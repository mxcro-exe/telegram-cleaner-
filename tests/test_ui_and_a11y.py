"""Automated verification of DOM ID integrity, PWA assets, security headers, and WCAG AA contrast."""

from __future__ import annotations

import json
from pathlib import Path
import re

from fastapi.testclient import TestClient

from cleaner_core.service import TelegramCleanerService
from web.server import STATIC_DIR, create_app


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_every_js_dom_id_exists_in_html() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_queried_ids = set(re.findall(r'\$\("([^"]+)"\)', js))
    missing = sorted(js_queried_ids - html_ids)
    assert not missing, f"app.js references missing HTML IDs: {missing}"


def test_wcag_aa_contrast_for_light_and_dark_tokens() -> None:
    pairs = [
        # Light mode
        ("#0F172A", "#FFFFFF"),
        ("#0F172A", "#EEF1F6"),
        ("#475569", "#FFFFFF"),
        ("#475569", "#EEF1F6"),
        ("#526075", "#FFFFFF"),
        ("#526075", "#EEF1F6"),
        ("#FFFFFF", "#0052CC"),
        ("#004BB8", "#EBF3FF"),
        ("#11662E", "#E7F6EC"),
        ("#8F4F00", "#FEF3C7"),
        ("#B91C1C", "#FDECEC"),
        ("#FFFFFF", "#C81E1E"),
        # Dark mode
        ("#F3F4F6", "#12151E"),
        ("#F3F4F6", "#080A0F"),
        ("#B4BDD0", "#12151E"),
        ("#93A0B8", "#12151E"),
        ("#FFFFFF", "#0A62D0"),
        ("#6EB4FF", "#12151E"),
        ("#4ADE80", "#12151E"),
        ("#FCD34D", "#12151E"),
        ("#FCA5A5", "#12151E"),
        ("#FFFFFF", "#DC2626"),
    ]
    for fg, bg in pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, f"WCAG AA contrast failed for {fg} on {bg}: {ratio:.2f}:1"


def test_css_has_44px_touch_targets_and_reduced_motion() -> None:
    css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
    assert "min-height: 44px" in css
    assert "min-width: 44px" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "overflow-x: hidden" in css


def test_pwa_routes_and_security_headers(tmp_path: Path) -> None:
    svc = TelegramCleanerService(tmp_path, demo_mode=True)
    app = create_app(svc, auth_token="tok_check", pairing_pin="112233")
    client = TestClient(app)

    for path in ("/", "/styles.css", "/app.js", "/sw.js", "/manifest.webmanifest", "/icon.svg"):
        res = client.get(path)
        assert res.status_code == 200, f"Failed static route {path}"
        assert res.headers.get("X-Content-Type-Options") == "nosniff"
        assert res.headers.get("X-Frame-Options") == "DENY"
        assert "Content-Security-Policy" in res.headers

    manifest = json.loads((STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["icons"][0]["src"] == "/icon.svg"
