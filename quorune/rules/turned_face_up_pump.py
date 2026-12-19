"""Event-bound temporary P/T boost when a controlled permanent turns face up."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..object_predicate import ObjectQuerySpec
from .temporary_target_interactions import TargetConditionSpec

TURNED_FACE_UP_PUMP_FIELD = "turned_face_up_creature_pump"
TURNED_FACE_UP_PUMP_TEMPLATE = "controlled-face-up-creature-pump-v1"
TURNED_FACE_UP_PUMP_MECHANIC = "cr-611-continuous-effects"
TURNED_FACE_UP_PUMP_CAPABILITIES = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "continuous.resolution.temporary_target_interactions",
)
_EFFECT_KEYS = frozenset({"op", "card", "power", "toughness", "target_condition", TURNED_FACE_UP_PUMP_FIELD})


def _creature_condition_dict() -> dict[str, Any]:
    return TargetConditionSpec(queries_any=(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),)).to_dict()


def turned_face_up_pump_effect(power: int, toughness: int) -> dict[str, Any]:
    if type(power) is not int or type(toughness) is not int or (power == 0 and toughness == 0):
        raise ValueError("A turned-face-up creature pump needs a nonzero integer P/T delta")
    return {
        "op": "modify_stats_until_end_of_turn",
        "card": "$context.card",
        "power": power,
        "toughness": toughness,
        "target_condition": _creature_condition_dict(),
        TURNED_FACE_UP_PUMP_FIELD: 1,
    }


def validate_turned_face_up_pump(effect: Mapping[str, Any]) -> tuple[int, int]:
    if (not isinstance(effect, Mapping) or set(effect) != _EFFECT_KEYS
            or effect.get("op") != "modify_stats_until_end_of_turn"
            or effect.get("card") != "$context.card"
            or type(effect.get(TURNED_FACE_UP_PUMP_FIELD)) is not int
            or effect.get(TURNED_FACE_UP_PUMP_FIELD) != 1):
        raise ValueError("Turned-face-up creature pump descriptor is malformed")
    power, toughness = effect.get("power"), effect.get("toughness")
    if type(power) is not int or type(toughness) is not int or (power == 0 and toughness == 0):
        raise ValueError("Turned-face-up creature pump needs a nonzero integer P/T delta")
    if effect.get("target_condition") != _creature_condition_dict():
        raise ValueError("Turned-face-up creature pump requires the creature target condition")
    return power, toughness


def turned_face_up_pump_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or TURNED_FACE_UP_PUMP_FIELD not in effect:
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if TURNED_FACE_UP_PUMP_MECHANIC not in mechanics:
        return ()
    try:
        validate_turned_face_up_pump(effect)
    except (TypeError, ValueError):
        return ()
    return TURNED_FACE_UP_PUMP_CAPABILITIES


def bind_turned_face_up_pump(host: Any, item: Any, effect: Mapping[str, Any]) -> Mapping[str, Any] | None:
    if not isinstance(effect, Mapping) or TURNED_FACE_UP_PUMP_FIELD not in effect:
        return effect
    power, toughness = validate_turned_face_up_pump(effect)
    context = getattr(item, "context", None) or {}
    card_ref = context.get("card")
    object_id = context.get("object_id")
    logical_id = context.get("logical_object_id")
    if not (isinstance(card_ref, str) and card_ref
            and isinstance(object_id, str) and object_id
            and isinstance(logical_id, str) and logical_id):
        raise ValueError("Turned-face-up pump trigger lost its original permanent incarnation")
    card = host.state.cards.get(object_id)
    if (card is None or card.zone != "battlefield" or card.phased_out
            or card.ref != card_ref or card.logical_object_id != logical_id):
        return None
    return {
        "op": "modify_stats_until_end_of_turn",
        "card": card.ref,
        "power": power,
        "toughness": toughness,
        "target_condition": _creature_condition_dict(),
    }


__all__ = [
    "TURNED_FACE_UP_PUMP_CAPABILITIES",
    "TURNED_FACE_UP_PUMP_FIELD",
    "TURNED_FACE_UP_PUMP_MECHANIC",
    "TURNED_FACE_UP_PUMP_TEMPLATE",
    "bind_turned_face_up_pump",
    "turned_face_up_pump_effect",
    "turned_face_up_pump_node_capabilities",
    "validate_turned_face_up_pump",
]
