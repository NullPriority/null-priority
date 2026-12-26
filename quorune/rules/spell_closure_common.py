"""Shared validators for direct single-effect resolving spell programs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD
from .effect_shape_walkers import nested_effects

_FIXED_ANY_SPELL_TARGET = {
    "zones": ["stack"],
    "categories": ["spell"],
    "source_exclusion": True,
    "count": 1,
}


def fixed_any_spell_target_schema() -> dict[str, object]:
    """Return a fresh target schema matching any other spell on the stack."""
    return {
        "zones": list(_FIXED_ANY_SPELL_TARGET["zones"]),
        "categories": list(_FIXED_ANY_SPELL_TARGET["categories"]),
        "source_exclusion": True,
        "count": 1,
    }


def is_unconditional_direct_spell_program(
    program: Any,
    *,
    check_cost_schema: bool = True,
    check_event_condition: bool = True,
) -> bool:
    """Return True for a resolving spell with no handlers and optional cost/condition checks."""
    return (
        (program.event, program.active_zone) == ("resolve", "stack")
        and program.ability_id.startswith("spell:")
        and not program.handlers
        and (not check_cost_schema or program.cost_schema is None)
        and (not check_event_condition or program.event_condition is None)
    )


def require_single_direct_spell_program(program: Any, error_message: str) -> None:
    """Require a resolving spell with one effect, no handlers, and no cost schema."""
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:")
        or len(program.effects) != 1
        or program.handlers
        or program.cost_schema is not None
    ):
        raise ValueError(error_message)


def single_direct_spell_dependencies(
    program: Any,
    *,
    matches: Callable[[Mapping[str, Any]], bool],
    dependencies: Callable[[Mapping[str, Any], Any], tuple[str, ...]],
    error_message: str,
) -> tuple[str, ...]:
    """Validate a single-effect direct spell whose event_condition is unchecked."""
    if not any(matches(effect) for effect in nested_effects((*program.effects, *program.handlers))):
        return ()
    require_single_direct_spell_program(program, error_message)
    return dependencies(program.effects[0], program.target_schema)


def counter_spell_destination_dependencies(
    effect: Any,
    target_schema: Any,
    *,
    destination: str,
    capabilities: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    """Validate the fixed any-spell counter effect targeting a single stack spell."""
    if (
        not isinstance(effect, Mapping)
        or thaw_value(effect) != {
            "op": "counter_stack_target",
            "stack": "$target.0",
            COUNTER_DESTINATION_FIELD: destination,
        }
        or not isinstance(target_schema, Mapping)
        or thaw_value(target_schema) != _FIXED_ANY_SPELL_TARGET
        or type(target_schema.get("count")) is not int
        or target_schema.get("source_exclusion") is not True
    ):
        raise ValueError(error_message)
    return capabilities


def destroy_followup_program_dependencies(
    program: Any,
    *,
    matches: Callable[[Any], bool],
    dependencies: Callable[[Any, Any], tuple[str, ...]],
    error_message: str,
) -> tuple[str, ...]:
    """Validate an unconditional single-effect direct destroy-followup spell."""
    marked = tuple(
        effect for effect in nested_effects((program.effects, program.handlers))
        if matches(effect)
    )
    if not marked:
        return ()
    if (
        len(marked) != 1
        or tuple(program.effects) != marked
        or program.handlers
        or program.cost_schema is not None
        or program.event_condition is not None
        or (program.event, program.active_zone) != ("resolve", "stack")
        or not program.ability_id.startswith("spell:")
    ):
        raise ValueError(error_message)
    return dependencies(marked[0], program.target_schema)


def destroy_followup_target_dependencies(
    effect: Any,
    target_schema: Any,
    *,
    matches: Callable[[Any], bool],
    expected_target: FrozenMap,
    descriptor_cls: type[Any],
    capabilities: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    """Validate a destroy-with-followup effect against its exact target schema."""
    if (
        not matches(effect)
        or set(effect) != {"op", "card", "followup"}
        or effect["card"] != "$target.0"
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or FrozenMap(target_schema) != expected_target
    ):
        raise ValueError(error_message)
    descriptor_cls.from_dict(effect["followup"])
    return capabilities
