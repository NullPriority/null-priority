"""Closed ordered damage and controller-owned mixed-zone land entry."""

from __future__ import annotations

from ..private_hand_entry_model import (
    ANNOUNCED_LAND_ENTRY_CAPABILITY,
    PRIVATE_HAND_COLLECTION_OPERATION,
    announced_land_entry_selection,
    uses_announced_land_entry_collection,
    validate_announced_land_entry_selection,
)
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from .damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS
from .effect_shape_walkers import nested_effects


TEMPLATE = "announced-x-damage-then-owned-land-collection-v1"
_DAMAGE_MECHANICS = ("declared-effect-amount", "cr-115-targets", "cr-120-damage")


def announced_land_entry_effect():
    return {"op": PRIVATE_HAND_COLLECTION_OPERATION, "player": "$controller",
            "selection": announced_land_entry_selection()}


def announced_land_entry_node_capabilities(effects, target_schema, cost_schema):
    if not any(uses_announced_land_entry_collection(effect) for effect in effects):
        return None
    if (len(effects) != 2 or cost_schema is not None or not target_schema
            or type(target_schema.get("count")) is not int
            or all(FrozenMap(target_schema) != FrozenMap(_FIXED_DAMAGE_TARGET_SCHEMAS[key])
                   for key in ("any_target", "creature"))):
        return ()
    damage, entry = effects
    expected_damage = {"op": "damage", "source": "$source", "target": "$target.0",
                       "amount": CastXAmountSpec().to_dict()}
    if FrozenMap(damage) != FrozenMap(expected_damage) or FrozenMap(entry) != FrozenMap(announced_land_entry_effect()):
        return ()
    from .capabilities import capability_dependencies_for_node

    try:
        CastXAmountSpec.from_dict(damage["amount"])
        CastXAmountSpec.from_dict(entry["selection"]["maximum"])
        validate_announced_land_entry_selection(entry["selection"], maximum=CastXAmountSpec().to_dict())
        damage_dependencies = capability_dependencies_for_node(
            effects=(damage,), target_schema=target_schema, mechanic_ids=_DAMAGE_MECHANICS,
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return tuple(sorted({*damage_dependencies, ANNOUNCED_LAND_ENTRY_CAPABILITY,
                        DECLARED_AMOUNT_CAPABILITY, "zone.move.fixed_private_hand_choice"})) if damage_dependencies else ()


def announced_land_entry_program_dependencies(program):
    if not any(uses_announced_land_entry_collection(effect)
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = announced_land_entry_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.handlers or program.event_condition is not None):
        raise ValueError("Announced land entry requires the ordered damage and land instructions of its resolving spell")
    return required


def is_closed_announced_land_entry_program(program):
    try:
        required = announced_land_entry_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
