"""Shared StackItem fixture builders for test modules."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from quorune.model import CardInstance, StackItem

if TYPE_CHECKING:
    from quorune.engine import CommanderEngine

_UNSET: Any = object()


def make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    kind: str = "spell",
    source_object_id: str | None = _UNSET,
    card_object_id: str | None = _UNSET,
    semantic_key: str | None = _UNSET,
    targets: Iterable[str] = _UNSET,
    modes: list[int] = _UNSET,
    x_value: int | None = _UNSET,
    visibility: list[str] = _UNSET,
    context: dict[str, Any] | None = _UNSET,
    mana_spent_counts: dict[str, int] | None = _UNSET,
) -> StackItem:
    """Construct a StackItem preserving exact field presence and types."""
    kwargs: dict[str, Any] = {
        "stack_id": stack_id,
        "ref": ref,
        "kind": kind,
        "controller": controller,
        "label": label,
    }
    if source_object_id is not _UNSET:
        kwargs["source_object_id"] = source_object_id
    if card_object_id is not _UNSET:
        kwargs["card_object_id"] = card_object_id
    if semantic_key is not _UNSET:
        kwargs["semantic_key"] = semantic_key
    if targets is not _UNSET:
        kwargs["targets"] = targets
    if modes is not _UNSET:
        kwargs["modes"] = modes
    if x_value is not _UNSET:
        kwargs["x_value"] = x_value
    if visibility is not _UNSET:
        kwargs["visibility"] = visibility
    if context is not _UNSET:
        kwargs["context"] = context if context is not None else {}
    if mana_spent_counts is not _UNSET:
        kwargs["mana_spent_counts"] = mana_spent_counts
    return StackItem(**kwargs)


def make_effect_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    kind: str = "spell",
    source_object_id: str | None = _UNSET,
    card_object_id: str | None = _UNSET,
    non_card_kind: str | None = None,
    x_value: int | None = _UNSET,
    effects: list[dict[str, Any]] | None = None,
    effect: Mapping[str, Any] | None = None,
    copy_effect: bool = False,
    op: str | None = None,
    effect_fields: Mapping[str, Any] | None = None,
    extra_effect: Mapping[str, Any] | None = None,
    base_context: Mapping[str, Any] | None = None,
    extra_context: Mapping[str, Any] | None = None,
    merge_extra_into_effect: bool = False,
) -> StackItem:
    """Construct a StackItem with a context['effects'] payload."""
    if effects is not None:
        effect_list: list[Any] = effects
    elif effect is not None:
        effect_list = [dict(effect) if copy_effect else effect]
    elif op is not None:
        built: dict[str, Any] = {"op": op}
        if effect_fields:
            built.update(effect_fields)
        if extra_effect:
            built.update(extra_effect)
        if merge_extra_into_effect and extra_context:
            built.update(extra_context)
        effect_list = [built]
    else:
        effect_list = []

    ctx: dict[str, Any] = dict(base_context) if base_context is not None else {}
    ctx["effects"] = effect_list
    if extra_context:
        ctx.update(extra_context)

    resolved_card_oid = card_object_id
    if non_card_kind is not None:
        src = None if source_object_id is _UNSET else source_object_id
        resolved_card_oid = None if kind == non_card_kind else src

    return make_stack_item(
        stack_id=stack_id,
        ref=ref,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=resolved_card_oid,
        x_value=x_value,
        context=ctx,
    )


def make_engine_stack_item(
    engine: CommanderEngine,
    *,
    controller: str,
    label: str,
    kind: str = "triggered_ability",
    ref: str | None = None,
    targets: Iterable[str] = _UNSET,
    source_object_id: str | None = _UNSET,
    source: CardInstance | None = _UNSET,
    card_object_id: str | None = _UNSET,
    semantic_key: str | None = _UNSET,
    include_visibility: bool = True,
    context: dict[str, Any] | None = _UNSET,
    append_to_stack: bool = False,
) -> StackItem:
    """Construct a StackItem backed by an engine's ref generator and seats."""
    item_ref = engine._next_ref("S") if ref is None else ref
    resolved_source_oid = source_object_id
    if source is not _UNSET:
        resolved_source_oid = source.object_id if source is not None else None
    item = make_stack_item(
        stack_id=engine._stable_runtime_id("stack", item_ref),
        ref=item_ref,
        kind=kind,
        controller=controller,
        label=label,
        semantic_key=semantic_key,
        visibility=list(engine.seats) if include_visibility else _UNSET,
        targets=targets,
        source_object_id=resolved_source_oid,
        card_object_id=card_object_id,
        context=context,
    )
    if append_to_stack:
        engine.state.stack.append(item)
    return item
