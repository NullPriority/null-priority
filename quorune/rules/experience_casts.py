"""An exact committed instant-or-sorcery cast observed by its controller."""

from collections.abc import Mapping
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .experience_results import current_experience_counters


FIELD = "cast_mana_value_exceeds_source_controller_experience"
CAPABILITY = "trigger.event.cast_exceeds_experience"
TEMPLATE = "controller-instant-sorcery-above-experience-v1"
CONDITION = FrozenMap({"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
    {"field": FIELD, "op": "truthy", "value": True},
]})
RESULT = FrozenMap({
    "op": "place_player_counters", "subjects": "controller", "source": "$source",
    "counter": "experience", "amount": 1,
})
DEPENDENCIES = (
    CAPABILITY, "quantity_expression.controller_experience", "counter.producer.fixed_player_effect",
    "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def cast_exceeds_experience(host, source, context):
    from ..native_rules import native
    experience_spell_qualifies = native.experience_spell_qualifies

    mana_value = context.get("mana_value")
    if type(mana_value) not in {int, float} or context.get("controller") != source.controller:
        raise GameRuleError("Experience threshold requires the original committed controller and mana value")
    try:
        result = experience_spell_qualifies(mana_value, current_experience_counters(host.state, source.controller))
    except (TypeError, ValueError, OverflowError) as exc:
        raise GameRuleError(str(exc)) from exc
    if result is None:
        raise GameRuleError("The committed experience cast threshold is malformed")
    return result


def _uses_experience_threshold(value):
    if isinstance(value, Mapping):
        return value.get("field") == FIELD or any(_uses_experience_threshold(child) for child in value.values())
    return isinstance(value, (tuple, list)) and any(_uses_experience_threshold(child) for child in value)


def experience_cast_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    marked = (program.provenance.get("template_id") == TEMPLATE or CAPABILITY in program.capability_dependencies
              or _uses_experience_threshold(program.event_condition))
    condition = FrozenMap(program.event_condition or {})
    if not marked and condition != CONDITION:
        return ()
    if (program.event != "spell.cast" or program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or condition != CONDITION or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != RESULT
            or type(program.effects[0].get("amount")) is not int):
        raise ValueError("Experience threshold requires the complete original qualifying cast and player-counter result")
    return DEPENDENCIES
