"""Shared read-only stack-item lookup helpers for semantic runtime modules."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .card_lookup import card_by_key_or_ref_str, card_by_oid
from .context import SemanticNodeError


def current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    """Return the currently resolving stack item matching ``stack_ref`` for ``actor``."""
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind not in allowed_kinds
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError("Stack item is not currently resolving for this actor")
            return item
    raise SemanticNodeError(f"Resolving stack item not found: {stack_ref}")


def stack_source_ids(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None
    if not src_lid and src_oid:
        source_card = host.state.cards.get(src_oid)
        if source_card is not None:
            src_lid = source_card.logical_object_id
    return (
        src_oid if isinstance(src_oid, str) and src_oid else None,
        src_lid if isinstance(src_lid, str) and src_lid else None,
    )


def is_spell_stack_item(entry: Any) -> bool:
    """Return False if ``entry`` is None or its ``kind`` contains ``'ability'``."""
    if entry is None:
        return False
    kind = str(getattr(entry, "kind", "") or "").lower()
    if "ability" in kind:
        return False
    return True


def require_current_resolving_item(sink: Any, intent: Any, message: str) -> Any:
    """Require the current top stack item to match a resolving source and actor."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(message)
    return item


def require_matching_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    """Find the highest stack item with the required ref, actor, and resolving flag."""
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def is_uncounterable(host_or_query: Any, item: Any) -> bool:
    """Return True if ``item`` or its backing card has ``cant_be_countered`` set."""
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("cant_be_countered"):
        return True
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered"):
        return True
    src_oid = getattr(item, "card_object_id", None) or getattr(item, "source_object_id", None)
    if src_oid:
        card = card_by_oid(host_or_query, str(src_oid)) or card_by_key_or_ref_str(
            host_or_query, str(src_oid)
        )
        if card is not None:
            card_ann = getattr(card, "annotations", None)
            if isinstance(card_ann, Mapping) and card_ann.get("cant_be_countered"):
                return True
    return False


__all__ = [
    "current_resolving_item",
    "is_spell_stack_item",
    "is_uncounterable",
    "require_current_resolving_item",
    "require_matching_resolving_item",
    "stack_source_ids",
]
