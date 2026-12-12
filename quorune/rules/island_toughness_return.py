from __future__ import annotations

"""Bind a live Island count to the canonical public creature return."""

from dataclasses import replace

from ..live_battlefield_quantities import current_live_battlefield_count
from ..live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import (
    PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneSeatRelation,
)
from ..replacement.immutable import FrozenMap
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison


FIELD = "island_toughness_return_version"
CAPABILITY = "zone.return.opponent_creatures_island_toughness"
TEMPLATE = "return-opponent-creatures-live-island-toughness-v1"
MECHANICS = ("return-to-owner-hand", "fixed-public-zone-move", "fixed-public-zone-move-set")

ISLANDS = LiveBattlefieldQuantitySpec(
    "source_controller", ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=("island",)),
)


def _opposing_creatures():
    return PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        origin=PublicZoneOrigin.BATTLEFIELD,
        destination=PublicZoneDestination.OWNER_HAND,
        seat_relation=PublicZoneSeatRelation.OPPONENTS,
    )


def instruction():
    return {"op": "move_public_zone_set", "source": "$source", "set": _opposing_creatures().to_dict(), FIELD: 1}


def payload_dependencies(effect):
    if type(effect.get(FIELD)) is not int or FrozenMap(effect) != FrozenMap(instruction()):
        raise ValueError("Island-toughness return requires the exact opposing creature set and owner destination")
    return (CAPABILITY, "zone.move.fixed_public_set", "zone.change.destination_replacement",
            *ISLANDS.capability_dependencies)


def bind(host, effect, item, *, resolve_source):
    required = payload_dependencies(effect)
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or program is None
            or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None or program.handlers
            or not program.ability_id.startswith("spell:")
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(instruction()),)
            or not set(required) <= set(program.capability_dependencies)):
        raise ValueError("Island-toughness return requires its original untargeted resolving spell")
    amount = current_live_battlefield_count(host, item.controller, ISLANDS)
    spec = _opposing_creatures()
    threshold = TargetNumericCharacteristicSpec(
        TargetNumericCharacteristic.TOUGHNESS, TargetNumericComparison.AT_MOST, amount,
    )
    query = replace(spec.query, numeric_characteristic=threshold)
    return {"op": "move_public_zone_set", "source": resolve_source(effect["source"]),
            "set": replace(spec, query=query).to_dict()}
