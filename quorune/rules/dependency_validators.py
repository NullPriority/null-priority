"""Shared leaf validators for exact-declaration rule dependency checks."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap, thaw_value


def is_plain_battlefield_trigger(program: Any, event: str) -> bool:
    """Return True when a program is an untimed, costless, handlerless battlefield event."""
    return (
        (program.event, program.active_zone) == (event, "battlefield")
        and program.cost_schema is None
        and not program.handlers
        and program.trigger_limit is None
    )


def has_plain_battlefield_event(
    program: Any,
    event: str,
    event_condition: Mapping[str, Any] | None,
) -> bool:
    """Return True when a program is an untimed, handlerless battlefield event."""
    return (
        is_plain_battlefield_trigger(program, event)
        and FrozenMap(program.event_condition or {}) == FrozenMap(event_condition or {})
    )


def require_exact_trigger_effects(
    program: Any,
    event: str,
    event_condition: Mapping[str, Any] | None,
    expected_effects: Sequence[Mapping[str, Any]],
    error_message: str,
    *,
    required_coverage: Collection[str] = (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    target_schema: Mapping[str, Any] | None = None,
    trigger_limit: Mapping[str, Any] | None = None,
) -> None:
    """Fail closed unless a battlefield trigger matches its exact declaration."""
    target_matches = (
        program.target_schema is None
        if target_schema is None
        else FrozenMap(program.target_schema or {}) == FrozenMap(target_schema)
    )
    event_matches = (
        has_plain_battlefield_event(program, event, event_condition)
        if trigger_limit is None
        else (
            (program.event, program.active_zone) == (event, "battlefield")
            and FrozenMap(program.event_condition or {}) == FrozenMap(event_condition or {})
            and program.cost_schema is None
            and not program.handlers
            and thaw_value(program.trigger_limit) == trigger_limit
        )
    )
    if (
        not event_matches
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or not target_matches
        or not set(required_coverage) <= set(program.coverage)
        or tuple(FrozenMap(effect) for effect in program.effects)
        != tuple(FrozenMap(effect) for effect in expected_effects)
    ):
        raise ValueError(error_message)


def require_exact_thawed_trigger(
    program: Any,
    event: str,
    expected_condition: Mapping[str, Any],
    expected_effect: Mapping[str, Any],
    error_message: str,
) -> None:
    """Fail closed unless a battlefield trigger matches its thawed condition and single effect."""
    if (
        (program.event, program.active_zone) != (event, "battlefield")
        or program.handlers
        or program.target_schema is not None
        or program.cost_schema is not None
        or thaw_value(program.event_condition) != expected_condition
        or len(program.effects) != 1
        or type(program.effects[0].get("schema_version")) is not int
        or thaw_value(program.effects[0]) != expected_effect
    ):
        raise ValueError(error_message)


def has_prefixed_battlefield_activation(program: Any) -> bool:
    """Return True when a program is a paid, single-handler battlefield ability."""
    return (
        (program.event, program.active_zone) == ("activate", "battlefield")
        and program.ability_id.startswith("ability:")
        and len(program.handlers) == 1
        and program.cost_schema is not None
        and program.event_condition is None
        and program.trigger_limit is None
    )


def require_original_battlefield_activation(
    program: Any,
    error_message: str,
) -> Any:
    """Validate an ungranted battlefield activation and return its catalog ability."""
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (
        (program.event, program.active_zone) != ("activate", "battlefield")
        or len(program.handlers) != 1
        or program.event_condition is not None
        or program.trigger_limit is not None
        or program.provenance.get("granted_only")
    ):
        raise ValueError(error_message)
    return ActivatedAbilityCatalogHandler().validate(program.handlers[0])


def activation_matches_program(program: Any, ability: Any) -> bool:
    """Return True when an activation catalog entry matches its program key, id, and cost."""
    from ..compiler.activated_costs import activated_ability_cost

    return (
        ability.builtin_semantic_key == program.key
        and program.ability_id == f"ability:{ability.ability_id}"
        and FrozenMap(activated_ability_cost(ability)) == FrozenMap(program.cost_schema)
    )


def require_native_closed_turn_result(
    program: Any,
    shape: tuple[str, str, str],
    spec: tuple[Any, Any, Any],
    coverage: Collection[str],
    template_id: str | None,
    error_message: str,
) -> None:
    """Fail closed unless a program matches its exact native closed turn result."""
    from _quorune_rules_native import native_closed_turn_result

    if not native_closed_turn_result(program, shape, spec, coverage, template_id):
        raise ValueError(error_message)


def require_resolving_stack_node_capabilities(
    program: Any,
    node_capabilities_fn: Callable[..., tuple[str, ...]],
    error_message: str,
    *,
    forbid_cost_schema: bool = False,
    forbid_event_condition: bool = True,
) -> tuple[str, ...]:
    """Fail closed unless a handlerless resolving stack spell yields node capabilities."""
    required = node_capabilities_fn(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if (
        not required
        or (program.event, program.active_zone) != ("resolve", "stack")
        or program.handlers
        or (forbid_cost_schema and program.cost_schema is not None)
        or (forbid_event_condition and program.event_condition is not None)
    ):
        raise ValueError(error_message)
    return required


def validate_effect_field_trigger_program(
    program: Any,
    *,
    field: str,
    event: str,
    event_condition: Mapping[str, Any],
    expected_effects: Sequence[Mapping[str, Any]],
    dependencies: tuple[str, ...],
    error_message: str,
    require_none_condition: bool = False,
    require_int_field: bool = False,
    required_coverage: Collection[str] = (),
) -> tuple[str, ...]:
    """Validate an effect-field-gated untargeted battlefield trigger program."""
    from .effect_shape_walkers import nested_effects
    from .rdup_2_common import validate_trigger_program

    if not any(field in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if require_none_condition and program.event_condition is not None:
        raise ValueError(error_message)
    deps = validate_trigger_program(
        program,
        event=event,
        event_condition=event_condition,
        expected_effects=expected_effects,
        dependencies=dependencies,
        error=error_message,
    )
    if (
        (require_int_field and type(program.effects[0].get(field)) is not int)
        or (required_coverage and not set(required_coverage) <= set(program.coverage))
    ):
        raise ValueError(error_message)
    return deps
