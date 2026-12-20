"""Typed CR 123 sticker-sheet parsing, validation, and runtime-coverage helpers.

This module builds directly on ``quorune.rules.name_stickers`` without
duplicating sheet data or fabricating unreviewed sticker sheets. It enforces
CR 123.2 outside-the-game constraints and exposes an honest matrix of which
printed ability/stats slots are already executable as ``Marker`` placements
versus which ability slots remain pinned-only residuals.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from ..errors import GameRuleError
from .name_sticker_sheets import NAME_STICKER_SHEETS
from .name_stickers import (
    Marker,
    MarkerKind,
    _ABILITIES,
    _GRANTS,
    _STATS,
    _check_printed_slots,
    reject_game_insert,
)

STICKER_SHEET_TYPE_LINE = "stickers"
_SLOT_LINE_RE = re.compile(r"^(?P<price>(?:\{TK\})+)\s+—\s+(?P<body>.+)$")
_SLOT_PREFIX_RE = re.compile(r"^(?:\{TK\})+\s*[—-]\s*")
_STATS_BODY_RE = re.compile(r"^(?P<power>[0-9]+)/(?P<toughness>[0-9]+)$")


def is_sticker_sheet_type_line(type_line: str | None) -> bool:
    """Return True iff *type_line* normalizes to the CR 123 ``Stickers`` type."""
    normalized = " ".join(str(type_line or "").casefold().split())
    return normalized == STICKER_SHEET_TYPE_LINE


def is_sticker_slot_line(text: str | None) -> bool:
    """Return True when *text* starts with a ticket-cost sticker slot prefix."""
    return bool(_SLOT_PREFIX_RE.match(str(text or "").strip()))


@dataclass(frozen=True, slots=True)
class StickerSlotLine:
    """One parsed ``{TK}... — <body>`` slot line from a sticker sheet."""

    kind: MarkerKind
    ticket_cost: int
    body: str
    raw_line: str
    power: int | None = None
    toughness: int | None = None

    def __post_init__(self) -> None:
        if type(self.kind) is not MarkerKind or self.kind is MarkerKind.ART:
            raise ValueError("Text sticker slot must be an ability or stats slot")
        if type(self.ticket_cost) is not int or self.ticket_cost <= 0:
            raise ValueError("Sticker slot ticket cost must be a positive integer")
        if type(self.body) is not str or not self.body.strip():
            raise ValueError("Sticker slot body must be non-empty")
        if self.kind is MarkerKind.STATS:
            if (
                type(self.power) is not int
                or type(self.toughness) is not int
                or self.power < 0
                or self.toughness < 0
            ):
                raise ValueError("Stats sticker slot requires nonnegative integer P/T")
        elif self.power is not None or self.toughness is not None:
            raise ValueError("Ability sticker slot must not carry power/toughness")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "kind": self.kind.value,
            "ticket_cost": self.ticket_cost,
            "body": self.body,
            "raw_line": self.raw_line,
        }
        if self.kind is MarkerKind.STATS:
            result["power"] = self.power
            result["toughness"] = self.toughness
        return result


@dataclass(frozen=True, slots=True)
class StickerSlotCoverage:
    """Honest runtime-support status for one slot on a reviewed sticker sheet."""

    sheet: str
    kind: MarkerKind
    slot: int
    tickets: int
    text: str
    runtime_supported: bool
    marker_key: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "kind": self.kind.value,
            "slot": self.slot,
            "tickets": self.tickets,
            "text": self.text,
            "runtime_supported": self.runtime_supported,
            "marker_key": self.marker_key,
        }


@dataclass(frozen=True, slots=True)
class StickerSheetSpec:
    """Validated CR 123 sticker sheet metadata derived from printed text."""

    oracle_id: str
    name: str
    reviewed: bool
    name_stickers: tuple[str, ...]
    ability_slots: tuple[StickerSlotLine, ...]
    stats_slots: tuple[StickerSlotLine, ...]
    coverage: tuple[StickerSlotCoverage, ...]

    @property
    def all_slots(self) -> tuple[StickerSlotLine, ...]:
        return (*self.ability_slots, *self.stats_slots)

    def to_dict(self) -> dict[str, Any]:
        return {
            "oracle_id": self.oracle_id,
            "name": self.name,
            "reviewed": self.reviewed,
            "name_stickers": list(self.name_stickers),
            "ability_slots": [slot.to_dict() for slot in self.ability_slots],
            "stats_slots": [slot.to_dict() for slot in self.stats_slots],
            "coverage": [entry.to_dict() for entry in self.coverage],
        }


def parse_sticker_slot_line(line: str) -> StickerSlotLine:
    """Parse one exact ``{TK}+ — <body>`` sticker-sheet slot line.

    Fails closed on missing/non-em-dash separators, malformed ticket symbols,
    empty bodies, or non-integer power/toughness pairs.
    """
    if type(line) is not str:
        raise ValueError("Sticker slot line must be a string")
    stripped = line.strip()
    match = _SLOT_LINE_RE.fullmatch(stripped)
    if match is None:
        raise ValueError(f"Malformed sticker slot line: {stripped!r}")
    price_text = match.group("price")
    body = match.group("body").strip()
    if not body:
        raise ValueError("Sticker slot line has an empty body")
    ticket_cost = len(price_text) // 4
    stats_match = _STATS_BODY_RE.fullmatch(body)
    if stats_match is not None:
        return StickerSlotLine(
            kind=MarkerKind.STATS,
            ticket_cost=ticket_cost,
            body=body,
            raw_line=stripped,
            power=int(stats_match.group("power")),
            toughness=int(stats_match.group("toughness")),
        )
    return StickerSlotLine(
        kind=MarkerKind.ABILITY,
        ticket_cost=ticket_cost,
        body=body,
        raw_line=stripped,
    )


def parse_sticker_sheet_text(
    oracle_text: str,
) -> tuple[tuple[StickerSlotLine, ...], tuple[StickerSlotLine, ...]]:
    """Parse an Unfinity sticker sheet's printed lines (2 ability, 2 stats)."""
    if type(oracle_text) is not str:
        raise ValueError("Sticker sheet oracle_text must be a string")
    lines = [line.strip() for line in oracle_text.splitlines() if line.strip()]
    parsed = tuple(parse_sticker_slot_line(line) for line in lines)
    abilities = tuple(slot for slot in parsed if slot.kind is MarkerKind.ABILITY)
    stats = tuple(slot for slot in parsed if slot.kind is MarkerKind.STATS)
    if len(parsed) != 4 or len(abilities) != 2 or len(stats) != 2:
        raise ValueError(
            "Sticker sheet must contain exactly 2 ability slots and 2 stats slots"
        )
    if tuple(slot.kind for slot in parsed) != (
        MarkerKind.ABILITY,
        MarkerKind.ABILITY,
        MarkerKind.STATS,
        MarkerKind.STATS,
    ):
        raise ValueError(
            "Sticker sheet slots must list 2 ability slots before 2 stats slots"
        )
    return abilities, stats


def available_reviewed_sheet_ids() -> tuple[str, ...]:
    """Return sorted oracle IDs of the reviewed Unfinity sticker sheets."""
    return tuple(sorted(NAME_STICKER_SHEETS))


def validate_outside_the_game_sheet(record: Any) -> None:
    """Enforce CR 123.2: sticker sheets cannot be starting game cards."""
    reject_game_insert(record)


def sheet_slot_coverage(oracle_id: str) -> tuple[StickerSlotCoverage, ...]:
    """Report exact runtime-support status for each printed ability/stats slot."""
    from .sticker_ability_grants import sticker_ability_slot_spec

    if oracle_id not in NAME_STICKER_SHEETS:
        return ()
    entries: list[StickerSlotCoverage] = []
    for index, (tickets, text) in enumerate(_ABILITIES.get(oracle_id, ())):
        supported = text in _GRANTS or sticker_ability_slot_spec(oracle_id, index) is not None
        marker_key = (
            Marker(oracle_id, MarkerKind.ABILITY, index).key if supported else None
        )
        entries.append(
            StickerSlotCoverage(
                sheet=oracle_id,
                kind=MarkerKind.ABILITY,
                slot=index,
                tickets=tickets,
                text=text,
                runtime_supported=supported,
                marker_key=marker_key,
            )
        )
    for index, (tickets, power, toughness) in enumerate(_STATS.get(oracle_id, ())):
        marker_key = Marker(oracle_id, MarkerKind.STATS, index).key
        entries.append(
            StickerSlotCoverage(
                sheet=oracle_id,
                kind=MarkerKind.STATS,
                slot=index,
                tickets=tickets,
                text=f"{power}/{toughness}",
                runtime_supported=True,
                marker_key=marker_key,
            )
        )
    return tuple(entries)


def resolve_slot_marker(
    oracle_id: str,
    kind: MarkerKind,
    slot: int,
    *,
    insert: int = 1,
) -> Marker:
    """Return a validated ``Marker`` for an executable sticker slot, else fail closed."""
    if type(kind) is not MarkerKind:
        raise ValueError("Expected a MarkerKind")
    return Marker(oracle_id, kind, slot, insert)


def sticker_sheet_spec(record: Any) -> StickerSheetSpec:
    """Validate and parse a ``type_line == 'Stickers'`` catalog record.

    Reviewed sheets are cross-checked against ``name_stickers._ABILITIES`` and
    ``name_stickers._STATS`` via ``_check_printed_slots`` so any printed text
    drift fails closed with ``GameRuleError``.
    """
    type_line = getattr(record, "type_line", None)
    if not is_sticker_sheet_type_line(type_line):
        raise GameRuleError("Record is not a CR 123 sticker sheet")
    oracle_id = getattr(record, "oracle_id", None)
    name = getattr(record, "name", None)
    oracle_text = getattr(record, "oracle_text", None)
    if type(oracle_id) is not str or not oracle_id:
        raise GameRuleError("Sticker sheet requires a non-empty oracle_id")
    if type(name) is not str or not name:
        raise GameRuleError("Sticker sheet requires a non-empty name")
    review = NAME_STICKER_SHEETS.get(oracle_id)
    reviewed = review is not None
    if reviewed:
        if review[0] != name:
            raise GameRuleError("Sticker sheet name differs from reviewed registry")
        _check_printed_slots(record)
        abilities, stats = parse_sticker_sheet_text(oracle_text)
        return StickerSheetSpec(
            oracle_id=oracle_id,
            name=name,
            reviewed=True,
            name_stickers=review[1],
            ability_slots=abilities,
            stats_slots=stats,
            coverage=sheet_slot_coverage(oracle_id),
        )
    abilities, stats = parse_sticker_sheet_text(oracle_text)
    return StickerSheetSpec(
        oracle_id=oracle_id,
        name=name,
        reviewed=False,
        name_stickers=(),
        ability_slots=abilities,
        stats_slots=stats,
        coverage=(),
    )
