"""Validate one group trigger that creates a token before distributing counters."""

from collections.abc import Mapping
from ..native_rules import native
grouped_graveyard_departure_condition = native.native_creature_graveyard_departure_condition
native_grouped_graveyard_counter_subtype = native.native_grouped_graveyard_counter_subtype
native_validate_graveyard_departure_draw = native.native_validate_graveyard_departure_draw

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_placement_sets import controlled_counter_subtype_subjects
from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .counter_placement_capability_shapes import fixed_counter_placement_set_node_capabilities
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

COVERAGE = "grouped_graveyard_departure_token_then_counters"
VARIANT = "one_or_more_controller_creature_cards_leave_graveyard"
TOKEN_MECHANIC, COUNTER_MECHANIC = ("cr-111-tokens", "cr-122-counters")


DEPARTURE_DRAW_COVERAGE = "own_turn_grouped_graveyard_departure_draw"
DEPARTURE_DRAW_TEMPLATE = "fixed-own-turn-graveyard-departure-draw-v1"
DEPARTURE_DRAW_DEPENDENCIES = (
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "trigger.usage.once_per_turn", "zone.draw.library_to_hand",
)


def token_then_subtype_counter_dependencies(effects, *, target_schema=None):
    """Recognize two ordered, untargeted operations on one fixed subtype."""
    if target_schema is not None or len(effects) != 2:
        return ()
    raw_subtype = native_grouped_graveyard_counter_subtype(thaw_value(freeze_value(effects)))
    subtype = canonical_creature_subtype(raw_subtype) if raw_subtype is not None else None
    if subtype is None:
        return ()
    token, counter = effects
    affected = counter.get("set")
    if not isinstance(affected, Mapping) or FrozenMap(affected) != FrozenMap(controlled_counter_subtype_subjects(subtype).to_dict()):
        return ()
    token_caps = fixed_token_creation_node_capabilities(
        effects=(thaw_value(token),), target_schema=None, mechanic_ids={TOKEN_MECHANIC},
    )
    counter_caps = fixed_counter_placement_set_node_capabilities(
        effects=(thaw_value(counter),), target_schema=None, mechanic_ids=(COUNTER_MECHANIC,),
    )
    if not token_caps or not counter_caps:
        return ()
    return (*token_caps, *counter_caps)


def grouped_graveyard_departure_program_dependencies(program, *, event):
    required = token_then_subtype_counter_dependencies(program.effects, target_schema=program.target_schema)
    if (
        not required or program.active_zone != "battlefield" or program.event != event
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", COVERAGE} <= set(program.coverage)
        or FrozenMap(program.event_condition or {}) != FrozenMap(grouped_graveyard_departure_condition())
    ):
        raise ValueError("Grouped graveyard departures require one closed token and counter sequence")
    return (*required, "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap")


def own_turn_departure_draw_dependencies(program, event):
    needed_coverage = {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", DEPARTURE_DRAW_COVERAGE}
    if (program.active_zone != "battlefield" or program.event != event or not needed_coverage <= set(program.coverage)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or len(program.effects) != 1 or "intervening_condition" in program.coverage):
        raise ValueError("Graveyard departure draw needs its original grouped, untargeted public trigger")
    native_validate_graveyard_departure_draw(
        thaw_value(program.event_condition), thaw_value(program.effects[0]), thaw_value(program.trigger_limit),
    )
    return DEPARTURE_DRAW_DEPENDENCIES
