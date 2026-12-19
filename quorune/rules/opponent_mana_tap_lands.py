from __future__ import annotations

"""Closed trigger-result contract for tapping all lands of an opponent who taps a land for mana."""

from typing import Any, Mapping

from ..affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..triggered_mana_model import LAND_MANA_TAP_EVENT

OPPONENT_MANA_TAP_LANDS_VARIANT = "opponent_mana_tapped_land_tap_all_lands"
OPPONENT_MANA_TAP_LANDS_FIELD = "mana_tapped_player_land_tap_version"
OPPONENT_MANA_TAP_LANDS_TEMPLATE = "mana-tapped-land-tap-player-lands-v1"
OPPONENT_MANA_TAP_LANDS_PLAYER_REF = "$context.player"


def opponent_mana_tap_lands_condition() -> dict[str, Any]:
    return {"field": "player", "op": "ne", "value": "$source.controller"}


def opponent_mana_tap_lands_effect(
    player: str = OPPONENT_MANA_TAP_LANDS_PLAYER_REF,
    source: str | None = "$source",
) -> dict[str, Any]:
    group = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )
    return {
        "op": "set_public_tap_state",
        "source": source,
        "set": group.to_dict(),
        "tapped": True,
        OPPONENT_MANA_TAP_LANDS_FIELD: 1,
    }


def is_opponent_mana_tap_lands_effect(effect: Any) -> bool:
    return isinstance(effect, Mapping) and OPPONENT_MANA_TAP_LANDS_FIELD in effect


def decode_opponent_mana_tap_lands(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> AffectedPermanentSetSpec:
    raw_set = effect.get("set")
    player = raw_set.get("target_controller") if isinstance(raw_set, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (
            type(player) is not str
            or not player
            or player.startswith("$")
            or (source is not None and (type(source) is not str or not source or source.startswith("$")))
        ):
            raise AffectedPermanentSetError("Opponent land mana-tap requires its bound player")
    elif player != OPPONENT_MANA_TAP_LANDS_PLAYER_REF or source != "$source":
        raise AffectedPermanentSetError("Opponent land mana-tap requires $context.player and $source")
    if (
        type(effect.get(OPPONENT_MANA_TAP_LANDS_FIELD)) is not int
        or effect[OPPONENT_MANA_TAP_LANDS_FIELD] != 1
        or effect.get("tapped") is not True
        or FrozenMap(effect) != FrozenMap(opponent_mana_tap_lands_effect(player, source))
    ):
        raise AffectedPermanentSetError("Opponent land mana-tap requires the exact land-set tap shape")
    return AffectedPermanentSetSpec.from_dict(raw_set)


def opponent_mana_tap_lands_runtime_dependencies(program: Any) -> tuple[str, ...]:
    if (
        program.event != LAND_MANA_TAP_EVENT
        or len(program.effects) != 1
        or not is_opponent_mana_tap_lands_effect(program.effects[0])
    ):
        return ()
    try:
        decode_opponent_mana_tap_lands(program.effects[0])
    except (TypeError, ValueError):
        raise ValueError("Opponent land mana-tap requires the exact land-set tap shape") from None
    if (
        program.active_zone != "battlefield"
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or "one_or_more_event_batch" in program.coverage
        or FrozenMap(program.event_condition or {}) != FrozenMap(opponent_mana_tap_lands_condition())
    ):
        raise ValueError("Opponent land mana-tap requires the exact opponent land mana event")
    return ("permanent.tap_state.fixed_set", "trigger.event.normalized_public_action")


def bind_opponent_mana_tap_lands(host: Any, item: Any, effect: Mapping[str, Any]) -> Mapping[str, Any] | None:
    if not is_opponent_mana_tap_lands_effect(effect):
        return effect
    decode_opponent_mana_tap_lands(effect)
    seat = item.context.get("player")
    if (
        item.kind != "triggered_ability"
        or item.context.get("event") != LAND_MANA_TAP_EVENT
        or type(seat) is not str
        or seat not in host.state.players
    ):
        raise ValueError("Opponent land mana-tap lost its original mana-tapping player")
    if not host.state.players[seat].in_game:
        return None
    source_card = (
        host.state.cards.get(item.source_object_id)
        if getattr(item, "source_object_id", None)
        else None
    )
    source_ref = source_card.ref if source_card is not None else None
    return opponent_mana_tap_lands_effect(player=seat, source=source_ref)


__all__ = [
    "OPPONENT_MANA_TAP_LANDS_FIELD",
    "OPPONENT_MANA_TAP_LANDS_PLAYER_REF",
    "OPPONENT_MANA_TAP_LANDS_TEMPLATE",
    "OPPONENT_MANA_TAP_LANDS_VARIANT",
    "bind_opponent_mana_tap_lands",
    "decode_opponent_mana_tap_lands",
    "is_opponent_mana_tap_lands_effect",
    "opponent_mana_tap_lands_condition",
    "opponent_mana_tap_lands_effect",
    "opponent_mana_tap_lands_runtime_dependencies",
]
