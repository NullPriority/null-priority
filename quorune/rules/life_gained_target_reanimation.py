"""One original end-step creature target bounded by committed life gain."""

from collections.abc import Mapping
from ..native_rules import native
native_life_gain_for_mana_value = native.native_life_gain_for_mana_value
native_positive_life_gain_for_mana_value = native.native_positive_life_gain_for_mana_value

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact,
)
from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import ResolutionConditionBinding

CAPABILITY = "zone.reanimate.own_creature_mana_value_at_most_turn_life_gained"
PREDICATE = "mana_value_at_most_controller_life_gained_this_turn"
MECHANIC = "life-gained-target-reanimation"
TEMPLATE = "life-gained-end-step-target-reanimation-v1"
MANDATORY_TEMPLATE = "life-gained-required-end-step-target-reanimation-v1"
REANIMATION_CAPABILITY = "zone.reanimate.fixed_target"
REANIMATION_MECHANIC = "fixed-target-reanimation"
DEPENDENCIES = (
    CAPABILITY, REANIMATION_CAPABILITY, "target.revalidate_resolution",
    "zone.change.destination_replacement", "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "condition.history.fixed_public_query",
)


def life_gained_reanimation_schema(*, mandatory=False):
    return {
        "zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
        "types_any": ["creature"], "predicate": PREDICATE,
        **({"count": 1} if mandatory else {"min": 0, "max": 1}),
    }


def life_gained_reanimation_effect():
    return {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}


def _life_gained_threshold(amount):
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, schema_version=4,
        fact=FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN, amount=amount,
    )


def end_step_life_gained_condition(*, each=False):
    if type(each) is not bool:
        raise ValueError("End-step scope must be explicit")
    schedule = [{"field": "step", "op": "eq", "value": "end_step"}]
    if not each:
        schedule.insert(0, {"field": "player", "op": "eq", "value": "$source.controller"})
    return {"all": [
        {"all": schedule},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy",
         "value": True, "condition": _life_gained_threshold(1).to_dict()},
    ]}


def life_gained_reanimation_node_capabilities(effects, schema, mechanics):
    mandatory = isinstance(schema, Mapping) and type(schema.get("count")) is int
    if (not {MECHANIC, REANIMATION_MECHANIC, "cr-115-targets"} <= set(mechanics) or len(effects) != 1
            or FrozenMap(schema) != FrozenMap(life_gained_reanimation_schema(mandatory=mandatory))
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
    mandatory = type(schema.get("count")) is int
    intervening = FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in program.coverage
    if mandatory:
        schedule_ok = (not intervening and program.trigger_limit is None
                       and is_controller_end_step_schedule(program.event_condition))
    else:
        schedule_ok = intervening and FrozenMap(program.event_condition or {}) == FrozenMap(end_step_life_gained_condition())
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or not schedule_ok or program.cost_schema is not None or program.handlers):
        raise ValueError("Life-gain reanimation requires its original controller end step and matching target requirement")
    return required


def life_gained_reanimation_target_matches(host, row, *, actor, mandatory=False):
    from ..card_programs.runtime import fixed_public_state_condition_matches

    card = row.get("card")
    value = row.get("mana_value")
    if (actor not in host.state.players or row.get("zone") != "graveyard"
            or card is None or card.owner != actor or not card.is_card_object
            or type(value) not in {int, float}):
        return False
    amount = native_life_gain_for_mana_value(value) if mandatory else native_positive_life_gain_for_mana_value(value)
    if amount is None:
        return False
    if amount == 0:
        # Life gained cannot be negative. The target is legal even without a positive history threshold.
        return mandatory
    try:
        return fixed_public_state_condition_matches(
            host.state, ResolutionConditionBinding(controller=actor), _life_gained_threshold(amount),
            public_object_resolver=None, quantity_resolver=None, require_available=True,
        )
    except ValueError:
        return False
