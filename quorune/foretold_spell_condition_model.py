"""Domain schema validation for foretold-cast conditional resolution instructions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .replacement.immutable import thaw_value


FORETOLD_CAST_VERSION = 73
FORETOLD_CAST_CAPABILITY = "resolution.effect.foretold_cast_fact"
FORETOLD_CAST_MECHANIC = "fixed-foretold-cast-condition"
FORETOLD_CAST_FACT = "$context.was_foretold"


@dataclass(frozen=True, slots=True)
class ForetoldCastCondition:
    kind: str = "foretold_cast"
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "kind": self.kind}


def _contains_target_reference(value: Any) -> bool:
    if isinstance(value, str):
        return value == "$target" or value.startswith("$target.")
    if isinstance(value, Mapping):
        return any(_contains_target_reference(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_target_reference(item) for item in value)
    return False


def validate_foretold_instruction(
    effect: Mapping[str, Any],
) -> tuple[ForetoldCastCondition, tuple[Mapping[str, Any], ...]]:
    from .resolution_conditions import RESOLUTION_CONDITION_OPERATION, cast_fact_result_is_fixed

    expected = {
        "op",
        "schema_version",
        "player",
        "condition",
        "cast_fact",
        "effects",
        "mechanic_ids",
        "prefix_mechanic_ids",
    }
    if (
        not isinstance(effect, Mapping)
        or set(effect) != expected
        or effect.get("op") != RESOLUTION_CONDITION_OPERATION
        or type(effect.get("schema_version")) is not int
        or effect["schema_version"] != FORETOLD_CAST_VERSION
        or type(effect.get("player")) is not str
        or not effect["player"]
        or thaw_value(effect.get("condition")) != ForetoldCastCondition().to_dict()
        or not (type(effect.get("cast_fact")) is bool or effect.get("cast_fact") == FORETOLD_CAST_FACT)
    ):
        raise ValueError("Foretold cast condition requires its exact sealed cast fact")
    for field in ("mechanic_ids", "prefix_mechanic_ids"):
        values = effect[field]
        if (
            not isinstance(values, (list, tuple))
            or any(type(value) is not str or not value for value in values)
        ):
            raise ValueError("Foretold condition mechanics must be nonempty strings")
    nested = effect["effects"]
    if (
        not isinstance(nested, (list, tuple))
        or not 1 <= len(nested) <= 8
        or any(
            not isinstance(child, Mapping) or child.get("op") == RESOLUTION_CONDITION_OPERATION
            for child in nested
        )
    ):
        raise ValueError("Foretold condition requires a bounded nonnested effect list")
    if not effect["mechanic_ids"] or _contains_target_reference(nested) or not cast_fact_result_is_fixed(nested, effect["mechanic_ids"]):
        raise ValueError("Foretold condition requires a fixed closed nontargeted conditional result")
    return ForetoldCastCondition(), tuple(nested)
