"""ClearGram Studio & Telegram Cleaner unified entrypoint."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser

BASE_DIR = Path(__file__).resolve().parent


def find_free_port(host: str, preferred: int = 8765) -> int:
    """Return preferred port if available, else pick an ephemeral OS port."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    raise RuntimeError("No free TCP port available.")


def get_lan_ip() -> str:
    """Best-effort local Wi-Fi/LAN IP address for multi-device access."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        return "127.0.0.1"


def launch_web_studio(args: argparse.Namespace) -> None:
    """Start local FastAPI/uvicorn ClearGram Studio server."""
    try:
        import uvicorn
    except ModuleNotFoundError:
        print("[ERROR] Web UI requires 'fastapi' and 'uvicorn'.")
        print("Run: pip install -r requirements.txt   OR launch CLI mode with: python telegram_cleaner.py --cli")
        sys.exit(1)

    from cleaner_core.security import generate_local_auth_secret
    from cleaner_core.service import TelegramCleanerService
    from web.server import create_app

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    port = args.port or find_free_port(host, 8765)
    token, pin = generate_local_auth_secret()

    service = TelegramCleanerService(Path(args.base_dir).resolve(), demo_mode=args.demo)
    if args.profile != "default" and args.profile != service.paths.name:
        asyncio.run(service.switch_profile(args.profile))

    app = create_app(service, auth_token=token, pairing_pin=pin)
    local_url = f"http://127.0.0.1:{port}/?token={token}"

    print("\n" + "=" * 62)
    print("ClearGram Studio is running locally")
    print(f"  Local URL   : {local_url}")
    if args.lan:
        lan_ip = get_lan_ip()
        print(f"  Mobile/LAN  : http://{lan_ip}:{port}/")
        print(f"  Pairing PIN : {pin}  (enter this on phone/tablet)")
    else:
        print(f"  Pairing PIN : {pin}")
    print("  Press Ctrl+C to stop the local server.")
    print("=" * 62 + "\n")

    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.7)
            webbrowser.open(local_url)

        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="warning")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ClearGram Studio — Local Telegram Cleaner")
    parser.add_argument("--cli", action="store_true", help="Run interactive terminal CLI mode instead of Web Studio")
    parser.add_argument("--demo", action="store_true", help="Start Web Studio preloaded with synthetic demo chats")
    parser.add_argument("--dry-run", action="store_true", help="Run CLI in non-destructive dry-run mode")
    parser.add_argument("--lan", action="store_true", help="Allow tablet/phone access over local Wi-Fi using Pairing PIN")
    parser.add_argument("--port", type=int, default=0, help="TCP port for Web Studio (default: 8765 or auto)")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the browser")
    parser.add_argument("--profile", default="default", help="Account profile name (default: default)")
    parser.add_argument("--base-dir", default=str(BASE_DIR), help="Optional workspace directory override")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.cli:
        from cli import run_cli

        try:
            asyncio.run(run_cli(Path(args.base_dir).resolve(), profile=args.profile, dry_run=args.dry_run))
        except (KeyboardInterrupt, EOFError):
            print("\nInterrupted by user. Exiting safely.")
    else:
        try:
            launch_web_studio(args)
        except KeyboardInterrupt:
            print("\nServer stopped cleanly.")


if __name__ == "__main__":
    main()
