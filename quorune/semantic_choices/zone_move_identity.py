"""Replacement identity for a single object changing zones."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.reanimation_followup import _bottom_origin
from ..semantic_runtime import ZoneMoveIntent
from ..zone_trigger_events import ZoneTransitionKind


@dataclass(frozen=True, slots=True, kw_only=True)
class DelayedBottomDrawIntent(ZoneMoveIntent):
    origin: FrozenMap

    def __post_init__(self):
        ZoneMoveIntent.__post_init__(self)
        object.__setattr__(self, "origin", _bottom_origin(self.origin))
        if (self.expected_zones != ("battlefield",) or self.destination != "library"
                or self.new_controller is not None or self.tapped_policy != "preserve"
                or self.required_types or self.owned_only or self.controlled_only
                or not self.optional_if_missing or not self.semantic_events
                or type(self.expected_zone_change_counter) is not int or self.expected_zone_change_counter < 0
                or self.effect_entry_counters or self.library_face_down_entry or self.transformed_entry
                or self.entry_enchantment is not None or self.suspend_source is not None
                or self.transition_kind is not ZoneTransitionKind.ORDINARY or self.triggered_movement_cause is not None):
            raise ValueError("A delayed bottom move requires its original battlefield incarnation")


def validate_delayed_bottom_identity(value, validate_move):
    if not isinstance(value, Mapping) or "origin" not in value:
        raise ValueError("Missing delayed entry identity")
    fields = validate_move({key: v for key, v in value.items() if key != "origin"})
    intent = DelayedBottomDrawIntent(
        **{**fields, "expected_zones": tuple(fields["expected_zones"]),
           "required_types": tuple(fields["required_types"]), "effect_entry_counters": tuple(fields["effect_entry_counters"])},
        origin=_bottom_origin(value["origin"]),
    )
    return {**fields, "origin": dict(intent.origin)}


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
    if isinstance(intent, DelayedBottomDrawIntent):
        return "delayed_bottom_draw", {**identity, "origin": dict(intent.origin)}
    from ..rules.artifact_entry import ArtifactReturnIntent

    if isinstance(intent, ArtifactReturnIntent):
        return "artifact_entry_return", {**identity, "entry_source_ref": intent.entry_source_ref}
    from ..semantic_runtime.borg_return_intent import (
        LIBRARY_ASSIMILATION_KIND, BorgReturnIntent, LibraryAssimilationIntent,
    )

    if isinstance(intent, LibraryAssimilationIntent):
        from ..reveal_until_library_selection_model import GROUPED_RECEIPT_FIELD

        return LIBRARY_ASSIMILATION_KIND, {**identity, GROUPED_RECEIPT_FIELD: intent.receipt.to_dict()}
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
