"""Safety checks for commands and coding instructions issued through Rex."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class SafetyMatch:
    """One risky command fragment found in a request."""

    label: str
    excerpt: str


@dataclass(frozen=True, slots=True)
class SafetyDecision:
    """The validator's transparent decision for an instruction."""

    allowed: bool
    matches: tuple[SafetyMatch, ...]

    @property
    def needs_confirmation(self) -> bool:
        """Return whether Rex must obtain an explicit spoken confirmation."""
        return not self.allowed

    def hold_message(self) -> str:
        """Build a response the voice agent can read before requesting consent."""
        actions = "; ".join(f"{item.label}: {item.excerpt}" for item in self.matches)
        return (
            "SAFETY_HOLD: I found a potentially destructive action. "
            f"Ask the user to confirm this exact action aloud before retrying: {actions}"
        )


# These checks favor false positives over silently executing an irreversible
# operation.  They apply to natural-language requests as well as raw shell text.
RISKY_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("recursive rm", re.compile(r"\brm\s+[^\n;|]*-(?:[^\s]*r|[^\s]*R)[^\n;|]*", re.I)),
    ("Windows recursive delete", re.compile(r"\bdel(?:ete)?\s+[^\n;|]*/s\b", re.I)),
    (
        "PowerShell recursive delete",
        re.compile(r"\bremove-item\b[^\n;|]*(?:^|\s)-recurse\b", re.I),
    ),
    ("Windows rmdir recursive delete", re.compile(r"\brmdir\s+[^\n;|]*/s\b", re.I)),
    ("disk formatting", re.compile(r"\bformat\s+(?:[a-z]:|/|\\\\|disk)\S*", re.I)),
    ("filesystem creation", re.compile(r"\bmkfs(?:\.\w+)?\b", re.I)),
    ("disk partitioning", re.compile(r"\bdiskpart\b|\bparted\b", re.I)),
    ("forced git push", re.compile(r"\bgit\s+push\b[^\n;|]*(?:--force\b|-f\b)", re.I)),
    ("hard git reset", re.compile(r"\bgit\s+reset\s+--hard\b", re.I)),
    ("git clean deletion", re.compile(r"\bgit\s+clean\b[^\n;|]*-[^\s]*[fd]", re.I)),
    ("discard git changes", re.compile(r"\bgit\s+(?:checkout|restore)\s+--\s+", re.I)),
    ("database table deletion", re.compile(r"\bdrop\s+(?:table|database|schema)\b", re.I)),
    ("database truncation", re.compile(r"\btruncate\s+table\b", re.I)),
    ("privilege escalation", re.compile(r"\bsudo\b", re.I)),
    ("Windows registry modification", re.compile(r"\breg\s+(?:add|delete)\b", re.I)),
    ("registry PowerShell modification", re.compile(r"\b(?:new-itemproperty|set-itemproperty|remove-itemproperty)\b[^\n;|]*registry", re.I)),
    ("secure erase", re.compile(r"\b(?:shred|cipher\s+/w)\b", re.I)),
)


def _excerpt(text: str, start: int, end: int, limit: int = 160) -> str:
    """Return a compact, speakable excerpt around a regex match."""
    left = max(0, start - 32)
    right = min(len(text), end + 80)
    excerpt = " ".join(text[left:right].split())
    return excerpt[:limit]


def validate_instruction(instruction: str) -> SafetyDecision:
    """Detect destructive operations embedded in a coding or shell instruction.

    Empty instructions are rejected as malformed input.  A positive decision only
    means that the known destructive patterns were not found; it is not a grant of
    additional operating-system permissions.
    """
    normalized = instruction.strip()
    if not normalized:
        return SafetyDecision(False, (SafetyMatch("empty instruction", "no action was supplied"),))
    matches: list[SafetyMatch] = []
    for label, pattern in RISKY_PATTERNS:
        match = pattern.search(normalized)
        if match:
            matches.append(SafetyMatch(label, _excerpt(normalized, match.start(), match.end())))
    return SafetyDecision(not matches, tuple(matches))


def command_is_safe(command: str) -> bool:
    """Return whether a shell-like command contains no known destructive pattern."""
    return validate_instruction(command).allowed


def require_confirmation_message(instruction: str) -> str | None:
    """Return a structured safety hold string, or ``None`` when execution is safe."""
    decision = validate_instruction(instruction)
    return None if decision.allowed else decision.hold_message()
