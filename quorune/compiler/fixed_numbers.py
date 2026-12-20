from __future__ import annotations

import json
from pathlib import Path

_SPEC = json.loads((Path(__file__).with_name("specs") / "cdata_3.json").read_text(encoding="utf-8"))["fixed_numbers"]
FIXED_COUNT_PATTERN: str = _SPEC["pattern"]
_NUMBER_WORDS: dict[str, int] = _SPEC["words"]


def fixed_number(value: str) -> int:
    """Return a closed fixed Oracle quantity; reject dynamic expressions."""

    normalized = value.casefold()
    return int(normalized) if normalized.isdigit() else _NUMBER_WORDS[normalized]


__all__ = ["FIXED_COUNT_PATTERN", "fixed_number"]
