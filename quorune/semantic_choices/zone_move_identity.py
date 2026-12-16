"""Replacement identity for a single object changing zones."""

from __future__ import annotations

from typing import Any

from ..semantic_runtime import ZoneMoveIntent


def zone_move_intent_identity(intent: ZoneMoveIntent) -> tuple[str, dict[str, Any]]:
    identity: dict[str, Any] = {
        "actor": intent.actor,
        "object_ref": intent.object_ref,
        "expected_zones": list(intent.expected_zones),
        "destination": intent.destination,
        "reason": intent.reason,
        "required_types": list(intent.required_types),
        "owned_only": intent.owned_only,
        "controlled_only": intent.controlled_only,
        "new_controller": intent.new_controller,
        "tapped_policy": intent.tapped_policy,
        "semantic_events": intent.semantic_events,
        "optional_if_missing": intent.optional_if_missing,
    }
    if (
        intent.expected_zone_change_counter is not None
        or intent.effect_entry_counters
    ):
        identity.update(
            {
                "expected_zone_change_counter": (
                    intent.expected_zone_change_counter
                ),
                "effect_entry_counters": [
                    counter.to_dict()
                    for counter in intent.effect_entry_counters
                ],
            }
        )
    if intent.library_face_down_entry:
        identity['cloak_entry' if intent.cloak_entry else 'manifest_entry'] = True
    from ..rules.artifact_entry import ArtifactReturnIntent

    if isinstance(intent, ArtifactReturnIntent):
        return "artifact_entry_return", {**identity, "entry_source_ref": intent.entry_source_ref}
    from ..semantic_runtime.borg_return_intent import BorgReturnIntent

    if isinstance(intent, BorgReturnIntent):
        return "borg_assimilation_return", {
            **identity,
            "linked_source": intent.linked_source.to_dict(),
            "linked_pair": intent.linked_pair,
            "entry_source_ref": intent.entry_source_ref,
        }
    from ..semantic_runtime.entry_enchantment_return_intent import EntryEnchantmentReturnIntent

    if isinstance(intent, EntryEnchantmentReturnIntent):
        return "enchantment_entry_return", {**identity, "entry_source_ref": intent.entry_source_ref}
    if intent.suspend_source is not None:
        identity["suspend_source"] = intent.suspend_source
    if intent.transformed_entry:
        identity["transformed_entry"] = True
    return "zone_move", identity
