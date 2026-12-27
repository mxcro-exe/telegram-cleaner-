<div align="center">

# ClearGram Studio

**A local-first, privacy-hardened cleaner for Telegram Groups, Channels, and Personal DMs.**

Built with **Python**, **Telethon**, **FastAPI**, and an installable **Progressive Web App (PWA)** — plus a hardened interactive **CLI mode**.

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Telethon](https://img.shields.io/badge/Telethon-MTProto-26A5E4?style=flat-square&logo=telegram&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Local_Studio-009688?style=flat-square&logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

</div>

---

## Why ClearGram Studio?

Cleaning hundreds of dead channels, promo groups, and deleted-account chats in Telegram manually takes hours and risks leaving important groups or losing conversations. **ClearGram Studio** runs **100% locally on your own machine**—your Telegram session and API keys never touch any external third-party server—while giving you visual curation, smart clutter filtering, reversible Soft Quarantine, pre-delete HTML/JSON backups, and strict safeguards.

---

## Core Features

### Safety First (Zero Accidental Wipes)
- **Permanent Protection Locks:** All **Bots** (including your own), **Saved Messages**, and **Telegram System / OTP chats** (`777000`, `42777`, official support) are automatically excluded and never listed for removal.
- **Dry-Run Simulation:** Preview every action and output log without altering any Telegram chat.
- **Soft Quarantine (`Archive + Mute`):** Stage selected chats inside Telegram's Archive folder and mute notifications reversibly before deciding to permanently delete later.
- **Pre-Delete Chat Backup:** Optionally export up to the last 200 messages of selected chats to clean, local **HTML + JSON** archives before deletion.
- **Explicit Destruction Gate:** Permanent cleanup always requires typing `YES DELETE` verbatim.
- **Rate-Limit Protection:** Built-in randomized pacing (`0.6–1.1s`) and automatic `FloodWaitError` countdown handling.

### Smart Curation & Ecosystem UX
- **QR Code + Phone OTP/2FA Login:** Sign in by scanning a QR code from Telegram Mobile (*Settings → Devices → Link Desktop Device*) or using Phone + OTP + 2FA with retry protection.
- **Live Hygiene Telemetry:** Circular Hygiene Gauge, keep/clean ratio bar, and per-chat Clutter Signal Meter (`0–100` noise score).
- **One-Tap Filter Chips:** Filter by *Deleted Accounts*, *Archived*, *50+ Unread*, *Inactive 90d+*, *Created by You (`[OWNER]`)*, *Promo Risk*, and *New Since Last Scan*.
- **Two-Way Keep Sync:** Keep toggles sync back to `keep_list.txt` and `keep_friends.txt` automatically; edits support title, `@username`, ID, and `-100...` channel IDs.
- **Responsive Across Devices + LAN Pairing:** Adaptive Desktop, Tablet, and Mobile PWA UI with Light/Dark/System themes, global `/` / `Ctrl+K` search, `J`/`K`/`Space` keyboard navigation, and optional local Wi-Fi phone access secured by a 6-digit Pairing PIN.
- **Multi-Account Profiles:** Switch cleanly between isolated profiles (`default`, `work`, etc.) with per-profile sessions, keep lists, and logs.

---

## Architecture

```text
telegram_cleaner/
├── cleaner_core/           # Core Telethon engine, rules, OS keyring & exporters
│   ├── models.py           # ChatTarget, ScanSnapshot, AppSettings, CleanupJobState
│   ├── rules.py            # Word-boundary matching, range parsing, noise scoring
│   ├── security.py         # OS Credential Vault (keyring), masking, auth secrets
│   ├── profiles.py         # Multi-profile isolation & path traversal guard
│   ├── exporter.py         # Crash-safe append logs, cached reports, HTML/JSON backups
│   └── service.py          # QR/OTP auth, live scan diffing, quarantine, pause/resume queue
├── web/                    # Local-first FastAPI server + zero-build PWA frontend
│   ├── server.py           # REST + SSE event stream, CSRF & Pairing PIN auth, GZip
│   └── static/             # HTML5, 8-pt CSS design system, ES2022 JS, Service Worker
├── cli.py                  # Enhanced interactive CLI (ranges, -token undo, dry-run)
├── telegram_cleaner.py     # Unified launcher (--demo, --lan, --cli, --profile)
├── run_cleaner.bat         # One-click Windows launcher with auto .venv & pip setup
├── build_share_zip.py      # Builds sanitized, zero-PII telegram_cleaner_ready.zip
└── tests/                  # Automated unit, API, security, and WCAG AA tests
```

```mermaid
flowchart LR
    UI["Browser / Phone PWA<br/>(Desktop, Tablet, Mobile)"] <-->|"Cookie / Bearer + CSRF<br/>REST + SSE Stream"| API["FastAPI Local Server<br/>(127.0.0.1 or --lan PIN)"]
    API <--> SVC["cleaner_core.service<br/>(Scan, Quarantine, Backup, Queue)"]
    SVC <-->|"MTProto"| TG["Telegram Servers"]
    SVC <--> VAULT["OS Credential Manager<br/>(keyring / config.json)"]
    SVC <--> FILES["Local Rules & Backups<br/>(keep_*.txt, .cleargram/, logs)"]
```

---

## Quick Start

### 1. Prerequisites
- **Python 3.8+** ([python.org/downloads](https://www.python.org/downloads/) — check **"Add python.exe to PATH"** on Windows).
- Telegram API credentials (`api_id` and `api_hash`) from [my.telegram.org](https://my.telegram.org) → **API development tools**.

### 2. Launch (Windows 1-Click)
Double-click **`run_cleaner.bat`** — it automatically creates a local `.venv`, installs dependencies from `requirements.txt`, and opens **ClearGram Studio** in your browser.

### 3. Launch (Manual / Cross-Platform)
```bash
git clone https://github.com/mxcro-exe/telegram-cleaner-.git
cd telegram-cleaner-
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python telegram_cleaner.py
```

---

## Usage Modes

| Command | Description |
| --- | --- |
| `python telegram_cleaner.py` | Start **ClearGram Web Studio** on `http://127.0.0.1:8765` and open your browser |
| `python telegram_cleaner.py --demo` | Explore the full UI safely using synthetic demo chats (no Telegram login needed) |
| `python telegram_cleaner.py --lan` | Bind to local network (`0.0.0.0`) to use from your phone/tablet via 6-digit Pairing PIN |
| `python telegram_cleaner.py --cli` | Run the interactive terminal cleaner (supports `1-10` ranges & `-token` un-keep) |
| `python telegram_cleaner.py --cli --dry-run` | Run CLI simulation mode without modifying any chats |
| `python telegram_cleaner.py --profile work` | Launch using an isolated secondary profile under `profiles/work/` |

---

## Security & Privacy

- **Local Execution Only:** Everything runs on your computer (`127.0.0.1` by default). No analytics, telemetry, or external servers are used.
- **Credential Vault:** `api_id`, `api_hash`, and `phone` are stored in your OS Credential Manager via `keyring` when available.
- **Browser Auth Hardening:** Local API mutations require an `HttpOnly` `SameSite=Strict` session cookie paired with `X-ClearGram-CSRF: 1` (or `Authorization: Bearer`) plus strict `CSP` and `X-Frame-Options: DENY` headers.
- **Git Protection:** `.gitignore` automatically excludes `config.json`, `*.session`, `scan_report*.txt`, `cleanup_log.txt`, `.cleargram/`, `profiles/`, and `telegram_cleaner_ready.zip` so personal secrets are never committed.

> **Warning:** Never commit or share `config.json`, `*.session`, or `cleanup_log.txt`—those grant access to your Telegram account and expose chat metadata.

---

## Testing & Packaging

Run the full automated suite (`rules`, `security`, `CLI guards`, `FastAPI auth/API`, `WCAG AA contrast`, and `share ZIP hygiene`):

```bash
python -m pytest -v
```

Build a clean, zero-PII zip package (`telegram_cleaner_ready.zip`) to share with friends:

```bash
python build_share_zip.py
```

---

## License

Released under the [MIT License](LICENSE).
