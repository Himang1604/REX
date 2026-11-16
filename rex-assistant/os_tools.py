"""Cross-platform desktop-control tools exposed to the Rex voice agent."""

from __future__ import annotations

import os
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

import psutil

from config import APP_ALIASES, current_platform

try:
    from agents import function_tool
except ImportError:  # Makes offline tests and static inspection possible.
    def function_tool(function: Callable[..., Any]) -> Callable[..., Any]:
        """Fallback decorator used only when OpenAI Agents SDK is absent."""
        return function


@dataclass(frozen=True, slots=True)
class ApplicationTarget:
    """A resolved, platform-safe application launch target."""

    requested_name: str
    platform: str
    command: tuple[str, ...]

    @property
    def is_uri(self) -> bool:
        """Return whether this target is a URI scheme rather than an executable."""
        return len(self.command) == 1 and self.command[0].endswith(":")


def resolve_application(app_name: str, platform_name: str | None = None) -> ApplicationTarget:
    """Resolve a configured application alias without launching anything."""
    normalized = " ".join(app_name.strip().lower().split())
    platform_key = platform_name or current_platform()
    aliases = APP_ALIASES.get(platform_key)
    if aliases is None:
        raise ValueError(f"Unsupported platform {platform_key!r}.")
    command = aliases.get(normalized)
    if command is None:
        supported = ", ".join(sorted(aliases))
        raise ValueError(f"Unknown application {app_name!r}. Supported aliases: {supported}.")
    return ApplicationTarget(app_name, platform_key, command)


def _launch(target: ApplicationTarget) -> None:
    """Launch a previously validated target without invoking a shell."""
    executable = target.command[0]
    if target.platform == "Windows":
        if target.is_uri:
            os.startfile(executable)  # type: ignore[attr-defined]  # nosec B606: URI is configured.
            return
        subprocess.Popen(list(target.command), shell=False)  # noqa: S603
        return
    if target.platform == "Darwin":
        subprocess.Popen(["open", "-a", executable], shell=False)  # noqa: S603
        return
    if executable == "xdg-open":
        subprocess.Popen([executable, "."], shell=False)  # noqa: S603
        return
    resolved = shutil.which(executable)
    if not resolved:
        raise FileNotFoundError(f"Cannot find {executable!r} on PATH.")
    subprocess.Popen([resolved, *target.command[1:]], shell=False)  # noqa: S603


@function_tool
def open_application(app_name: str) -> str:
    """Open one of Rex's approved desktop application aliases.

    Supported aliases include Spotify, VS Code, Chrome, Terminal, File Explorer
    or Finder, Calculator, and Notepad. This tool never executes arbitrary shell
    text supplied by the user.
    """
    target = resolve_application(app_name)
    _launch(target)
    return f"Opened {target.requested_name}."


@function_tool
def open_website(url: str) -> str:
    """Open a valid HTTP or HTTPS website in the user's default browser."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only complete http:// or https:// URLs may be opened.")
    if not webbrowser.open_new_tab(parsed.geturl()):
        raise RuntimeError("The operating system did not accept the browser launch request.")
    return f"Opened {parsed.geturl()}."


def _lock_screen(platform_name: str) -> None:
    """Lock the current graphical session using platform-native commands."""
    if platform_name == "Windows":
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], shell=False)  # noqa: S603
    elif platform_name == "Darwin":
        subprocess.Popen(
            ["/System/Library/CoreServices/Menu Extras/User.menu/Contents/Resources/CGSession", "-suspend"],
            shell=False,
        )  # noqa: S603
    elif platform_name == "Linux":
        subprocess.Popen(["loginctl", "lock-session"], shell=False)  # noqa: S603
    else:  # pragma: no cover - guarded by current_platform
        raise ValueError(f"Unsupported platform {platform_name!r}.")


@function_tool
def run_safe_system_action(action: str) -> str:
    """Run a narrow, approved system action: lock_screen, battery_status, or cpu_status.

    The tool intentionally excludes shutdown, restart, arbitrary commands, and
    configuration changes.
    """
    normalized = action.strip().lower().replace(" ", "_")
    if normalized == "lock_screen":
        _lock_screen(current_platform())
        return "Locked the screen."
    if normalized == "battery_status":
        battery = psutil.sensors_battery()
        if battery is None:
            return "Battery information is unavailable on this computer."
        state = "charging" if battery.power_plugged else "on battery"
        remaining = "unknown" if battery.secsleft < 0 else f"{battery.secsleft // 60} minutes remaining"
        return f"Battery is {battery.percent:.0f}% and {state}; {remaining}."
    if normalized == "cpu_status":
        usage = psutil.cpu_percent(interval=0.2)
        return f"CPU usage is {usage:.0f} percent."
    raise ValueError("Supported actions are: lock_screen, battery_status, cpu_status.")
