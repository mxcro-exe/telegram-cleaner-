"""End-to-end API, security, job lifecycle, and zip packaging tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
import httpx
import pytest

from build_share_zip import build_share_zip
from cleaner_core.service import TelegramCleanerService
from web.server import create_app


def _make_app(tmp_path: Path):
    svc = TelegramCleanerService(tmp_path, demo_mode=True)
    app = create_app(svc, auth_token="test_secret_token_123", pairing_pin="654321")
    return app, svc, "test_secret_token_123", "654321"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_api_auth_csrf_and_pairing(tmp_path: Path) -> None:
    app, _, token, pin = _make_app(tmp_path)
    client = TestClient(app)

    # Unauthenticated API call rejected
    r_unauth = client.get("/api/status")
    assert r_unauth.status_code == 401

    # Wrong PIN rejected
    assert client.post("/api/pair", json={"pin": "000000"}).status_code == 401

    # Valid PIN sets HttpOnly cookie, then CSRF header required on mutations
    r_pair = client.post("/api/pair", json={"pin": pin})
    assert r_pair.status_code == 200
    assert client.get("/api/status").status_code == 200
    assert client.put("/api/settings", json={"theme": "dark"}).status_code == 403

    r_ok = client.put("/api/settings", json={"theme": "dark"}, headers={"X-ClearGram-CSRF": "1"})
    assert r_ok.status_code == 200
    assert r_ok.json()["theme"] == "dark"

    # Bearer header also works cleanly
    client.cookies.clear()
    r_bearer = client.get("/api/status", headers={"Authorization": f"Bearer {token}"})
    assert r_bearer.status_code == 200


@pytest.mark.anyio
async def test_demo_scan_keep_sync_quarantine_backup_and_delete(tmp_path: Path) -> None:
    app, svc, token, _ = _make_app(tmp_path)
    hdr = {"Authorization": f"Bearer {token}"}
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        snap = (await client.post("/api/scan", json={"demo": True}, headers=hdr)).json()
        assert snap["snapshot"]["counts"]["groups"] == 6
        assert snap["snapshot"]["counts"]["friends"] == 6

        # Toggle keep on a friend and confirm persistence to keep_friends.txt
        target_friend_id = snap["snapshot"]["friends"][3]["entity_id"]
        toggled = (
            await client.post(
                "/api/keep/toggle",
                json={"bucket": "FRIEND", "entity_ids": [target_friend_id], "keep": True},
                headers=hdr,
            )
        ).json()
        assert target_friend_id in toggled["keep_friend_ids"]
        assert "promo_deals99" in (tmp_path / "keep_friends.txt").read_text(encoding="utf-8")

        async def wait_job_done(job_id: str) -> dict:
            for _ in range(60):
                st = (await client.get("/api/status", headers=hdr)).json()["job"]
                if st and st["job_id"] == job_id and st["status"] == "completed":
                    return st
                await asyncio.sleep(0.02)
            raise AssertionError(f"Job {job_id} did not complete: {st}")

        # Dry-run on one group
        grp_id = snap["snapshot"]["groups"][1]["entity_id"]
        dry = (
            await client.post(
                "/api/jobs/start",
                json={"action_mode": "dry_run", "entity_ids": [grp_id]},
                headers=hdr,
            )
        ).json()
        assert dry["action_mode"] == "dry_run"
        dry_done = await wait_job_done(dry["job_id"])
        assert dry_done["done"] == 1

        # Quarantine and restore
        q_job = (
            await client.post(
                "/api/jobs/start",
                json={"action_mode": "quarantine", "entity_ids": [grp_id]},
                headers=hdr,
            )
        ).json()
        await wait_job_done(q_job["job_id"])
        assert len((await client.get("/api/quarantine", headers=hdr)).json()["items"]) == 1

        rest_job = (
            await client.post(
                "/api/jobs/start",
                json={"action_mode": "restore", "entity_ids": [grp_id]},
                headers=hdr,
            )
        ).json()
        await wait_job_done(rest_job["job_id"])
        assert len((await client.get("/api/quarantine", headers=hdr)).json()["items"]) == 0

        # Permanent delete rejects wrong phrase
        bad_del = await client.post(
            "/api/jobs/start",
            json={"action_mode": "delete", "entity_ids": [grp_id], "confirm_phrase": "yes"},
            headers=hdr,
        )
        assert bad_del.status_code == 400

        # Permanent delete with backup_before_delete creates HTML + JSON backups
        del_job = (
            await client.post(
                "/api/jobs/start",
                json={
                    "action_mode": "delete",
                    "entity_ids": [grp_id],
                    "backup_before_delete": True,
                    "confirm_phrase": "YES DELETE",
                },
                headers=hdr,
            )
        ).json()
        del_done = await wait_job_done(del_job["job_id"])
        assert del_done["done"] == 1
        assert len(del_done["backup_paths"]) == 1
        assert Path(del_done["backup_paths"][0]).exists()

        # Cross-session quarantine purge when snapshot is cleared (e.g. after restart)
        q_item_id = snap["snapshot"]["groups"][3]["entity_id"]
        q2 = (
            await client.post(
                "/api/jobs/start",
                json={"action_mode": "quarantine", "entity_ids": [q_item_id]},
                headers=hdr,
            )
        ).json()
        await wait_job_done(q2["job_id"])
        svc.snapshot = None
        del_q = (
            await client.post(
                "/api/jobs/start",
                json={"action_mode": "delete", "entity_ids": [q_item_id], "confirm_phrase": "YES DELETE"},
                headers=hdr,
            )
        ).json()
        await wait_job_done(del_q["job_id"])
        assert len((await client.get("/api/quarantine", headers=hdr)).json()["items"]) == 0

        # Empty-body DELETE /api/credentials succeeds cleanly
        r_del_creds = await client.request("DELETE", "/api/credentials", headers=hdr)
        assert r_del_creds.status_code == 200

        # Profile switch clears job_state cleanly
        sw = (await client.post("/api/profile/switch", json={"profile": "work"}, headers=hdr)).json()
        assert sw["profile"] == "work"
        assert sw["job"] is None


def test_share_zip_contains_zero_personal_data(tmp_path: Path) -> None:
    import json

    out = build_share_zip(tmp_path / "share_test.zip")
    forbidden: list[str] = []
    cfg_path = Path(__file__).resolve().parent.parent / "config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        forbidden.extend([str(cfg.get("api_id", "")), str(cfg.get("api_hash", "")), str(cfg.get("phone", ""))])

    with zipfile.ZipFile(out) as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        assert "telegram_cleaner/telegram_cleaner.py" in names
        assert "telegram_cleaner/web/static/index.html" in names
        assert "telegram_cleaner/cleaner_core/service.py" in names
        assert not any(
            n.endswith((".session", "config.json", "cleanup_log.txt"))
            or "scan_report" in n
            or "/profiles/" in n
            or "/.cleargram/" in n
            for n in names
        )
        # Ensure packaged keep lists contain only comments and blank lines
        for rule_name in ("telegram_cleaner/keep_list.txt", "telegram_cleaner/keep_friends.txt"):
            active = [
                ln.strip()
                for ln in zf.read(rule_name).decode("utf-8").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            assert active == [], f"{rule_name} should contain no pre-filled personal rules"

        for info in zf.infolist():
            text = zf.read(info.filename).decode("utf-8", errors="ignore")
            for f in forbidden:
                if f:
                    assert f.lower() not in text.lower(), f"Forbidden string leaked in {info.filename}"
