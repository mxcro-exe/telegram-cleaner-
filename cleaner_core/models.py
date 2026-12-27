"""Core domain models for Telegram Cleaner."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProtectedCounts:
    """Counts of chats always excluded from deletion."""

    bots: int = 0
    saved: int = 0
    system: int = 0

    def summary_text(self) -> str:
        """Human-readable summary matching legacy CLI wording."""
        return (
            f"{self.bots} Bots (own + others), "
            f"{self.saved} Saved Messages, "
            f"{self.system} Telegram System/OTP chats"
        )

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True)
class ChatTarget:
    """Normalized metadata for a removable group, channel, or friend DM."""

    index: int
    bucket: str  # "GROUP_CHANNEL" or "FRIEND"
    kind: str  # "CHANNEL", "SUPERGROUP", "GROUP", or "FRIEND"
    title: str
    username: str
    entity_id: int
    is_owner: bool
    is_archived: bool
    is_contact: bool
    is_deleted_account: bool
    snippet: str
    dialog: object | None = field(default=None, repr=False, compare=False)
    is_mutual_contact: bool = False
    unread_count: int = 0
    last_activity_iso: str = ""
    days_inactive: int | None = None
    categories: tuple[str, ...] = ()
    noise_score: int = 0
    is_new_since_last: bool = False

    def to_dict(self, mask_snippet: bool = False) -> dict[str, Any]:
        """Serialize target safely without the Telethon dialog object."""
        safe_snippet = self.snippet
        if mask_snippet and safe_snippet not in {"", "[empty]", "[media/no text]"}:
            safe_snippet = "[hidden for privacy]"
        return {
            "index": self.index,
            "bucket": self.bucket,
            "kind": self.kind,
            "title": self.title,
            "username": self.username,
            "entity_id": self.entity_id,
            "is_owner": self.is_owner,
            "is_archived": self.is_archived,
            "is_contact": self.is_contact,
            "is_deleted_account": self.is_deleted_account,
            "is_mutual_contact": self.is_mutual_contact,
            "unread_count": self.unread_count,
            "last_activity_iso": self.last_activity_iso,
            "days_inactive": self.days_inactive,
            "snippet": safe_snippet,
            "categories": list(self.categories),
            "noise_score": self.noise_score,
            "is_new_since_last": self.is_new_since_last,
        }


@dataclass
class ScanSnapshot:
    """Result of scanning a Telegram account or demo dataset."""

    profile: str
    scanned_at: str
    me_display: str
    me_username: str
    protected: ProtectedCounts
    groups: list[ChatTarget]
    friends: list[ChatTarget]
    is_demo: bool = False

    def to_dict(self, mask_snippets: bool = False) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "scanned_at": self.scanned_at,
            "me_display": self.me_display,
            "me_username": self.me_username,
            "protected": self.protected.to_dict(),
            "protected_summary": self.protected.summary_text(),
            "groups": [g.to_dict(mask_snippet=mask_snippets) for g in self.groups],
            "friends": [f.to_dict(mask_snippet=mask_snippets) for f in self.friends],
            "is_demo": self.is_demo,
            "counts": {
                "groups": len(self.groups),
                "friends": len(self.friends),
                "total_removable": len(self.groups) + len(self.friends),
            },
        }


@dataclass
class AppSettings:
    """User preferences persisted and synced across connected browsers/devices."""

    theme: str = "system"  # "system", "light", "dark"
    default_delete_scope: str = "self"  # "self" (revoke=False) or "both" (revoke=True)
    mask_snippets: bool = False
    auto_save_keeps: bool = True
    backup_before_delete: bool = False
    active_profile: str = "default"
    onboarding_completed: bool = False
    desktop_notifications: bool = False
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        valid_themes = {"system", "light", "dark"}
        valid_scopes = {"self", "both"}
        theme = data.get("theme", "system")
        scope = data.get("default_delete_scope", "self")
        return cls(
            theme=theme if theme in valid_themes else "system",
            default_delete_scope=scope if scope in valid_scopes else "self",
            mask_snippets=bool(data.get("mask_snippets", False)),
            auto_save_keeps=bool(data.get("auto_save_keeps", True)),
            backup_before_delete=bool(data.get("backup_before_delete", False)),
            active_profile=str(data.get("active_profile", "default") or "default"),
            onboarding_completed=bool(data.get("onboarding_completed", False)),
            desktop_notifications=bool(data.get("desktop_notifications", False)),
            updated_at=str(data.get("updated_at", "")),
        )


@dataclass
class QuarantineEntry:
    """Soft-quarantined chat archived and muted before optional permanent purge."""

    entity_id: int
    bucket: str
    kind: str
    title: str
    username: str
    quarantined_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JobItemResult:
    """Per-chat execution record inside a cleanup or quarantine run."""

    entity_id: int
    bucket: str
    kind: str
    title: str
    status: str  # "pending", "removed", "closed", "quarantined", "restored", "dry_run", "failed", "skipped"
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CleanupJobState:
    """Live progress state for a running, paused, or completed batch job."""

    job_id: str
    status: str  # "idle", "running", "paused", "completed", "cancelled", "error"
    action_mode: str  # "delete", "quarantine", "restore", "dry_run"
    revoke_friends: bool
    total: int
    done: int = 0
    failed: int = 0
    skipped: int = 0
    current_title: str = ""
    flood_wait_sec: int = 0
    started_at: str = ""
    finished_at: str = ""
    log_path: str = ""
    backup_paths: list[str] = field(default_factory=list)
    items: list[JobItemResult] = field(default_factory=list)
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "action_mode": self.action_mode,
            "revoke_friends": self.revoke_friends,
            "total": self.total,
            "done": self.done,
            "failed": self.failed,
            "skipped": self.skipped,
            "current_title": self.current_title,
            "flood_wait_sec": self.flood_wait_sec,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "log_path": self.log_path,
            "backup_paths": self.backup_paths,
            "items": [i.to_dict() for i in self.items],
            "error_message": self.error_message,
        }
