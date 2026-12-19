"""Noncreature-spell-cast trigger putting a collection counter on source, sacrificing at 3+ to draw and optionally fetch a Plains tapped."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_placement import CounterPlacementError, place_counters_on_refs
from ..errors import GameRuleError
from ..library_order_model import SHUFFLE_CAPABILITY
from ..library_search_model import (
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
    FixedCountedLibrarySearchTemplate,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_trigger_events import ZoneTransitionKind
from .effect_shape_walkers import nested_effects


FIELD = "noncreature_cast_collection_sacrifice"
TEMPLATE = "noncreature-cast-collection-counter-sacrifice-draw-plains-v1"
EVENT = "spell.cast"
COUNTER_NAME = "collection"
SACRIFICE_THRESHOLD = 3
CONDITION = {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}
DEPENDENCIES = (
    "counter.placement.quantity_replacement",
    "permanent.sacrifice.fixed_source",
    "zone.draw.library_to_hand",
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
    SHUFFLE_CAPABILITY,
    "effect.choice.optional_fixed",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def instruction() -> dict:
    return {"op": "choose_objects", FIELD: 1}


def plains_search_effect() -> dict:
    return FixedCountedLibrarySearchTemplate(
        1, False,
        FrozenMap({"types": ["land"], "subtypes_any": ["plains"]}),
        "battlefield", False, enters_tapped=True,
    ).effect()


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or thaw_value(FrozenMap(program.event_condition or {})) != CONDITION
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or program.handlers
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(thaw_value(FrozenMap(effect)) for effect in program.effects) != (instruction(),)
    ):
        raise ValueError("Noncreature-cast collection sacrifice requires its exact untargeted spell.cast trigger")
    return DEPENDENCIES


def bind_noncreature_cast_collection_sacrifice(host, item, effects) -> list[dict] | None:
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != EVENT
            or tuple(thaw_value(FrozenMap(effect)) for effect in effects) != (instruction(),)
            or item.controller not in host.state.players
        ):
            raise ValueError("Noncreature-cast collection sacrifice lost its original ability or committed cast event")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    source_logical = item.context.get("source_logical_object_id")
    if (
        source is None
        or source.zone != "battlefield"
        or (source_logical is not None and source.logical_object_id != source_logical)
    ):
        return []

    try:
        place_counters_on_refs(
            host,
            actor=item.controller,
            object_refs=(source.ref,),
            counter_name=COUNTER_NAME,
            amount=1,
            reason=item.label or "collection counter",
            source_ref=source.ref,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc

    live = host.state.cards.get(source.object_id)
    if (
        live is None
        or live.zone != "battlefield"
        or live.logical_object_id != source.logical_object_id
        or int(live.counters.get(COUNTER_NAME, 0)) < SACRIFICE_THRESHOLD
    ):
        return []

    host.move_card(
        live.object_id,
        "graveyard",
        reason=f"Sacrificed {live.ref} with {SACRIFICE_THRESHOLD}+ {COUNTER_NAME} counters",
        transition_kind=ZoneTransitionKind.SACRIFICE,
    )
    if host.state.cards[live.object_id].zone == "battlefield":
        return []

    return [
        {"op": "draw", "player": item.controller, "count": 1, "private": True},
        {
            "op": "offer_optional_effect",
            "player": item.controller,
            "effects": [plains_search_effect()],
        },
    ]
