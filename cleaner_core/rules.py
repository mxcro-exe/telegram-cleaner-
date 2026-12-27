"""Rule loading, matching, smart categorization, and selection parsing."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Iterable

from .models import ChatTarget

PROMO_TITLE_HINTS = (
    "signal",
    "crypto",
    "forex",
    "xauusd",
    "vip trade",
    "airdrop",
    "casino",
    "betting",
    "18+",
    "xxx",
    "movie request",
)


def normalize_text(value: str) -> str:
    """Collapse whitespace and casefold for resilient text matching."""
    return " ".join(value.split()).casefold()


def clean_snippet(dialog: object, max_len: int = 56) -> str:
    """Extract a single-line safe preview of the latest message in a dialog."""
    msg = getattr(dialog, "message", None)
    raw = getattr(msg, "message", "") or getattr(msg, "text", "") or ""
    flat = " ".join(raw.split())
    if not flat:
        return "[media/no text]" if msg else "[empty]"
    return flat if len(flat) <= max_len else flat[: max_len - 3] + "..."


def load_rules_file(path: Path, defaults: list[str] | None = None) -> list[str]:
    """Load non-empty, non-comment rules from file, creating defaults if missing."""
    if not path.exists():
        lines = ["# One rule per line (Name, @username, or ID). Lines starting with # are ignored."]
        if defaults:
            lines.extend(defaults)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rules: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        cleaned = raw.strip()
        if cleaned and not cleaned.startswith("#"):
            rules.append(cleaned)
    return rules


def save_rules_file(path: Path, rules: Iterable[str], header_comments: list[str] | None = None) -> list[str]:
    """Persist deduplicated rules while preserving any existing leading comment lines."""
    comments: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                comments.append(line.rstrip())
            elif stripped:
                break
    if not comments:
        comments = list(
            header_comments
            or ["# Add titles, @usernames, or IDs to KEEP (one per line; # lines are ignored)."]
        )

    seen: set[str] = set()
    cleaned_rules: list[str] = []
    for rule in rules:
        r = rule.strip()
        if not r or r.startswith("#"):
            continue
        key = normalize_text(r)
        if key not in seen:
            seen.add(key)
            cleaned_rules.append(r)

    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join([*comments, *cleaned_rules]) + "\n"
    path.write_text(content, encoding="utf-8")
    return cleaned_rules


def add_rules_to_file(path: Path, additions: Iterable[str]) -> list[str]:
    """Append new keep rules into a rule file without duplicates."""
    existing = load_rules_file(path)
    return save_rules_file(path, [*existing, *additions])


def remove_rules_from_file(path: Path, removals: Iterable[str]) -> list[str]:
    """Remove matching rules from a rule file."""
    remove_keys = {normalize_text(r) for r in removals if r.strip()}
    existing = load_rules_file(path)
    remaining = [r for r in existing if normalize_text(r) not in remove_keys]
    return save_rules_file(path, remaining)


def matches_rule(
    target: ChatTarget,
    rules: Iterable[str],
    allow_partial_title: bool = False,
    word_boundary: bool = False,
) -> bool:
    """Return True if target matches any configured title, @username, or ID rule."""
    norm_title = normalize_text(target.title)
    norm_user = target.username.lstrip("@").casefold() if target.username else ""
    str_id = str(target.entity_id)
    neg_channel_id = f"-100{target.entity_id}"

    for rule in rules:
        raw = rule.strip()
        if not raw:
            continue
        if raw.lstrip("-").isdigit():
            if raw == str_id or raw == neg_channel_id:
                return True
        elif raw.startswith("@"):
            if norm_user and raw[1:].casefold() == norm_user:
                return True
        else:
            norm_rule = normalize_text(raw)
            if not norm_rule:
                continue
            if norm_title == norm_rule:
                return True
            if norm_user and raw.casefold() == norm_user:
                return True
            if word_boundary:
                if re.search(rf"(?<!\w){re.escape(norm_rule)}(?!\w)", norm_title):
                    return True
                if norm_user and norm_user.startswith(norm_rule):
                    return True
            elif allow_partial_title and norm_rule in norm_title:
                return True
    return False


def parse_selection_tokens(tokens_raw: str, valid_indices: set[int]) -> tuple[set[int], list[str]]:
    """Parse comma-separated indices, integer ranges (e.g. 1-5), and text/ID/@user tokens."""
    matched_indices: set[int] = set()
    text_tokens: list[str] = []

    for part in tokens_raw.split(","):
        token = part.strip()
        if not token:
            continue
        range_match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", token)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2))
            lo, hi = (start, end) if start <= end else (end, start)
            if hi - lo <= 5000:
                matched_indices.update(i for i in range(lo, hi + 1) if i in valid_indices)
                continue
        if token.isdigit():
            idx = int(token)
            if idx in valid_indices:
                matched_indices.add(idx)
                continue
        text_tokens.append(token)
    return matched_indices, text_tokens


def compute_days_inactive(last_dt: datetime | None, now: datetime | None = None) -> tuple[str, int | None]:
    """Convert dialog timestamp into ISO date string and days inactive."""
    if last_dt is None:
        return "", None
    ref = now or datetime.now(timezone.utc)
    dt = last_dt if last_dt.tzinfo is not None else last_dt.replace(tzinfo=timezone.utc)
    days = max(0, (ref - dt).days)
    return dt.isoformat(), days


def compute_smart_categories(
    *,
    bucket: str,
    title: str,
    snippet: str,
    is_owner: bool,
    is_archived: bool,
    is_contact: bool,
    is_deleted_account: bool,
    unread_count: int,
    days_inactive: int | None,
) -> tuple[str, ...]:
    """Assign explainable clutter/safety category tags without auto-deleting anything."""
    cats: list[str] = []
    if is_deleted_account:
        cats.append("deleted_account")
    if is_owner:
        cats.append("owned")
    if is_archived:
        cats.append("archived")
    if is_contact:
        cats.append("contact")
    if unread_count >= 50:
        cats.append("high_unread")
    if days_inactive is not None and days_inactive >= 90:
        cats.append("inactive_90d")
    if bucket == "FRIEND" and snippet in {"[empty]", "[media/no text]"}:
        cats.append("empty_or_media")

    combined = normalize_text(f"{title} {snippet}")
    if any(hint in combined for hint in PROMO_TITLE_HINTS):
        cats.append("promo_risk")
    return tuple(cats)


def compute_noise_score(
    *,
    bucket: str,
    is_owner: bool,
    is_contact: bool,
    is_deleted_account: bool,
    is_archived: bool,
    unread_count: int,
    days_inactive: int | None,
    categories: tuple[str, ...],
) -> int:
    """Compute a 0-100 clutter/noise priority score (higher = safer/more likely clutter)."""
    score = 20
    if is_deleted_account:
        score += 55
    if is_archived:
        score += 18
    if unread_count >= 200:
        score += 22
    elif unread_count >= 50:
        score += 12
    if days_inactive is not None:
        if days_inactive >= 180:
            score += 20
        elif days_inactive >= 90:
            score += 12
    if "promo_risk" in categories:
        score += 20
    if bucket == "GROUP_CHANNEL" and not is_owner:
        score += 8

    if is_owner:
        score -= 35
    if is_contact and not is_deleted_account:
        score -= 30
    return max(0, min(100, score))


def rule_identifier_for_target(target: ChatTarget) -> str:
    """Return the most durable identifier to save into keep_list.txt / keep_friends.txt."""
    if target.username:
        return f"@{target.username.lstrip('@')}"
    if target.bucket == "GROUP_CHANNEL" and target.kind in {"CHANNEL", "SUPERGROUP"}:
        return f"-100{target.entity_id}"
    return str(target.entity_id)
