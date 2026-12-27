"""Build a clean, zero-PII shareable telegram_cleaner_ready.zip from the current codebase."""

from __future__ import annotations

from pathlib import Path
import zipfile

BASE_DIR = Path(__file__).resolve().parent
OUT_ZIP = BASE_DIR / "telegram_cleaner_ready.zip"

INCLUDE_FILES = [
    ".gitignore",
    "README.md",
    "build_share_zip.py",
    "cli.py",
    "config.example.json",
    "requirements.txt",
    "run_cleaner.bat",
    "telegram_cleaner.py",
]

INCLUDE_DIRS = [
    "assets",
    "cleaner_core",
    "web",
]

CLEAN_KEEP_LIST = """# Add Group or Channel names, @usernames, or IDs to KEEP (one per line).
# Matching is case-insensitive and ignores extra spaces. Lines starting with # are ignored.
# Examples:
# College Updates
# @my_favorite_channel
# -1001234567890
"""

CLEAN_KEEP_FRIENDS = """# Add friends' Full Names, @usernames, or User IDs to KEEP (one per line).
# Matching is case-insensitive and ignores extra spaces. Lines starting with # are ignored.
# Examples:
# Rahul Kumar
# @best_friend
"""


def build_share_zip(output_path: Path = OUT_ZIP) -> Path:
    """Package sanitized application files into telegram_cleaner_ready.zip."""
    if output_path.exists():
        output_path.unlink()

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in INCLUDE_FILES:
            src = BASE_DIR / rel
            if src.exists():
                zf.write(src, arcname=f"telegram_cleaner/{rel}")

        for folder in INCLUDE_DIRS:
            root = BASE_DIR / folder
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                if "__pycache__" in path.parts or path.suffix == ".pyc":
                    continue
                rel = path.relative_to(BASE_DIR).as_posix()
                zf.write(path, arcname=f"telegram_cleaner/{rel}")

        zf.writestr("telegram_cleaner/keep_list.txt", CLEAN_KEEP_LIST)
        zf.writestr("telegram_cleaner/keep_friends.txt", CLEAN_KEEP_FRIENDS)

    return output_path


if __name__ == "__main__":
    zip_out = build_share_zip()
    print(f"Built clean shareable package: {zip_out} ({zip_out.stat().st_size} bytes)")
