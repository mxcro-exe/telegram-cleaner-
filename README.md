<div align="center">

<img src="./assets/live-banner.svg" alt="ClearGram Studio Aurora Banner" width="100%"/>

<br/>

[![Bundle](https://img.shields.io/badge/IN_REPO_BUNDLE-telegram__cleaner.zip_(0.40_MB)-8B5CF6?style=for-the-badge&logo=github)](./telegram_cleaner.zip)
![Telethon](https://img.shields.io/badge/Telethon-MTProto-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Local_Studio-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PWA](https://img.shields.io/badge/PWA-Installable-EC4899?style=for-the-badge)
[![Author](https://img.shields.io/badge/BUILT_BY-mxcro--exe-0F172A?style=for-the-badge&logo=github)](https://github.com/mxcro-exe)
[![License](https://img.shields.io/badge/LICENSE-PROPRIETARY_%C2%A9_mxcro-EF4444?style=for-the-badge)](./LICENSE)

</div>

---

## Declutter Hundreds of Telegram Chats Safely — 100% On Your PC

Manually leaving dead channels, promo groups, and deleted-account chats takes hours — and one wrong click removes an important group. **ClearGram Studio** connects directly via **Telethon MTProto** from your own machine. No cloud proxy, no analytics, no third-party servers.

<div align="center">
<img src="./assets/showcase.svg" alt="ClearGram 6-Gate Hygiene Pipeline" width="100%"/>
</div>

---

## Instant Start (Try Demo Without Logging In!)

```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. Explore the full Studio UI immediately using synthetic chats (zero login needed)
python telegram_cleaner.py --demo

# 3. Or double-click the Windows launcher:
run_cleaner.bat
```

### Login Options (Real Account)
1. **QR Code Login** (*Telegram → Settings → Devices → Link Desktop Device*)
2. **Phone + OTP + 2FA** (configure `api_id` / `api_hash` locally from `my.telegram.org` — see `config.example.json`, store securely via OS `keyring`)

---

## Safety Guarantees & Smart Filters

| Safeguard | How It Protects You |
| :--- | :--- |
| **Permanent Protection Locks** | Bots (including your own), Saved Messages & official Telegram System/OTP chats (`777000`, `42777`) can never be queued for removal |
| **Dry-Run Simulation** | Full preview log before touching any chat |
| **Soft Quarantine** | Archive + Mute first — review later before committing |
| **Pre-Delete Export** | Optionally export up to the last `200` messages per chat as local **HTML + JSON** (`cleaner_core/exporter.py`) |
| **Explicit Destruction Gate** | Permanent cleanup requires typing **`YES DELETE`** verbatim |
| **Anti-Flood Pacing** | Randomized `0.6–1.1s` delay + automatic `FloodWaitError` countdown |

### One-Tap Studio Filters & Telemetry
- **Circular Hygiene Gauge** & `0–100` **Clutter Signal Meter** per chat
- **Filters:** *Deleted Accounts* · *Archived* · *50+ Unread* · *Inactive 90d+* · *Created by You* · *Promo Risk* · *New Since Last Scan*
- **Two-Way Keep Sync:** Toggle favorites straight to `keep_list.txt` and `keep_friends.txt` (accepts title, `@username`, numeric ID, or `-100...` channel ID — both files in this repo are blank comment-only templates).

---

## Architecture & Module Map

| Path | Role |
| :--- | :--- |
| `telegram_cleaner.py` | Main launcher (`--demo` + web studio server) |
| `cli.py` | Command-line interface for scripted hygiene workflows |
| `cleaner_core/service.py` | Telethon MTProto scanner, quarantine & safe cleanup orchestrator |
| `cleaner_core/rules.py` & `profiles.py` | Clutter scoring heuristics & filter profiles |
| `cleaner_core/security.py` | Protection locks, keyring handling & `YES DELETE` gate |
| `cleaner_core/exporter.py` | Local HTML + JSON message history exporter |
| `web/server.py` & `web/static/` | FastAPI backend + installable PWA (`manifest.webmanifest`, `sw.js`, `app.js`) |
| `tests/` | 5 pytest suites (`test_rules.py`, `test_security_and_profiles.py`, `test_service_and_cli.py`, `test_ui_and_a11y.py`, `test_web_api.py`) |
| **`telegram_cleaner.zip` (0.40 MB)** | Clean package right inside repo root |

```powershell
# Verify unit, API, security & accessibility tests
pytest
```

> **Privacy Reminder:** Never commit your local `.session` files or real `config.json` / personal keep lists. This repo ships only `config.example.json` and empty template lists.

---

## License & Author

**Built & Maintained by [mxcro (`mxcro-exe`)](https://github.com/mxcro-exe)**  
**Copyright © 2026–2027 mxcro (mxcro-exe). All Rights Reserved.**

This project (*ClearGram Studio — Local-First Telegram Cleaner*) is distributed under a **Proprietary Software License — All Rights Reserved**. See [`LICENSE`](./LICENSE) for full terms, third-party exclusions, and authorization contact details.

<div align="center">
<br/>
<img src="./assets/footer-wave.svg" alt="ClearGram Aurora Footer" width="100%"/>
</div>
