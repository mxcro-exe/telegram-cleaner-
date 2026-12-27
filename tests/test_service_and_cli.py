"""Tests for Telethon dialog classification and enhanced CLI guards."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import types
from unittest.mock import patch

from telethon.tl.types import Channel, Chat, User

import cli
from cleaner_core.service import classify_dialog


def _mk_dialog(entity, title: str = "", msg_text: str = "hello", archived: bool = False, unread: int = 0):
    return types.SimpleNamespace(
        entity=entity,
        title=title,
        is_user=isinstance(entity, User),
        archived=archived,
        unread_count=unread,
        date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        message=types.SimpleNamespace(message=msg_text, text=msg_text) if msg_text is not None else None,
    )


def test_classify_dialog_protections_and_diff() -> None:
    counters = {"GROUP_CHANNEL": 0, "FRIEND": 0}
    assert classify_dialog(_mk_dialog(User(id=1, bot=True, first_name="Bot")), counters, 99) == ("BOT", None)
    assert classify_dialog(_mk_dialog(User(id=99, is_self=True, first_name="Me")), counters, 99) == ("SAVED", None)
    assert classify_dialog(_mk_dialog(User(id=777000, first_name="Telegram")), counters, 99) == ("SYSTEM", None)
    assert classify_dialog(_mk_dialog(User(id=42777, first_name="Support")), counters, 99) == ("SYSTEM", None)

    k1, t1 = classify_dialog(
        _mk_dialog(User(id=10, first_name="Asha", last_name="K", contact=True)),
        counters,
        99,
        previous_ids={999},
    )
    assert k1 == "FRIEND" and t1 is not None
    assert t1.title == "Asha K" and t1.is_new_since_last is True

    k2, t2 = classify_dialog(
        _mk_dialog(Channel(id=20, title="Devs", photo=None, date=None, megagroup=True, creator=True), unread=80),
        counters,
        99,
        previous_ids={20},
    )
    assert k2 == "SUPERGROUP" and t2 is not None
    assert t2.is_owner is True and t2.is_new_since_last is False
    assert "high_unread" in t2.categories

    k3, t3 = classify_dialog(
        _mk_dialog(Chat(id=30, title="Old Room", photo=None, participants_count=3, date=None, version=1)),
        counters,
        99,
    )
    assert k3 == "GROUP" and t3 is not None


def test_cli_empty_keep_guard_for_groups_and_unkeep(tmp_path: Path) -> None:
    counters = {"GROUP_CHANNEL": 0, "FRIEND": 0}
    _, g1 = classify_dialog(_mk_dialog(Channel(id=101, title="Chan One", photo=None, date=None, megagroup=False)), counters, 1)
    _, g2 = classify_dialog(_mk_dialog(Channel(id=102, title="Group Two", photo=None, date=None, megagroup=True)), counters, 1)
    _, g3 = classify_dialog(_mk_dialog(Channel(id=103, title="Group Three", photo=None, date=None, megagroup=True)), counters, 1)
    targets = [g1, g2, g3]
    rep = tmp_path / "groups_report.txt"

    # Empty Enter when nothing kept yet must NOT skip straight to removing all groups
    with patch("builtins.input", side_effect=["", "q"]):
        res, kept = cli.select_targets_to_remove("GROUPS & CHANNELS", targets, [], rep, "0 Bots", is_friends=False)
        assert res is None and kept == []

    # Add range 1-3, then un-keep -2, then lock
    with patch("builtins.input", side_effect=["1-3", "-2", ""]):
        res, newly_kept = cli.select_targets_to_remove("GROUPS & CHANNELS", targets, [], rep, "0 Bots", is_friends=False)
        assert [t.entity_id for t in res] == [102]
        assert [t.entity_id for t in newly_kept] == [101, 103]
