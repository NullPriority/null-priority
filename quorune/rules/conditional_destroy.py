"""Optional targeted destruction gated by a resolution-time public target condition."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..object_predicate import ObjectQuerySpec
from .temporary_target_interactions import TargetConditionSpec

CONDITIONAL_DESTROY_FIELD = "conditional_destroy_target_state"
CONDITIONAL_DESTROY_TEMPLATE = "optional-destroy-target-creature-if-tapped-v1"
CONDITIONAL_DESTROY_CAPABILITIES = (
    "effect.choice.optional_fixed",
    "permanent.destroy.effect",
    "target.revalidate_resolution",
    "continuous.resolution.temporary_target_interactions",
)
_TARGET_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "count": 1,
}


def _tapped_creature_condition() -> dict[str, Any]:
    return TargetConditionSpec(
        queries_any=(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), tapped=True),),
    ).to_dict()


def optional_destroy_tapped_creature_effect() -> dict[str, Any]:
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [
            {
                "op": "destroy",
                "card": "$target.0",
                "target_condition": _tapped_creature_condition(),
                CONDITIONAL_DESTROY_FIELD: 1,
            }
        ],
    }


def conditional_destroy_target_schema() -> dict[str, Any]:
    return dict(_TARGET_SCHEMA)


def validate_optional_destroy_tapped_creature(effect: Mapping[str, Any]) -> None:
    if (not isinstance(effect, Mapping)
            or effect.get("op") != "offer_optional_effect"
            or effect.get("player") != "$controller"
            or set(effect) != {"op", "player", "effects"}):
        raise ValueError("Optional conditional destroy wrapper is malformed")
    children = effect.get("effects")
    if not isinstance(children, (list, tuple)) or len(children) != 1 or not isinstance(children[0], Mapping):
        raise ValueError("Optional conditional destroy requires one child effect")
    child = children[0]
    if (set(child) != {"op", "card", "target_condition", CONDITIONAL_DESTROY_FIELD}
            or child.get("op") != "destroy"
            or child.get("card") != "$target.0"
            or type(child.get(CONDITIONAL_DESTROY_FIELD)) is not int
            or child[CONDITIONAL_DESTROY_FIELD] != 1
            or child.get("target_condition") != _tapped_creature_condition()):
        raise ValueError("Optional conditional destroy child descriptor is malformed")


def conditional_destroy_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    children = effects[0].get("effects")
    if not (isinstance(children, (list, tuple)) and len(children) == 1
            and isinstance(children[0], Mapping) and CONDITIONAL_DESTROY_FIELD in children[0]):
        return ()
    if target_schema != _TARGET_SCHEMA:
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not {"fixed-optional-effect-choice", "destroy", "cr-115-targets"}.issubset(mechanics):
        return ()
    try:
        validate_optional_destroy_tapped_creature(effects[0])
    except (TypeError, ValueError):
        return ()
    return CONDITIONAL_DESTROY_CAPABILITIES


__all__ = [
    "CONDITIONAL_DESTROY_CAPABILITIES",
    "CONDITIONAL_DESTROY_FIELD",
    "CONDITIONAL_DESTROY_TEMPLATE",
    "conditional_destroy_node_capabilities",
    "conditional_destroy_target_schema",
    "optional_destroy_tapped_creature_effect",
    "validate_optional_destroy_tapped_creature",
]
