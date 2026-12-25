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


def require_int(
    value: Any,
    label: str,
    *,
    error_cls: type[Exception] = ValueError,
    noun: str = "an integer",
    include_repr: bool = False,
    minimum: int | None = None,
) -> int:
    """Validate that value is an exact int (excluding bool) and optional lower bound."""
    if type(value) is not int:
        detail = f", got {value!r}" if include_repr else ""
        raise error_cls(f"{label} must be {noun}{detail}")
    if minimum is not None and value < minimum:
        raise error_cls(f"{label} must be >= {minimum}, got {value}")
    return value


def is_creature_mapping(
    obj: Mapping[str, Any],
    *,
    flag_is_authoritative: bool = False,
    types_key: str = "types",
    types_before_type_line: bool = True,
    types_authoritative: bool = False,
    strip_types: bool = True,
) -> bool:
    """Return True when a card/object mapping represents a creature."""
    flag = obj.get("is_creature")
    if flag_is_authoritative:
        if flag is not None:
            return bool(flag)
    elif flag is True:
        return True

    def _has_creature_type() -> bool | None:
        raw_types = obj.get(types_key)
        if types_authoritative:
            if not isinstance(raw_types, (list, tuple, set)) or not raw_types:
                return None
        elif raw_types is None:
            return None
        matched = any(
            (str(t).strip() if strip_types else str(t)).casefold() == "creature"
            for t in raw_types
        )
        return matched if types_authoritative else (True if matched else None)

    def _type_line_has_creature() -> bool:
        return "creature" in str(obj.get("type_line", "")).casefold()

    if types_before_type_line:
        found = _has_creature_type()
        return _type_line_has_creature() if found is None else found
    return _type_line_has_creature() or bool(_has_creature_type())


def card_mana_value_from_host(
    host: Any,
    card: Any,
    *,
    fallback_cmc: bool = False,
    fallback_record: bool = False,
    fallback_card_attrs: tuple[str, ...] = (),
    clamp_nonneg: bool = False,
    ignore_parse_errors: bool = False,
    numeric_only: bool = False,
    strict_nonneg_int: bool = False,
    strict_optional: bool = False,
    guard_host: bool = False,
    error_message: str | None = None,
) -> int | None:
    """Resolve a card's mana value from a host's effective card data with explicit fallback modes."""
    if strict_nonneg_int:
        if not guard_host or (host is not None and hasattr(host, "_effective_card_data")):
            try:
                mv = host._effective_card_data(card).get("mana_value")
                if type(mv) is int and mv >= 0:
                    return mv
            except Exception:
                if not guard_host:
                    raise
        for attr in fallback_card_attrs:
            val = getattr(card, attr, None)
            if type(val) is int and val >= 0:
                return val
        return 0
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if numeric_only:
        for key in ("mana_value", "cmc") if fallback_cmc else ("mana_value",):
            candidate = data.get(key)
            if isinstance(candidate, (int, float)):
                return int(candidate)
        for attr in fallback_card_attrs:
            candidate = getattr(card, attr, None)
            if type(candidate) in (int, float):
                return int(candidate)
        return 0
    if mv is None and fallback_cmc:
        mv = data.get("cmc")
    if error_message is not None:
        if type(mv) is bool or not isinstance(mv, (int, float)) or mv < 0:
            raise ValueError(error_message)
        return int(mv)
    if strict_optional:
        if isinstance(mv, bool) or mv is None:
            return None
        if isinstance(mv, int):
            return mv
        if isinstance(mv, float) and mv.is_integer():
            return int(mv)
        return None
    if mv is None:
        if not fallback_record:
            return 0
        mv = getattr(host.card_record(card), "mana_value", 0) or 0
    try:
        result = int(mv)
    except (TypeError, ValueError):
        if ignore_parse_errors:
            return 0
        raise
    return max(0, result) if clamp_nonneg else result


def card_mana_value_from_mapping(
    card: Mapping[str, Any] | None,
    *,
    allow_none: bool = False,
    clamp_nonneg: bool = False,
    missing_error: str | None = None,
    invalid_error: str | None = None,
) -> int | None:
    """Resolve a card's mana value from a card mapping with optional strict validation."""
    if card is None:
        if allow_none:
            return None
        raise ValueError(missing_error or "card mapping is missing mana_value")
    if "mana_value" in card:
        mv = card["mana_value"]
        if invalid_error is not None and (
            isinstance(mv, bool) or not isinstance(mv, (int, float)) or mv < 0
        ):
            raise ValueError(invalid_error)
        result = int(mv)
        return max(0, result) if clamp_nonneg else result
    if missing_error is not None:
        raise ValueError(missing_error)
    return 0
