"""End-step counter placement, draw from the current or last-known count, then sacrifice."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .controlled_creature_counter_tokens import END_STEP_CONDITION
from .event_counter_threshold import pin_counter_observation_departures

CAPABILITY = "trigger.end_step.time_counter_draw_x_sacrifice_at_nine"
OBSERVATION = "source_time_observation"
FIELD = "source_time_reward"
EFFECTS = (
    {"op": "place_counters", "card": "$source.zone_object", "counter": "time", "amount": 1, "source": "$source"},
    {"op": "draw", "player": "$controller", "private": True, FIELD: "draw"},
    {"op": "sacrifice_if_present", "card": "$source.zone_object", FIELD: "threshold"},
)
DEPS = (
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "counter.producer.fixed_event_trigger",
    "trigger.effect.fixed_event",
    "trigger.end_step.time_counter_draw_x_sacrifice_at_nine",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.draw.library_to_hand",
)


def program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(FIELD in e for e in program.effects):
        return ()
    if (program.event != "step.begin" or program.active_zone != "battlefield"
            or program.target_schema is not None or FrozenMap(program.event_condition or {}) != END_STEP_CONDITION
            or FrozenMap({"effects": program.effects}) != FrozenMap({"effects": EFFECTS})
            or type(program.effects[0]["amount"]) is not int or program.effects[1]["private"] is not True):
        raise ValueError("Invalid end-step source counter sequence")
    return DEPS


def capture(source, program):
    if CAPABILITY not in program.capability_dependencies:
        return {}
    program_dependencies(program)
    return {"source_logical_object_id": source.logical_object_id, OBSERVATION: {
        "counter": "time", "departure_count": None,
        "subject": {"reference": source.ref, "logical_object_id": source.logical_object_id},
    }}


def _observation(context):
    row = context.get(OBSERVATION)
    if not isinstance(row, Mapping) or row.get("counter") != "time" or "departure_count" not in row:
        raise ValueError("Missing source time-counter observation")
    subject = row.get("subject")
    if not isinstance(subject, Mapping) or subject.get("logical_object_id") != context.get("source_logical_object_id"):
        raise ValueError("Time-counter observation refers to a different source")
    return row, subject


def pin_departure(host, cards, *, error_type):
    pin_counter_observation_departures(host, cards, context_field=OBSERVATION,
                                      read_observation=_observation, error_type=error_type)


def bind(host, item, effect):
    observed, subject = _observation(item.context)
    logical = subject["logical_object_id"]
    if (logical.rpartition("@")[0] != item.source_object_id
            or item.context.get("step") != "end_step" or item.context.get("event") != "step.begin"):
        raise ValueError("Time-counter reward requires its original end step")
    source = host.state.cards.get(item.source_object_id)
    present = (source is not None and source.zone == "battlefield" and source.logical_object_id == logical
               and source.ref == subject["reference"] and not source.phased_out)
    count = source.counters.get("time", 0) if present else observed["departure_count"]
    if count is None and source is not None and source.phased_out:
        return None
    if type(count) is not int or count < 0:
        raise ValueError("Time-counter reward lost its last known count")
    if FrozenMap(effect) == FrozenMap(EFFECTS[1]):
        return {"op": "draw", "player": item.controller, "private": True, "count": count} if count else None
    if FrozenMap(effect) != FrozenMap(EFFECTS[2]):
        raise ValueError("Invalid time-counter reward instruction")
    if present and count >= 9 and source.controller == item.controller:
        return {"op": "sacrifice_if_present", "card": source.ref}
    return None
