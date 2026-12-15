"""Exile a committed opponent death, then distribute one fixed subtype counter set."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..affected_permanents import AffectedPermanentSetSpec
from ..counter_placement_sets import controlled_counter_subtype_subjects
from ..event_card_return import OPPONENT_DEATH_EXILE_COUNTER_CAPABILITY, DEATH_EXILE_VERSION, death_source_exile_effect
from ..replacement.immutable import FrozenMap


TEMPLATE = "opponent-death-exile-then-subtype-counters-v1"


def condition():
    return {"field": "controller", "op": "ne", "value": "$source.controller"}


def instructions(subtype):
    return (
        death_source_exile_effect(),
        {"op": "place_counters_on_set", "source": "$source", "counter": "+1/+1", "amount": 1,
         "set": controlled_counter_subtype_subjects(subtype).to_dict()},
    )


def node_capabilities(effects, target_schema):
    if (target_schema is not None or len(effects) != 2 or effects[0] != death_source_exile_effect()
            or type(effects[0][DEATH_EXILE_VERSION]) is not int
            or effects[1].get("op") != "place_counters_on_set" or type(effects[1].get("amount")) is not int):
        return ()
    try:
        spec = AffectedPermanentSetSpec.from_dict(effects[1]["set"])
        subtype, = spec.query.subtypes_all
        if tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, instructions(subtype))):
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    from .counter_placement_capability_shapes import fixed_counter_placement_set_node_capabilities

    counters = fixed_counter_placement_set_node_capabilities(
        effects=effects[1:], target_schema=None, mechanic_ids=("cr-122-counters",),
    )
    if not counters:
        return ()
    return (*counters, OPPONENT_DEATH_EXILE_COUNTER_CAPABILITY, "card.exile.public_graveyard",
            "zone.change.destination_replacement", "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "counter.producer.fixed_event_trigger")


def program_dependencies(program):
    effects = program.effects
    if (OPPONENT_DEATH_EXILE_COUNTER_CAPABILITY not in program.capability_dependencies
            and not (len(effects) == 2 and DEATH_EXILE_VERSION in effects[0]
                     and effects[1].get("op") == "place_counters_on_set")):
        return ()
    required = node_capabilities(effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or "one_or_more_event_batch" in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())):
        raise ValueError("Death exile and counters require one original opposing creature death")
    return required
