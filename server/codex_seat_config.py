from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


DEFAULT_CODEX_CALL_LIMIT = 200
MAX_CODEX_CALL_LIMIT = 1000
CodexCallReservation = tuple[str | None, int, bool, int]


@dataclass(frozen=True, slots=True)
class CodexSeatConfig:
    model: str
    reasoning_effort: str
    ultrafast: bool
    call_limit: int
    instructions: str = ""
    ultrafast_available: bool = False

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> CodexSeatConfig:
        return cls(
            row["model"], row["reasoning_effort"], bool(row["ultrafast"]),
            row["call_limit"], row["instructions"], bool(row["ultrafast_available"]),
        )
