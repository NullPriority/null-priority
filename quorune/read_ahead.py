from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import re
from typing import Any


READ_AHEAD_MECHANIC_ID = "read ahead"
READ_AHEAD_ENTRY_HANDLER_ID = "replacement.entry.read-ahead.v1"
READ_AHEAD_CAPABILITIES = (
    "counter.producer.saga_lore",
    "state_based.saga_final_chapter",
)

_CHAPTER_PREFIX = re.compile(
    r"^(?P<symbols>[IVXLCDM]+(?:\s*,\s*[IVXLCDM]+)*)\s*(?:—|–|-)\s*",
    re.IGNORECASE,
)
_ROMAN_DIGITS = (
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
    (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
    (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
)


def _roman_chapter(symbol: str) -> int | None:
    """CR 715.2a. Accept canonical plain Roman numerals (I through MMMCMXCIX)."""

    symbol = symbol.strip()
    # MMMDCCCLXXXVIII is the longest spelling. Unicode case folding
    # alone would also accept dotless i as a chapter symbol.
    if not symbol.isascii() or not 1 <= len(symbol) <= 15:
        return None
    symbol = symbol.upper()
    offset = number = 0
    for value, token in _ROMAN_DIGITS:
        while symbol.startswith(token, offset):
            offset += len(token)
            number += value
    if offset != len(symbol) or not 1 <= number <= 3999:
        return None

    # Reject additive aliases such as IIII and repeated subtractives like IXIX.
    remainder = number
    canonical = []
    for value, token in _ROMAN_DIGITS:
        count, remainder = divmod(remainder, value)
        canonical.append(token * count)
    return number if "".join(canonical) == symbol else None


@dataclass(frozen=True, slots=True)
class SagaChapterLine:
    """One printed ordinary Saga chapter carrier and its effect body."""

    chapters: tuple[int, ...]
    body: str

    def __post_init__(self) -> None:
        chapters = tuple(self.chapters)
        if (
            not chapters
            or chapters != tuple(sorted(set(chapters)))
            or any(type(value) is not int or value < 1 for value in chapters)
            or not isinstance(self.body, str)
            or not self.body.strip()
        ):
            raise ValueError("Saga chapter line is malformed")
        object.__setattr__(self, "chapters", chapters)
        object.__setattr__(self, "body", self.body.strip())


def saga_chapter_line(value: str) -> SagaChapterLine | None:
    """Parse one closed Roman-numeral Saga chapter prefix."""

    if not isinstance(value, str):
        return None
    match = _CHAPTER_PREFIX.match(value.strip())
    if match is None:
        return None
    body = value.strip()[match.end() :].strip()
    if not body:
        return None
    chapters: list[int] = []
    for symbol in match.group("symbols").split(","):
        chapter = _roman_chapter(symbol)
        if chapter is None or (chapters and chapter <= chapters[-1]):
            return None
        chapters.append(chapter)
    return SagaChapterLine(chapters=tuple(chapters), body=body)


def saga_chapter_numbers(lines: Iterable[str]) -> tuple[int, ...]:
    """Parse one closed contiguous printed chapter-symbol vocabulary."""

    chapters: set[int] = set()
    for line in lines:
        normalized = str(line).strip()
        parsed = saga_chapter_line(normalized)
        if parsed is None:
            if _CHAPTER_PREFIX.match(normalized) is not None:
                return ()
            continue
        chapters.update(parsed.chapters)
    if not chapters:
        return ()
    ordered = tuple(sorted(chapters))
    if ordered != tuple(range(1, ordered[-1] + 1)):
        return ()
    return ordered


def read_ahead_entry_handler_descriptor(
    chapter_numbers: Sequence[int],
) -> dict[str, Any]:
    chapters = tuple(chapter_numbers)
    if (
        not chapters
        or any(type(value) is not int or value < 1 for value in chapters)
        or chapters != tuple(range(1, chapters[-1] + 1))
    ):
        raise ValueError(
            "Read Ahead requires contiguous positive chapter numbers"
        )
    return {
        "handler_id": READ_AHEAD_ENTRY_HANDLER_ID,
        "schema_version": 1,
        "event": "zone.change",
        "chapter_numbers": list(chapters),
        "counter_name": "lore",
        "rule_id": "714.3b",
    }


__all__ = [
    "READ_AHEAD_CAPABILITIES",
    "READ_AHEAD_ENTRY_HANDLER_ID",
    "READ_AHEAD_MECHANIC_ID",
    "SagaChapterLine",
    "read_ahead_entry_handler_descriptor",
    "saga_chapter_line",
    "saga_chapter_numbers",
]


GRANTED_READ_AHEAD_CAPABILITY = "counter.producer.granted_saga_read_ahead"
GRANTED_READ_AHEAD_ENTRY = "granted_read_ahead_entry"


def controlled_saga_read_ahead_query():
    from .object_predicate import ObjectQuerySpec

    return ObjectQuerySpec(zones=("battlefield",), subtypes_any=("saga",))


def controlled_saga_read_ahead_grant():
    return {
        "handler_id": "continuous.ability.fixed-query-keyword-grant.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "target_controller": "source_controller",
            "predicate": controlled_saga_read_ahead_query().to_dict(),
            "exclude_source": False,
        },
        "modifier": {"add_abilities": ["Read Ahead"]},
    }


def read_ahead_grant_descriptor_dependencies(descriptor):
    from collections.abc import Mapping
    from .replacement.immutable import thaw_value

    modifier = descriptor.get("modifier")
    if (not isinstance(modifier, Mapping)
            or "Read Ahead" not in modifier.get("add_abilities", ())):
        return ()
    if thaw_value(descriptor) != controlled_saga_read_ahead_grant():
        raise ValueError("Granted Read Ahead requires the exact controlled Saga query")
    return (GRANTED_READ_AHEAD_CAPABILITY,)
