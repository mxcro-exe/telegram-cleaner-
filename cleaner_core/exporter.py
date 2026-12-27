"""Reporting, append-only crash-safe logs, and pre-delete chat transcript exports."""

from __future__ import annotations

from datetime import datetime
import hashlib
import html
import json
from pathlib import Path

from .models import ChatTarget

_REPORT_HASH_CACHE: dict[Path, str] = {}


def format_target_line(target: ChatTarget, status: str, mask_snippets: bool = False) -> str:
    """Format a group/channel/friend line consistently for screen and reports."""
    tags = [target.kind]
    if target.is_owner:
        tags.append("OWNER")
    if target.is_contact:
        tags.append("CONTACT")
    if target.is_deleted_account:
        tags.append("DELETED")
    if target.is_archived:
        tags.append("ARCHIVED")
    user_part = f" | @{target.username}" if target.username else ""
    snippet = target.snippet
    if mask_snippets and snippet not in {"", "[empty]", "[media/no text]"}:
        snippet = "[redacted]"
    msg_part = f' | last: "{snippet}"' if snippet else ""
    return f"[{target.index:>3}] [{status:<6}] [{'/'.join(tags)}] {target.title}{user_part}{msg_part} (id={target.entity_id})"


def write_report_if_changed(
    report_path: Path,
    heading: str,
    targets: list[ChatTarget],
    keep_indices: set[int],
    protected_summary: str,
    *,
    mask_snippets: bool = False,
) -> bool:
    """Persist KEEP vs REMOVE preview only when content selection changes."""
    body_lines = [
        f"Always protected: {protected_summary}",
        f"Total scanned: {len(targets)} | Keep: {len(keep_indices)} | Remove: {len(targets) - len(keep_indices)}",
        "-" * 75,
        "",
        "=== KEEP LIST ===",
    ]
    body_lines.extend(format_target_line(t, "KEEP", mask_snippets=mask_snippets) for t in targets if t.index in keep_indices)
    body_lines.extend(["", "=== REMOVE / DELETE LIST ==="])
    body_lines.extend(format_target_line(t, "REMOVE", mask_snippets=mask_snippets) for t in targets if t.index not in keep_indices)

    body_text = "\n".join(body_lines) + "\n"
    digest = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
    if _REPORT_HASH_CACHE.get(report_path) == digest and report_path.exists():
        return False

    header = f"{heading} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(header + body_text, encoding="utf-8")
    _REPORT_HASH_CACHE[report_path] = digest
    return True


class IncrementalCleanupLogger:
    """Append-only logger that flushes every line immediately to prevent lost runs."""

    def __init__(self, log_path: Path, total: int, action_label: str) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = self.log_path.open("a", encoding="utf-8")
        if self.log_path.stat().st_size > 0:
            self._fp.write("\n" + "=" * 65 + "\n")
        self._fp.write(f"Cleanup run started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        self._fp.write(f"Total queued: {total} | {action_label}\n")
        self._fp.write("-" * 65 + "\n")
        self._fp.flush()

    def log_line(self, line: str) -> None:
        self._fp.write(line + "\n")
        self._fp.flush()

    def close(self, summary: str) -> None:
        try:
            self._fp.write(summary + "\n")
            self._fp.flush()
        finally:
            self._fp.close()


def write_chat_backup_files(
    backups_dir: Path,
    target: ChatTarget,
    messages: list[dict[str, str]],
) -> tuple[Path, Path]:
    """Write self-contained JSON and HTML backup archive for a chat before deletion."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_slug = "".join(ch if ch.isalnum() else "_" for ch in target.title)[:32].strip("_") or str(target.entity_id)
    stem = f"{stamp}_{target.entity_id}_{safe_slug}"

    json_path = backups_dir / f"{stem}.json"
    html_path = backups_dir / f"{stem}.html"

    payload = {
        "exported_at": datetime.now().isoformat(),
        "target": target.to_dict(mask_snippet=False),
        "message_count": len(messages),
        "messages": messages,
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    rows = []
    for msg in messages:
        dt = html.escape(msg.get("date", ""))
        sender = html.escape(msg.get("sender", ""))
        text = html.escape(msg.get("text", "")).replace("\n", "<br>")
        rows.append(f"<div class='msg'><div class='meta'><span>{sender}</span><time>{dt}</time></div><p>{text}</p></div>")

    title_esc = html.escape(target.title)
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ClearGram Backup — {title_esc}</title>
<style>
  body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:760px;margin:32px auto;padding:0 16px;background:#f5f5f7;color:#111827;line-height:1.55}}
  header{{background:#fff;padding:20px 24px;border-radius:14px;border:1px solid rgba(15,23,42,.08);margin-bottom:20px}}
  .msg{{background:#fff;padding:14px 18px;border-radius:12px;border:1px solid rgba(15,23,42,.08);margin-bottom:10px}}
  .meta{{display:flex;justify-content:space-between;font-size:.82rem;color:#57606f;margin-bottom:6px}}
  p{{margin:0}}
</style>
</head>
<body>
<header><h1>{title_esc}</h1><p>Kind: {html.escape(target.kind)} · ID: {target.entity_id} · Messages archived: {len(messages)}</p></header>
{''.join(rows) or '<p>No text messages recorded.</p>'}
</body>
</html>
"""
    html_path.write_text(doc, encoding="utf-8")
    return json_path, html_path
