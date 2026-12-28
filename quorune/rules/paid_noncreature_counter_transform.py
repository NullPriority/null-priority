"""Bind a paid noncreature cast to its exact intervening-if result."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import treasure_token_effect
from ..replacement.immutable import thaw_value
from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE

CAPABILITY = "trigger.resolution.paid_noncreature_counter_transform"
MECHANIC = "fixed-paid-noncreature-counter-transform"
THRESHOLD_FIELD = "paid_cast_source_counter_threshold"
TEMPLATE = MECHANIC + "-v1"
COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", SPELL_HISTORY_TRANSFORM_COVERAGE)
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_effect", "permanent.transform.face_change",
    "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
)
TREASURE_MECHANIC = "fixed-paid-noncreature-treasure"
TREASURE_TEMPLATE = TREASURE_MECHANIC + "-v1"
TREASURE_COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition")
TREASURE_DEPENDENCIES = (
    "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    "token.creation.fixed_definition", "mana.activated.fixed_output",
)


def event_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
        {"field": "mana_spent_total", "op": "gte", "value": 4},
    ]}


def ordered_effects():
    return (
        {"op": "place_counters", "card": "$source.zone_object",
         "counter": "+1/+1", "amount": 1, "source": "$source"},
        {"op": "transform", "card": "$source.zone_object",
         "expected_transform_count": "$source.transform_count",
         THRESHOLD_FIELD: {"schema_version": 1, "counter": "+1/+1", "minimum": 3}},
    )


def paid_cast_transform_runtime_dependencies(program):
    marked = (MECHANIC in program.coverage or CAPABILITY in program.capability_dependencies
              or program.provenance.get("template_id") == TEMPLATE
              or any(THRESHOLD_FIELD in effect for effect in program.effects))
    treasure = (TREASURE_MECHANIC in program.coverage
                or program.provenance.get("template_id") == TREASURE_TEMPLATE)
    if not marked and not treasure:
        return ()
    if marked and treasure:
        raise ValueError("A paid cast cannot combine unrelated results")
    if treasure:
        coverage = (*TREASURE_COVERAGE, TREASURE_MECHANIC)
        effects = (treasure_token_effect(1),)
    else:
        coverage = (*COVERAGE, MECHANIC)
        effects = ordered_effects()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not set(coverage).issubset(program.coverage)
            or thaw_value(program.event_condition) != event_condition()
            or [thaw_value(effect) for effect in program.effects] != list(effects)
            or (treasure and type(program.effects[0]["quantity"]) is not int)):
        raise ValueError("Paid noncreature cast requires its complete occurrence and exact result")
    return TREASURE_DEPENDENCIES if treasure else DEPENDENCIES


def recheck_committed_payment(context):
    spent = context.get("mana_spent_total")
    stack = context.get("stack")
    return (context.get("event") == "spell.cast" and type(stack) is str and bool(stack)
            and type(spent) is int and spent >= 4)


def paid_cast_source_threshold_holds(value, source):
    if (value != ordered_effects()[1][THRESHOLD_FIELD] or type(value["schema_version"]) is not int
            or type(value["minimum"]) is not int):
        raise ValueError("Paid-cast transform requires the exact current source counter threshold")
    return source.counters.get(value["counter"], 0) >= value["minimum"]
