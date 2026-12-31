from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


DEFAULT_CODEX_CALL_LIMIT = 200
MAX_CODEX_CALL_LIMIT = 1000
# Reserved, like personal:mcp. A colon cannot occur in a lobby model ID.
LOCAL_AI_MODEL = "local:utility"
DEFAULT_LOCAL_AI_DIFFICULTY = 4
NAVIGATOR_DIFFICULTY = 5
_LOCAL_PROFILES = {f"local:{level}": level for level in range(1, NAVIGATOR_DIFFICULTY + 1)}
CodexCallReservation = tuple[str | None, int, bool, int]


def local_ai_difficulty(profile: str) -> int:
    """Only for Local AI rows. Pre-slider tables stored the placeholder 'none'."""
    return _LOCAL_PROFILES.get(profile, DEFAULT_LOCAL_AI_DIFFICULTY)


def local_ai_account(profile: str) -> str:
    """Stable administration label, never an authentication or seat identifier."""
    return f"local-ai-{local_ai_difficulty(profile)}"


@dataclass(frozen=True, slots=True)
class CodexSeatConfig:
    model: str
    reasoning_effort: str
    ultrafast: bool
    call_limit: int
    instructions: str = ""
    ultrafast_available: bool = False

    @classmethod
    def local_ai(cls, difficulty: int) -> CodexSeatConfig:
        # Reuse the roster's per-controller profile field. This reserved model
        # is excluded from every provider roster and never reserves calls.
        profile = f"local:{difficulty}"
        if type(difficulty) is not int or profile not in _LOCAL_PROFILES:
            raise ValueError("Local AI difficulty must be an integer from 1 to 5.")
        return cls(LOCAL_AI_MODEL, profile, False, 1)

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> CodexSeatConfig:
        return cls(
            row["model"], row["reasoning_effort"], bool(row["ultrafast"]),
            row["call_limit"], row["instructions"], bool(row["ultrafast_available"]),
        )
