"""Apply one persistent copy from two independently revalidated targets."""

from __future__ import annotations

from collections.abc import Mapping

from ..copy_value_types import CopySnapshot
from ..entry_results import record_persistent_copy
from ..errors import GameRuleError
from ..rules.persistent_public_copy import (
    ARTIFACT_RETAINING_COPY_VERSION, CONTROLLED_ARTIFACT_COPY_VERSION,
    is_closed_controlled_artifact_copy_program, is_closed_persistent_public_copy_program,
    persistent_public_copy_values, validate_controlled_artifact_copy_effect,
    validate_persistent_public_copy_effect,
)
from .persistent_copy import resolving_persistent_copy_item


def original_copy_permanent(host, item, ref):
    card = host._resolve_object(item.controller, ref, zones={"battlefield"})
    targets = item.context.get("target_snapshots")
    snapshot = targets.get(ref) if isinstance(targets, Mapping) else None
    if (not isinstance(snapshot, Mapping) or snapshot.get("object_id") != card.object_id
            or type(card.zone_change_counter) is not int or card.zone_change_counter < 0
            or getattr(card, "zone", "battlefield") != "battlefield"
            or getattr(card, "ref", ref) != ref
            or snapshot.get("ref", ref) != ref
            or type(snapshot.get("zone_change_counter")) is not int
            or snapshot["zone_change_counter"] != card.zone_change_counter
            or snapshot.get("logical_object_id", card.logical_object_id) != card.logical_object_id
            or card.phased_out):
        raise GameRuleError("Persistent copy requires the original target incarnation")
    return card


def _capture_targets(host, item, recipient_ref, model_ref, *, exception=None):
    recipient = original_copy_permanent(host, item, recipient_ref)
    model = original_copy_permanent(host, item, model_ref)
    if recipient.object_id == model.object_id:
        raise GameRuleError("Copy roles require distinct physical objects")
    projected = persistent_public_copy_values(host, model, recipient=recipient, exception=exception)
    try:
        snapshot = CopySnapshot(projected)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return recipient, model.ref, snapshot


def apply_controlled_artifact_copy(host, effect, *, actor, reason):
    from ..token_copy_recipes import TokenCopyExceptionSpec
    from .objects_stack_and_tokens import _commit_temporary_creature_copies

    try:
        validate_controlled_artifact_copy_effect(effect, resolved=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=("activated_ability",))
    program = host.semantics.get(item.semantic_key)
    if (item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_controlled_artifact_copy_program(program)):
        raise GameRuleError("Controlled artifact copy requires its trusted resolving activation")
    recipient_ref, model_ref = effect["recipient"], effect["model"]
    if (item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (recipient_ref, model_ref)
            or item.context.get("target_groups_current") != {"copying": [recipient_ref], "copied": [model_ref]}):
        raise GameRuleError("Controlled artifact copy requires its original revalidated target roles")
    if recipient_ref is None or model_ref is None:
        return None
    exception = (
        TokenCopyExceptionSpec(add_card_types=("artifact",))
        if effect[CONTROLLED_ARTIFACT_COPY_VERSION] == ARTIFACT_RETAINING_COPY_VERSION
        else TokenCopyExceptionSpec(remove_legendary=True)
    )
    recipient, target, snapshot = _capture_targets(
        host, item, recipient_ref, model_ref, exception=exception,
    )
    result, = _commit_temporary_creature_copies(
        host, actor, target, (recipient,), snapshot.materialize(), reason,
    )
    return result


def apply_persistent_public_copy(host, effect, *, actor, reason):
    try:
        validate_persistent_public_copy_effect(effect, resolved=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=("spell", "spell_copy"))
    program = host.semantics.get(item.semantic_key)
    if (item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_persistent_public_copy_program(program)):
        raise GameRuleError("Persistent copy requires its trusted resolving spell")
    recipient_ref, model_ref = effect["recipient"], effect["model"]
    if (item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (recipient_ref, model_ref)
            or item.context.get("target_groups_current") != {"recipient": [recipient_ref], "model": [model_ref]}):
        raise GameRuleError("Persistent copy requires its revalidated target roles in order")
    if recipient_ref is None or model_ref is None:
        return None
    recipient, target, snapshot = _capture_targets(host, item, recipient_ref, model_ref)
    record_persistent_copy(recipient, snapshot.materialize(), host=host)
    host._log(actor, "permanent.copy", f"{recipient.ref} became a copy of {target}.",
              {"source": recipient.ref, "target": target, "reason": reason},
              importance=2, changed_objects=[recipient.object_id])
    return recipient.ref
