"""End-step total-toughness intervening thresholds (10: draw, 20: untap own creatures, 40: opponents lose half life rounded up)."""

from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)
from ..errors import GameRuleError
from ..fractional_quantity_model import HALF_LIFE_OPERATION, HalfQuantitySpec
from ..object_predicate import ObjectQuerySpec
from ..public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec
from ..public_characteristic_aggregates import current_public_characteristic_aggregate
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


CONDITION_KIND = "controller_creatures_total_toughness_at_least"
FIELD = "end_step_total_toughness_thresholds"
TEMPLATE = "end-step-total-toughness-10-20-40-v1"
EVENT = "step.begin"
CAPABILITIES = (
    "trigger.condition.fixed_public_state",
    "quantity_expression.public_characteristic_aggregate",
    "zone.draw.library_to_hand",
    "permanent.tap_state.fixed_set",
    "life.loss.half_current_player",
    "life.change.effect",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)
_TOUGHNESS_SPEC = PublicCharacteristicAggregateSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    characteristic="toughness",
    reduction="sum",
    controller_relation="source_controller",
)
_OWN_CREATURES_SET = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    controller_relation=PermanentControllerRelation.ACTOR,
)


def condition_spec(minimum: int = 10) -> dict:
    if type(minimum) is not int or minimum < 1:
        raise ValueError("Total toughness threshold must be a positive integer")
    return {"schema_version": 1, "kind": CONDITION_KIND, "minimum": minimum}


def event_condition(minimum: int = 10) -> dict:
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "end_step"},
        {
            "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
            "op": "truthy",
            "value": True,
            "condition": condition_spec(minimum),
        },
    ]}


def instruction() -> dict:
    return {"op": "choose_objects", FIELD: 1}


def is_total_toughness_condition(value) -> bool:
    return isinstance(value, Mapping) and value.get("kind") == CONDITION_KIND


def validate_condition_spec(value) -> int:
    if not is_total_toughness_condition(value) or type(value.get("schema_version")) is not int:
        raise ValueError("Expected a controller total-toughness condition")
    minimum = value.get("minimum")
    if thaw_value(FrozenMap(value)) != condition_spec(minimum):
        raise ValueError("Controller total-toughness condition is malformed")
    return minimum


def branch_effects_for_total(total: int) -> list[dict]:
    effects: list[dict] = []
    if total >= 10:
        effects.append({"op": "draw", "player": "$controller", "count": 1, "private": True})
    if total >= 20:
        effects.append({
            "op": "set_public_tap_state",
            "source": "$source",
            "set": _OWN_CREATURES_SET.to_dict(),
            "tapped": False,
        })
    if total >= 40:
        effects.append({
            "op": HALF_LIFE_OPERATION,
            "amount": HalfQuantitySpec("up").to_dict(),
            "scope": "opponents",
        })
    return effects


def total_toughness_for(host, controller: str) -> int:
    return int(current_public_characteristic_aggregate(host, controller, _TOUGHNESS_SPEC))


def current_total_toughness_holds(host, source, raw_condition) -> bool:
    minimum = validate_condition_spec(raw_condition)
    if source is None or source.controller not in host.state.players:
        return False
    return total_toughness_for(host, source.controller) >= minimum


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
        or thaw_value(FrozenMap(program.event_condition or {})) != event_condition(10)
        or len(program.effects) != 1
        or type(program.effects[0].get(FIELD)) is not int
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("End-step total toughness thresholds require their exact own end-step trigger")
    return CAPABILITIES


def bind_end_step_total_toughness(host, item, effects):
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != EVENT
            or item.context.get("step") != "end_step"
            or item.controller not in host.active_seats
            or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != (instruction(),)
        ):
            raise ValueError("End-step total toughness lost its original end-step trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return branch_effects_for_total(total_toughness_for(host, item.controller))
