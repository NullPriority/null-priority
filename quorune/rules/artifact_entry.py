"""Noncopiable artifact addition on an accepted graveyard entry."""
from dataclasses import dataclass, replace
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
from .entry_enchantment_setting import EntryEnchantmentSetting

FIELD = "resolution_entry_artifact"


@dataclass(frozen=True, slots=True)
class ArtifactSetting(EntryEnchantmentSetting):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactReturnIntent(ZoneMoveIntent):
    entry_source_ref: str

    def __post_init__(self):
        ZoneMoveIntent.__post_init__(self)
        ArtifactSetting(self.entry_source_ref)
        if (self.expected_zones != ("graveyard",) or self.destination != "battlefield"
                or self.new_controller != self.actor or self.required_types != ("creature",)
                or self.expected_zone_change_counter is None or not self.optional_if_missing
                or self.effect_entry_counters or self.transformed_entry or self.entry_enchantment
                or self.library_face_down_entry):
            raise ValueError("Artifact return requires one original graveyard creature")


def plan_entry(plan, setting):
    if plan.origin != "graveyard" or not plan.card.is_card_object:
        raise ValueError("Artifact return requires a physical card from a graveyard")
    if plan.destination != "battlefield":
        return plan
    event = plan.prepared_replacement.event
    if FIELD in event.payload:
        raise ValueError("Artifact entry already applied")
    payload = FrozenMap({**event.payload, FIELD: setting.to_dict()})
    return replace(plan, prepared_replacement=replace(plan.prepared_replacement, event=replace(event, payload=payload)))


def commit_entry(host, card, event):
    from ..continuous_effect_model import (ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
        ContinuousObjectIdentity, ContinuousOperation, Layer)
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec

    setting = ArtifactSetting.from_dict(event.payload[FIELD])
    if card.zone != "battlefield":
        raise ValueError("Artifact entry requires its resulting battlefield incarnation")
    effect = ContinuousEffect(
        effect_id=f"artifact-entry:{setting.source_ref}:{card.logical_object_id}", source_id=setting.source_ref,
        layer=Layer.TYPE, sublayer="4", timestamp=host._next_zone_timestamp(),
        operations=(ContinuousOperation("add_types", ("Artifact",), field="card_types"),),
        origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),))
    commit_continuous_effect(host.state, effect)
