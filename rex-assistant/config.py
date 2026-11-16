"""Configuration and logging for the Rex desktop assistant.

The module is deliberately dependency-light so command-line tooling and tests can
import it even before the optional audio stack has been installed.
"""

from __future__ import annotations

import logging
import os
import platform
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Final

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - available in production requirements
    load_dotenv = None  # type: ignore[assignment]


PROJECT_DIR: Final[Path] = Path(__file__).resolve().parent
ASSETS_DIR: Final[Path] = PROJECT_DIR / "assets"
LOGS_DIR: Final[Path] = PROJECT_DIR / "logs"
METRICS_DB: Final[Path] = PROJECT_DIR / "metrics.db"
WAKE_SAMPLE_RATE: Final[int] = 16_000
TTS_SAMPLE_RATE: Final[int] = 24_000
PRE_ROLL_SECONDS: Final[float] = 1.2
ACTIVATION_CHIME_SECONDS: Final[float] = 0.12
LOG_MAX_BYTES: Final[int] = 2_000_000
LOG_BACKUP_COUNT: Final[int] = 5


# Values are command arguments or URI schemes, never shell fragments.  The
# platform-specific launcher in os_tools.py passes every command as a list.
APP_ALIASES: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "Windows": {
        "spotify": ("spotify:",),
        "vs code": ("code",),
        "vscode": ("code",),
        "chrome": ("chrome",),
        "terminal": ("wt",),
        "file explorer": ("explorer",),
        "explorer": ("explorer",),
        "calculator": ("calc",),
        "notepad": ("notepad",),
    },
    "Darwin": {
        "spotify": ("Spotify",),
        "vs code": ("Visual Studio Code",),
        "vscode": ("Visual Studio Code",),
        "chrome": ("Google Chrome",),
        "terminal": ("Terminal",),
        "finder": ("Finder",),
        "file explorer": ("Finder",),
        "calculator": ("Calculator",),
        "notepad": ("TextEdit",),
    },
    "Linux": {
        "spotify": ("spotify",),
        "vs code": ("code",),
        "vscode": ("code",),
        "chrome": ("google-chrome",),
        "terminal": ("x-terminal-emulator",),
        "file explorer": ("xdg-open",),
        "finder": ("xdg-open",),
        "calculator": ("gnome-calculator",),
        "notepad": ("gedit",),
    },
}


class ConfigurationError(RuntimeError):
    """Raised when Rex cannot make a required external service request."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime settings loaded from environment variables."""

    openai_api_key: str | None
    picovoice_access_key: str | None
    wake_word_model: Path
    voice_model: str
    codex_model: str | None
    workspace_dir: Path
    log_file: Path

    @property
    def porcupine_ready(self) -> bool:
        """Return whether local Porcupine wake-word detection is configured."""
        return bool(self.picovoice_access_key and self.wake_word_model.is_file())

    def require_openai_api_key(self) -> str:
        """Return the API key or explain precisely how to configure Rex."""
        if not self.openai_api_key:
            raise ConfigurationError(
                "OPENAI_API_KEY is required for voice transcription, speech, and agent requests. "
                "Copy .env.example to .env and set it before activating Rex."
            )
        return self.openai_api_key


def load_settings() -> Settings:
    """Load .env and validate paths without requiring optional wake-word assets."""
    if load_dotenv is not None:
        load_dotenv(PROJECT_DIR / ".env", override=False)
    workspace = Path(os.getenv("REX_WORKSPACE_DIR", str(PROJECT_DIR))).expanduser().resolve()
    return Settings(
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        picovoice_access_key=os.getenv("PICOVOICE_ACCESS_KEY") or None,
        wake_word_model=Path(
            os.getenv("REX_WAKE_WORD_MODEL", str(ASSETS_DIR / "hey_rex.ppn"))
        ).expanduser().resolve(),
        voice_model=os.getenv("REX_VOICE_MODEL", "gpt-5-mini"),
        codex_model=os.getenv("REX_CODEX_MODEL") or None,
        workspace_dir=workspace,
        log_file=LOGS_DIR / "rex.log",
    )


def configure_logging(log_file: Path | None = None) -> logging.Logger:
    """Configure a rotating file logger suitable for a windowless executable."""
    destination = log_file or LOGS_DIR / "rex.log"
    destination.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("rex")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not any(isinstance(handler, RotatingFileHandler) for handler in logger.handlers):
        handler = RotatingFileHandler(
            destination,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(handler)
    return logger


def current_platform() -> str:
    """Return a supported platform label, failing clearly on unsupported systems."""
    name = platform.system()
    if name not in APP_ALIASES:
        raise ConfigurationError(f"Rex does not currently support platform {name!r}.")
    return name
