"""Build a single-file, windowless RexAssistant executable with PyInstaller."""

from __future__ import annotations

import os
import sys
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent


def main() -> None:
    """Invoke PyInstaller with all dynamically imported Rex modules bundled."""
    try:
        import PyInstaller.__main__
    except ImportError as error:
        raise RuntimeError("PyInstaller is not installed; run pip install -r requirements.txt.") from error

    separator = ";" if os.name == "nt" else ":"
    args = [
        str(PROJECT_DIR / "app.py"),
        "--name",
        "RexAssistant",
        "--onefile",
        "--noconsole",
        "--clean",
        "--add-data",
        f"{PROJECT_DIR / 'assets'}{separator}assets",
        "--hidden-import",
        "agents",
        "--hidden-import",
        "agents.voice",
        "--hidden-import",
        "openai_codex",
        "--hidden-import",
        "pvporcupine",
        "--hidden-import",
        "pynput",
        "--hidden-import",
        "sounddevice",
        "--collect-all",
        "agents",
        "--collect-all",
        "openai_codex",
    ]
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    main()
