"""Paired-kicker entry life gain bound to the committed entering spell fact."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..paired_kicker import PAIRED_KICKER_CAPABILITY, PAIRED_KICKER_PAID_FIELD, PairedKickerPaid

PAIRED_KICKER_ENTRY_LIFE_FIELD = "paired_kicker_entry_life"
PAIRED_KICKER_ENTRY_LIFE_TEMPLATE = "paired-kicker-entry-life-v1"
PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES = (PAIRED_KICKER_CAPABILITY, "life.change.effect")
_EFFECT_KEYS = frozenset({"op", "player", "delta", PAIRED_KICKER_ENTRY_LIFE_FIELD})


def paired_kicker_entry_life_effect(per_kick: int, *, player: str = "$controller") -> dict[str, Any]:
    if type(per_kick) is not int or per_kick <= 0:
        raise ValueError("Paired-kicker entry life requires a positive integer per kick")
    return {
        "op": "life",
        "player": player,
        "delta": 0,
        PAIRED_KICKER_ENTRY_LIFE_FIELD: {"schema_version": 1, "per_kick": per_kick},
    }


def validate_paired_kicker_entry_life(effect: Mapping[str, Any], *, player: str = "$controller") -> int:
    if (not isinstance(effect, Mapping) or set(effect) != _EFFECT_KEYS
            or effect.get("op") != "life"
            or effect.get("player") != player
            or type(effect.get("delta")) is not int
            or effect.get("delta") != 0):
        raise ValueError("Paired-kicker entry life descriptor is malformed")
    marker = effect.get(PAIRED_KICKER_ENTRY_LIFE_FIELD)
    if (not isinstance(marker, Mapping) or set(marker) != {"schema_version", "per_kick"}
            or type(marker.get("schema_version")) is not int or marker["schema_version"] != 1
            or type(marker.get("per_kick")) is not int or marker["per_kick"] <= 0):
        raise ValueError("Paired-kicker entry life marker is malformed")
    return marker["per_kick"]


def paired_kicker_entry_life_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or PAIRED_KICKER_ENTRY_LIFE_FIELD not in effect:
        return ()
    try:
        validate_paired_kicker_entry_life(effect)
    except (TypeError, ValueError):
        return ()
    return PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES


def needs_paired_kicker_entry_fact(host: Any, card: Any) -> bool:
    if card.zone != "stack" or PAIRED_KICKER_PAID_FIELD not in card.annotations:
        return False
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    for program in semantics.runtime_handler_programs_for_oracle(
        card.oracle_id,
        active_zone="battlefield",
        event="permanent.enter.self",
    ):
        if any(
            isinstance(effect, Mapping) and PAIRED_KICKER_ENTRY_LIFE_FIELD in effect
            for effect in getattr(program, "effects", ())
        ):
            return True
    for program in semantics.programs_for_oracle(
        card.oracle_id,
        active_zone="battlefield",
        event="permanent.enter.self",
    ):
        if any(
            isinstance(effect, Mapping) and PAIRED_KICKER_ENTRY_LIFE_FIELD in effect
            for effect in getattr(program, "effects", ())
        ):
            return True
    return False


def bind_paired_kicker_entry_life(host: Any, item: Any, effect: Mapping[str, Any]) -> Mapping[str, Any] | None:
    if not isinstance(effect, Mapping) or PAIRED_KICKER_ENTRY_LIFE_FIELD not in effect:
        return effect
    per_kick = validate_paired_kicker_entry_life(effect)
    if getattr(item, "kind", None) != "triggered_ability":
        raise ValueError("Paired-kicker entry life requires its triggered ability")
    context = getattr(item, "context", None) or {}
    raw_paid = context.get(PAIRED_KICKER_PAID_FIELD)
    if raw_paid is None:
        return None
    paid = PairedKickerPaid.from_dict(raw_paid)
    count = len(paid.selected_ordinals)
    if count <= 0:
        return None
    return {
        "op": "life",
        "player": item.controller,
        "delta": per_kick * count,
    }


__all__ = [
    "PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES",
    "PAIRED_KICKER_ENTRY_LIFE_FIELD",
    "PAIRED_KICKER_ENTRY_LIFE_TEMPLATE",
    "bind_paired_kicker_entry_life",
    "needs_paired_kicker_entry_fact",
    "paired_kicker_entry_life_effect",
    "paired_kicker_entry_life_node_capabilities",
    "validate_paired_kicker_entry_life",
]
