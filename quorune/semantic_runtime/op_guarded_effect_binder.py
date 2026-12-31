"""Shared binder factories for op-guarded source-field stack effect wrappers."""

from __future__ import annotations

from collections.abc import Callable, Container, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

_VALID_WHEN = ("present", "not_none", "truthy")
_VALID_TARGET_ACCEPT = ("str_only", "ref_or_str")
_VALID_TARGET_GUARD = ("missing", "falsy")


@dataclass(frozen=True, slots=True)
class ContextField:
    """Declarative rule copying ``dest`` from ``item.context``."""

    dest: str
    keys: tuple[str, ...] = ()
    when: Literal["present", "not_none", "truthy"] = "present"
    coerce: Callable[[Any], Any] | None = None
    overwrite: bool = False

    def __post_init__(self) -> None:
        if self.when not in _VALID_WHEN:
            raise ValueError(f"Unsupported ContextField.when: {self.when!r}")


@dataclass(frozen=True, slots=True)
class TargetFallback:
    """Declarative fallback populating ``dest`` from ``item.targets[0]``."""

    dest: str
    accept: Literal["str_only", "ref_or_str"] = "str_only"
    guard: Literal["missing", "falsy"] = "missing"

    def __post_init__(self) -> None:
        if self.accept not in _VALID_TARGET_ACCEPT:
            raise ValueError(f"Unsupported TargetFallback.accept: {self.accept!r}")
        if self.guard not in _VALID_TARGET_GUARD:
            raise ValueError(f"Unsupported TargetFallback.guard: {self.guard!r}")


@dataclass(frozen=True, slots=True)
class OpBindRule:
    """Declarative post-source-bind rules for a single op."""

    context_fields: tuple[ContextField, ...] = ()
    copy_context_keys: tuple[str, ...] = ()
    target_fallback: TargetFallback | None = None
    defaults: Mapping[str, Any] = field(default_factory=dict)


def coerce_list_or_empty(value: Any) -> list[Any]:
    return list(value or ())


def coerce_tuple_or_empty(value: Any) -> tuple[Any, ...]:
    return tuple(value or ())


def coerce_str_or_empty(value: Any) -> str:
    return str(value or "")


def coerce_str_or_none(value: Any) -> str | None:
    return str(value) if value else None


def coerce_nonneg_int(value: Any) -> int:
    """Convert ``value`` to a non-negative ``int``, rejecting ``bool``."""
    if isinstance(value, bool):
        raise TypeError("bool is not a valid non-negative integer")
    return max(0, int(value))


def from_fields_binder(
    bind_fields: Callable[[Any, Mapping[str, Any], Any], tuple[Any, ...]],
) -> Callable[[Any, Any, Mapping[str, Any], Any], dict[str, Any]]:
    """Adapt ``bind_fields(item, raw_effect, op) -> (..., bound)`` to ``bind_base``."""

    def _bind_base(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
        op: Any,
    ) -> dict[str, Any]:
        *_, bound = bind_fields(item, raw_effect, op)
        return bound

    return _bind_base


def from_versioned_actor_source(
    version_key: str,
    bind_fn: Callable[[Any, Any, Mapping[str, Any]], Any],
    *,
    expected_version: Any = 1,
) -> Callable[[Any, Any, Mapping[str, Any], Any], dict[str, Any]]:
    """Adapt ``shared_bind_versioned_actor_source`` returning dict or ``(bound, ...)``."""

    def _bind_base(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
        op: Any,
    ) -> dict[str, Any]:
        from .context import shared_bind_versioned_actor_source

        result = shared_bind_versioned_actor_source(
            host,
            item,
            raw_effect,
            version_key=version_key,
            op=op,
            bind_fn=bind_fn,
            expected_version=expected_version,
        )
        return result[0] if isinstance(result, tuple) else result

    return _bind_base


def _apply_op_bind_rule(item: Any, bound: dict[str, Any], rule: OpBindRule) -> None:
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in rule.copy_context_keys:
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
        for cf in rule.context_fields:
            if not cf.overwrite and cf.dest in bound:
                continue
            for src_key in cf.keys or (cf.dest,):
                if src_key not in item_ctx:
                    continue
                raw_val = item_ctx[src_key]
                if cf.when == "not_none" and raw_val is None:
                    continue
                if cf.when == "truthy" and not raw_val:
                    continue
                bound[cf.dest] = cf.coerce(raw_val) if cf.coerce is not None else raw_val
                break

    tf = rule.target_fallback
    if tf is not None:
        already_set = tf.dest in bound if tf.guard == "missing" else bool(bound.get(tf.dest))
        if not already_set:
            targets = getattr(item, "targets", None) or ()
            if targets:
                first = targets[0]
                if tf.accept == "str_only":
                    if isinstance(first, str):
                        bound[tf.dest] = first
                else:
                    val = first.get("ref") if isinstance(first, Mapping) else str(first)
                    if val:
                        bound[tf.dest] = str(val)

    for key, value in rule.defaults.items():
        bound.setdefault(key, value)


def make_op_guarded_effect_binder(
    ops: Container[Any],
    bind_fields: Callable[[Any, Mapping[str, Any], Any], tuple[Any, ...]],
) -> Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]:
    """Return a binder that checks ``op in ops`` and returns the bound effect dict."""

    def _bind_effect(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        op = raw_effect.get("op")
        if op not in ops:
            return None
        *_, bound = bind_fields(item, raw_effect, op)
        return bound

    return _bind_effect


def make_op_guarded_host_effect_binder(
    ops: Container[Any],
    bind_effect: Callable[[Any, Any, Mapping[str, Any], Any], dict[str, Any]],
) -> Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]:
    """Return a binder that checks ``op in ops`` and forwards ``host, item, raw_effect, op``."""

    def _bind_effect(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        op = raw_effect.get("op")
        if op not in ops:
            return None
        return bind_effect(host, item, raw_effect, op)

    return _bind_effect


def make_op_dispatch_binder(
    handlers: Mapping[Any, Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]],
) -> Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]:
    """Return a binder that dispatches ``raw_effect.get('op')`` to a per-op handler."""

    def _bind_effect(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        handler = handlers.get(raw_effect.get("op"))
        if handler is None:
            return None
        return handler(host, item, raw_effect)

    return _bind_effect


def make_declarative_op_effect_binder(
    ops: Container[Any],
    bind_base: Callable[[Any, Any, Mapping[str, Any], Any], dict[str, Any]],
    rules: Mapping[Any, OpBindRule] | None = None,
    *,
    default_rule: OpBindRule | None = None,
    coerce_op_str: bool = False,
    post_bind: (
        Callable[[Any, Any, Mapping[str, Any], Any, dict[str, Any]], dict[str, Any] | None]
        | None
    ) = None,
) -> Callable[[Any, Any, Mapping[str, Any]], dict[str, Any] | None]:
    """Return an op-guarded binder applying declarative per-op context/target/default rules."""

    def _bind_effect(
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        op = str(raw_effect.get("op") or "") if coerce_op_str else raw_effect.get("op")
        if op not in ops:
            return None
        bound = bind_base(host, item, raw_effect, op)
        rule = default_rule
        if rules is not None and op in rules:
            rule = rules[op]
        if rule is not None:
            _apply_op_bind_rule(item, bound, rule)
        if post_bind is not None:
            return post_bind(host, item, raw_effect, op, bound)
        return bound

    return _bind_effect
