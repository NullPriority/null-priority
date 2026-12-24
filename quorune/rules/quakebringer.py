"""Typed rules module for Quakebringer's multi-zone upkeep damage trigger."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

CAPABILITY = "trigger.multizone.battlefield_or_graveyard_subtype_upkeep_damage"
MECHANIC = "quakebringer-multizone-upkeep-damage"
OPERATION = "quakebringer_deal_damage_each_opponent"
TEMPLATE_ID = "quakebringer-multizone-upkeep-damage-v1"
DEPENDENCIES = (CAPABILITY,)

DAMAGE_AMOUNT = 2
REQUIRED_GRAVEYARD_SUBTYPE = "Giant"
ACTIVE_ZONES = ("battlefield", "graveyard")


def quakebringer_damage_instruction(amount: int = DAMAGE_AMOUNT) -> dict[str, Any]:
    """Return the closed semantic instruction for Quakebringer's upkeep trigger."""
    if type(amount) is not int or amount <= 0:
        raise ValueError("Quakebringer damage amount must be a positive integer")
    return {
        "op": OPERATION,
        "schema_version": 1,
        "amount": amount,
        "source": "$source",
        "controller": "$controller",
        "active_zones": list(ACTIVE_ZONES),
        "graveyard_requires_controlled_subtype": REQUIRED_GRAVEYARD_SUBTYPE,
    }


def _card_zone(card: Any) -> str:
    zone = getattr(card, "zone", None)
    return str(zone).casefold() if zone is not None else ""


def _card_subtypes(card: Any) -> frozenset[str]:
    subtypes = getattr(card, "subtypes", None)
    if subtypes:
        return frozenset(str(s).casefold() for s in subtypes)
    type_line = getattr(card, "type_line", "") or ""
    if "\u2014" in type_line:
        tail = type_line.split("\u2014", 1)[1]
    elif "-" in type_line:
        tail = type_line.split("-", 1)[1]
    else:
        return frozenset()
    return frozenset(part.strip().casefold() for part in tail.split() if part.strip())


def _battlefield_cards(state: Any) -> Iterable[Any]:
    battlefield = getattr(state, "battlefield", None)
    if battlefield is None:
        return ()
    if isinstance(battlefield, Mapping):
        return battlefield.values()
    return battlefield


def player_controls_subtype(
    state: Any,
    player_id: str,
    subtype: str = REQUIRED_GRAVEYARD_SUBTYPE,
) -> bool:
    """Return True if player_id controls a permanent on the battlefield with the given subtype."""
    wanted = subtype.casefold()
    for card in _battlefield_cards(state):
        if getattr(card, "controller", None) != player_id:
            continue
        if wanted in _card_subtypes(card):
            return True
    return False


def quakebringer_trigger_controller(source_card: Any) -> str | None:
    """Return the controlling player for Quakebringer in its current zone (CR 109.5 / 113.6m)."""
    zone = _card_zone(source_card)
    if zone == "battlefield":
        return getattr(source_card, "controller", None)
    if zone == "graveyard":
        return getattr(source_card, "owner", None) or getattr(source_card, "controller", None)
    return None


def should_trigger_quakebringer(
    state: Any,
    source_card: Any,
    active_player: str,
    *,
    required_subtype: str = REQUIRED_GRAVEYARD_SUBTYPE,
) -> bool:
    """Evaluate Quakebringer's multi-zone 'triggers only if' condition at upkeep beginning.

    Triggers only if:
    - active_player matches Quakebringer's controller (on battlefield) or owner (in graveyard), AND
    - Quakebringer is on the battlefield (even if it is no longer a Giant and no other Giant is controlled), OR
    - Quakebringer is in its owner's graveyard AND that player controls at least one Giant.
    """
    zone = _card_zone(source_card)
    controller = quakebringer_trigger_controller(source_card)
    if controller is None or controller != active_player:
        return False
    if zone == "battlefield":
        return True
    if zone == "graveyard":
        return player_controls_subtype(state, controller, required_subtype)
    return False


def living_opponents_in_order(state: Any, controller: str) -> tuple[str, ...]:
    """Return surviving opponent IDs in deterministic seat order."""
    seat_order = getattr(state, "turn_order", None)
    players = getattr(state, "players", {})
    if seat_order:
        candidates = [pid for pid in seat_order if pid in players]
    else:
        candidates = list(players.keys())
    result: list[str] = []
    for pid in candidates:
        if pid == controller:
            continue
        player = players[pid]
        if getattr(player, "eliminated", False):
            continue
        if getattr(player, "conceded", False):
            continue
        result.append(pid)
    return tuple(result)


def execute_quakebringer_damage(
    state: Any,
    source_card: Any,
    *,
    controller: str,
    amount: int = DAMAGE_AMOUNT,
    engine: Any = None,
) -> dict[str, int]:
    """Deal ``amount`` damage from Quakebringer (or its LKI) to each living opponent.

    This is NOT an intervening-if ability: once triggered, it resolves and deals damage
    even if Quakebringer has since left the battlefield or graveyard (CR 603.3a / 400.7).
    """
    if type(amount) is not int or amount <= 0:
        raise ValueError("Quakebringer damage amount must be a positive integer")
    opponents = living_opponents_in_order(state, controller)
    dealt: dict[str, int] = {}
    for opp_id in opponents:
        if engine is not None and hasattr(engine, "deal_damage_to_player"):
            engine.deal_damage_to_player(state, source_card, opp_id, amount)
        else:
            player = state.players[opp_id]
            player.life -= amount
        dealt[opp_id] = amount
    return dealt
