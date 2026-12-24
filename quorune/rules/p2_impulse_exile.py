"""Canonical shared impulse-exile and play-from-exile window mechanics.

Centralizes the genuinely shared primitives across ``quorune.rules.p2_*``
card modules without flattening card-specific state shapes or rulings:

- :func:`exile_top_cards`: copy-and-split top ``count`` library cards with
  optional exile-zone / provenance annotations.
- :func:`exile_until`: copy-and-exile from the top of a library until a
  predicate matches.
- :func:`check_cast_window_access`: expiration, membership, nonland, and
  boolean timing guard for spell-only exile windows.
- :func:`check_exile_play_timing`: CR 305.1 / 307.1 play/cast timing guard
  for exile windows that allow lands as well as spells.
- :func:`validate_free_cast_costs`: CR 118.9 / 107.3b cost guard for casting
  without paying a spell's mana cost.
- :func:`expire_window`: mark a frozen dataclass exile window ``expired=True``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any, TypeVar

_WindowT = TypeVar("_WindowT")

__all__ = [
    "check_cast_window_access",
    "check_exile_play_timing",
    "exile_top_cards",
    "exile_until",
    "expire_window",
    "validate_free_cast_costs",
]


def exile_top_cards(
    library: Sequence[Mapping[str, Any]],
    count: int,
    *,
    zone: str | None = None,
    exiled_with: str | None = None,
) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """Copy ``library`` and split off the top ``count`` cards for exile.

    Returns ``(remaining, exiled)`` with fresh shallow ``dict`` copies so caller
    inputs are never mutated. When ``zone`` or ``exiled_with`` is provided, it
    is set on each exiled card copy.
    """
    lib_list = [dict(c) for c in library]
    take = max(0, count)
    exiled = lib_list[:take]
    if zone is not None or exiled_with is not None:
        for card in exiled:
            if zone is not None:
                card["zone"] = zone
            if exiled_with is not None:
                card["exiled_with"] = exiled_with
    return tuple(lib_list[take:]), tuple(exiled)


def exile_until(
    library: Sequence[Mapping[str, Any]],
    predicate: Callable[[Mapping[str, Any]], bool],
) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...], dict[str, Any] | None]:
    """Exile cards from the top of ``library`` until ``predicate`` matches.

    Returns ``(remaining, skipped, hit)`` where ``hit`` is ``None`` if the
    library runs out without a match. All returned cards are fresh ``dict``
    copies.
    """
    remaining = [dict(c) for c in library]
    skipped: list[dict[str, Any]] = []
    hit: dict[str, Any] | None = None
    while remaining:
        top = remaining.pop(0)
        if predicate(top):
            hit = top
            break
        skipped.append(top)
    return tuple(remaining), tuple(skipped), hit


def check_cast_window_access(
    *,
    expired: bool = False,
    in_window: bool = True,
    is_land_card: bool = False,
    timing_ok: bool = True,
) -> tuple[bool, str | None]:
    """Validate expiration, membership, nonland status, and timing for spell casts."""
    if expired:
        return False, "window_expired"
    if not in_window:
        return False, "not_in_exile_window"
    if is_land_card:
        return False, "cannot_cast_land"
    if not timing_ok:
        return False, "illegal_timing"
    return True, None


def check_exile_play_timing(
    *,
    is_land_card: bool,
    is_instant_speed: bool,
    is_active_player: bool,
    is_main_phase: bool,
    stack_empty: bool,
    land_plays_remaining: int,
) -> tuple[bool, str | None]:
    """Validate CR 305.1 / 307.1 timing for playing a land or casting a spell from exile.

    Returns ``(True, None)`` when legal, otherwise one of:
    ``"not_active_player"``, ``"not_main_phase"``, ``"stack_not_empty"``,
    ``"no_land_plays_remaining"``, or ``"illegal_timing"``.
    """
    if is_land_card:
        if not is_active_player:
            return False, "not_active_player"
        if not is_main_phase:
            return False, "not_main_phase"
        if not stack_empty:
            return False, "stack_not_empty"
        if land_plays_remaining <= 0:
            return False, "no_land_plays_remaining"
        return True, None
    if not is_instant_speed and not (is_active_player and is_main_phase and stack_empty):
        return False, "illegal_timing"
    return True, None


def validate_free_cast_costs(
    *,
    alternative_cost_chosen: bool = False,
    has_x_cost: bool = False,
    x_value: int | None = None,
    mandatory_additional_costs_paid: bool = True,
) -> tuple[bool, str | None]:
    """Validate CR 118.9 / 107.3b cost constraints for casting without paying mana cost."""
    if alternative_cost_chosen:
        return False, "alternative_cost_forbidden"
    if has_x_cost and (x_value is None or x_value != 0):
        return False, "x_must_be_zero"
    if not mandatory_additional_costs_paid:
        return False, "mandatory_additional_cost_unpaid"
    return True, None


def expire_window(window: _WindowT) -> _WindowT:
    """Return a copy of a frozen exile window dataclass marked ``expired=True``."""
    return replace(window, expired=True)
