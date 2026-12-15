"""Choose the exact token-entry result using the original ability's resolution history."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_placement_sets import controlled_counter_subjects
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


FIELD = "token_entry_resolution_ordinal"
TEMPLATE = "controlled-token-entry-ordered-ordinal-results-v1"
CONDITION = {"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"field": "token", "op": "eq", "value": True},
]}
DEPENDENCIES = (
    "condition.history.fixed_public_query", "resolution.effect.public_condition",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "life.change.effect", "zone.draw.library_to_hand", "counter.producer.fixed_permanent_set_effect",
    "counter.placement.quantity_replacement",
)


def instruction():
    return {"op": "choose_objects", FIELD: 1}


def program_dependencies(program):
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONDITION)
            or not isinstance(program.ability_id, str) or not program.ability_id.startswith("trigger:")
            or program.handlers or program.trigger_limit is not None
            or program.target_schema is not None or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or tuple(program.effects) != (instruction(),) or type(program.effects[0][FIELD]) is not int):
        raise ValueError("Token-entry ordinal results require the original untargeted controlled token entry")
    return DEPENDENCIES


def bind_token_entry_ordinal(host, item, effects, record_ordinal):
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (not required or not set(required).issubset(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
                or item.context.get("event") != "permanent.enter" or item.context.get("token") is not True
                or item.context.get("to") != "battlefield" or tuple(effects) != tuple(program.effects)
                or type(effects[0][FIELD]) is not int):
            raise ValueError("Token-entry ordinal results lost their original ability or committed event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    ordinal = record_ordinal(host, item)
    if ordinal == 1:
        return [{"op": "life", "player": "$controller", "delta": 1}]
    if ordinal == 2:
        return [{"op": "draw", "player": "$controller", "count": 1, "private": True}]
    if ordinal == 3:
        return [{
            "op": "place_counters_on_set", "source": "$source", "counter": "+1/+1", "amount": 1,
            "set": controlled_counter_subjects("creature").to_dict(),
        }]
    return []
