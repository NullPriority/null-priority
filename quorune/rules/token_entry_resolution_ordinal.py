"""Choose the exact token-entry result using the original ability's resolution history."""

from ..counter_placement_sets import controlled_counter_subjects
from .rdup_4_common import bind_ordinal_effects, ordinal_program_dependencies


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
    return ordinal_program_dependencies(
        program,
        field=FIELD,
        event="permanent.enter",
        condition=CONDITION,
        expected_instruction=instruction(),
        dependencies=DEPENDENCIES,
        error_message="Token-entry ordinal results require the original untargeted controlled token entry",
    )


def _branch_effects(ordinal):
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


def bind_token_entry_ordinal(host, item, effects, record_ordinal):
    return bind_ordinal_effects(
        host,
        item,
        effects,
        record_ordinal,
        field=FIELD,
        event="permanent.enter",
        error_message="Token-entry ordinal results lost their original ability or committed event",
        program_dependencies_fn=program_dependencies,
        branch_effects_fn=_branch_effects,
        require_token=True,
    )
