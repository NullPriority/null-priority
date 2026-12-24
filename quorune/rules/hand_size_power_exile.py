from __future__ import annotations

"""Bind a live controller hand count to canonical battlefield creature exile."""

from dataclasses import replace
from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import (
    PUBLIC_NEGATIVE_POWER_EXILE_VERSION,
    PublicZoneDestination,
    PublicZoneMoveSetSpec,
    PublicZoneOrigin,
    PublicZoneSeatRelation,
)
from ..replacement.immutable import FrozenMap
from ..target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericCharacteristicSpec,
    TargetNumericComparison,
)


FIELD = "hand_size_power_exile"
GREATER_THAN = "greater_than"
LESS_THAN = "less_than"
COMPARISONS = frozenset({GREATER_THAN, LESS_THAN})
GREATER_TEMPLATE = "exile-creatures-power-greater-than-hand-size-v1"
LESS_TEMPLATE = "exile-creatures-power-less-than-hand-size-v1"
MECHANICS = ("exile", "fixed-public-zone-move", "fixed-public-zone-move-set")
DEPENDENCIES = ("zone.move.fixed_public_set", "zone.change.destination_replacement")


def _all_creatures() -> PublicZoneMoveSetSpec:
    return PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        origin=PublicZoneOrigin.BATTLEFIELD,
        destination=PublicZoneDestination.EXILE,
        seat_relation=PublicZoneSeatRelation.ANY,
    )


def instruction(comparison: str) -> dict:
    if comparison not in COMPARISONS:
        raise ValueError("Hand-size power exile comparison must be greater_than or less_than")
    return {
        "op": "move_public_zone_set",
        "source": "$source",
        "set": _all_creatures().to_dict(),
        FIELD: {"schema_version": 1, "comparison": comparison},
    }


def _comparison_from_effect(effect: Mapping) -> str:
    spec = effect.get(FIELD)
    if (not isinstance(spec, Mapping) or set(spec) != {"schema_version", "comparison"}
            or type(spec["schema_version"]) is not int or spec["schema_version"] != 1
            or type(spec["comparison"]) is not str or spec["comparison"] not in COMPARISONS):
        raise ValueError("Hand-size power exile requires a closed version-1 comparison")
    comparison = spec["comparison"]
    if FrozenMap(effect) != FrozenMap(instruction(comparison)):
        raise ValueError("Hand-size power exile requires the exact untargeted battlefield creature exile set")
    return comparison


def payload_dependencies(effect: Mapping) -> tuple[str, ...]:
    _comparison_from_effect(effect)
    return DEPENDENCIES


def _program_authorizes_effect(program, effect: Mapping) -> bool:
    expected = FrozenMap(effect)
    if program.target_schema is None:
        return tuple(map(FrozenMap, program.effects)) == (expected,)
    if program.effects or not isinstance(program.target_schema, Mapping):
        return False
    modes = program.target_schema.get("modes")
    if not isinstance(modes, Mapping):
        return False
    for mode in modes.values():
        if not isinstance(mode, Mapping):
            continue
        mode_effects = mode.get("effects")
        if isinstance(mode_effects, (list, tuple)) and tuple(map(FrozenMap, mode_effects)) == (expected,):
            return True
    return False


def bind(host, effect: Mapping, item, *, resolve_source):
    comparison = _comparison_from_effect(effect)
    required = payload_dependencies(effect)
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or program is None
            or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None
            or program.event_condition is not None or program.handlers
            or not program.ability_id.startswith("spell:")
            or not _program_authorizes_effect(program, effect)
            or not set(required) <= set(program.capability_dependencies)):
        raise ValueError("Hand-size power exile requires its original resolving spell")
    player = host.state.players.get(item.controller)
    if player is None or "hand" not in player.zones:
        raise ValueError("Controller hand count is unavailable")
    hand_count = len(player.zones["hand"])
    base = _all_creatures()
    if comparison == GREATER_THAN:
        threshold = TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, hand_count + 1,
        )
        bound_spec = replace(base, query=replace(base.query, numeric_characteristic=threshold))
    elif hand_count == 0:
        bound_spec = replace(base, schema_version=PUBLIC_NEGATIVE_POWER_EXILE_VERSION)
    else:
        threshold = TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_MOST, hand_count - 1,
        )
        bound_spec = replace(base, query=replace(base.query, numeric_characteristic=threshold))
    return {
        "op": "move_public_zone_set",
        "source": resolve_source(effect["source"]),
        "set": bound_spec.to_dict(),
    }
