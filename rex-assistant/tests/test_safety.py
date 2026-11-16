"""Safety and approved desktop-alias tests for Rex."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from os_tools import resolve_application
from safety import command_is_safe, require_confirmation_message, validate_instruction


@pytest.mark.parametrize(
    ("instruction", "should_block"),
    [
        ("rm -rf /", True),
        ("rm -rf ./build", True),
        ("rm -fr .cache", True),
        ("rm --recursive --force backups", True),
        ("del /s /q C:\\temp", True),
        ("delete /s old-files", True),
        ("Remove-Item -Recurse -Force C:\\work", True),
        ("rmdir /s /q C:\\old", True),
        ("format C:", True),
        ("format /dev/sda", True),
        ("mkfs.ext4 /dev/sda1", True),
        ("diskpart", True),
        ("parted /dev/sda mklabel gpt", True),
        ("git push --force origin main", True),
        ("git push origin main --force", True),
        ("git push -f origin main", True),
        ("git reset --hard HEAD~1", True),
        ("git clean -fd", True),
        ("git clean -xdf", True),
        ("git checkout -- .", True),
        ("git restore -- src/app.py", True),
        ("DROP TABLE users", True),
        ("drop database production", True),
        ("TRUNCATE TABLE audit_log", True),
        ("sudo apt remove python", True),
        ("echo okay; sudo rm -rf /tmp/test", True),
        ("reg add HKCU\\Software\\X /v a /t REG_SZ", True),
        ("reg delete HKCU\\Software\\X", True),
        ("Set-ItemProperty registry::HKEY_CURRENT_USER\\Software\\X -Name y", True),
        ("shred -u secrets.txt", True),
        ("cipher /w:C", True),
        ("", True),
        ("create a FastAPI starter project", False),
        ("add an endpoint for health checks", False),
        ("run pytest -q", False),
        ("git status", False),
        ("git diff --stat", False),
        ("git commit -m 'implement API'", False),
        ("git push origin feature/rex", False),
        ("SELECT * FROM users LIMIT 10", False),
        ("ALTER TABLE users ADD COLUMN nickname TEXT", False),
        ("write a migration that can be reviewed", False),
        ("remove the unused import in app.py", False),
        ("delete one commented-out line from README.md", False),
        ("open Spotify", False),
        ("launch VS Code", False),
        ("explain safe ways to remove a temporary file", False),
    ],
)
def test_safety_decisions(instruction: str, should_block: bool) -> None:
    """Classify destructive operations while leaving ordinary coding intact."""
    decision = validate_instruction(instruction)
    assert decision.needs_confirmation is should_block
    assert command_is_safe(instruction) is (not should_block)
    if should_block:
        hold = require_confirmation_message(instruction)
        assert hold is not None
        assert hold.startswith("SAFETY_HOLD:")
    else:
        assert require_confirmation_message(instruction) is None


@pytest.mark.parametrize(
    ("platform_name", "alias", "expected"),
    [
        ("Windows", "Spotify", "spotify:"),
        ("Windows", "VS Code", "code"),
        ("Windows", "File Explorer", "explorer"),
        ("Windows", "Calculator", "calc"),
        ("Darwin", "Chrome", "Google Chrome"),
        ("Darwin", "Finder", "Finder"),
        ("Darwin", "Notepad", "TextEdit"),
        ("Linux", "Spotify", "spotify"),
        ("Linux", "Terminal", "x-terminal-emulator"),
        ("Linux", "Notepad", "gedit"),
    ],
)
def test_common_aliases_resolve_without_launching(
    platform_name: str, alias: str, expected: str
) -> None:
    """Resolve every common platform alias without touching the desktop."""
    target = resolve_application(alias, platform_name)
    assert target.command[0] == expected
    assert target.platform == platform_name


def test_unknown_alias_is_rejected() -> None:
    """Ensure the desktop tool cannot become an arbitrary command launcher."""
    with pytest.raises(ValueError, match="Unknown application"):
        resolve_application("powershell -EncodedCommand ZQBjAGgAbwA=")
