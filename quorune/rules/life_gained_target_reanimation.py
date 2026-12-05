"""One original end-step creature target bounded by committed life gain."""

from collections.abc import Mapping
from _quorune_rules_native import native_positive_life_gain_for_mana_value

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact,
)
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import ResolutionConditionBinding

CAPABILITY = "zone.reanimate.own_creature_mana_value_at_most_turn_life_gained"
PREDICATE = "mana_value_at_most_controller_life_gained_this_turn"
MECHANIC = "life-gained-target-reanimation"
TEMPLATE = "life-gained-end-step-target-reanimation-v1"
REANIMATION_CAPABILITY = "zone.reanimate.fixed_target"
REANIMATION_MECHANIC = "fixed-target-reanimation"
DEPENDENCIES = (
    CAPABILITY, REANIMATION_CAPABILITY, "target.revalidate_resolution",
    "zone.change.destination_replacement", "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "condition.history.fixed_public_query",
)


def life_gained_reanimation_schema():
    return {
        "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
        "types_any": ["creature"], "min": 0, "max": 1, "predicate": PREDICATE,
    }


def life_gained_reanimation_effect():
    return {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}


def _life_gained_threshold(amount):
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, schema_version=4,
        fact=FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN, amount=amount,
    )


def end_step_life_gained_condition():
    return {"all": [
        {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "end_step"},
        ]},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
         "value": True, "condition": _life_gained_threshold(1).to_dict()},
    ]}


def life_gained_reanimation_node_capabilities(effects, schema, mechanics):
    if (not {MECHANIC, REANIMATION_MECHANIC, "cr-115-targets"} <= set(mechanics) or len(effects) != 1
            or FrozenMap(schema) != FrozenMap(life_gained_reanimation_schema())
            or FrozenMap(effects[0]) != FrozenMap(life_gained_reanimation_effect())
            or effects[0]["tapped"] is not False):
        return ()
    return DEPENDENCIES


def life_gained_reanimation_runtime_dependencies(program):
    schema = program.target_schema or {}
    if not isinstance(schema, Mapping):
        if CAPABILITY in program.capability_dependencies:
            raise ValueError("Life-gain reanimation requires its typed graveyard target")
        return ()
    if schema.get("predicate") != PREDICATE and CAPABILITY not in program.capability_dependencies:
        return ()
    required = life_gained_reanimation_node_capabilities(program.effects, schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(end_step_life_gained_condition())
            or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE not in program.coverage
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Life-gain reanimation requires its original gated controller end step")
    return required


def life_gained_reanimation_target_matches(host, row, *, actor):
    from ..card_programs.runtime import fixed_public_state_condition_matches

    card = row.get("card")
    value = row.get("mana_value")
    if (actor not in host.state.players or row.get("zone") != "graveyard"
            or card is None or card.owner != actor or not card.is_card_object
            or type(value) not in {int, float}):
        return False
    amount = native_positive_life_gain_for_mana_value(value)
    if amount is None:
        return False
    try:
        return fixed_public_state_condition_matches(
            host.state, ResolutionConditionBinding(controller=actor), _life_gained_threshold(amount),
            public_object_resolver=None, quantity_resolver=None, require_available=True,
        )
    except ValueError:
        return False
