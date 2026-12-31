"""Effect actor, controller, and source-object binding helpers for semantic_runtime.

Depends only on ``.card_lookup`` and ``.context``.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .card_lookup import card_by_object_id_or_ref
from .context import SemanticNodeError


def bind_effect_player_and_source(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    *,
    card_by_oid_or_ref_fn: Callable[[Any, str], Any],
) -> tuple[str, str, str, dict[str, Any]]:
    """Resolve ``player`` (handling ``$controller``), ``_source_object_id``, and ``_source_ref``."""
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(
        raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = card_by_oid_or_ref_fn(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    return controller, source_oid, source_ref, bound


def resolve_item_controller_source_and_turn(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    *,
    resolve_state_fn: Callable[[Any], Any],
    turn_seq_fn: Callable[[Any], int],
) -> tuple[str, str, Any, str, int]:
    """Read controller, source object/card/ref, and turn sequence without copying ``raw_effect``."""
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = resolve_state_fn(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(
        getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid
    )
    turn_seq = turn_seq_fn(host)
    return controller, source_oid, source_card, source_ref, turn_seq


def require_controller_and_bind_source(
    item: Any,
    raw_effect: Mapping[str, Any],
    op: str,
    *,
    error_cls: type[Exception],
) -> tuple[str, str, dict[str, Any]]:
    """Require controller (raising ``error_cls`` if empty) and bind ``source_ref`` before copying."""
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise error_cls(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return controller, source_ref, bound


def bind_controller_source_fields(
    item: Any,
    raw_effect: Mapping[str, Any],
    op: Any,
) -> tuple[str, str, dict[str, Any]]:
    """Bind the required controller and public source before copying an effect."""
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return controller, source_ref, bound


def bind_controller_source_object_fields(
    item: Any,
    raw_effect: Mapping[str, Any],
    op: Any,
) -> tuple[str, str, str, dict[str, Any]]:
    """Read the source object identity before copying the bound effect fields."""
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return controller, source_ref, source_object_id, bound


def shared_bind_actor_source_fields(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> tuple[dict[str, Any], str, str]:
    """Copy an effect before binding its internal actor and source-object fields."""
    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller
    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref
    return bound, controller, source_ref


def bind_item_controller_first_actor_source(
    item: Any,
    bound: dict[str, Any],
    source_ref: Any = None,
) -> Any:
    """Bind ``_actor`` preferring ``item.controller`` (when non-empty str) and fill ``_source_ref``."""
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor
    if source_ref is None:
        source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref
    return actor


def bind_raw_actor_source_ref(
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect after binding ``_actor`` and direct ``_source_ref`` fallback."""
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


def bind_item_card_actor_source_ref(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect after binding ``item.controller`` and ``card_object_id`` card ref."""
    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


__all__ = [
    "bind_controller_source_fields",
    "bind_controller_source_object_fields",
    "bind_effect_player_and_source",
    "bind_item_card_actor_source_ref",
    "bind_item_controller_first_actor_source",
    "bind_raw_actor_source_ref",
    "require_controller_and_bind_source",
    "resolve_item_controller_source_and_turn",
    "shared_bind_actor_source_fields",
]
