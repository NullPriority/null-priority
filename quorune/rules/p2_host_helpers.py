"""Shared host-coupled seat and card-reference helpers for ``quorune.rules.p2_*`` modules."""

from __future__ import annotations

from typing import Any

from ..errors import GameRuleError

__all__ = [
    "active_seats",
    "find_card_by_ref",
    "require_active_seat",
    "require_seat",
]


def active_seats(host: Any) -> tuple[str, ...]:
    """Return active player seats in host/state order, filtering out lost/eliminated players."""
    host_active = getattr(host, "active_seats", None)
    if host_active is not None:
        return tuple(host_active() if callable(host_active) else host_active)
    state_active = getattr(host.state, "active_seats", None)
    if callable(state_active):
        return tuple(state_active())
    return tuple(
        seat
        for seat, player in host.state.players.items()
        if not getattr(player, "lost", False) and not getattr(player, "eliminated", False)
    )


def require_seat(
    host: Any,
    seat: str,
    *,
    label: str | None = None,
    active: bool = False,
) -> str:
    """Validate that ``seat`` is a known player seat (and optionally still active via APNAP order)."""
    if type(seat) is not str or not seat or seat not in host.state.players:
        if label is not None:
            raise GameRuleError(f"Unknown {label} seat: {seat!r}")
        raise GameRuleError(f"Unknown seat: {seat!r}")
    if active and seat not in host.apnap_order():
        raise GameRuleError(f"Seat {seat!r} is no longer active in the game")
    return seat


def require_active_seat(host: Any, seat: str, *, label: str = "actor") -> str:
    """Validate that ``seat`` is known and still active per :func:`active_seats`."""
    require_seat(host, seat, label=label)
    if seat not in active_seats(host):
        raise GameRuleError(f"{label.capitalize()} seat {seat!r} is no longer active")
    return seat


def find_card_by_ref(host: Any, ref: str, *, strict: bool = False) -> Any | None:
    """Look up a card object in ``host.state.cards`` by its exact ``ref``.

    When ``strict=True``, non-string or empty ``ref`` values raise ``GameRuleError``;
    otherwise they return ``None``.
    """
    if type(ref) is not str or not ref:
        if strict:
            raise GameRuleError("Object reference must be a non-empty string")
        return None
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None
