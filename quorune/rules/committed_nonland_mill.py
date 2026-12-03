from __future__ import annotations

"""One triggerable announcement for the public results of a single Mill batch."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..target_cardinality import selected_target_count_descriptor


MILL_EVENT = "mill.committed_public_nonland"
MILL_COUNT = "committed_nonland_mill_count"
MILL_CAPABILITY = "trigger.event.committed_public_nonland_mill"
MILL_MECHANIC = "trigger-event-committed-public-nonland-mill"
MILL_VARIANT = "committed_public_nonland_mill_counter_targets"
MILL_DRAW_COUNTER_VARIANT = "committed_public_nonland_mill_draw_counter"
MILL_DRAW_COUNTER_CAPABILITY = "trigger.result.committed_nonland_mill_draw_counter"
MILL_DRAW_COUNTER_MECHANIC = "committed-nonland-mill-draw-counter"
MILL_CREATURE_EVENT = "mill.committed_public_creature"
MILL_CREATURE_COUNT = "committed_creature_mill_count"
MILL_CREATURE_VARIANT = "committed_public_player_creature_mill"
MILL_CREATURE_CAPABILITY = "trigger.event.committed_public_player_creature_mill"
MILL_CREATURE_MECHANIC = "trigger-event-committed-public-player-creature-mill"
MILL_DRAW_COUNTER_DEPS = (
    MILL_DRAW_COUNTER_CAPABILITY, MILL_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "zone.draw.library_to_hand", "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "trigger.placement.apnap",
)
MILL_CREATURE_DEPS = (
    MILL_CREATURE_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "token.creation.fixed_definition", "trigger.placement.apnap",
)
MILL_REQUIREMENTS = (
    MILL_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "counter.producer.fixed_event_trigger", "counter.producer.quantified_target_set",
    "counter.producer.fixed_permanent_target_set_effect",
    "target.cardinality.any_number", "target.revalidate_resolution", "trigger.placement.apnap",
)


def committed_mill_trigger_condition():
    return {"field": MILL_COUNT, "op": "truthy", "value": True}


def committed_creature_mill_condition():
    return {"field": MILL_CREATURE_COUNT, "op": "truthy", "value": True}


def committed_mill_draw_counter_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1, "source": "$source"},
    )


def committed_creature_mill_token_effect():
    from ..fixed_token_production import fixed_ordinary_token_name

    return {"op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Horror"),
            "quantity": 1, "characteristics": {
                "type_line": "Token Creature — Horror", "literal_token_name_version": 1,
                "colors": ["B"], "power": "1", "toughness": "1",
            }}


def _fixed_observer_dependencies(program):
    from .trigger_limits import TriggerLimitSpec

    creature = program.event == MILL_CREATURE_EVENT
    expected = (committed_creature_mill_token_effect(),) if creature else committed_mill_draw_counter_effects()
    expected_condition = committed_creature_mill_condition() if creature else committed_mill_trigger_condition()
    expected_limit = None if creature else TriggerLimitSpec().to_dict()
    expected_mechanic = MILL_CREATURE_MECHANIC if creature else MILL_DRAW_COUNTER_MECHANIC
    if (program.event != (MILL_CREATURE_EVENT if creature else MILL_EVENT)
            or program.active_zone != "battlefield" or program.handlers or program.cost_schema is not None
            or program.target_schema is not None or program.destination is not None
            or program.trigger_limit != expected_limit
            or FrozenMap(program.event_condition or {}) != FrozenMap(expected_condition)
            or tuple(FrozenMap(effect) for effect in program.effects) != tuple(FrozenMap(effect) for effect in expected)
            or expected_mechanic not in program.coverage):
        raise ValueError("The fixed Mill observer needs its exact occurrence and printed results")
    return MILL_CREATURE_DEPS if creature else MILL_DRAW_COUNTER_DEPS


def committed_mill_counter_target_schema(*, maximum=1):
    return {"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["creature"], "up_to": maximum}


def committed_mill_counter_effect():
    return {
        "op": "place_counters_on_targets", "schema_version": 2,
        "cards": "$targets", "maximum_targets": selected_target_count_descriptor(),
        "announced_target_count": True, "counter": "+1/+1", "amount": 1, "source": "$source",
    }


def committed_mill_counter_dependencies(effects, target_schema):
    if (len(effects) != 1 or not isinstance(target_schema, Mapping) or type(target_schema.get("up_to")) is not int
            or FrozenMap(target_schema) != FrozenMap(committed_mill_counter_target_schema())
            or type(effects[0].get("schema_version")) is not int or type(effects[0].get("amount")) is not int
            or effects[0].get("announced_target_count") is not True
            or FrozenMap(effects[0]) != FrozenMap(committed_mill_counter_effect())):
        return ()
    return MILL_REQUIREMENTS


def committed_mill_counter_program_dependencies(program):
    if (program.event == MILL_CREATURE_EVENT or MILL_CREATURE_CAPABILITY in program.capability_dependencies
            or MILL_DRAW_COUNTER_CAPABILITY in program.capability_dependencies or MILL_DRAW_COUNTER_MECHANIC in program.coverage):
        return _fixed_observer_dependencies(program)
    if program.event != MILL_EVENT and MILL_CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.event != MILL_EVENT or program.active_zone != "battlefield"
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(committed_mill_trigger_condition())
            or MILL_MECHANIC not in program.coverage):
        raise ValueError("Committed nonland Mill counters require their complete normalized battlefield trigger")
    required = committed_mill_counter_dependencies(program.effects, program.target_schema)
    if not required:
        raise ValueError("Committed nonland Mill counters lost their original optional target group")
    return required


def committed_mill_target_context(program, event, occurrence):
    if program.event not in {MILL_EVENT, MILL_CREATURE_EVENT}:
        return {}
    count = occurrence.get(MILL_CREATURE_COUNT if event == MILL_CREATURE_EVENT else MILL_COUNT)
    required = committed_mill_counter_program_dependencies(program)
    if (event != program.event or type(count) is not int or count <= 0
            or not set(required) <= set(program.capability_dependencies)):
        raise ValueError("The Mill trigger requires its authorized positive committed occurrence")
    if program.target_schema is None:
        return {}
    return {"target_schema_override": committed_mill_counter_target_schema(maximum=count)}


def publish_committed_nonland_mill(host, results):
    """Dispatch one positive public count, preserving distinct Mill instructions."""
    from ..milling import current_public_milled_cards
    from ..trigger_processing import enqueue_trigger_batch
    from .event_subscriptions import event_has_capability_subscriber

    nonland = event_has_capability_subscriber(host, MILL_EVENT, MILL_CAPABILITY)
    creature = event_has_capability_subscriber(host, MILL_CREATURE_EVENT, MILL_CREATURE_CAPABILITY)
    if not (nonland or creature):
        return
    groups = tuple(
        (result.player, tuple(host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
                              for card in current_public_milled_cards(host, result)))
        for result in results
    )
    event_id = f"mill:{host.state.turn_sequence}:{host.state.event_sequence}"
    count = sum("land" not in kinds for _player, group in groups for kinds in group)
    triggers = []
    if nonland and count:
        host._dispatch_semantic_event(
            MILL_EVENT, {MILL_COUNT: count, "event_id": event_id},
            sources=host._semantic_event_sources(zones={"battlefield"}), trigger_batch=triggers,
        )
    if creature:
        for player, group in groups:
            creature_count = sum("creature" in kinds for kinds in group)
            if creature_count:
                host._dispatch_semantic_event(
                    MILL_CREATURE_EVENT, {MILL_CREATURE_COUNT: creature_count, "player": player,
                                          "event_id": f"{event_id}:creature:{player}"},
                    sources=host._semantic_event_sources(zones={"battlefield"}), trigger_batch=triggers,
                )
    if triggers:
        enqueue_trigger_batch(host, triggers)
