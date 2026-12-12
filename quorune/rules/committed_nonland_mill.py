from __future__ import annotations

"""One triggerable announcement for the public results of a single Mill batch."""

from collections.abc import Mapping

from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
from ..replacement.immutable import FrozenMap
from ..target_cardinality import selected_target_count_descriptor


CREATURE_MILL_EVENT = "mill.player_committed_creatures"
CREATURE_MILL_TEMPLATE = "player-mill-creature-token-v1"
CREATURE_MILL_REQUIREMENTS = (
    "zone.mill.fixed", "zone.mill.committed_public_cards", "token.creation.fixed_definition",
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def creature_mill_token_effect():
    return {
        "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Horror"),
        "quantity": 1,
        "characteristics": fixed_creature_token_characteristics(("Creature",), "Horror", ["B"], "1", "1"),
    }


MILL_EVENT = "mill.committed_public_nonland"
MILL_COUNT = "committed_nonland_mill_count"
MILL_CAPABILITY = "trigger.event.committed_public_nonland_mill"
MILL_MECHANIC = "trigger-event-committed-public-nonland-mill"
MILL_VARIANT = "committed_public_nonland_mill_counter_targets"
MILL_DRAW_COUNTER_VARIANT = "committed_public_nonland_mill_draw_source_counter"
MILL_DRAW_COUNTER_REQUIREMENTS = (
    MILL_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "zone.draw.library_to_hand", "counter.producer.fixed_effect",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)
MILL_OPTIONAL_TOKEN_TEMPLATE = "committed-nonland-mill-optional-token-v1"
MILL_OPTIONAL_TOKEN_REQUIREMENTS = (
    MILL_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "token.creation.fixed_definition", "effect.choice.optional_fixed",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)
MILL_REQUIREMENTS = (
    MILL_CAPABILITY, "zone.mill.fixed", "zone.mill.committed_public_cards",
    "counter.producer.fixed_event_trigger", "counter.producer.quantified_target_set",
    "counter.producer.fixed_permanent_target_set_effect",
    "target.cardinality.any_number", "target.revalidate_resolution", "trigger.placement.apnap",
)


def committed_mill_trigger_condition():
    return {"field": MILL_COUNT, "op": "truthy", "value": True}


def committed_mill_draw_counter_effects():
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
         "counter": "+1/+1", "amount": 1},
    )


def committed_mill_optional_token_effect():
    subtypes = "Zombie Mutant"
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [{
        "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name(subtypes),
        "quantity": "$context." + MILL_COUNT,
        "characteristics": fixed_creature_token_characteristics(("Creature",), subtypes, ["B"], "2", "2"),
    }]}


def optional_mill_token_node_capabilities(effects, target_schema, mechanics):
    if (target_schema is None and MILL_MECHANIC in mechanics and len(effects) == 1
            and FrozenMap(effects[0]) == FrozenMap(committed_mill_optional_token_effect())):
        return MILL_OPTIONAL_TOKEN_REQUIREMENTS
    return ()


def is_optional_mill_token_program(program):
    return ((program.event, program.active_zone) == (MILL_EVENT, "battlefield")
            and not program.handlers and program.cost_schema is None
            and FrozenMap(program.event_condition or {}) == FrozenMap(committed_mill_trigger_condition())
            and bool(optional_mill_token_node_capabilities(program.effects, program.target_schema, program.coverage)))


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
    if (program.event == CREATURE_MILL_EVENT
            or getattr(program, "provenance", {}).get("template_id") == CREATURE_MILL_TEMPLATE):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..native_rules import native

        if not native.native_closed_turn_result(
            program, ("trigger:", CREATURE_MILL_EVENT, "battlefield"), ((creature_mill_token_effect(),), None, None),
            (CURRENT_ABILITY_FRAGMENT_COVERAGE,), CREATURE_MILL_TEMPLATE,
        ):
            raise ValueError("Creature mill requires one fixed token for each qualifying player")
        return CREATURE_MILL_REQUIREMENTS
    if program.event != MILL_EVENT and MILL_CAPABILITY not in program.capability_dependencies:
        return ()
    if (program.event != MILL_EVENT or program.active_zone != "battlefield"
            or program.handlers or program.cost_schema is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(committed_mill_trigger_condition())
            or MILL_MECHANIC not in program.coverage):
        raise ValueError("Committed nonland Mill counters require their complete normalized battlefield trigger")
    if program.trigger_limit is not None:
        from .trigger_limits import (
            MILL_OPTIONAL_TOKEN_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_CAPABILITY, OPTIONAL_RESULT_LIMIT_KIND,
            TRIGGER_ONCE_PER_TURN_CAPABILITY, TriggerLimitSpec,
        )

        limit = TriggerLimitSpec.from_dict(program.trigger_limit)
        if limit == TriggerLimitSpec(MILL_OPTIONAL_TOKEN_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND):
            if not is_optional_mill_token_program(program):
                raise ValueError("Optional Mill tokens require their original positive batch and fixed definition")
            return (*MILL_OPTIONAL_TOKEN_REQUIREMENTS, OPTIONAL_RESULT_LIMIT_CAPABILITY)
        if (limit != TriggerLimitSpec()
                or program.target_schema is not None
                or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, committed_mill_draw_counter_effects()))
                or type(program.effects[0]["count"]) is not int or program.effects[0]["private"] is not True
                or type(program.effects[1]["amount"]) is not int):
            raise ValueError("The limited Mill draw requires its complete draw and counter scope")
        return (*MILL_DRAW_COUNTER_REQUIREMENTS, TRIGGER_ONCE_PER_TURN_CAPABILITY)
    required = committed_mill_counter_dependencies(program.effects, program.target_schema)
    if not required:
        raise ValueError("Committed nonland Mill counters lost their original optional target group")
    return required


def committed_mill_target_context(program, event, occurrence):
    if program.event != MILL_EVENT:
        return {}
    count = occurrence.get(MILL_COUNT)
    required = committed_mill_counter_program_dependencies(program)
    if (event != MILL_EVENT or type(count) is not int or count <= 0
            or not set(required) <= set(program.capability_dependencies)):
        raise ValueError("Committed nonland Mill targets require their positive authorized occurrence count")
    if is_optional_mill_token_program(program):
        return {MILL_COUNT: count}
    return ({"target_schema_override": committed_mill_counter_target_schema(maximum=count)}
            if program.target_schema is not None else {})


def publish_committed_nonland_mill(host, results):
    """Dispatch one positive public count, preserving distinct Mill instructions."""
    from ..milling import current_public_milled_cards
    from ..trigger_processing import enqueue_trigger_batch
    from .event_subscriptions import event_has_capability_subscriber

    from ..native_rules import native

    nonlands = event_has_capability_subscriber(host, MILL_EVENT, MILL_CAPABILITY)
    creatures = event_has_capability_subscriber(host, CREATURE_MILL_EVENT, "zone.mill.committed_public_cards")
    if not (nonlands or creatures):
        return
    # Mill batches contain one committed result per distinct player. Keep that
    # boundary even if players mill several qualifying cards simultaneously.
    count, players = native.OutcomeTemplates.public_mill_groups([
        (result.player, [
            sorted(host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0])
            for card in current_public_milled_cards(host, result)
        ]) for result in results
    ])
    if not ((nonlands and count) or (creatures and players)):
        return
    triggers = []
    sources = host._semantic_event_sources(zones={"battlefield"})
    event_id = f"mill:{host.state.turn_sequence}:{host.state.event_sequence}"
    if nonlands and count:
        host._dispatch_semantic_event(
            MILL_EVENT, {MILL_COUNT: count, "event_id": event_id},
            sources=sources, trigger_batch=triggers,
        )
    if creatures:
        for player in players:
            host._dispatch_semantic_event(
                CREATURE_MILL_EVENT, {"player": player, "event_id": f"{event_id}:creature:{player}"},
                sources=sources, trigger_batch=triggers,
            )
    enqueue_trigger_batch(host, triggers)
