"""Async Telegram & Demo service layer with scan diffing, quarantine, backups, and queue controls."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import random
from typing import Any, Awaitable, Callable
import uuid

from telethon import TelegramClient, errors
from telethon.tl.functions.account import UpdateNotifySettingsRequest
from telethon.tl.functions.folders import EditPeerFoldersRequest
from telethon.tl.functions.messages import DeleteHistoryRequest
from telethon.tl.types import (
    Channel,
    Chat,
    InputFolderPeer,
    InputNotifyPeer,
    InputPeerNotifySettings,
    User,
)

from .exporter import IncrementalCleanupLogger, write_chat_backup_files, write_report_if_changed
from .models import (
    AppSettings,
    ChatTarget,
    CleanupJobState,
    JobItemResult,
    ProtectedCounts,
    QuarantineEntry,
    ScanSnapshot,
)
from .profiles import ProfilePaths, get_profile_paths, list_profiles, validate_profile_name
from .rules import (
    add_rules_to_file,
    clean_snippet,
    compute_days_inactive,
    compute_noise_score,
    compute_smart_categories,
    load_rules_file,
    matches_rule,
    remove_rules_from_file,
    rule_identifier_for_target,
)
from .security import (
    clear_credentials,
    load_saved_credentials,
    mask_phone,
    purge_reports_and_logs,
    save_credentials,
    validate_credentials,
)

try:
    import qrcode
    import qrcode.image.svg
except ImportError:  # pragma: no cover - optional fallback
    qrcode = None  # type: ignore

SYSTEM_USER_IDS = {777000, 42777}
MIN_DELAY_SEC = 0.6
MAX_DELAY_SEC = 1.1


def classify_dialog(
    dialog: object,
    index_by_bucket: dict[str, int],
    me_id: int,
    previous_ids: set[int] | None = None,
    now: datetime | None = None,
) -> tuple[str, ChatTarget | None]:
    """Classify a dialog into protected ('BOT'/'SAVED'/'SYSTEM') or a removable ChatTarget."""
    entity = dialog.entity
    archived = bool(getattr(dialog, "archived", False))
    unread_count = int(getattr(dialog, "unread_count", 0) or 0)
    last_dt = getattr(dialog, "date", None)
    if last_dt is None and getattr(dialog, "message", None) is not None:
        last_dt = getattr(dialog.message, "date", None)
    last_iso, days_inactive = compute_days_inactive(last_dt, now=now)

    if isinstance(entity, User) or getattr(dialog, "is_user", False):
        entity_id = int(getattr(entity, "id", 0) or 0)
        if getattr(entity, "bot", False):
            return "BOT", None
        if getattr(entity, "is_self", False) or entity_id == me_id:
            return "SAVED", None
        if getattr(entity, "support", False) or entity_id in SYSTEM_USER_IDS:
            return "SYSTEM", None

        first = (getattr(entity, "first_name", "") or "").strip()
        last = (getattr(entity, "last_name", "") or "").strip()
        full_name = f"{first} {last}".strip()
        is_deleted = bool(getattr(entity, "deleted", False))
        is_contact = bool(getattr(entity, "contact", False))
        is_mutual = bool(getattr(entity, "mutual_contact", False))
        title = full_name or ("Deleted Account" if is_deleted else f"User-{entity_id}")
        snippet = clean_snippet(dialog)

        cats = compute_smart_categories(
            bucket="FRIEND",
            title=title,
            snippet=snippet,
            is_owner=False,
            is_archived=archived,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            unread_count=unread_count,
            days_inactive=days_inactive,
        )
        noise = compute_noise_score(
            bucket="FRIEND",
            is_owner=False,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            is_archived=archived,
            unread_count=unread_count,
            days_inactive=days_inactive,
            categories=cats,
        )

        idx = index_by_bucket["FRIEND"] = index_by_bucket["FRIEND"] + 1
        return "FRIEND", ChatTarget(
            index=idx,
            bucket="FRIEND",
            kind="FRIEND",
            title=title,
            username=getattr(entity, "username", "") or "",
            entity_id=entity_id,
            is_owner=False,
            is_archived=archived,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            snippet=snippet,
            dialog=dialog,
            is_mutual_contact=is_mutual,
            unread_count=unread_count,
            last_activity_iso=last_iso,
            days_inactive=days_inactive,
            categories=cats,
            noise_score=noise,
            is_new_since_last=(previous_ids is not None and entity_id not in previous_ids),
        )

    if isinstance(entity, Channel):
        kind = "SUPERGROUP" if getattr(entity, "megagroup", False) else "CHANNEL"
    elif isinstance(entity, Chat):
        kind = "GROUP"
    else:
        return "UNKNOWN", None

    entity_id = int(getattr(entity, "id", 0) or 0)
    title = getattr(dialog, "title", None) or getattr(entity, "title", "") or f"Untitled-{entity_id}"
    is_owner = bool(getattr(entity, "creator", False))
    snippet = clean_snippet(dialog)

    cats = compute_smart_categories(
        bucket="GROUP_CHANNEL",
        title=title,
        snippet=snippet,
        is_owner=is_owner,
        is_archived=archived,
        is_contact=False,
        is_deleted_account=False,
        unread_count=unread_count,
        days_inactive=days_inactive,
    )
    noise = compute_noise_score(
        bucket="GROUP_CHANNEL",
        is_owner=is_owner,
        is_contact=False,
        is_deleted_account=False,
        is_archived=archived,
        unread_count=unread_count,
        days_inactive=days_inactive,
        categories=cats,
    )

    idx = index_by_bucket["GROUP_CHANNEL"] = index_by_bucket["GROUP_CHANNEL"] + 1
    return kind, ChatTarget(
        index=idx,
        bucket="GROUP_CHANNEL",
        kind=kind,
        title=title,
        username=getattr(entity, "username", "") or "",
        entity_id=entity_id,
        is_owner=is_owner,
        is_archived=archived,
        is_contact=False,
        is_deleted_account=False,
        snippet=snippet if snippet != "[empty]" else "",
        dialog=dialog,
        unread_count=unread_count,
        last_activity_iso=last_iso,
        days_inactive=days_inactive,
        categories=cats,
        noise_score=noise,
        is_new_since_last=(previous_ids is not None and entity_id not in previous_ids),
    )


def build_demo_snapshot(profile_name: str = "default") -> ScanSnapshot:
    """Build a synthetic, non-PII dataset for safe UI preview and automated verification."""
    now = datetime.now(timezone.utc)

    def make_item(
        index: int,
        bucket: str,
        kind: str,
        title: str,
        username: str,
        entity_id: int,
        *,
        is_owner: bool = False,
        is_archived: bool = False,
        is_contact: bool = False,
        is_deleted: bool = False,
        unread: int = 0,
        days_ago: int = 12,
        snippet: str = "",
        is_new: bool = False,
    ) -> ChatTarget:
        dt = now - timedelta(days=days_ago)
        cats = compute_smart_categories(
            bucket=bucket,
            title=title,
            snippet=snippet,
            is_owner=is_owner,
            is_archived=is_archived,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            unread_count=unread,
            days_inactive=days_ago,
        )
        noise = compute_noise_score(
            bucket=bucket,
            is_owner=is_owner,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            is_archived=is_archived,
            unread_count=unread,
            days_inactive=days_ago,
            categories=cats,
        )
        return ChatTarget(
            index=index,
            bucket=bucket,
            kind=kind,
            title=title,
            username=username,
            entity_id=entity_id,
            is_owner=is_owner,
            is_archived=is_archived,
            is_contact=is_contact,
            is_deleted_account=is_deleted,
            snippet=snippet,
            dialog=None,
            is_mutual_contact=is_contact and not is_deleted,
            unread_count=unread,
            last_activity_iso=dt.isoformat(),
            days_inactive=days_ago,
            categories=cats,
            noise_score=noise,
            is_new_since_last=is_new,
        )

    groups = [
        make_item(1, "GROUP_CHANNEL", "SUPERGROUP", "Python India Community", "pyindia", 2001001, unread=14, days_ago=3, snippet="Weekly meetup slides posted"),
        make_item(2, "GROUP_CHANNEL", "CHANNEL", "Daily Crypto Signals VIP", "cryptosignals_demo", 2001002, is_archived=True, unread=420, days_ago=145, snippet="Join VIP signal room now", is_new=True),
        make_item(3, "GROUP_CHANNEL", "SUPERGROUP", "Weekend Football Turf", "", 2001003, is_owner=True, unread=0, days_ago=6, snippet="Sunday 7 AM slot booked"),
        make_item(4, "GROUP_CHANNEL", "CHANNEL", "Movie Request Dump 2024", "moviereq_dump", 2001004, is_archived=True, unread=890, days_ago=240, snippet="New release uploaded"),
        make_item(5, "GROUP_CHANNEL", "GROUP", "Old Hackathon Team 2023", "", 2001005, unread=2, days_ago=410, snippet="Final zip submitted"),
        make_item(6, "GROUP_CHANNEL", "CHANNEL", "Tech Release Notes", "techreleases", 2001006, unread=65, days_ago=19, snippet="v2.4 release notes"),
    ]

    friends = [
        make_item(1, "FRIEND", "FRIEND", "Arjun Mehta", "arjun_m", 3001001, is_contact=True, unread=0, days_ago=1, snippet="See you at standup tomorrow"),
        make_item(2, "FRIEND", "FRIEND", "Deleted Account", "", 3001002, is_deleted=True, is_archived=True, unread=0, days_ago=380, snippet="[empty]"),
        make_item(3, "FRIEND", "FRIEND", "Priya Nair", "priya_design", 3001003, is_contact=True, unread=1, days_ago=4, snippet="Sent the Figma tokens link"),
        make_item(4, "FRIEND", "FRIEND", "Promo Offer Bot-Like", "promo_deals99", 3001004, unread=12, days_ago=110, snippet="Claim exclusive airdrop bonus", is_new=True),
        make_item(5, "FRIEND", "FRIEND", "Deleted Account", "", 3001005, is_deleted=True, unread=0, days_ago=290, snippet="[media/no text]"),
        make_item(6, "FRIEND", "FRIEND", "Karthik Dev", "karthik_dev", 3001006, is_contact=True, unread=0, days_ago=95, snippet="Thanks for the script"),
    ]

    return ScanSnapshot(
        profile=profile_name,
        scanned_at=now.isoformat(),
        me_display="Demo Workspace",
        me_username="demo_account",
        protected=ProtectedCounts(bots=18, saved=1, system=1),
        groups=groups,
        friends=friends,
        is_demo=True,
    )


class TelegramCleanerService:
    """Coordinates credentials, auth (QR/OTP), scan caching, quarantine, backups, and execution."""

    def __init__(
        self,
        base_dir: Path,
        *,
        demo_mode: bool = False,
        initial_profile: str | None = None,
    ) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.settings_file = self.base_dir / ".cleargram" / "settings.json"
        self.settings = self._load_settings()
        self.demo_mode = demo_mode
        active_prof = validate_profile_name(initial_profile) if initial_profile else self.settings.active_profile
        self.paths: ProfilePaths = get_profile_paths(self.base_dir, active_prof)
        self.paths.ensure_dirs()

        self._client: TelegramClient | None = None
        self._pending_phone: str = ""
        self._qr_login_obj: Any = None
        self._qr_task: asyncio.Task[Any] | None = None
        self._qr_status: str = "idle"
        self._qr_error: str = ""

        self.snapshot: ScanSnapshot | None = None
        self.keep_group_ids: set[int] = set()
        self.keep_friend_ids: set[int] = set()

        self.job_state: CleanupJobState | None = None
        self._job_task: asyncio.Task[Any] | None = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._cancel_requested = False

        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

        if self.demo_mode:
            self.load_demo_data()

    # ------------------------------------------------------------------
    # Event broadcasting (SSE)
    # ------------------------------------------------------------------
    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        payload = {"type": event_type, "data": data}
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    # ------------------------------------------------------------------
    # Settings & Profiles (cross-device sync)
    # ------------------------------------------------------------------
    def _load_settings(self) -> AppSettings:
        if self.settings_file.exists():
            try:
                raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return AppSettings.from_dict(raw)
            except (json.JSONDecodeError, OSError):
                pass
        return AppSettings()

    def update_settings(self, patch: dict[str, Any]) -> AppSettings:
        current = self.settings.to_dict()
        for key in (
            "theme",
            "default_delete_scope",
            "mask_snippets",
            "auto_save_keeps",
            "backup_before_delete",
            "onboarding_completed",
            "desktop_notifications",
        ):
            if key in patch:
                current[key] = patch[key]
        current["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.settings = AppSettings.from_dict(current)
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(
            json.dumps(self.settings.to_dict(), indent=2) + "\n",
            encoding="utf-8",
        )
        self._emit("settings", self.settings.to_dict())
        return self.settings

    async def switch_profile(self, profile_name: str) -> dict[str, Any]:
        slug = validate_profile_name(profile_name)
        if self.job_state and self.job_state.status in {"running", "paused"}:
            raise RuntimeError("Cannot switch profiles while a cleanup job is active.")
        await self.disconnect()
        self.paths = get_profile_paths(self.base_dir, slug)
        self.paths.ensure_dirs()
        self.snapshot = None
        self.keep_group_ids.clear()
        self.keep_friend_ids.clear()
        self.job_state = None
        self.settings.active_profile = slug
        self.update_settings({"active_profile": slug})
        if self.demo_mode:
            self.load_demo_data()
        return await self.get_status()

    def list_available_profiles(self) -> list[str]:
        return list_profiles(self.base_dir)

    # ------------------------------------------------------------------
    # Credentials & Auth (Phone/OTP/2FA + QR)
    # ------------------------------------------------------------------
    def get_credentials_info(self) -> dict[str, Any]:
        creds, source = load_saved_credentials(self.paths)
        if creds:
            api_id, _, phone = creds
            return {
                "configured": True,
                "source": source,
                "api_id": api_id,
                "phone_masked": mask_phone(phone),
            }
        return {"configured": False, "source": source, "api_id": None, "phone_masked": ""}

    def store_credentials(self, api_id: int | str, api_hash: str, phone: str, *, prefer_keyring: bool = True) -> dict[str, Any]:
        parsed_id, clean_hash, clean_phone = validate_credentials(api_id, api_hash, phone)
        self.demo_mode = False
        storage = save_credentials(
            self.paths,
            parsed_id,
            clean_hash,
            clean_phone,
            prefer_keyring=prefer_keyring,
        )
        return {
            "configured": True,
            "source": storage,
            "api_id": parsed_id,
            "phone_masked": mask_phone(clean_phone),
        }

    def wipe_credentials(self, *, remove_session: bool = False, purge_reports: bool = False) -> dict[str, Any]:
        res = clear_credentials(self.paths, remove_config_json=True, remove_session=remove_session)
        removed_reports = purge_reports_and_logs(self.paths) if purge_reports else []
        return {"cleared": res, "removed_reports": removed_reports}

    async def _ensure_client(self, api_id: int | None = None, api_hash: str | None = None) -> TelegramClient:
        if self._client is not None:
            if not self._client.is_connected():
                await self._client.connect()
            return self._client

        if api_id is None or api_hash is None:
            creds, _ = load_saved_credentials(self.paths)
            if not creds:
                raise RuntimeError("Telegram API credentials are not configured yet.")
            api_id, api_hash, _ = creds

        self._client = TelegramClient(str(self.paths.session_path), api_id, api_hash)
        await self._client.connect()
        return self._client

    async def disconnect(self) -> None:
        if self._qr_task and not self._qr_task.done():
            self._qr_task.cancel()
        self._qr_task = None
        self._qr_login_obj = None
        self._qr_status = "idle"
        if self._client is not None:
            try:
                await self._client.disconnect()
            finally:
                self._client = None

    async def get_status(self) -> dict[str, Any]:
        creds_info = self.get_credentials_info()
        authorized = False
        me_display = ""
        me_username = ""
        if self.demo_mode:
            authorized = True
            me_display = "Demo Workspace"
            me_username = "demo_account"
        elif self._client is not None and self._client.is_connected():
            try:
                authorized = await self._client.is_user_authorized()
                if authorized:
                    me = await self._client.get_me()
                    me_display = f"{getattr(me, 'first_name', '') or ''} {getattr(me, 'last_name', '') or ''}".strip() or "Telegram User"
                    me_username = getattr(me, "username", "") or ""
            except Exception:
                authorized = False
        elif creds_info["configured"] and Path(f"{self.paths.session_path}.session").exists():
            # Avoid blocking startup; only mark session_file_present
            pass

        return {
            "demo_mode": self.demo_mode,
            "profile": self.paths.name,
            "profiles": self.list_available_profiles(),
            "credentials": creds_info,
            "session_exists": Path(f"{self.paths.session_path}.session").exists(),
            "authorized": authorized,
            "me_display": me_display,
            "me_username": me_username,
            "qr_status": self._qr_status,
            "qr_error": self._qr_error,
            "settings": self.settings.to_dict(),
            "quarantine_count": len(self.load_quarantine()),
            "has_snapshot": self.snapshot is not None,
            "job": self.job_state.to_dict() if self.job_state else None,
        }

    async def connect_existing_session(self) -> dict[str, Any]:
        if self.demo_mode:
            return await self.get_status()
        client = await self._ensure_client()
        try:
            if await client.is_user_authorized():
                return await self.get_status()
            return {**(await self.get_status()), "needs_login": True}
        except (errors.AuthKeyUnregisteredError, errors.SessionRevokedError) as exc:
            await self.disconnect()
            raise RuntimeError("Saved Telegram session expired or was revoked. Clear the session and sign in again.") from exc

    async def start_phone_login(self, phone: str | None = None) -> dict[str, Any]:
        self.demo_mode = False
        creds, _ = load_saved_credentials(self.paths)
        target_phone = (phone or (creds[2] if creds else "")).strip().replace(" ", "").replace("-", "")
        if not (target_phone.startswith("+") and target_phone[1:].isdigit() and 8 <= len(target_phone) <= 18):
            raise ValueError("Valid phone number with country code is required (e.g. +919876543210).")
        client = await self._ensure_client()
        if await client.is_user_authorized():
            return {"status": "authorized"}
        await client.send_code_request(target_phone)
        self._pending_phone = target_phone
        return {"status": "code_sent", "phone_masked": mask_phone(target_phone)}

    async def verify_phone_code(self, code: str) -> dict[str, Any]:
        if self.demo_mode:
            return {"status": "authorized"}
        client = await self._ensure_client()
        clean_code = (code or "").strip()
        if not clean_code:
            raise ValueError("Enter the OTP code sent to your Telegram app.")
        try:
            await client.sign_in(self._pending_phone, clean_code)
            return {"status": "authorized"}
        except errors.SessionPasswordNeededError:
            return {"status": "password_required"}
        except errors.PhoneCodeInvalidError as exc:
            raise ValueError("Incorrect OTP code. Please check Telegram and try again.") from exc
        except errors.PhoneCodeExpiredError as exc:
            raise ValueError("OTP code expired. Request a new login code.") from exc

    async def verify_2fa_password(self, password: str) -> dict[str, Any]:
        if self.demo_mode:
            return {"status": "authorized"}
        client = await self._ensure_client()
        try:
            await client.sign_in(password=password)
            return {"status": "authorized"}
        except errors.PasswordHashInvalidError as exc:
            raise ValueError("Incorrect 2-Step Verification password.") from exc

    async def start_qr_login(self) -> dict[str, Any]:
        """Begin Telethon QR login and return SVG markup + URL."""
        self.demo_mode = False
        if qrcode is None:
            raise RuntimeError("QR rendering package 'qrcode' is not installed. Use Phone + OTP login instead.")
        client = await self._ensure_client()
        if await client.is_user_authorized():
            self._qr_status = "authorized"
            return {"status": "authorized", "svg": "", "url": ""}

        if self._qr_task and not self._qr_task.done():
            self._qr_task.cancel()

        self._qr_error = ""
        self._qr_login_obj = await client.qr_login()
        self._qr_status = "pending"

        svg_buf = io.BytesIO()
        img = qrcode.make(self._qr_login_obj.url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
        img.save(svg_buf)
        svg_text = svg_buf.getvalue().decode("utf-8")

        async def _wait_qr() -> None:
            try:
                await self._qr_login_obj.wait(timeout=120)
                self._qr_status = "authorized"
                self._emit("auth", {"status": "authorized"})
            except errors.SessionPasswordNeededError:
                self._qr_status = "password_required"
                self._emit("auth", {"status": "password_required"})
            except asyncio.TimeoutError:
                self._qr_status = "expired"
                self._emit("auth", {"status": "expired"})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                self._qr_status = "error"
                self._qr_error = str(exc)
                self._emit("auth", {"status": "error", "message": self._qr_error})

        self._qr_task = asyncio.create_task(_wait_qr())
        return {"status": "pending", "svg": svg_text, "url": self._qr_login_obj.url}

    # ------------------------------------------------------------------
    # Scanning, Rule Matching & Keep Toggling
    # ------------------------------------------------------------------
    def _load_previous_ids(self) -> set[int] | None:
        if not self.paths.last_scan_file.exists():
            return None
        try:
            data = json.loads(self.paths.last_scan_file.read_text(encoding="utf-8"))
            ids = data.get("entity_ids")
            if isinstance(ids, list):
                return {int(x) for x in ids}
        except (json.JSONDecodeError, OSError, ValueError):
            pass
        return None

    def _save_last_scan_ids(self, snapshot: ScanSnapshot) -> None:
        all_ids = [t.entity_id for t in snapshot.groups] + [t.entity_id for t in snapshot.friends]
        payload = {"scanned_at": snapshot.scanned_at, "entity_ids": all_ids}
        self.paths.last_scan_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.last_scan_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def _apply_saved_rules_to_snapshot(self, snapshot: ScanSnapshot) -> None:
        group_rules = load_rules_file(self.paths.keep_groups_file)
        friend_rules = load_rules_file(self.paths.keep_friends_file)

        self.keep_group_ids = {
            t.entity_id for t in snapshot.groups if matches_rule(t, group_rules, allow_partial_title=False)
        }
        self.keep_friend_ids = {
            t.entity_id for t in snapshot.friends if matches_rule(t, friend_rules, word_boundary=True)
        }

    def load_demo_data(self) -> ScanSnapshot:
        self.demo_mode = True
        snap = build_demo_snapshot(self.paths.name)
        self.snapshot = snap
        self._apply_saved_rules_to_snapshot(snap)
        # Keep realistic contacts in demo mode by default so UI demonstrates Keep vs Remove cleanly
        for f in snap.friends:
            if f.is_contact and not f.is_deleted_account:
                self.keep_friend_ids.add(f.entity_id)
        for g in snap.groups:
            if g.is_owner:
                self.keep_group_ids.add(g.entity_id)
        return snap

    async def scan_dialogs(self, *, force_demo: bool = False) -> ScanSnapshot:
        if force_demo or self.demo_mode:
            snap = self.load_demo_data()
            self._emit("scan_done", self.get_serialized_snapshot())
            return snap

        client = await self._ensure_client()
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session is not authorized. Please sign in first.")

        me = await client.get_me()
        me_display = f"{getattr(me, 'first_name', '') or ''} {getattr(me, 'last_name', '') or ''}".strip() or "Telegram User"
        me_username = getattr(me, "username", "") or ""
        previous_ids = self._load_previous_ids()
        now = datetime.now(timezone.utc)

        groups: list[ChatTarget] = []
        friends: list[ChatTarget] = []
        counters = {"GROUP_CHANNEL": 0, "FRIEND": 0}
        protected = {"BOT": 0, "SAVED": 0, "SYSTEM": 0}
        seen = 0

        async for dialog in client.iter_dialogs(ignore_migrated=True):
            kind, target = classify_dialog(dialog, counters, me.id, previous_ids=previous_ids, now=now)
            seen += 1
            if kind in protected:
                protected[kind] += 1
            elif target is not None:
                if target.bucket == "FRIEND":
                    friends.append(target)
                else:
                    groups.append(target)
            if seen % 25 == 0:
                self._emit("scan_progress", {"scanned": seen, "groups": len(groups), "friends": len(friends)})

        snap = ScanSnapshot(
            profile=self.paths.name,
            scanned_at=now.isoformat(),
            me_display=me_display,
            me_username=me_username,
            protected=ProtectedCounts(bots=protected["BOT"], saved=protected["SAVED"], system=protected["SYSTEM"]),
            groups=groups,
            friends=friends,
            is_demo=False,
        )
        self.snapshot = snap
        self._apply_saved_rules_to_snapshot(snap)
        self._save_last_scan_ids(snap)
        self._write_both_reports()
        self._emit("scan_done", self.get_serialized_snapshot())
        return snap

    def _write_both_reports(self) -> None:
        if not self.snapshot:
            return
        keep_group_idx = {t.index for t in self.snapshot.groups if t.entity_id in self.keep_group_ids}
        keep_friend_idx = {t.index for t in self.snapshot.friends if t.entity_id in self.keep_friend_ids}
        write_report_if_changed(
            self.paths.groups_report_file,
            "GROUPS & CHANNELS Preview",
            self.snapshot.groups,
            keep_group_idx,
            self.snapshot.protected.summary_text(),
            mask_snippets=self.settings.mask_snippets,
        )
        write_report_if_changed(
            self.paths.friends_report_file,
            "FRIENDS / PERSONAL DMs Preview",
            self.snapshot.friends,
            keep_friend_idx,
            self.snapshot.protected.summary_text(),
            mask_snippets=self.settings.mask_snippets,
        )

    def get_serialized_snapshot(self) -> dict[str, Any]:
        if not self.snapshot:
            return {"snapshot": None, "keep_group_ids": [], "keep_friend_ids": []}
        return {
            "snapshot": self.snapshot.to_dict(mask_snippets=self.settings.mask_snippets),
            "keep_group_ids": sorted(self.keep_group_ids),
            "keep_friend_ids": sorted(self.keep_friend_ids),
            "group_rules": load_rules_file(self.paths.keep_groups_file),
            "friend_rules": load_rules_file(self.paths.keep_friends_file),
        }

    def update_keep_selection(
        self,
        bucket: str,
        entity_ids: list[int],
        keep: bool,
        *,
        persist_rules: bool | None = None,
    ) -> dict[str, Any]:
        if not self.snapshot:
            raise RuntimeError("No scanned chats available yet.")
        should_persist = self.settings.auto_save_keeps if persist_rules is None else persist_rules

        if bucket == "GROUP_CHANNEL":
            targets = [t for t in self.snapshot.groups if t.entity_id in set(entity_ids)]
            keep_set = self.keep_group_ids
            rule_path = self.paths.keep_groups_file
        elif bucket == "FRIEND":
            targets = [t for t in self.snapshot.friends if t.entity_id in set(entity_ids)]
            keep_set = self.keep_friend_ids
            rule_path = self.paths.keep_friends_file
        else:
            raise ValueError("Invalid bucket. Expected GROUP_CHANNEL or FRIEND.")

        rule_tokens: list[str] = []
        rule_removals: list[str] = []
        for t in targets:
            ident = rule_identifier_for_target(t)
            if keep:
                keep_set.add(t.entity_id)
                rule_tokens.append(ident)
            else:
                keep_set.discard(t.entity_id)
                rule_removals.extend([ident, t.title, str(t.entity_id)])
                if t.username:
                    rule_removals.append(f"@{t.username.lstrip('@')}")

        if should_persist and targets:
            if keep:
                add_rules_to_file(rule_path, rule_tokens)
            else:
                remove_rules_from_file(rule_path, rule_removals)

        self._write_both_reports()
        return self.get_serialized_snapshot()

    def set_rules(self, bucket: str, rules: list[str]) -> dict[str, Any]:
        from .rules import save_rules_file

        path = self.paths.keep_groups_file if bucket == "GROUP_CHANNEL" else self.paths.keep_friends_file
        saved = save_rules_file(path, rules)
        if self.snapshot:
            self._apply_saved_rules_to_snapshot(self.snapshot)
            self._write_both_reports()
        return {"rules": saved, **self.get_serialized_snapshot()}

    # ------------------------------------------------------------------
    # Quarantine persistence
    # ------------------------------------------------------------------
    def load_quarantine(self) -> list[dict[str, Any]]:
        if not self.paths.quarantine_file.exists():
            return []
        try:
            data = json.loads(self.paths.quarantine_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def _save_quarantine(self, entries: list[dict[str, Any]]) -> None:
        self.paths.quarantine_file.parent.mkdir(parents=True, exist_ok=True)
        self.paths.quarantine_file.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    # ------------------------------------------------------------------
    # Batch Execution: Dry-Run / Quarantine / Restore / Delete
    # ------------------------------------------------------------------
    async def _export_target_backup(self, target: ChatTarget) -> str:
        messages: list[dict[str, str]] = []
        if self.demo_mode or target.dialog is None:
            messages.append({
                "date": target.last_activity_iso or datetime.now(timezone.utc).isoformat(),
                "sender": target.title,
                "text": target.snippet or "Archived demo snapshot message.",
            })
        elif self._client is not None:
            async for msg in self._client.iter_messages(target.dialog.entity, limit=200):
                text = (getattr(msg, "message", "") or getattr(msg, "text", "") or "").strip() or "[media/no text]"
                sender_obj = await msg.get_sender()
                sender_name = (
                    getattr(sender_obj, "first_name", None)
                    or getattr(sender_obj, "title", None)
                    or str(getattr(msg, "sender_id", "Unknown"))
                )
                msg_dt = getattr(msg, "date", None)
                messages.append({
                    "date": msg_dt.isoformat() if msg_dt else "",
                    "sender": str(sender_name),
                    "text": text,
                })
            messages.reverse()
        _, html_path = write_chat_backup_files(self.paths.backups_dir, target, messages)
        return str(html_path)

    def _resolve_targets_by_ids(self, entity_ids: list[int]) -> list[ChatTarget]:
        if not self.snapshot:
            raise RuntimeError("Scan chats first before running an action.")
        wanted = set(entity_ids)
        all_targets = [*self.snapshot.groups, *self.snapshot.friends]
        selected: list[ChatTarget] = []
        for t in all_targets:
            if t.entity_id not in wanted:
                continue
            if t.bucket == "GROUP_CHANNEL" and t.entity_id in self.keep_group_ids:
                continue
            if t.bucket == "FRIEND" and t.entity_id in self.keep_friend_ids:
                continue
            selected.append(t)
        return selected

    async def start_job(
        self,
        *,
        action_mode: str,
        entity_ids: list[int],
        revoke_friends: bool = False,
        backup_before_delete: bool = False,
        confirm_phrase: str = "",
    ) -> CleanupJobState:
        if action_mode not in {"dry_run", "quarantine", "restore", "delete"}:
            raise ValueError("Unsupported action_mode.")
        if self._job_task and not self._job_task.done():
            raise RuntimeError("Another job is already running.")
        if action_mode == "delete" and confirm_phrase.strip() != "YES DELETE":
            raise ValueError("Confirmation phrase must exactly match 'YES DELETE'.")

        if action_mode == "restore":
            quarantine_map = {int(q["entity_id"]): q for q in self.load_quarantine()}
            targets: list[ChatTarget] = []
            if self.snapshot:
                for t in [*self.snapshot.groups, *self.snapshot.friends]:
                    if t.entity_id in set(entity_ids) and t.entity_id in quarantine_map:
                        targets.append(t)
            for eid in entity_ids:
                if eid in quarantine_map and not any(t.entity_id == eid for t in targets):
                    q = quarantine_map[eid]
                    targets.append(
                        ChatTarget(
                            index=0,
                            bucket=q["bucket"],
                            kind=q["kind"],
                            title=q["title"],
                            username=q.get("username", ""),
                            entity_id=eid,
                            is_owner=False,
                            is_archived=True,
                            is_contact=False,
                            is_deleted_account=False,
                            snippet="",
                        )
                    )
        else:
            quarantine_map = {int(q["entity_id"]): q for q in self.load_quarantine()}
            if self.snapshot is not None:
                targets = self._resolve_targets_by_ids(entity_ids)
                # Also allow purging quarantined items not present in current snapshot
                if action_mode == "delete":
                    resolved_ids = {t.entity_id for t in targets}
                    for eid in entity_ids:
                        if eid not in resolved_ids and eid in quarantine_map:
                            q = quarantine_map[eid]
                            targets.append(
                                ChatTarget(
                                    index=0,
                                    bucket=q["bucket"],
                                    kind=q["kind"],
                                    title=q["title"],
                                    username=q.get("username", ""),
                                    entity_id=eid,
                                    is_owner=False,
                                    is_archived=True,
                                    is_contact=False,
                                    is_deleted_account=False,
                                    snippet="",
                                )
                            )
            elif action_mode == "delete":
                targets = [
                    ChatTarget(
                        index=0,
                        bucket=q["bucket"],
                        kind=q["kind"],
                        title=q["title"],
                        username=q.get("username", ""),
                        entity_id=int(q["entity_id"]),
                        is_owner=False,
                        is_archived=True,
                        is_contact=False,
                        is_deleted_account=False,
                        snippet="",
                    )
                    for eid in entity_ids
                    if (q := quarantine_map.get(eid)) is not None
                ]
                if not targets:
                    raise RuntimeError("Scan chats first before running an action.")
            else:
                targets = self._resolve_targets_by_ids(entity_ids)

        if not targets:
            raise ValueError("No eligible chats selected (kept chats are excluded automatically).")

        job = CleanupJobState(
            job_id=uuid.uuid4().hex[:10],
            status="running",
            action_mode=action_mode,
            revoke_friends=revoke_friends,
            total=len(targets),
            started_at=datetime.now(timezone.utc).isoformat(),
            log_path=str(self.paths.log_file),
            items=[
                JobItemResult(
                    entity_id=t.entity_id,
                    bucket=t.bucket,
                    kind=t.kind,
                    title=t.title,
                    status="pending",
                )
                for t in targets
            ],
        )
        self.job_state = job
        self._pause_event.set()
        self._cancel_requested = False

        async def _runner() -> None:
            await self._execute_job(job, targets, backup_before_delete=backup_before_delete)

        self._job_task = asyncio.create_task(_runner())
        return job

    def pause_job(self) -> CleanupJobState:
        if not self.job_state or self.job_state.status != "running":
            raise RuntimeError("No running job to pause.")
        self._pause_event.clear()
        self.job_state.status = "paused"
        self._emit("job_update", self.job_state.to_dict())
        return self.job_state

    def resume_job(self) -> CleanupJobState:
        if not self.job_state or self.job_state.status != "paused":
            raise RuntimeError("No paused job to resume.")
        self.job_state.status = "running"
        self._pause_event.set()
        self._emit("job_update", self.job_state.to_dict())
        return self.job_state

    def cancel_job(self) -> CleanupJobState:
        if not self.job_state or self.job_state.status not in {"running", "paused"}:
            raise RuntimeError("No active job to cancel.")
        self._cancel_requested = True
        self._pause_event.set()
        return self.job_state

    async def _execute_job(
        self,
        job: CleanupJobState,
        targets: list[ChatTarget],
        *,
        backup_before_delete: bool,
    ) -> None:
        logger = IncrementalCleanupLogger(
            self.paths.log_file,
            job.total,
            f"action={job.action_mode} | revoke_friends={job.revoke_friends} | demo={self.demo_mode}",
        )
        quarantine_entries = {int(q["entity_id"]): q for q in self.load_quarantine()}

        try:
            for pos, target in enumerate(targets, start=1):
                await self._pause_event.wait()
                if self._cancel_requested:
                    for item in job.items[pos - 1 :]:
                        if item.status == "pending":
                            item.status = "skipped"
                            job.skipped += 1
                    job.status = "cancelled"
                    logger.log_line(f"Job cancelled safely at item {pos}/{job.total}.")
                    break

                job.current_title = target.title
                item = job.items[pos - 1]
                self._emit("job_update", job.to_dict())

                if job.action_mode == "dry_run":
                    await asyncio.sleep(0.03 if self.demo_mode else 0.02)
                    item.status = "dry_run"
                    item.detail = f"Would {'revoke & ' if job.revoke_friends and target.bucket == 'FRIEND' else ''}remove [{target.kind}]"
                    job.done += 1
                    logger.log_line(f"[{pos}/{job.total}] DRY-RUN [{target.kind}] {target.title} (id={target.entity_id})")
                    self._emit("job_update", job.to_dict())
                    continue

                if backup_before_delete and job.action_mode == "delete":
                    try:
                        bpath = await self._export_target_backup(target)
                        job.backup_paths.append(bpath)
                    except Exception as exc:
                        logger.log_line(f"[{pos}/{job.total}] BACKUP_WARN {target.title}: {exc}")

                if self.demo_mode or (target.dialog is None and job.action_mode != "restore"):
                    await asyncio.sleep(0.05)
                    if job.action_mode == "quarantine":
                        quarantine_entries[target.entity_id] = QuarantineEntry(
                            entity_id=target.entity_id,
                            bucket=target.bucket,
                            kind=target.kind,
                            title=target.title,
                            username=target.username,
                            quarantined_at=datetime.now(timezone.utc).isoformat(),
                        ).to_dict()
                        item.status = "quarantined"
                    elif job.action_mode == "restore":
                        quarantine_entries.pop(target.entity_id, None)
                        item.status = "restored"
                    else:
                        quarantine_entries.pop(target.entity_id, None)
                        item.status = "removed"
                    job.done += 1
                    logger.log_line(f"[{pos}/{job.total}] {item.status.upper()} [{target.kind}] {target.title} (id={target.entity_id})")
                    self._emit("job_update", job.to_dict())
                    continue

                # Live Telethon Execution
                client = await self._ensure_client()
                revoke = job.revoke_friends if target.bucket == "FRIEND" else False
                while True:
                    try:
                        entity = target.dialog.entity if target.dialog is not None else await client.get_entity(target.entity_id)
                        input_peer = await client.get_input_entity(entity)
                        if job.action_mode == "quarantine":
                            await client(EditPeerFoldersRequest(folder_peers=[InputFolderPeer(peer=input_peer, folder_id=1)]))
                            mute_forever = datetime.now(timezone.utc) + timedelta(days=3650)
                            await client(
                                UpdateNotifySettingsRequest(
                                    peer=InputNotifyPeer(peer=input_peer),
                                    settings=InputPeerNotifySettings(silent=True, mute_until=mute_forever),
                                )
                            )
                            quarantine_entries[target.entity_id] = QuarantineEntry(
                                entity_id=target.entity_id,
                                bucket=target.bucket,
                                kind=target.kind,
                                title=target.title,
                                username=target.username,
                                quarantined_at=datetime.now(timezone.utc).isoformat(),
                            ).to_dict()
                            item.status = "quarantined"
                        elif job.action_mode == "restore":
                            await client(EditPeerFoldersRequest(folder_peers=[InputFolderPeer(peer=input_peer, folder_id=0)]))
                            await client(
                                UpdateNotifySettingsRequest(
                                    peer=InputNotifyPeer(peer=input_peer),
                                    settings=InputPeerNotifySettings(
                                        silent=False,
                                        mute_until=datetime.fromtimestamp(0, tz=timezone.utc),
                                    ),
                                )
                            )
                            quarantine_entries.pop(target.entity_id, None)
                            item.status = "restored"
                        else:
                            res = await client.delete_dialog(entity, revoke=revoke)
                            if target.bucket == "FRIEND" and getattr(res, "offset", 0) > 0:
                                while getattr(res, "offset", 0) > 0:
                                    res = await client(
                                        DeleteHistoryRequest(peer=input_peer, max_id=0, just_clear=False, revoke=revoke)
                                    )
                            quarantine_entries.pop(target.entity_id, None)
                            item.status = "removed"

                        job.done += 1
                        logger.log_line(
                            f"[{pos}/{job.total}] {item.status.upper()} [{target.kind}] {target.title} (id={target.entity_id})"
                        )
                        break
                    except errors.FloodWaitError as wait_err:
                        wait_s = int(getattr(wait_err, "seconds", 10)) + 2
                        logger.log_line(f"  [RATE LIMIT] Waiting {wait_s}s for Telegram FloodWait...")
                        for remaining in range(wait_s, 0, -1):
                            if self._cancel_requested:
                                break
                            job.flood_wait_sec = remaining
                            self._emit("job_update", job.to_dict())
                            await asyncio.sleep(1)
                        job.flood_wait_sec = 0
                    except (errors.ChannelPrivateError, errors.UserNotParticipantError):
                        quarantine_entries.pop(target.entity_id, None)
                        item.status = "closed"
                        item.detail = "Already removed/private"
                        job.done += 1
                        logger.log_line(
                            f"[{pos}/{job.total}] CLOSED [{target.kind}] {target.title} (already removed/private)"
                        )
                        break
                    except Exception as exc:  # noqa: BLE001 - isolate individual target failure
                        item.status = "failed"
                        item.detail = f"{type(exc).__name__}: {exc}"
                        job.failed += 1
                        logger.log_line(f"[{pos}/{job.total}] FAILED [{target.kind}] {target.title}: {item.detail}")
                        break

                self._emit("job_update", job.to_dict())
                if pos < job.total and not self._cancel_requested:
                    await asyncio.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC))

            # Update in-memory snapshot after destructive removal in demo or live
            if job.action_mode == "delete" and self.snapshot:
                removed_ids = {i.entity_id for i in job.items if i.status in {"removed", "closed"}}
                self.snapshot.groups = [g for g in self.snapshot.groups if g.entity_id not in removed_ids]
                self.snapshot.friends = [f for f in self.snapshot.friends if f.entity_id not in removed_ids]
                self._write_both_reports()

            self._save_quarantine(list(quarantine_entries.values()))
            if job.status == "running":
                job.status = "completed"
            job.current_title = ""
            job.finished_at = datetime.now(timezone.utc).isoformat()
            self._emit("job_update", job.to_dict())
            if self.snapshot:
                self._emit("scan_done", self.get_serialized_snapshot())
        except Exception as exc:
            job.status = "error"
            job.error_message = f"{type(exc).__name__}: {exc}"
            job.finished_at = datetime.now(timezone.utc).isoformat()
            self._emit("job_update", job.to_dict())
        finally:
            logger.close(f"Summary: done={job.done}, failed={job.failed}, skipped={job.skipped}")
