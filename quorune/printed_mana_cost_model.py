from __future__ import annotations

"""Versioned authority for the ordinary printed casting price."""

import re
from collections.abc import Mapping
from dataclasses import dataclass


MANA_HUES = tuple("WUBRG")
MANA_TYPES = (*MANA_HUES, "C")
_HYBRIDS = ("W/U", "W/B", "U/B", "U/R", "B/R", "B/G", "R/G", "R/W", "G/W", "G/U")
_PHYREXIAN = frozenset(f"{color}/P" for color in (*MANA_HUES, *_HYBRIDS))
_PRINTED = frozenset({
    *MANA_TYPES, "X", "S", *_HYBRIDS, *_PHYREXIAN,
    *(f"{base}/{color}" for base in ("2", "C") for color in MANA_HUES),
})


@dataclass(frozen=True, slots=True)
class PrintedSymbol:
    """One canonical CR 107.4 symbol, without its enclosing braces."""

    token: str

    def __post_init__(self) -> None:
        if type(self.token) is not str or (
            self.token not in _PRINTED and not re.fullmatch(r"0|[1-9][0-9]*", self.token)
        ):
            raise ValueError("Invalid printed mana symbol")

    @classmethod
    def parse_cost(cls, text: str) -> tuple[PrintedSymbol, ...]:
        if type(text) is not str or not text.isascii() or not re.fullmatch(r"(?:\{[^{}]+\})+", text):
            raise ValueError("Expected consecutive braced mana symbols")
        return tuple(cls(token.upper()) for token in text[1:-1].split("}{"))

    def matches_reference(self, reference: str) -> bool:
        """H is a rules-text selector only, never a payable token."""
        if reference == "H":
            return self.token in _PHYREXIAN
        return reference in MANA_HUES and reference in self.token.split("/")

    def complex_payment_choices(self) -> tuple[tuple[str, str | int], ...]:
        """Return fixed price arms only. X and ordinary mana belong to the base."""
        if self.token == "S":
            return (("snow", 1),)
        if "/" not in self.token:
            return ()
        return tuple(
            ("life", 2) if part == "P" else
            ("generic", 2) if part == "2" else ("mana", part)
            for part in self.token.split("/")
        )

    def production_arms(self) -> tuple[tuple[str, int], ...]:
        if self.token == "X":
            raise ValueError("Mana production requires a resolved quantity")
        if self.token == "S":
            return (("C", 1),)
        return tuple(
            ("C", int(part)) if part.isdigit() else (part, 1)
            for part in self.token.removesuffix("/P").split("/")
        )


# Independent of the printed price. Earlier checkpoints tracked payment
# traits but did not serialize the origin of every produced unit.
MANA_ORIGIN_VERSION_FIELD = "mana_origin_version"
MANA_ORIGIN_VERSION = 1


def read_mana_origin_version(data: Mapping) -> int | None:
    if MANA_ORIGIN_VERSION_FIELD not in data:
        return None
    value = data[MANA_ORIGIN_VERSION_FIELD]
    if type(value) is not int or value != MANA_ORIGIN_VERSION:
        raise ValueError("Unsupported mana origin version")
    return value


def mana_origin_fields(version: int | None) -> dict[str, int]:
    if version is None:
        return {}
    fields = {MANA_ORIGIN_VERSION_FIELD: version}
    read_mana_origin_version(fields)
    return fields


def records_mana_origins(state) -> bool:
    # GameState.from_dict explicitly sets None for historical records.
    # Lightweight protocol adapters without a version use current behavior.
    return bool(mana_origin_fields(getattr(state, MANA_ORIGIN_VERSION_FIELD, MANA_ORIGIN_VERSION)))


PRINTED_MANA_COST_VERSION_FIELD = "printed_mana_cost_version"
SNOW_MANA_COST_VERSION = 2
STRICT_ANNOUNCED_CAST_X_VERSION = 3
PHYREXIAN_MANA_COST_VERSION = 4
CURRENT_PRINTED_MANA_COST_VERSION = PHYREXIAN_MANA_COST_VERSION
PRINTED_PHYREXIAN_LIFE_FIELD = "printed_phyrexian_life"


def _supported_version(value) -> int:
    if type(value) is not int or value not in (
        1, SNOW_MANA_COST_VERSION, STRICT_ANNOUNCED_CAST_X_VERSION, PHYREXIAN_MANA_COST_VERSION,
    ):
        raise ValueError("Unsupported printed mana cost authority version")
    return value


def read_printed_mana_cost_version(data: Mapping) -> int | None:
    if PRINTED_MANA_COST_VERSION_FIELD not in data:
        return None
    return _supported_version(data[PRINTED_MANA_COST_VERSION_FIELD])


def printed_mana_cost_format_fields(version: int | None) -> dict[str, int]:
    return {} if version is None else {PRINTED_MANA_COST_VERSION_FIELD: _supported_version(version)}


def cast_snow_mana_required(option: Mapping) -> int:
    if "snow" not in option:
        return 0
    amount = option["snow"]
    if type(amount) is not int or amount < 1:
        raise ValueError("A printed snow mana obligation must be a positive integer")
    return amount


def cast_snow_payment_kwargs(option: Mapping) -> dict[str, int]:
    amount = cast_snow_mana_required(option)
    return {"snow_required": amount} if amount else {}


def phyrexian_mana_choices(symbol: str) -> tuple[tuple[str, str | int], ...]:
    """The ordinary colors or two life represented by one Phyrexian symbol."""
    token = symbol.upper()
    if token not in _PHYREXIAN:
        return ()
    return PrintedSymbol(token).complex_payment_choices()


def printed_phyrexian_life_payment(option: Mapping) -> int:
    if PRINTED_PHYREXIAN_LIFE_FIELD not in option:
        return 0
    amount = option[PRINTED_PHYREXIAN_LIFE_FIELD]
    if type(amount) is not int or amount <= 0 or amount % 2:
        raise ValueError("Printed Phyrexian life payments require positive pairs of life")
    return amount
