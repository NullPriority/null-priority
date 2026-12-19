from __future__ import annotations

"""Pure choice vocabulary for one destruction snapshot, before coupled commit."""

from dataclasses import dataclass
from typing import Sequence

from .regeneration import RegenerationSource
from .replacement.model import AffectedObject, ReplaceableEvent, ReplacementClass, ReplacementEffect, ReplacementEventBatch
from .replacement.operations import SetField
from .umbra_armor_model import UmbraArmorProtection


DESTRUCTION_EVENT_ID_PREFIX = "destroy:"
REGENERATION_CHOICE_MARKER = ":regen-snapshot:"


def _choice_prefix(subject, prohibited):
    # Even a finite or counter choice must expire if the competing grants
    # change. Preserve the original vocabulary when there are no providers.
    if not subject.regeneration_sources:
        return subject.logical_object_id
    import hashlib
    import json

    providers = sorted(
        (item.source.object_id, item.source.logical_object_id, item.prohibits)
        for item in subject.regeneration_sources
    )
    state = [providers, subject.regeneration_shields, subject.shield_counters, prohibited]
    digest = hashlib.sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest()
    return subject.logical_object_id + REGENERATION_CHOICE_MARKER + digest


@dataclass(frozen=True, slots=True)
class DestructionReplacementSubject:
    object_id: str
    object_ref: str
    logical_object_id: str
    owner: str
    controller: str
    indestructible: bool = False
    shield_counters: int = 0
    regeneration_shields: int = 0
    regeneration_sources: tuple[RegenerationSource, ...] = ()

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (
            self.object_id, self.object_ref, self.logical_object_id, self.owner, self.controller,
        )):
            raise ValueError("Destruction replacement subject identity is malformed")
        if type(self.indestructible) is not bool:
            raise ValueError("Destruction indestructibility must be boolean")
        if any(type(value) is not int or value < 0 for value in (self.shield_counters, self.regeneration_shields)):
            raise ValueError("Destruction replacement resources must be nonnegative integers")
        if not isinstance(self.regeneration_sources, tuple) or any(
            not isinstance(item, RegenerationSource)
            or item.recipient.object_id != self.object_id
            or item.recipient.logical_object_id != self.logical_object_id
            for item in self.regeneration_sources
        ):
            raise ValueError("Malformed regeneration source snapshot")

        if len(set(self.regeneration_sources)) != len(self.regeneration_sources):
            raise ValueError("Duplicate regeneration provider")
        grants = [item.source.logical_object_id for item in self.regeneration_sources if not item.prohibits]
        if len(set(grants)) != len(grants):
            raise ValueError("Ambiguous static regeneration choice")

    @property
    def regeneration_prohibited(self) -> bool:
        return any(item.prohibits for item in self.regeneration_sources)

    def allows_regeneration(self, *, event_prohibited):
        return not event_prohibited and not self.regeneration_prohibited

    def static_replacements(self):
        """Use the same identity for presenting and recovering a selected effect."""
        if self.regeneration_prohibited:
            return {}
        return {
            "static_regeneration:" + item.source.logical_object_id: item
            for item in self.regeneration_sources
        }


@dataclass(frozen=True, slots=True)
class DestructionReplacementOptions:
    batch: ReplacementEventBatch
    effects: tuple[ReplacementEffect, ...]


def destruction_replacement_options(
    subjects: Sequence[DestructionReplacementSubject],
    protections: Sequence[UmbraArmorProtection],
    *, batch_id: str, apnap_order: Sequence[str], cause: str,
    regeneration_prohibited: bool = False,
) -> DestructionReplacementOptions:
    """Describe competing protections; this is not a mutation or commit plan."""
    if cause not in {"effect", "state_based_action"} or type(regeneration_prohibited) is not bool:
        raise ValueError("Destruction replacement cause or regeneration prohibition is malformed")
    if cause == "state_based_action" and regeneration_prohibited:
        raise ValueError("State-based destruction cannot prohibit regeneration")
    supplied = tuple(subjects)
    if any(not isinstance(subject, DestructionReplacementSubject) for subject in supplied):
        raise ValueError("Destruction replacement options require typed subjects")
    by_id = {subject.object_id: subject for subject in supplied}
    if len(by_id) != len(supplied):
        raise ValueError("Destruction replacement subjects must be distinct")
    # A single simultaneous event cannot observe two incarnations of a
    # provider, even if one of those observations is a prohibition.
    physical = {}
    logical = {}
    def check_identity(key, incarnation):
        if (physical.setdefault(key, incarnation) != incarnation
                or logical.setdefault(incarnation, key) != key):
            raise ValueError("Conflicting destruction replacement identities")

    for subject in supplied:
        identities = [(subject.object_id, subject.logical_object_id)]
        identities.extend((item.source.object_id, item.source.logical_object_id)
                          for item in subject.regeneration_sources)
        for key, incarnation in identities:
            check_identity(key, incarnation)
    protections = tuple(protections)
    if any(not isinstance(protection, UmbraArmorProtection) for protection in protections):
        raise ValueError("Destruction replacement options require typed Aura relationships")
    # The same Aura may both grant or prohibit regeneration and supply
    # Umbra armor. It must describe one snapshot across both providers.
    armor_instances = set()
    armor_relationships = {}
    for protection in protections:
        # A single Aura may have multiple instances, but cannot be
        # attached to two recipients in one destruction snapshot.
        aura = protection.aura_object_id
        relation = (protection.aura_ref, protection.aura_controller, protection.recipient_object_id)
        instance = (aura, protection.instance)
        if instance in armor_instances or armor_relationships.setdefault(aura, relation) != relation:
            raise ValueError("Ambiguous Umbra armor replacement")
        armor_instances.add(instance)
        check_identity(protection.aura_object_id, protection.aura_logical_object_id)
        check_identity(protection.recipient_object_id, protection.recipient_logical_object_id)
    events = []
    effects = []
    for subject in sorted(supplied, key=lambda value: value.object_id):
        events.append(ReplaceableEvent(
            event_id=DESTRUCTION_EVENT_ID_PREFIX + subject.logical_object_id, kind="permanent.destroy",
            affected_player=None, affected_object=AffectedObject(subject.object_id, subject.owner, subject.controller),
            payload={"object_id": subject.object_id, "logical_object_id": subject.logical_object_id,
                     "disposition": "indestructible" if subject.indestructible else "destroy",
                     "cause": cause, "clear_damage": False, "umbra_aura_object_id": None},
        ))
        condition = {"object_id": subject.object_id, "disposition": "destroy"}
        choices = []
        if subject.allows_regeneration(event_prohibited=regeneration_prohibited):
            if subject.regeneration_shields:
                choices.append(("regeneration", subject.object_id, "Regenerate " + subject.object_ref,
                                (SetField("disposition", "regeneration"),)))
            for suffix, item in sorted(subject.static_replacements().items(), key=lambda pair: pair[1].source.object_id):
                # Distinct effects must remain selectable alongside a consumable shield.
                choices.append((suffix, item.source.object_id,
                                "Regenerate " + subject.object_ref + " without using a shield",
                                (SetField("disposition", suffix),)))
        if subject.shield_counters and cause == "effect":
            choices.append(("shield", subject.object_id, "Remove a shield counter from " + subject.object_ref,
                            (SetField("disposition", "shield_counter"),)))
        for protection in protections:
            if protection.recipient_object_id != subject.object_id:
                continue
            if (protection.recipient_logical_object_id != subject.logical_object_id
                    or protection.recipient_controller != subject.controller):
                raise ValueError("Umbra armor recipient snapshot is stale")
            choices.append((f"umbra:{protection.aura_logical_object_id}:{protection.instance}",
                            protection.aura_object_id, "Use Umbra armor from " + protection.aura_ref,
                            (SetField("disposition", "umbra_armor"), SetField("clear_damage", True),
                             SetField("umbra_aura_object_id", protection.aura_object_id),
                             SetField("umbra_aura_logical_object_id", protection.aura_logical_object_id))))
        # Keep explicit destroy accounting and stale Aura validation, but
        # never expose an impossible effect to replacement ordering.
        if subject.indestructible:
            continue
        prefix = _choice_prefix(subject, regeneration_prohibited)
        for suffix, source_id, label, operations in choices:
            effects.append(ReplacementEffect(
                effect_id=prefix + ":" + suffix, source_id=source_id,
                event_kind="permanent.destroy", replacement_class=ReplacementClass.OTHER,
                conditions=condition, operations=operations, label=label,
            ))
    return DestructionReplacementOptions(
        ReplacementEventBatch(batch_id, tuple(events), tuple(apnap_order)), tuple(effects),
    )
