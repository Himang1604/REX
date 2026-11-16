"""Persistent, guarded Codex SDK integration for Rex coding requests."""

from __future__ import annotations

import atexit
import os
import threading
from pathlib import Path
from typing import Any, Callable

from config import configure_logging, load_settings
from safety import validate_instruction

try:
    from agents import function_tool
except ImportError:  # Enables offline safety tests.
    def function_tool(function: Callable[..., Any]) -> Callable[..., Any]:
        """Fallback decorator used only when OpenAI Agents SDK is absent."""
        return function


LOGGER = configure_logging()
CODEX_DEVELOPER_INSTRUCTIONS = """You are the implementation engine for Rex, a local voice assistant.
Work only inside the thread's configured workspace. Inspect before editing, make
the requested changes, run focused verification when feasible, and finish with a
concise summary of files changed and checks run. Do not perform destructive
operations unless this turn was explicitly confirmed by the user."""


class PersistentCodex:
    """Own one Codex client and one durable thread per resolved workspace."""

    def __init__(self) -> None:
        self._client: Any | None = None
        self._threads: dict[Path, Any] = {}
        self._lock = threading.RLock()

    def _get_client(self) -> Any:
        """Lazily construct and authenticate the official Codex SDK client."""
        if self._client is None:
            try:
                from openai_codex import Codex
            except ImportError as error:  # pragma: no cover - dependency declaration covers it
                raise RuntimeError("openai-codex is not installed; run pip install -r requirements.txt.") from error
            settings = load_settings()
            api_key = settings.require_openai_api_key()
            client = Codex()
            client.login_api_key(api_key)
            self._client = client
        return self._client

    @staticmethod
    def _workspace(path_text: str) -> Path:
        """Resolve an existing coding workspace, rejecting non-directories."""
        workspace = Path(path_text).expanduser().resolve()
        if not workspace.is_dir():
            raise ValueError(f"Workspace directory does not exist: {workspace}")
        return workspace

    def run(self, instruction: str, workspace_dir: str) -> str:
        """Run an instruction on the workspace's persistent Codex conversation."""
        workspace = self._workspace(workspace_dir)
        with self._lock:
            client = self._get_client()
            thread = self._threads.get(workspace)
            if thread is None:
                try:
                    from openai_codex import ApprovalMode, Sandbox
                except ImportError as error:  # pragma: no cover
                    raise RuntimeError("openai-codex installation is incomplete.") from error
                settings = load_settings()
                thread = client.thread_start(
                    cwd=str(workspace),
                    sandbox=Sandbox.workspace_write,
                    approval_mode=ApprovalMode.auto_review,
                    developer_instructions=CODEX_DEVELOPER_INSTRUCTIONS,
                    model=settings.codex_model,
                )
                self._threads[workspace] = thread
                LOGGER.info("Started persistent Codex thread for %s", workspace)
            result = thread.run(instruction)
            response = getattr(result, "final_response", None)
            return str(response or "Codex completed the request without a text summary.")

    def close(self) -> None:
        """Close the process-wide SDK transport during orderly shutdown."""
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None
                self._threads.clear()


_CODEX = PersistentCodex()
atexit.register(_CODEX.close)


@function_tool
def run_codex_task(instruction: str, workspace_dir: str = ".", confirmed: bool = False) -> str:
    """Execute a software-engineering task in a persistent, workspace-bound Codex thread.

    Destructive shell, Git, database, privilege, registry, and formatting actions
    are placed on a safety hold unless the caller has first obtained explicit
    spoken confirmation and invokes this tool with ``confirmed=True``.
    """
    decision = validate_instruction(instruction)
    if decision.needs_confirmation and not confirmed:
        LOGGER.warning("Safety hold for Codex instruction: %s", decision.matches)
        return decision.hold_message()
    if decision.needs_confirmation:
        LOGGER.warning("Executing verbally confirmed risky Codex instruction: %s", decision.matches)
    return _CODEX.run(instruction, workspace_dir)
