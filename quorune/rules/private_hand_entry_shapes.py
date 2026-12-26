from __future__ import annotations

"""Capability closure for the complete versioned private collection payload."""

from collections.abc import Mapping

from ..object_predicate import object_query_capabilities
from ..private_hand_entry_model import (
    PRIVATE_HAND_COLLECTION_CAPABILITY, PRIVATE_HAND_COLLECTION_MECHANICS,
    PRIVATE_HAND_COLLECTION_OPERATION, PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION, PRIVATE_HAND_TYPE_SLOTS_CAPABILITY,
    decode_private_hand_collection,
)

DRAW_THEN_LAND_ENTRY_TEMPLATE = "entry-draw-three-then-tapped-lands-v1"
DRAW_THEN_LAND_ENTRY_CAPABILITY = "trigger.etb.draw_three_optional_put_up_to_three_lands_tapped"


def private_hand_collection_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) not in (1, 2) or target_schema is not None
            or not set(PRIVATE_HAND_COLLECTION_MECHANICS) <= set(mechanic_ids)):
        return ()
    try:
        spec = decode_private_hand_collection(effects[-1])
    except (KeyError, TypeError, ValueError):
        return ()
    if spec.maximum == 3:
        if (len(effects) != 2 or "cr-121-drawing-a-card" not in mechanic_ids
                or effects[0] != {"op": "draw", "player": "$controller", "count": 3, "private": True}
                or type(effects[0]["count"]) is not int or effects[0]["private"] is not True):
            return ()
    elif len(effects) != 1:
        return ()
    return (PRIVATE_HAND_COLLECTION_CAPABILITY, "zone.move.fixed_private_hand_choice",
            "zone.change.destination_replacement", "attachment.aura.typed_restriction",
            *object_query_capabilities(spec.query),
            *((DRAW_THEN_LAND_ENTRY_CAPABILITY, "zone.draw.library_to_hand",
               "trigger.event.normalized_zone_change", "trigger.placement.apnap") if spec.maximum == 3 else ()),
            *((PRIVATE_HAND_TYPE_SLOTS_CAPABILITY,) if spec.one_of_each else ()))


def draw_then_land_entry_runtime_dependencies(program):
    """Keep the private three-land continuation bound to its complete original entry trigger."""
    from .effect_shape_walkers import nested_effects

    if (DRAW_THEN_LAND_ENTRY_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(effect.get("op") == PRIVATE_HAND_COLLECTION_OPERATION
                        and isinstance(selection := effect.get("selection"), Mapping)
                        and selection.get("schema_version") == PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION
                        for effect in nested_effects((program.effects, getattr(program, "handlers", ()))))):
        return ()
    required = private_hand_collection_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (DRAW_THEN_LAND_ENTRY_CAPABILITY not in required
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or not program.ability_id.startswith("trigger:") or program.event_condition is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("The draw and tapped land collection require one complete, untargeted self-entry trigger")
    return required
