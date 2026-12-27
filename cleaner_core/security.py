"""Security helpers: OS keyring credential vault, privacy masking, and local auth tokens."""

from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
from typing import Any

from .profiles import ProfilePaths

KEYRING_SERVICE = "cleargram.telegram_cleaner"

try:
    import keyring  # type: ignore
except ImportError:  # pragma: no cover - optional fallback
    keyring = None  # type: ignore


def _keyring_account(profile_name: str) -> str:
    return f"profile:{profile_name}:credentials"


def validate_credentials(api_id: int | str, api_hash: str, phone: str) -> tuple[int, str, str]:
    """Validate Telegram API credentials and E.164 phone number."""
    try:
        parsed_id = int(str(api_id).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("api_id must be a positive integer.") from exc
    if parsed_id <= 0:
        raise ValueError("api_id must be greater than zero.")

    clean_hash = str(api_hash or "").strip()
    if len(clean_hash) < 16 or any(ch.isspace() for ch in clean_hash):
        raise ValueError("api_hash appears invalid (expected 16+ non-whitespace characters).")

    clean_phone = str(phone or "").strip().replace(" ", "").replace("-", "")
    if not (clean_phone.startswith("+") and clean_phone[1:].isdigit() and 8 <= len(clean_phone) <= 18):
        raise ValueError("Phone must include '+' and country code (8-18 chars, e.g. +919876543210).")

    return parsed_id, clean_hash, clean_phone


def _read_keyring_secret(profile_name: str) -> dict[str, Any] | None:
    if keyring is None:
        return None
    try:
        raw = keyring.get_password(KEYRING_SERVICE, _keyring_account(profile_name))
        if not raw:
            return None
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except Exception:
        return None
    return None


def _write_keyring_secret(profile_name: str, payload: dict[str, Any]) -> bool:
    if keyring is None:
        return False
    try:
        keyring.set_password(KEYRING_SERVICE, _keyring_account(profile_name), json.dumps(payload))
        return True
    except Exception:
        return False


def _delete_keyring_secret(profile_name: str) -> bool:
    if keyring is None:
        return False
    try:
        keyring.delete_password(KEYRING_SERVICE, _keyring_account(profile_name))
        return True
    except Exception:
        return False


def load_saved_credentials(paths: ProfilePaths) -> tuple[tuple[int, str, str] | None, str]:
    """Load credentials from OS keyring first, falling back to config.json."""
    kr_data = _read_keyring_secret(paths.name)
    if kr_data:
        try:
            creds = validate_credentials(kr_data["api_id"], kr_data["api_hash"], kr_data["phone"])
            return creds, "keyring"
        except (KeyError, ValueError):
            pass

    if paths.config_file.exists():
        try:
            data = json.loads(paths.config_file.read_text(encoding="utf-8"))
            creds = validate_credentials(data["api_id"], data["api_hash"], data["phone"])
            return creds, "config.json"
        except (ValueError, KeyError, json.JSONDecodeError, TypeError):
            return None, "invalid_config"

    return None, "none"


def save_credentials(
    paths: ProfilePaths,
    api_id: int,
    api_hash: str,
    phone: str,
    *,
    prefer_keyring: bool = True,
    keep_json_backup: bool = False,
) -> str:
    """Persist validated credentials into OS keyring (or config.json fallback)."""
    parsed_id, clean_hash, clean_phone = validate_credentials(api_id, api_hash, phone)
    payload = {"api_id": parsed_id, "api_hash": clean_hash, "phone": clean_phone}

    if prefer_keyring and _write_keyring_secret(paths.name, payload):
        if not keep_json_backup and paths.config_file.exists():
            # Leave existing config.json intact if migrating? Caller decides; do not silently destroy user file unless asked.
            pass
        return "keyring"

    paths.config_file.parent.mkdir(parents=True, exist_ok=True)
    paths.config_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(paths.config_file, 0o600)
    except OSError:
        pass
    return "config.json"


def clear_credentials(paths: ProfilePaths, remove_config_json: bool = True, remove_session: bool = False) -> dict[str, bool]:
    """Delete stored credentials (and optionally session/report artifacts)."""
    removed_keyring = _delete_keyring_secret(paths.name)
    removed_json = False
    removed_session = False
    if remove_config_json and paths.config_file.exists():
        paths.config_file.unlink(missing_ok=True)
        removed_json = True
    if remove_session:
        for suffix in (".session", ".session-journal"):
            p = Path(f"{paths.session_path}{suffix}")
            if p.exists():
                p.unlink(missing_ok=True)
                removed_session = True
    return {
        "keyring": removed_keyring,
        "config_json": removed_json,
        "session": removed_session,
    }


def purge_reports_and_logs(paths: ProfilePaths) -> list[str]:
    """Delete plaintext scan report files and return removed filenames."""
    removed: list[str] = []
    for candidate in (paths.groups_report_file, paths.friends_report_file, paths.legacy_report_file):
        if candidate.exists():
            candidate.unlink(missing_ok=True)
            removed.append(candidate.name)
    return removed


def mask_phone(phone: str) -> str:
    """Return partially masked phone string safe for UI status badges."""
    clean = (phone or "").strip()
    if len(clean) <= 6:
        return clean
    return f"{clean[:3]}••••{clean[-3:]}"


def generate_local_auth_secret() -> tuple[str, str]:
    """Generate a high-entropy bearer/cookie token and 6-digit LAN pairing PIN."""
    token = secrets.token_urlsafe(32)
    pin = f"{secrets.randbelow(1_000_000):06d}"
    return token, pin
