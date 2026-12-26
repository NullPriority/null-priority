"""Three independent live public power gates in a single ordered upkeep ability."""

from collections.abc import Mapping
from ..native_rules import native
native_ordered_power_thresholds_valid = native.native_ordered_power_thresholds_valid

from ..continuous_conditions import FixedPublicStateConditionSpec
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import (
    ORDERED_UPKEEP_POWER_COUNTER_FIELD as FIELD, RESOLUTION_CONDITION_CAPABILITY,
    RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION,
    controlled_creature_power_condition, ordered_upkeep_counter_stage, validate_upkeep_power_counter_stage,
)
from .cumulative_object_upkeep import CONTROLLER_UPKEEP
from .upkeep_game_win import PLAYER_WIN_CAPABILITY


CAPABILITY = "resolution.effect.ordered_upkeep_power_results"
MECHANIC = "fixed-ordered-upkeep-power-results"
TEMPLATE = "ordered-upkeep-power-results-v1"
DEPENDENCIES = (
    CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, PLAYER_WIN_CAPABILITY, "counter.producer.fixed_permanent_set_effect",
    "life.change.effect", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
_LIFE_MECHANIC = "cr-119-life"
_WIN_MECHANIC = "cr-104-ending-the-game"


def _power_stage(required, instruction, mechanic, actor="$controller"):
    return {
        "op": RESOLUTION_CONDITION_OPERATION, "player": actor,
        "condition": controlled_creature_power_condition(required).to_dict(),
        "effects": [instruction], "mechanic_ids": [mechanic], "prefix_mechanic_ids": [],
    }


def ordered_upkeep_power_stages(counter, life, win, gain):
    return (ordered_upkeep_counter_stage(counter),
            _power_stage(life, {"op": "life", "player": "$controller", "delta": gain}, _LIFE_MECHANIC),
            _power_stage(win, {"op": "win_game", "player": "$controller"}, _WIN_MECHANIC))


def _power_threshold(effect):
    condition = FixedPublicStateConditionSpec.from_dict(effect["condition"])
    numeric = condition.predicate.numeric_characteristic
    return numeric.value


def ordered_upkeep_power_capabilities(effects, target_schema, mechanic_ids, cost_schema):
    if target_schema is not None or cost_schema is not None or len(effects) != 3:
        return ()
    if not {MECHANIC, RESOLUTION_CONDITION_MECHANIC} <= set(mechanic_ids):
        return ()
    try:
        counter, life, win = map(_power_threshold, effects)
        gain = effects[1]["effects"][0]["delta"]
        if (any(type(value) is not int or not 1 <= value <= 30 for value in (counter, life, win, gain))
                or not native_ordered_power_thresholds_valid(counter, life, win, gain)):
            return ()
        validate_upkeep_power_counter_stage(effects[0])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return ()
    if tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, ordered_upkeep_power_stages(counter, life, win, gain))):
        return ()
    return DEPENDENCIES


def is_ordered_upkeep_power_sequence(effects):
    return any(isinstance(effect, Mapping) and FIELD in effect for effect in effects)


def ordered_upkeep_power_program_dependencies(program):
    if not is_ordered_upkeep_power_sequence((*program.effects, *program.handlers)) and CAPABILITY not in program.capability_dependencies:
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONTROLLER_UPKEEP)
            or program.trigger_limit is not None or program.handlers
            or "intervening_condition" in program.coverage):
        raise ValueError("Ordered power gates require the original ordinary controller upkeep")
    required = ordered_upkeep_power_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if not required:
        raise ValueError("Ordered power gates require all three exact immutable power and result pairs")
    return required
