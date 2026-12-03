"""Bind ordered life loss and an optional counter to the same upkeep participant."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, SCHEDULED_PLAYER_DEPARTURE_COVERAGE


CAPABILITY = "trigger.effect.opponent_upkeep_life_optional_creature_counter"
TEMPLATE = "opponent-upkeep-life-optional-creature-counter-v1"


def upkeep_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "up_to": 1, "controller_seat": "$context.player"}


def effects(life_lost):
    return (
        {"op": "lose_life", "player": "$context.player", "amount": life_lost},
        {"op": "place_counters_on_targets", "cards": "$targets", "maximum_targets": 1,
         "counter": "-1/-1", "amount": 1, "source": "$source"},
    )


def upkeep_counter_node_capabilities(instructions, schema):
    if (len(instructions) != 2 or not all(isinstance(effect, Mapping) for effect in instructions)
            or thaw_value(schema) != target_schema() or type(schema["up_to"]) is not int):
        return ()
    life_lost = instructions[0].get("amount")
    if (type(life_lost) is not int or life_lost <= 0
            or thaw_value(instructions) != list(effects(life_lost))
            or type(instructions[1]["amount"]) is not int or type(instructions[1]["maximum_targets"]) is not int):
        return ()

    from .node_capability_shapes import fixed_counter_placement_target_set_node_capabilities

    ordinary_schema = {key: value for key, value in target_schema().items() if key != "controller_seat"}
    ordinary_schema["controller_relation"] = "you"
    counter = fixed_counter_placement_target_set_node_capabilities(
        effects=instructions[1:], target_schema=ordinary_schema, mechanic_ids=("cr-122-counters", "cr-115-targets"),
    )
    if not counter:
        return ()
    return tuple(dict.fromkeys((CAPABILITY, SCHEDULED_PLAYER_CAPABILITY, "life.change.effect",
                                "trigger.effect.fixed_event", "trigger.placement.apnap", *counter)))


def upkeep_counter_runtime_dependencies(program):
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and getattr(program, "provenance", {}).get("template_id") != TEMPLATE):
        return ()
    required = upkeep_counter_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != upkeep_condition()
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
        raise ValueError("Opponent-upkeep life and counters require the exact current participant and target schema")
    return required
