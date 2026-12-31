"""Closed source-death counter placement and its printed owner shuffle variant."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..counter_snapshot import permanent_counter_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


DEATH_COUNTER_SHUFFLE_FIELD = "source_death_counter_shuffle"
DEATH_COUNTER_PLACEMENT_FIELD = "source_death_counter_placement"
DEATH_COUNTER_PLACEMENT_CAPABILITY = "counter.producer.source_death_placement"
GUARDED_PLACEMENT_TEMPLATE = "source-death-counter-guarded-placement-v1"
OPTIONAL_TARGET_TEMPLATE = "source-death-counter-optional-target-v1"
DEATH_COUNTER_SHUFFLE_DEPENDENCIES = (
    "counter.producer.fixed_multikind_effect",
    "library.shuffle.fixed_controller",
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
DEATH_COUNTER_PLACEMENT_DEPENDENCIES = (
    DEATH_COUNTER_PLACEMENT_CAPABILITY,
    "counter.placement.quantity_replacement",
    *(capability for capability in DEATH_COUNTER_SHUFFLE_DEPENDENCIES if capability != "library.shuffle.fixed_controller"),
)
GUARDED_PLACEMENT_DEPENDENCIES = (*DEATH_COUNTER_PLACEMENT_DEPENDENCIES, "trigger.condition.fixed_public_state")
GUARDED_PLACEMENT_COVERAGE = ("intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE)


def death_counter_condition():
    # Both CR 603.4 checks read the same pre-departure facts, even after a return.
    return {"field": "counter_names", "op": "truthy"}


def _death_counter_batch(field):
    return {
        "op": "place_counter_batch",
        "card": "$target.0",
        "placements": "$context.death_counter_placements",
        "source": "$stack",
        field: 1,
    }


def death_counter_placement_effects():
    return (_death_counter_batch(DEATH_COUNTER_PLACEMENT_FIELD),)


def death_counter_shuffle_effects():
    return (
        _death_counter_batch(DEATH_COUNTER_SHUFFLE_FIELD),
        {
            "op": "shuffle_into_library",
            "card": "$context.death_counter_arrival",
            "owner": "$context.death_counter_owner",
            DEATH_COUNTER_SHUFFLE_FIELD: 1,
        },
    )


def death_counter_shuffle_target_schema(*, optional=False):
    return {
        "categories": ["permanent"],
        "zones": ["battlefield"],
        "types_any": ["creature"],
        "controller_relation": "you",
        ("up_to" if optional else "count"): 1,
    }


def death_counter_shuffle_dependencies(program):
    shuffle = any(DEATH_COUNTER_SHUFFLE_FIELD in effect for effect in program.effects)
    placement = any(DEATH_COUNTER_PLACEMENT_FIELD in effect for effect in program.effects)
    if not (shuffle or placement):
        if any(e.get("op") == "offer_dies_distribute_source_counters" for e in program.effects):
            return ()
        if ((program.event, program.active_zone) == ("creature.dies.self", "battlefield")
                and DEATH_COUNTER_PLACEMENT_CAPABILITY in program.capability_dependencies):
            raise ValueError("Source-death counters require their original placement descriptor")
        return ()
    expected_effects = death_counter_shuffle_effects() if shuffle else death_counter_placement_effects()
    marker = DEATH_COUNTER_SHUFFLE_FIELD if shuffle else DEATH_COUNTER_PLACEMENT_FIELD
    template = program.provenance.get("template_id")
    guarded = template == GUARDED_PLACEMENT_TEMPLATE
    optional = template == OPTIONAL_TARGET_TEMPLATE
    coverage = set(program.coverage).intersection(GUARDED_PLACEMENT_COVERAGE)
    if (
        (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
        or (shuffle and (guarded or optional))
        or program.event_condition != (death_counter_condition() if guarded else None)
        or coverage != (set(GUARDED_PLACEMENT_COVERAGE) if guarded else set())
        or program.trigger_limit is not None
        or program.cost_schema is not None
        or program.handlers
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or program.target_schema is None
        or type(program.target_schema.get("up_to" if optional else "count")) is not int
        or FrozenMap(program.target_schema) != FrozenMap(death_counter_shuffle_target_schema(optional=optional))
        or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, expected_effects))
        or any(type(effect[marker]) is not int for effect in program.effects)
    ):
        raise ValueError("Departure counter placement requires its own death and original controlled target result")
    if guarded:
        return GUARDED_PLACEMENT_DEPENDENCIES
    return DEATH_COUNTER_SHUFFLE_DEPENDENCIES if shuffle else DEATH_COUNTER_PLACEMENT_DEPENDENCIES


def resolve_departure_shuffle(state, active_seats, effect):
    """Validate the captured owner and locate the exact current graveyard card."""
    marker = effect[DEATH_COUNTER_SHUFFLE_FIELD]
    owner = effect.get("owner")
    allowed = {
        "op", "card", "owner", DEATH_COUNTER_SHUFFLE_FIELD, "reason",
        "_replacement_selections", "_runtime_source",
    }
    if (
        set(effect) - allowed
        or type(marker) is not int
        or marker != 1
        or type(owner) is not str
        or owner not in state.players
    ):
        raise GameRuleError("A departure shuffle requires the captured owner")
    if owner not in active_seats:
        return None
    try:
        arrival = ContinuousObjectIdentity.from_dict(effect.get("card"))
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError("A departure shuffle requires the captured graveyard object") from exc
    card = state.cards.get(arrival.object_id)
    if (
        card is None
        or card.zone != "graveyard"
        or card.logical_object_id != arrival.logical_object_id
        or not card.is_card_object
    ):
        return owner, None
    if card.owner != owner:
        raise GameRuleError("The departure shuffle's current card owner changed")
    return owner, card


def death_counter_shuffle_context(source, program, event, occurrence):
    if not death_counter_shuffle_dependencies(program):
        return {}
    change = occurrence.get("card_zone_change_counter")
    if (event != "creature.dies" or occurrence.get("card") != source.ref
            or occurrence.get("from") != "battlefield" or occurrence.get("to") != "graveyard"
            or occurrence.get("card_object_identity") != source.logical_object_id
            or type(change) is not int or change != source.zone_change_counter + 1):
        raise ValueError("Departure counters require the original battlefield departure")
    snapshot = permanent_counter_snapshot(source.counters)
    if program.event_condition is not None and (
        not snapshot or tuple(occurrence.get("counter_names", ())) != tuple(sorted(snapshot))
    ):
        raise ValueError("Conditional death placement lost the source's pre-departure counters")
    placements = [{"counter": name, "amount": count} for name, count in sorted(snapshot.items())]
    if DEATH_COUNTER_PLACEMENT_FIELD in program.effects[0]:
        return {"death_counter_placements": placements}
    return {
        "death_counter_arrival": ContinuousObjectIdentity(source.object_id, f"{source.object_id}@{change}").to_dict(),
        "death_counter_placements": placements,
        "death_counter_owner": source.owner,
    }
