"""The resolving activation and physical recipient of a persistent copy."""

from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module

from ..errors import GameRuleError

_PERSISTENT_COPY_HANDLERS: tuple[tuple[str, str, str, str], ...] = (
    ("..rules.first_main_named_copy", "is_instruction", "..rules.first_main_named_copy", "apply_named_next_turn_copy"),
    ("..rules.persistent_self_copy_trigger", "is_persistent_self_copy_trigger", ".persistent_copy_handlers", "apply_persistent_self_copy_trigger"),
    ("..rules.color_retaining_copy", "is_retained_color_upkeep_copy", ".persistent_copy_handlers", "apply_retained_color_upkeep_copy"),
    ("..rules.announced_artifact_copy", "is_announced_artifact_copy_effect", ".persistent_copy_handlers", "apply_announced_artifact_copy"),
    ("..rules.announced_graveyard_copy", "is_announced_graveyard_copy_effect", ".persistent_copy_handlers", "apply_announced_graveyard_copy"),
    ("..rules.linked_exile_copy", "is_linked_exile_copy_effect", ".persistent_copy_handlers", "apply_linked_exile_copy"),
    ("..rules.land_self_copy", "is_land_self_copy_effect", ".persistent_copy_handlers", "apply_land_self_copy"),
    ("..rules.graveyard_exile_copy", "is_graveyard_exile_copy_effect", ".persistent_copy_handlers", "apply_graveyard_exile_copy"),
    ("..rules.persistent_public_copy", "is_controlled_artifact_copy_effect", ".persistent_public_copy", "apply_controlled_artifact_copy"),
    ("..rules.persistent_public_copy", "is_persistent_public_copy_effect", ".persistent_public_copy", "apply_persistent_public_copy"),
    ("..rules.temp_self_copy_exception", "is_temp_self_copy_exception_effect", "..rules.temp_self_copy_exception", "apply_temp_self_copy_exception"),
)


def resolving_persistent_copy_item(host, effect, *, actor, kinds):
    """Authenticate the stack item independently of its original permanent."""
    context = effect.get("_runtime_source")
    if not isinstance(context, Mapping):
        raise GameRuleError("A persistent copy requires its resolving stack object")
    item = next((item for item in host.state.stack if item.ref == context.get("stack_ref")), None)
    if item is None or item.kind not in kinds or item.controller != actor:
        raise GameRuleError("A persistent copy requires its resolving stack object")
    return item


def resolving_persistent_copy_source(host, effect, *, actor, kind, allow_copy=False):
    """Keep an ability on a departed source from changing its new incarnation."""
    if effect["source"] is None:
        return None
    kinds = (kind, f"{kind}_copy") if allow_copy else (kind,)
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=kinds)
    context = effect["_runtime_source"]
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != context.get("logical_object_id")):
        return None
    if (source.ref != effect["source"] or source.object_id != context.get("object_id")
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        raise GameRuleError("The persistent copy source identity changed")
    return item, source


def persistent_copy_effect_handler(effect):
    for pred_mod, pred_attr, handler_mod, handler_attr in _PERSISTENT_COPY_HANDLERS:
        if getattr(import_module(pred_mod, __package__), pred_attr)(effect):
            return getattr(import_module(handler_mod, __package__), handler_attr)
    return None
