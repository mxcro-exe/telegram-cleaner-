    <div align="center">

    <img src="./assets/live-banner.svg" alt="CLEARGRAM STUDIO Live Animated Banner" width="100%"/>

    <br/>

    [![Download](https://img.shields.io/badge/PACKAGE-DOWNLOAD-8B5CF6?style=for-the-badge&logo=github)](./telegram_cleaner.zip)
    [![Owner](https://img.shields.io/badge/MAINTAINER-mxcro--exe-0F172A?style=for-the-badge&logo=github)](https://github.com/mxcro-exe)
    [![Status](https://img.shields.io/badge/STATUS-PRIVACY_HARDENED-10B981?style=for-the-badge)]()

    </div>

    ---

    ## Overview

    A **local-first, privacy-hardened Telegram cleaner** built with **Python, Telethon (MTProto), FastAPI, and an installable PWA**. Scan hundreds of dead channels, promo groups, and deleted chats safely with a **Dry-Run → Quarantine → Confirm** workflow while keeping sessions strictly on your own machine.

    > **Package Download:** [Download `telegram_cleaner.zip` (0.41 MB)](./telegram_cleaner.zip)

    ## Key Highlights

    - **Zero Third-Party Servers** — MTProto session & API credentials stay 100% local.
- **Multi-Step Safe Cleanup** — Scan, Review, Dry-Run, Quarantine & explicit confirmation gates.
- **Built-In Demo Mode** — Explore the full UI with synthetic chats via `--demo` without logging in.
- **Packaged Distribution** — Source modules and `telegram_cleaner.zip` ready to run.

    ## Architecture

    ```mermaid
    flowchart LR
  Scan["Scan Dialogs"] --> Dry["Dry-Run Preview"]
  Dry --> Q["Quarantine + Review"]
  Q --> Del["Confirmed Cleanup"]
    ```

    ## Structure

    | Component | Details |
    |---|---|
    | **Contents** | `cleaner_core/`, `web/`, `tests/`, `cli.py`, `telegram_cleaner.py`, `telegram_cleaner.zip` |
    | **Visuals** | `assets/live-banner.svg` & `assets/footer-wave.svg` |
    | **Release Package** | [Download `telegram_cleaner.zip` (0.41 MB)](./telegram_cleaner.zip) |

    ## Quick Start

    ```powershell
pip install -r requirements.txt
python telegram_cleaner.py --demo
```

    ## Notes

    > Personal lists, Telegram sessions, and API keys stay strictly local.

    <div align="center">
    <br/>
    <img src="./assets/footer-wave.svg" alt="CLEARGRAM STUDIO Footer" width="100%"/>
    </div>
