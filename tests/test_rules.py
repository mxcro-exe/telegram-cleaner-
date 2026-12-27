"""Tests for rule matching, range parsing, smart categories, and 2-way keep persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from cleaner_core.models import ChatTarget
from cleaner_core.rules import (
    add_rules_to_file,
    compute_noise_score,
    compute_smart_categories,
    load_rules_file,
    matches_rule,
    parse_selection_tokens,
    remove_rules_from_file,
    save_rules_file,
)


def _target(**kwargs) -> ChatTarget:
    defaults = dict(
        index=1,
        bucket="FRIEND",
        kind="FRIEND",
        title="Arjun Mehta",
        username="arjun_m",
        entity_id=123456,
        is_owner=False,
        is_archived=False,
        is_contact=True,
        is_deleted_account=False,
        snippet="hello",
    )
    defaults.update(kwargs)
    return ChatTarget(**defaults)


def test_matches_rule_word_boundary_prevents_overmatch() -> None:
    t_vasan = _target(title="Vasan", username="vasan_k", entity_id=999)
    t_sanjai = _target(title="~Sanjai Clg 1", username="sanjai1", entity_id=888)
    assert not matches_rule(t_vasan, ["an"], word_boundary=True)
    assert matches_rule(t_vasan, ["vasan"], word_boundary=True)
    assert matches_rule(t_sanjai, ["sanjai"], word_boundary=True)

    grp = _target(bucket="GROUP_CHANNEL", kind="CHANNEL", title="Tech Updates", username="techupd", entity_id=5555)
    assert matches_rule(grp, ["-1005555"])
    assert matches_rule(grp, ["5555"])
    assert matches_rule(grp, ["@TECHUPD"])
    assert matches_rule(grp, ["  tech   updates "])


def test_parse_selection_tokens_ranges_and_text() -> None:
    indices, texts = parse_selection_tokens("1, 3-5, @rahul, 999", {1, 2, 3, 4, 5, 6})
    assert indices == {1, 3, 4, 5}
    assert texts == ["@rahul", "999"]


def test_rules_two_way_persistence(tmp_path: Path) -> None:
    rf = tmp_path / "keep_friends.txt"
    rf.write_text("# Header comment\n@alice\n", encoding="utf-8")
    assert load_rules_file(rf) == ["@alice"]

    add_rules_to_file(rf, ["@ALICE", "@bob", "Charlie"])
    assert load_rules_file(rf) == ["@alice", "@bob", "Charlie"]

    remove_rules_from_file(rf, ["@BOB"])
    assert load_rules_file(rf) == ["@alice", "Charlie"]
    assert rf.read_text(encoding="utf-8").startswith("# Header comment\n")

    save_rules_file(rf, ["Delta", "delta"])
    assert load_rules_file(rf) == ["Delta"]


def test_smart_categories_and_noise_score() -> None:
    cats = compute_smart_categories(
        bucket="GROUP_CHANNEL",
        title="Daily Crypto Signals VIP",
        snippet="Join airdrop now",
        is_owner=False,
        is_archived=True,
        is_contact=False,
        is_deleted_account=False,
        unread_count=300,
        days_inactive=190,
    )
    assert {"archived", "high_unread", "inactive_90d", "promo_risk"}.issubset(set(cats))
    score = compute_noise_score(
        bucket="GROUP_CHANNEL",
        is_owner=False,
        is_contact=False,
        is_deleted_account=False,
        is_archived=True,
        unread_count=300,
        days_inactive=190,
        categories=cats,
    )
    assert score >= 80
