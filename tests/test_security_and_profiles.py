"""Tests for credential security, profile path safety, incremental logs, and report caching."""

from __future__ import annotations

from pathlib import Path
import pytest

from cleaner_core import security
from cleaner_core.exporter import IncrementalCleanupLogger, write_chat_backup_files, write_report_if_changed
from cleaner_core.models import ChatTarget
from cleaner_core.profiles import get_profile_paths, validate_profile_name


def test_validate_credentials_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError):
        security.validate_credentials("abc", "0123456789abcdef", "+919876543210")
    with pytest.raises(ValueError):
        security.validate_credentials("12345", "short", "+919876543210")
    with pytest.raises(ValueError):
        security.validate_credentials("12345", "0123456789abcdef", "+1")
    with pytest.raises(ValueError):
        security.validate_credentials("12345", "0123456789abcdef", "919876543210")

    api_id, api_hash, phone = security.validate_credentials("12345", "0123456789abcdef", "+91 98765-43210")
    assert api_id == 12345
    assert api_hash == "0123456789abcdef"
    assert phone == "+919876543210"
    assert security.mask_phone(phone) == "+91••••210"


def test_profile_slug_prevents_path_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        validate_profile_name("../evil")
    with pytest.raises(ValueError):
        validate_profile_name("Work Profile")
    paths = get_profile_paths(tmp_path, "work_1")
    assert paths.root_dir == tmp_path / "profiles" / "work_1"


def test_credentials_save_and_load_with_mocked_keyring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}

    class DummyKeyring:
        @staticmethod
        def set_password(svc: str, acct: str, val: str) -> None:
            store[(svc, acct)] = val

        @staticmethod
        def get_password(svc: str, acct: str) -> str | None:
            return store.get((svc, acct))

        @staticmethod
        def delete_password(svc: str, acct: str) -> None:
            store.pop((svc, acct), None)

    monkeypatch.setattr(security, "keyring", DummyKeyring())
    paths = get_profile_paths(tmp_path, "work")
    storage = security.save_credentials(paths, 55555, "abcdef0123456789", "+919999988888", prefer_keyring=True)
    assert storage == "keyring"
    assert not paths.config_file.exists()

    creds, src = security.load_saved_credentials(paths)
    assert creds == (55555, "abcdef0123456789", "+919999988888")
    assert src == "keyring"


def test_report_cache_and_incremental_append_logger(tmp_path: Path) -> None:
    t = ChatTarget(1, "FRIEND", "FRIEND", "Test Friend", "tf", 101, False, False, True, False, "secret msg")
    rep = tmp_path / "scan_report_friends.txt"

    assert write_report_if_changed(rep, "FRIENDS", [t], {1}, "0 Bots", mask_snippets=True) is True
    assert "[redacted]" in rep.read_text(encoding="utf-8")
    assert "secret msg" not in rep.read_text(encoding="utf-8")
    # Unchanged keep selection does not rewrite file
    assert write_report_if_changed(rep, "FRIENDS", [t], {1}, "0 Bots", mask_snippets=True) is False
    # Changed keep selection does rewrite
    assert write_report_if_changed(rep, "FRIENDS", [t], set(), "0 Bots", mask_snippets=True) is True

    log_path = tmp_path / "cleanup_log.txt"
    l1 = IncrementalCleanupLogger(log_path, 1, "action=dry_run")
    l1.log_line("[1/1] DRY-RUN Test Friend")
    # Verify flushed immediately before close
    assert "[1/1] DRY-RUN Test Friend" in log_path.read_text(encoding="utf-8")
    l1.close("Summary: done=1")

    l2 = IncrementalCleanupLogger(log_path, 1, "action=delete")
    l2.log_line("[1/1] REMOVED Test Friend")
    l2.close("Summary: done=1")
    full_log = log_path.read_text(encoding="utf-8")
    assert "DRY-RUN Test Friend" in full_log
    assert "REMOVED Test Friend" in full_log


def test_backup_html_escapes_script_injection(tmp_path: Path) -> None:
    t = ChatTarget(1, "FRIEND", "FRIEND", "<script>alert(1)</script>", "", 777, False, False, False, False, "hi")
    jp, hp = write_chat_backup_files(tmp_path, t, [{"date": "2026-12-27", "sender": "<b>x</b>", "text": "<img onerror=alert(1)>"}])
    assert jp.exists() and hp.exists()
    html_text = hp.read_text(encoding="utf-8")
    assert "<script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
