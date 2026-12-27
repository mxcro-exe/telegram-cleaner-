"""Profile management keeping root default files compatible alongside isolated named profiles."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

PROFILE_SLUG_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


@dataclass(frozen=True)
class ProfilePaths:
    """Resolved file paths for a Telegram Cleaner profile."""

    name: str
    root_dir: Path
    config_file: Path
    session_path: Path
    keep_groups_file: Path
    keep_friends_file: Path
    groups_report_file: Path
    friends_report_file: Path
    legacy_report_file: Path
    log_file: Path
    state_dir: Path
    state_file: Path
    quarantine_file: Path
    last_scan_file: Path
    backups_dir: Path

    def ensure_dirs(self) -> None:
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)


def validate_profile_name(name: str) -> str:
    """Validate and normalize a profile slug to prevent path traversal."""
    slug = (name or "default").strip().lower()
    if not PROFILE_SLUG_RE.fullmatch(slug):
        raise ValueError("Profile name must be 1-32 lowercase letters, digits, '-' or '_'.")
    return slug


def get_profile_paths(base_dir: Path, profile_name: str = "default") -> ProfilePaths:
    """Return file paths for 'default' (workspace root compatible) or a named profile."""
    slug = validate_profile_name(profile_name)
    state_root = base_dir / ".cleargram"
    if slug == "default":
        return ProfilePaths(
            name="default",
            root_dir=base_dir,
            config_file=base_dir / "config.json",
            session_path=base_dir / "cleaner_session",
            keep_groups_file=base_dir / "keep_list.txt",
            keep_friends_file=base_dir / "keep_friends.txt",
            groups_report_file=base_dir / "scan_report_groups.txt",
            friends_report_file=base_dir / "scan_report_friends.txt",
            legacy_report_file=base_dir / "scan_report.txt",
            log_file=base_dir / "cleanup_log.txt",
            state_dir=state_root / "default",
            state_file=state_root / "default" / "ui_state.json",
            quarantine_file=state_root / "default" / "quarantine.json",
            last_scan_file=state_root / "default" / "last_scan.json",
            backups_dir=state_root / "default" / "backups",
        )

    prof_dir = base_dir / "profiles" / slug
    return ProfilePaths(
        name=slug,
        root_dir=prof_dir,
        config_file=prof_dir / "config.json",
        session_path=prof_dir / "cleaner_session",
        keep_groups_file=prof_dir / "keep_list.txt",
        keep_friends_file=prof_dir / "keep_friends.txt",
        groups_report_file=prof_dir / "scan_report_groups.txt",
        friends_report_file=prof_dir / "scan_report_friends.txt",
        legacy_report_file=prof_dir / "scan_report.txt",
        log_file=prof_dir / "cleanup_log.txt",
        state_dir=state_root / slug,
        state_file=state_root / slug / "ui_state.json",
        quarantine_file=state_root / slug / "quarantine.json",
        last_scan_file=state_root / slug / "last_scan.json",
        backups_dir=state_root / slug / "backups",
    )


def list_profiles(base_dir: Path) -> list[str]:
    """List 'default' plus any created profile directories."""
    names = ["default"]
    profiles_dir = base_dir / "profiles"
    if profiles_dir.exists():
        for child in sorted(profiles_dir.iterdir()):
            if child.is_dir() and PROFILE_SLUG_RE.fullmatch(child.name):
                names.append(child.name)
    return names
