"""Retain the source's quest count for a Landfall counter reflexive."""

from ..replacement.immutable import FrozenMap, thaw_value
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from .event_counter_threshold import (
    current_or_departed_source_counter, initial_source_counter_observation, source_counter_observation,
)
from .landfall_life_loss_counters import LAND_CONDITION


CAPABILITY = "trigger.reflexive.land_entry_quest_counter_threshold"
CONTEXT = "source_landfall_quest_reflexive"
COUNTER = "quest"
THRESHOLD = 4
MECHANIC = "landfall-quest-counter-reflexive"
_TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                     "types_any": ["creature"], "controller_relation": "you"})
_RESULT = (
    FrozenMap({"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source"}),
    FrozenMap({"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Trample"}),
)
_CHILD = ReflexiveTriggerProgram(
    _RESULT, _TARGET, (MECHANIC, "cr-115-targets", "cr-122-counters", "cr-611-continuous-effects", "trample"),
    schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
)
CHILD_CAPABILITIES = (
    CAPABILITY, "combat.damage.assignment.trample", "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "counter.producer.fixed_effect", "counter.placement.quantity_replacement", "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
)


def quest_counter_child():
    return _CHILD


def quest_counter_child_capabilities(child):
    return CHILD_CAPABILITIES if child == _CHILD else ()


def quest_reflexive_context(source):
    if source.counters.get(COUNTER, 0) < THRESHOLD:
        return None
    return {CONTEXT: initial_source_counter_observation(source, COUNTER)}


def quest_reflexive_observation(context):
    return source_counter_observation(context, context_field=CONTEXT, counter=COUNTER)


def quest_reflexive_resolution_allowed(host, item, effects):
    if (item.kind != "triggered_ability" or item.context.get("event") != "trigger.reflexive"
            or not item.context.get("reflexive_parent") or tuple(FrozenMap(effect) for effect in effects) != _RESULT
            or item.context.get("target_schema_override") != thaw_value(_TARGET)):
        raise ValueError("The quest counter recheck requires its original targeted reflexive result")
    return current_or_departed_source_counter(host, item, context_field=CONTEXT, counter=COUNTER) >= THRESHOLD
