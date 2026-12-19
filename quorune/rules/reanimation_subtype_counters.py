"""Reanimation with conditional +1/+1 counters if the returned creature matches a subtype."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..effect_contracts import REANIMATE_OPERATION
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value

FIELD = "reanimation_subtype_counters"
VERSION = 113
TEMPLATE = "fixed-reanimation-subtype-counters-v1"
MECHANIC = "fixed-target-reanimation"
OWN_CREATURE_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "types_any": ["creature"],
    "owner_relation": "you",
    "count": 1,
}
DEPENDENCIES = (
    "zone.reanimate.fixed_target",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "counter.producer.fixed_effect",
)
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})


def reanimation_subtype_counters_effect(
    subtype: str,
    amount: int,
    *,
    counter: str = "+1/+1",
    card: str = "$target.0",
    controller: str = "$controller",
) -> dict[str, Any]:
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported reanimation subtype check: {subtype!r}")
    if type(amount) is not int or amount <= 0:
        raise ValueError("Reanimation subtype counters require a positive integer amount")
    return {
        "op": REANIMATE_OPERATION,
        "card": card,
        "controller": controller,
        "tapped": False,
        "schema_version": VERSION,
        FIELD: {
            "schema_version": 1,
            "subtype": canonical.casefold(),
            "counter": counter,
            "amount": amount,
        },
    }


def uses_reanimation_subtype_counters(effect: Any) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == REANIMATE_OPERATION
        and (FIELD in effect or effect.get("schema_version") == VERSION)
    )


def validate_reanimation_subtype_counters(effect: Mapping[str, Any], *, materialized: bool = False) -> tuple[str, str, int]:
    if (not isinstance(effect, Mapping)
            or set(effect) - _RUNTIME_FIELDS != {"op", "card", "controller", "tapped", "schema_version", FIELD}
            or effect.get("op") != REANIMATE_OPERATION
            or effect.get("tapped") is not False
            or type(effect.get("schema_version")) is not int
            or effect.get("schema_version") != VERSION):
        raise ValueError("Reanimation subtype counters descriptor is malformed")
    if not materialized and (effect.get("card") != "$target.0" or effect.get("controller") != "$controller"):
        raise ValueError("Reanimation subtype counters require the declared target and controller")
    if materialized and (
        type(effect.get("card")) is not str or not effect["card"] or effect["card"].startswith("$")
        or type(effect.get("controller")) is not str or not effect["controller"] or effect["controller"].startswith("$")
    ):
        raise ValueError("Resolved reanimation subtype counters require bound card and controller")
    marker = effect.get(FIELD)
    if (not isinstance(marker, Mapping)
            or set(marker) != {"schema_version", "subtype", "counter", "amount"}
            or type(marker.get("schema_version")) is not int or marker["schema_version"] != 1
            or type(marker.get("subtype")) is not str
            or type(marker.get("counter")) is not str or marker["counter"] not in ("+1/+1", "-1/-1")
            or type(marker.get("amount")) is not int or marker["amount"] <= 0):
        raise ValueError("Reanimation subtype counters marker is malformed")
    canonical = canonical_creature_subtype(marker["subtype"])
    if canonical is None or canonical.casefold() != marker["subtype"]:
        raise ValueError("Reanimation subtype counters require a canonical creature subtype")
    return marker["subtype"], marker["counter"], marker["amount"]


def reanimation_subtype_counters_node_capabilities(effects, target_schema) -> tuple[str, ...]:
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    if thaw_value(target_schema) != OWN_CREATURE_TARGET:
        return ()
    try:
        validate_reanimation_subtype_counters(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def apply_reanimation_subtype_counters(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> Any:
    from ..counter_placement import CounterPlacementError, place_counters_on_refs
    from ..zone_transitions import ZoneTransitionOwner

    try:
        subtype, counter_name, amount = validate_reanimation_subtype_counters(effect, materialized=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    card = host._resolve_object(actor, effect["card"], zones={"graveyard"})
    previous_counter = card.zone_change_counter
    controller = effect["controller"]
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "battlefield",
        reason=reason,
        controller=controller,
        tapped=False,
        putting_player=actor,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
    entered = (
        moved is not None
        and moved.zone == "battlefield"
        and not moved.phased_out
        and moved.zone_change_counter == previous_counter + 1
    )
    if entered:
        effective = host._effective_card_data(moved)
        _, subtypes, _ = host._type_parts(str(effective.get("type_line") or ""))
        if subtype in subtypes:
            try:
                place_counters_on_refs(
                    host,
                    actor=actor,
                    object_refs=(moved.ref,),
                    counter_name=counter_name,
                    amount=amount,
                    reason=reason,
                    source_ref=None,
                )
            except CounterPlacementError as exc:
                raise GameRuleError(str(exc)) from exc
    return moved


__all__ = [
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OWN_CREATURE_TARGET",
    "TEMPLATE",
    "VERSION",
    "apply_reanimation_subtype_counters",
    "reanimation_subtype_counters_effect",
    "reanimation_subtype_counters_node_capabilities",
    "uses_reanimation_subtype_counters",
    "validate_reanimation_subtype_counters",
]
