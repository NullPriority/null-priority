"""Shared state, player, version, descriptor, and player-stats helpers (Wave 26).

Extracted from ``quorune/semantic_runtime/`` modules to consolidate repeated
state-card and state-player lookups, versioned actor/source binding, catalog
descriptor validation, and player-stats mapping guards while preserving exact
runtime semantics, error types/messages, copy isolation, and return types.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .context import SemanticNodeError


def shared_resolve_state_cards(
    host_or_query: Any,
    resolve_state_fn: Callable[[Any], Any],
) -> tuple[Any, Any]:
    """Resolve runtime state and return ``(state, cards)``."""
    state = resolve_state_fn(host_or_query)
    return state, getattr(state, "cards", None) or {}


def shared_resolve_state_player(
    host_or_query: Any,
    player_id: Any,
    resolve_state_fn: Callable[[Any], Any],
) -> tuple[Any, Any]:
    """Resolve runtime state and return ``(state, pstate)`` for ``player_id``."""
    state = resolve_state_fn(host_or_query)
    players = getattr(state, "players", None) or {}
    return state, players.get(player_id)


def shared_require_version_flag(
    raw_effect: Mapping[str, Any],
    version_key: str,
    op: str,
    *,
    prefix: str = "Unsupported",
    op_label: str = "",
    repr_op: bool = False,
    expected_version: Any = 1,
    version_label: str | None = None,
) -> None:
    """Validate ``raw_effect.get(version_key) == expected_version``."""
    if raw_effect.get(version_key) != expected_version:
        op_text = repr(op) if repr_op else op
        label = version_key if version_label is None else version_label
        raise SemanticNodeError(f"{prefix} {label} for {op_label}{op_text}")


def shared_bind_versioned_actor_source(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    *,
    version_key: str,
    op: str,
    bind_fn: Callable[[Any, Any, Mapping[str, Any]], tuple[Any, Any, Any]],
    expected_version: Any = 1,
) -> tuple[Any, Any, Any]:
    """Validate ``version_key`` on ``raw_effect`` and bind actor/source fields."""
    if raw_effect.get(version_key) != expected_version:
        raise SemanticNodeError(f"Unsupported {version_key} for {op}")
    return bind_fn(host, item, raw_effect)


def shared_validate_descriptor_fields(
    descriptor: Mapping[str, Any],
    *,
    handler_id: Any,
    handler_id_msg: str,
    schema_version: Any = None,
    schema_version_msg: str | None = None,
    event: Any = None,
    event_msg: str | None = None,
    complete_card_field: str | None = None,
    complete_card_msg: str | None = None,
) -> None:
    """Validate descriptor identity, version, event, and admission fields."""
    if descriptor["handler_id"] != handler_id:
        raise SemanticNodeError(handler_id_msg)
    if schema_version_msg is not None and descriptor["schema_version"] != schema_version:
        raise SemanticNodeError(schema_version_msg)
    if event_msg is not None and descriptor["event"] != event:
        raise SemanticNodeError(event_msg)
    if complete_card_field is not None and descriptor[complete_card_field] is not True:
        raise SemanticNodeError(complete_card_msg or "")


def shared_player_stats(pstate: Any) -> Mapping[str, Any] | None:
    """Return ``pstate.stats`` if ``pstate`` is present and stats is a mapping."""
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    return stats if isinstance(stats, Mapping) else None


def shared_bind_controller_source(
    raw_effect: Mapping[str, Any],
    controller: Any,
    source_ref: Any,
) -> dict[str, Any]:
    """Return a shallow copy of ``raw_effect`` bound with ``controller`` and ``source_ref``."""
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound


def shared_bind_actor_source(
    raw_effect: Mapping[str, Any],
    actor: Any,
    source_ref: Any,
) -> dict[str, Any]:
    """Return a shallow copy of ``raw_effect`` bound with ``_actor`` and ``_source_ref``."""
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


def shared_bind_item_controller(
    raw_effect: Mapping[str, Any],
    item: Any,
) -> dict[str, Any]:
    """Return a shallow copy of ``raw_effect`` bound with ``_controller = item.controller``."""
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


def shared_plus_minus_counter_delta(card: Any) -> int:
    """Return net ``+1/+1`` minus ``-1/-1`` counter delta on ``card``."""
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return plus - minus
