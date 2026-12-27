"""Hardened interactive CLI workflow for ClearGram / Telegram Cleaner."""

from __future__ import annotations

import asyncio
from getpass import getpass
from pathlib import Path
import sys

from telethon import TelegramClient, errors

from cleaner_core.exporter import format_target_line, write_report_if_changed
from cleaner_core.models import ChatTarget
from cleaner_core.profiles import ProfilePaths, get_profile_paths
from cleaner_core.rules import (
    add_rules_to_file,
    load_rules_file,
    matches_rule,
    parse_selection_tokens,
    rule_identifier_for_target,
)
from cleaner_core.security import load_saved_credentials, save_credentials, validate_credentials
from cleaner_core.service import TelegramCleanerService


def configure_utf8_console() -> None:
    """Prevent UnicodeEncodeError on Windows consoles with emojis/non-ASCII names."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def load_or_prompt_credentials(paths: ProfilePaths) -> tuple[int, str, str]:
    """Load credentials from OS keyring/config.json or prompt interactively."""
    creds, source = load_saved_credentials(paths)
    if creds:
        _, _, phone = creds
        print(f"[INFO] Loaded saved credentials from {source} for {phone}.")
        return creds
    if source == "invalid_config":
        print("[WARN] config.json was invalid; please enter credentials again.")

    print("\n--- First-Time Telegram API Setup ---")
    print("  1. Open https://my.telegram.org and log in with your phone number.")
    print("  2. Click 'API development tools' and copy App api_id and App api_hash.")

    while True:
        raw_id = input("\nEnter api_id (numbers only): ").strip()
        raw_hash = input("Enter api_hash: ").strip()
        raw_phone = input("Enter phone with country code (e.g. +919876543210): ").strip()
        try:
            api_id, api_hash, phone = validate_credentials(raw_id, raw_hash, raw_phone)
            break
        except ValueError as exc:
            print(f"  [INVALID] {exc}")

    save_choice = input("Save credentials securely (OS Credential Vault / local config)? [Y/n]: ").strip().casefold()
    if save_choice != "n":
        target = save_credentials(paths, api_id, api_hash, phone, prefer_keyring=True)
        print(f"  Saved securely to {target} (keep credentials private; never share them).")

    return api_id, api_hash, phone


def apply_interactive_tokens(
    tokens_raw: str,
    targets: list[ChatTarget],
    keep_indices: set[int],
) -> tuple[list[ChatTarget], list[ChatTarget]]:
    """Apply keep additions and '-token' removals (supports indices, ranges 1-10, @user, IDs, words)."""
    added: list[ChatTarget] = []
    removed: list[ChatTarget] = []
    by_index = {t.index: t for t in targets}
    valid_indices = set(by_index.keys())

    add_parts: list[str] = []
    rem_parts: list[str] = []
    for raw in tokens_raw.split(","):
        tok = raw.strip()
        if not tok:
            continue
        if tok.startswith("-") and not tok[1:].isdigit():
            # e.g. -1-5 or -@user or -Rahul
            rem_parts.append(tok[1:].strip())
        elif tok.startswith("-") and tok[1:].isdigit() and int(tok[1:]) in valid_indices:
            rem_parts.append(tok[1:])
        else:
            add_parts.append(tok)

    if add_parts:
        idx_hits, text_hits = parse_selection_tokens(",".join(add_parts), valid_indices)
        for idx in sorted(idx_hits):
            if idx not in keep_indices:
                keep_indices.add(idx)
                added.append(by_index[idx])
        for tok in text_hits:
            for t in targets:
                if t.index not in keep_indices and matches_rule(t, [tok], word_boundary=True):
                    keep_indices.add(t.index)
                    added.append(t)

    if rem_parts:
        idx_hits, text_hits = parse_selection_tokens(",".join(rem_parts), valid_indices)
        for idx in sorted(idx_hits):
            if idx in keep_indices:
                keep_indices.discard(idx)
                removed.append(by_index[idx])
        for tok in text_hits:
            for t in targets:
                if t.index in keep_indices and matches_rule(t, [tok], word_boundary=True):
                    keep_indices.discard(t.index)
                    removed.append(t)

    return added, removed


def select_targets_to_remove(
    label: str,
    targets: list[ChatTarget],
    rules: list[str],
    report_path: Path,
    protected_summary: str,
    *,
    is_friends: bool,
) -> tuple[list[ChatTarget] | None, list[ChatTarget]]:
    """Interactive selector with range support, un-keep (-token), and empty-keep safety guard."""
    if not targets:
        print(f"\n[INFO] No {label} found.")
        return [], []

    keep_indices = {
        t.index
        for t in targets
        if matches_rule(t, rules, allow_partial_title=False, word_boundary=is_friends)
    }
    initial_keep = set(keep_indices)

    if not is_friends:
        owned_removable = [t for t in targets if t.is_owner and t.index not in keep_indices]
        if owned_removable:
            print(f"\n[WARN] Found {len(owned_removable)} group(s)/channel(s) created by YOU ([OWNER]):")
            for t in owned_removable[:15]:
                print("  " + format_target_line(t, "OWNER?"))
            ans = input("Keep groups/channels you created ([OWNER])? [Y/n]: ").strip().casefold()
            if ans != "n":
                keep_indices.update(t.index for t in owned_removable)

    allow_empty_none = False
    while True:
        kept = [t for t in targets if t.index in keep_indices]
        to_remove = [t for t in targets if t.index not in keep_indices]
        write_report_if_changed(report_path, f"{label} Preview", targets, keep_indices, protected_summary)

        print("\n" + "=" * 72)
        print(f"{label} -> KEEPING ({len(kept)}):")
        if kept:
            for t in kept:
                print("  " + format_target_line(t, "KEEP"))
        else:
            print("  (NONE YET!)")

        print(f"\n{label} -> WILL REMOVE / CLEAN ({len(to_remove)}):")
        preview_limit = 50 if is_friends else 30
        for t in to_remove[:preview_limit]:
            print("  " + format_target_line(t, "REMOVE"))
        if len(to_remove) > preview_limit:
            print(f"  ... and {len(to_remove) - preview_limit} more! Open '{report_path.name}' to see ALL {len(to_remove)}.")
        print("=" * 72)

        if not keep_indices and not allow_empty_none:
            example = "1, 3-6, Rahul" if is_friends else "1, 2-5, Study Group"
            prompt = (
                f"\n[ASK] No {label} kept yet. Enter numbers/ranges/names/@usernames to KEEP (e.g. {example}),\n"
                "prefix '-' to un-keep (e.g. -2), type 'NONE' to clean ALL listed items, or 'q' to cancel: "
            )
        else:
            prompt = (
                "\nPress Enter to lock this list,\n"
                "OR enter tokens to keep (e.g. 2, 5-10) / un-keep (-2, -5), 'all' to view all, or 'q' to cancel: "
            )

        choice = input(prompt).strip()
        low = choice.casefold()
        if low == "q":
            return None, []
        if low == "all":
            for t in to_remove:
                print("  " + format_target_line(t, "REMOVE"))
            continue
        if not keep_indices and not allow_empty_none:
            if low == "none":
                allow_empty_none = True
                newly_kept_targets = [t for t in targets if t.index in (keep_indices - initial_keep)]
                return to_remove, newly_kept_targets
            if not choice:
                print("  Please enter numbers/names to KEEP, or type 'NONE'.")
                continue
        elif not choice:
            newly_kept_targets = [t for t in targets if t.index in (keep_indices - initial_keep)]
            return to_remove, newly_kept_targets

        added, removed = apply_interactive_tokens(choice, targets, keep_indices)
        if added:
            print(f"  Added {len(added)} to KEEP:")
            for t in added:
                print("    + " + format_target_line(t, "KEEP"))
        if removed:
            print(f"  Removed {len(removed)} from KEEP:")
            for t in removed:
                print("    - " + format_target_line(t, "REMOVE"))
        if not added and not removed:
            print("  No matching chat found for your input.")


async def authenticate_cli(client: TelegramClient, phone: str) -> None:
    """Connect and authorize interactively with OTP/2FA retry handling."""
    await client.connect()
    if await client.is_user_authorized():
        return

    await client.send_code_request(phone)
    for attempt in range(1, 4):
        code = input("Enter the login code (OTP) sent to your Telegram app: ").strip()
        try:
            await client.sign_in(phone, code)
            return
        except errors.PhoneCodeInvalidError:
            if attempt == 3:
                raise
            print("  Incorrect OTP code. Please try again.")
        except errors.SessionPasswordNeededError:
            for pw_attempt in range(1, 4):
                pw = getpass("2-Step Verification enabled. Enter Telegram password (typing is hidden): ")
                try:
                    await client.sign_in(password=pw)
                    return
                except errors.PasswordHashInvalidError:
                    if pw_attempt == 3:
                        raise
                    print("  Incorrect 2FA password. Please try again.")


async def run_cli(base_dir: Path, *, profile: str = "default", dry_run: bool = False) -> None:
    """Run enhanced interactive CLI cleaner."""
    configure_utf8_console()
    paths = get_profile_paths(base_dir, profile)
    paths.ensure_dirs()
    group_rules = load_rules_file(paths.keep_groups_file)
    friend_rules = load_rules_file(paths.keep_friends_file)
    api_id, api_hash, phone = load_or_prompt_credentials(paths)

    service = TelegramCleanerService(base_dir, demo_mode=False, initial_profile=profile)

    client = TelegramClient(str(paths.session_path), api_id, api_hash)
    service._client = client
    try:
        try:
            await authenticate_cli(client, phone)
        except (errors.AuthKeyUnregisteredError, errors.SessionRevokedError):
            print(f"\n[ERROR] Telegram session expired or revoked. Delete '{paths.session_path.name}.session' and retry.")
            return

        print("[SCAN] Reading all chats (Main + Archived)...")
        snapshot = await service.scan_dialogs(force_demo=False)
        protected_summary = snapshot.protected.summary_text()
        print(f"\n[OK] Logged in as: {snapshot.me_display} (@{snapshot.me_username or 'no_username'})")
        print(f"[DONE] Found: {len(snapshot.groups)} Groups/Channels | {len(snapshot.friends)} Friends/Personal DMs")
        print(f"[SAFE] ALWAYS PROTECTED (never touched): {protected_summary}")

        print("\nChoose what to clean:")
        print("  [1] Groups & Channels ONLY")
        print("  [2] Friends / Personal DMs ONLY")
        print("  [3] BOTH (Groups/Channels + Friends DMs)")
        mode = input("Enter 1, 2, or 3 [3]: ").strip() or "3"
        if mode not in {"1", "2", "3"}:
            print("Invalid option. Exiting safely.")
            return

        to_remove: list[ChatTarget] = []
        newly_kept_groups: list[ChatTarget] = []
        newly_kept_friends: list[ChatTarget] = []
        revoke_friends = False

        if mode in {"1", "3"}:
            sel_g, newly_kept_groups = select_targets_to_remove(
                "GROUPS & CHANNELS",
                snapshot.groups,
                group_rules,
                paths.groups_report_file,
                protected_summary,
                is_friends=False,
            )
            if sel_g is None:
                print("Cancelled safely. Zero chats touched.")
                return
            to_remove.extend(sel_g)

        if mode in {"2", "3"}:
            sel_f, newly_kept_friends = select_targets_to_remove(
                "FRIENDS / PERSONAL DMs",
                snapshot.friends,
                friend_rules,
                paths.friends_report_file,
                protected_summary,
                is_friends=True,
            )
            if sel_f is None:
                print("Cancelled safely. Zero chats touched.")
                return
            if sel_f:
                del_scope = input(
                    "\nFor Friends chats, delete:\n"
                    "  [1] Only on YOUR side (Recommended - faster & safe)\n"
                    "  [2] For BOTH sides (Delete for everyone)\n"
                    "Choose 1 or 2 [1]: "
                ).strip() or "1"
                revoke_friends = del_scope == "2"
            to_remove.extend(sel_f)

        if newly_kept_groups or newly_kept_friends:
            save_keeps = input("\nSave newly kept chats to keep_list.txt / keep_friends.txt for next time? [Y/n]: ").strip().casefold()
            if save_keeps != "n":
                if newly_kept_groups:
                    add_rules_to_file(paths.keep_groups_file, [rule_identifier_for_target(t) for t in newly_kept_groups])
                if newly_kept_friends:
                    add_rules_to_file(paths.keep_friends_file, [rule_identifier_for_target(t) for t in newly_kept_friends])
                print("  Keep rules updated.")

        if not to_remove:
            print("\nNothing queued to remove. Zero chats touched.")
            return

        action_mode = "dry_run" if dry_run else "delete"
        if not dry_run:
            print("\nChoose execution action:")
            print("  [1] Dry-Run simulation (touch nothing)")
            print("  [2] Soft Quarantine (Archive + Mute first - reversible)")
            print("  [3] Permanent Cleanup (Leave / Delete)")
            act = input("Enter 1, 2, or 3 [3]: ").strip() or "3"
            action_mode = {"1": "dry_run", "2": "quarantine", "3": "delete"}.get(act, "")
            if not action_mode:
                print("Invalid option. Exiting safely.")
                return

        confirm_phrase = ""
        if action_mode == "delete":
            group_del = sum(1 for t in to_remove if t.bucket == "GROUP_CHANNEL")
            friend_del = sum(1 for t in to_remove if t.bucket == "FRIEND")
            print("\n" + "!" * 68)
            print(f"FINAL CONFIRMATION: Will remove {group_del} Groups/Channels + {friend_del} Friends DMs.")
            if friend_del:
                print(f"Friends delete mode: {'FOR BOTH SIDES (revoke=True)' if revoke_friends else 'ONLY ON YOUR SIDE (revoke=False)'}")
            print(f"ALWAYS SAFE: {protected_summary}")
            print("!" * 68)
            confirm_phrase = input("Type exact phrase  YES DELETE  to execute: ").strip()
            if confirm_phrase != "YES DELETE":
                print("Confirmation did not match 'YES DELETE'. Aborted safely; nothing removed.")
                return

        # Align service keep sets so _resolve_targets_by_ids keeps only unselected items excluded
        queued_ids = [t.entity_id for t in to_remove]
        service.keep_group_ids = {t.entity_id for t in snapshot.groups if t.entity_id not in set(queued_ids)}
        service.keep_friend_ids = {t.entity_id for t in snapshot.friends if t.entity_id not in set(queued_ids)}

        job = await service.start_job(
            action_mode=action_mode,
            entity_ids=queued_ids,
            revoke_friends=revoke_friends,
            confirm_phrase=confirm_phrase,
        )
        if service._job_task:
            await service._job_task
        print(f"\nCompleted ({job.action_mode})! Done: {job.done}, Failed: {job.failed}")
        print(f"Detailed log saved to: {paths.log_file}")
    finally:
        await service.disconnect()
