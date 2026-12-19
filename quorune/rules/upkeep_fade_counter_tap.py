from __future__ import annotations

"""The sealed upkeep participant taps untapped artifacts, creatures, or lands per fade counter on the source."""

from collections.abc import Iterable, Mapping
from typing import Any

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
)
from .effect_shape_walkers import nested_effects

UPKEEP_FADE_TAP_OPERATION = "choose_tap_permanents_by_source_counters"
UPKEEP_FADE_TAP_TEMPLATE = "upkeep-source-fade-counter-tap-v1"
UPKEEP_FADE_TAP_MECHANIC = "upkeep-source-fade-counter-tap"
UPKEEP_FADE_TAP_CAPABILITY = "permanent.tap_state.upkeep_fade_counter_choice"
UPKEEP_FADE_TAP_COUNTER = "fade"
UPKEEP_FADE_TAP_TYPES = ("artifact", "creature", "land")
UPKEEP_FADE_TAP_FIELD = "upkeep_source_fade_counter_tap"
_UPKEEP_CONDITION = {"all": [{"field": "step", "op": "eq", "value": "upkeep"}]}
_FADE_AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, counter_name=UPKEEP_FADE_TAP_COUNTER, schema_version=2)


def upkeep_fade_tap_effect(player: str = "$context.player") -> dict[str, Any]:
    return {
        "op": UPKEEP_FADE_TAP_OPERATION,
        "player": player,
        "counter": UPKEEP_FADE_TAP_COUNTER,
        "count": _FADE_AMOUNT.to_dict(),
        "types_any": list(UPKEEP_FADE_TAP_TYPES),
        "schema_version": 1,
        UPKEEP_FADE_TAP_FIELD: 1,
    }


def forced_tap_all_eligible_effect(player: str) -> dict[str, Any]:
    spec = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_any=UPKEEP_FADE_TAP_TYPES),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )
    return {
        "op": "set_public_tap_state",
        "source": None,
        "set": spec.to_dict(),
        "tapped": True,
    }


def uses_upkeep_fade_tap(effect: Any) -> bool:
    return isinstance(effect, Mapping) and (
        UPKEEP_FADE_TAP_FIELD in effect or effect.get("op") == UPKEEP_FADE_TAP_OPERATION
    )


def _validate_symbolic(effect: Mapping[str, Any]) -> None:
    if (
        not uses_upkeep_fade_tap(effect)
        or type(effect.get(UPKEEP_FADE_TAP_FIELD)) is not int
        or thaw_value(effect) != upkeep_fade_tap_effect()
        or ScalarEffectAmountSpec.from_dict(effect["count"]) != _FADE_AMOUNT
    ):
        raise ValueError("Upkeep fade-counter tap requires its sealed player and exact source fade count")


def decode_resolved_upkeep_fade_tap(effect: Mapping[str, Any]) -> tuple[str, int]:
    if not isinstance(effect, Mapping) or effect.get("op") != UPKEEP_FADE_TAP_OPERATION:
        raise ValueError("Resolved upkeep fade-counter tap has the wrong operation")
    player = effect.get("player")
    count = effect.get("count")
    if (
        type(player) is not str
        or not player
        or player.startswith("$")
        or type(count) is not int
        or count <= 0
        or effect.get("counter") != UPKEEP_FADE_TAP_COUNTER
        or tuple(effect.get("types_any") or ()) != UPKEEP_FADE_TAP_TYPES
        or type(effect.get("schema_version")) is not int
        or effect["schema_version"] != 1
        or type(effect.get(UPKEEP_FADE_TAP_FIELD)) is not int
        or effect[UPKEEP_FADE_TAP_FIELD] != 1
    ):
        raise ValueError("Resolved upkeep fade-counter tap has malformed fields")
    return player, count


def upkeep_fade_tap_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    if len(effects) != 1 or target_schema is not None:
        return ()
    try:
        _validate_symbolic(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY

    return (
        UPKEEP_FADE_TAP_CAPABILITY,
        SCALAR_AMOUNT_CAPABILITY,
        SCHEDULED_PLAYER_CAPABILITY,
        "permanent.tap.effect",
        "permanent.tap_state.fixed_set",
        "trigger.placement.apnap",
    )


def upkeep_fade_tap_program_dependencies(program: Any) -> tuple[str, ...]:
    marked = tuple(
        effect
        for effect in nested_effects((program.effects, program.handlers))
        if uses_upkeep_fade_tap(effect)
    )
    if not marked and UPKEEP_FADE_TAP_CAPABILITY not in program.capability_dependencies:
        return ()
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    owned = upkeep_fade_tap_node_capabilities(program.effects, program.target_schema)
    if (
        not owned
        or tuple(program.effects) != marked
        or program.event != "step.begin"
        or program.active_zone != "battlefield"
        or thaw_value(program.event_condition) != _UPKEEP_CONDITION
        or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage
        or program.cost_schema is not None
        or program.handlers
    ):
        raise ValueError("Upkeep fade-counter tap requires the exact original battlefield upkeep trigger")
    return owned


def bind_upkeep_fade_tap(host: Any, item: Any, effect: Mapping[str, Any]) -> Mapping[str, Any] | None:
    if not uses_upkeep_fade_tap(effect):
        return effect
    _validate_symbolic(effect)
    seat = item.context.get("player")
    if (
        item.kind != "triggered_ability"
        or item.context.get("event") != "step.begin"
        or item.context.get("step") != "upkeep"
        or type(seat) is not str
        or seat not in host.state.players
    ):
        raise ValueError("Upkeep fade-counter tap lost the original upkeep participant")
    if not host.state.players[seat].in_game:
        return None
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    amount = resolve_scalar_effect_amount(host, effect["count"], item, use_phased_source_lki=True)
    if not amount:
        return None
    return {
        **dict(effect),
        "player": seat,
        "count": amount,
    }


__all__ = [
    "UPKEEP_FADE_TAP_CAPABILITY",
    "UPKEEP_FADE_TAP_COUNTER",
    "UPKEEP_FADE_TAP_FIELD",
    "UPKEEP_FADE_TAP_MECHANIC",
    "UPKEEP_FADE_TAP_OPERATION",
    "UPKEEP_FADE_TAP_TEMPLATE",
    "UPKEEP_FADE_TAP_TYPES",
    "bind_upkeep_fade_tap",
    "decode_resolved_upkeep_fade_tap",
    "forced_tap_all_eligible_effect",
    "upkeep_fade_tap_effect",
    "upkeep_fade_tap_node_capabilities",
    "upkeep_fade_tap_program_dependencies",
    "uses_upkeep_fade_tap",
]
