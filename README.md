<div align="center">

<img src="assets/banner.svg" alt="ClearGram Studio: local-first Telegram cleaner" width="100%">

<br>

**A local-first, privacy-hardened cleaner for Telegram Groups, Channels and Personal DMs.**

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Telethon](https://img.shields.io/badge/Telethon-MTProto-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Local_Studio-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PWA](https://img.shields.io/badge/PWA-Installable-8B5CF6?style=for-the-badge&logo=pwa&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)

[**🚀 Quick Start**](#-quick-start) &nbsp;•&nbsp; [**✨ Features**](#-features) &nbsp;•&nbsp; [**🎮 Usage**](#-usage-modes) &nbsp;•&nbsp; [**🔐 Security**](#-security--privacy) &nbsp;•&nbsp; [**🧩 Architecture**](#-architecture)

</div>

---

## 💡 Why ClearGram Studio?

Cleaning hundreds of dead channels, promo groups and deleted-account chats by hand takes hours, and it is easy to leave an important group by mistake.

**ClearGram Studio runs 100% on your own machine.** Your Telegram session and API keys never touch any external third-party server.

> [!TIP]
> No login needed to look around. Run `python telegram_cleaner.py --demo` to explore the full UI with synthetic chats.

---

## 🧭 The Safe Cleanup Path

```mermaid
flowchart LR
    A(["🔍 Scan"]) --> B(["👀 Review"]) --> C(["🧪 Dry-Run"]) --> D(["📦 Quarantine"]) --> E(["💾 Backup"]) --> F(["🗑️ YES DELETE"])
    classDef blue fill:#2563eb,stroke:#93c5fd,color:#fff
    classDef violet fill:#7c3aed,stroke:#c4b5fd,color:#fff
    classDef teal fill:#0f766e,stroke:#5eead4,color:#fff
    classDef red fill:#dc2626,stroke:#fca5a5,color:#fff
    class A,B blue
    class C,D violet
    class E teal
    class F red
```

---

## ✨ Features

### 🔒 Safety First

| | Feature | What it does |
| :-: | --- | --- |
| 🤖 | **Permanent Protection Locks** | Bots (including your own), Saved Messages and Telegram System / OTP chats (`777000`, `42777`, official support) are never listed for removal |
| 🧪 | **Dry-Run Simulation** | Preview every action and log without changing any chat |
| 📦 | **Soft Quarantine** | Archive + Mute first, decide on permanent deletion later |
| 💾 | **Pre-Delete Backup** | Optionally export up to the last 200 messages per chat to local **HTML + JSON** |
| 🛑 | **Destruction Gate** | Permanent cleanup requires typing `YES DELETE` exactly |
| ⏱️ | **Rate-Limit Protection** | Randomized `0.6–1.1s` pacing and automatic `FloodWaitError` countdown |

### 🎨 Smart Curation

<table>
<tr>
<td width="50%" valign="top">

#### 📲 Easy Login
Scan a QR code (*Telegram → Settings → Devices → Link Desktop Device*) or use Phone + OTP + 2FA with retry protection.

</td>
<td width="50%" valign="top">

#### 📊 Live Hygiene Telemetry
Circular Hygiene Gauge, keep/clean ratio bar and a `0–100` Clutter Signal Meter for each chat.

</td>
</tr>
<tr>
<td width="50%" valign="top">

#### 🏷️ One-Tap Filters
*Deleted Accounts* • *Archived* • *50+ Unread* • *Inactive 90d+* • *Created by You* • *Promo Risk* • *New Since Last Scan*

</td>
<td width="50%" valign="top">

#### 🔄 Two-Way Keep Sync
Toggles save to `keep_list.txt` and `keep_friends.txt`. Edits accept title, `@username`, ID or `-100...` channel ID.

</td>
</tr>
<tr>
<td width="50%" valign="top">

#### 💻 Every Screen
Adaptive desktop, tablet and mobile PWA with Light / Dark / System themes. Optional Wi-Fi phone access with a 6-digit PIN.

</td>
<td width="50%" valign="top">

#### 👥 Multi-Account Profiles
Isolated profiles (`default`, `work`, etc.), each with its own session, keep lists and logs.

</td>
</tr>
</table>

### ⌨️ Keyboard Shortcuts

| Keys | Action |
| --- | --- |
| <kbd>/</kbd> or <kbd>Ctrl</kbd> + <kbd>K</kbd> | Global search |
| <kbd>J</kbd> <kbd>K</kbd> <kbd>Space</kbd> | Keyboard navigation |

---

## 🚀 Quick Start

### 1️⃣ Get the prerequisites
- **Python 3.8+** from [python.org](https://www.python.org/downloads/) (on Windows, check **"Add python.exe to PATH"**)
- **`api_id` and `api_hash`** from [my.telegram.org](https://my.telegram.org) → **API development tools**

### 2️⃣ Launch

**🪟 Windows, one click:** double-click **`run_cleaner.bat`**. It creates `.venv`, installs dependencies and opens the Studio in your browser.

<details>
<summary><b>🐧 🍎 Manual / cross-platform setup</b></summary>

<br>

```bash
git clone https://github.com/mxcro-exe/telegram-cleaner-.git
cd telegram-cleaner-
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python telegram_cleaner.py
```

</details>

---

## 🎮 Usage Modes

| Command | Description |
| --- | --- |
| `python telegram_cleaner.py` | 🌐 Web Studio on `http://127.0.0.1:8765` |
| `python telegram_cleaner.py --demo` | 🎭 Demo chats, no Telegram login |
| `python telegram_cleaner.py --lan` | 📱 Use from phone or tablet on your network (6-digit PIN) |
| `python telegram_cleaner.py --cli` | ⌨️ Terminal cleaner (`1-10` ranges, `-token` un-keep) |
| `python telegram_cleaner.py --cli --dry-run` | 🧪 CLI simulation, nothing is modified |
| `python telegram_cleaner.py --profile work` | 👥 Isolated profile under `profiles/work/` |

---

## 🔐 Security & Privacy

- 🏠 **Local execution only:** runs on `127.0.0.1` by default, with no analytics or telemetry
- 🗝️ **Credential vault:** `api_id`, `api_hash` and `phone` go to your OS Credential Manager via `keyring` when available
- 🛡️ **Browser hardening:** mutations need an `HttpOnly` `SameSite=Strict` cookie with `X-ClearGram-CSRF: 1` (or `Authorization: Bearer`), plus strict `CSP` and `X-Frame-Options: DENY`
- 🙈 **Git protection:** `.gitignore` excludes `config.json`, `*.session`, `scan_report*.txt`, `cleanup_log.txt`, `.cleargram/`, `profiles/` and `telegram_cleaner_ready.zip`

> [!CAUTION]
> Never commit or share `config.json`, `*.session` or `cleanup_log.txt`. They grant access to your Telegram account and expose chat metadata.

---

## 🧩 Architecture

```mermaid
flowchart LR
    UI["📱 Browser / Phone PWA"] <-->|"Cookie or Bearer + CSRF<br/>REST + SSE"| API["⚡ FastAPI Local Server<br/>127.0.0.1 or --lan PIN"]
    API <--> SVC["🧠 cleaner_core.service<br/>Scan, Quarantine, Backup, Queue"]
    SVC <-->|"MTProto"| TG["✈️ Telegram Servers"]
    SVC <--> VAULT["🔐 OS Credential Manager<br/>keyring / config.json"]
    SVC <--> FILES["📂 Rules and Backups<br/>keep_*.txt, .cleargram/, logs"]
    classDef ui fill:#2563eb,stroke:#93c5fd,color:#fff
    classDef core fill:#7c3aed,stroke:#c4b5fd,color:#fff
    classDef ext fill:#0f766e,stroke:#5eead4,color:#fff
    class UI,API ui
    class SVC core
    class TG,VAULT,FILES ext
```

<details>
<summary><b>📁 Project structure</b></summary>

<br>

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

</details>

---

## 🧪 Testing & Packaging

```bash
python -m pytest -v          # rules, security, CLI guards, API auth, WCAG AA, ZIP hygiene
python build_share_zip.py    # builds a zero-PII telegram_cleaner_ready.zip to share
```

---

<div align="center">

## 📄 License

Released under the [MIT License](LICENSE).

**Made for a calmer Telegram** 💙

</div>
