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
) -> None:
    """Validate ``raw_effect.get(version_key) == expected_version``."""
    if raw_effect.get(version_key) != expected_version:
        op_text = repr(op) if repr_op else op
        raise SemanticNodeError(f"{prefix} {version_key} for {op_label}{op_text}")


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
