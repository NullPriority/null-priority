"""Capture an intrinsic emblem replacement until actual battlefield admission."""

from dataclasses import dataclass

from ..rules.linked_loyalty_emblem import ENTRY_DEPENDENCIES, ENTRY_FIELD, ENTRY_HANDLER, entry_descriptor
from ..replacement_effects import ReplacementClass, ReplacementEffect, SetField
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class LinkedLoyaltyEmblemEntryHandler:
    handler_id: str = ENTRY_HANDLER
    event: str = "zone.change"
    schema_version: int = 1
    family: str = "replacement.zone.entry_state"
    capability_dependencies: tuple[str, ...] = ENTRY_DEPENDENCIES
    rule_references: tuple[str, ...] = ("109.5", "113.1", "400.7", "614.1c", "614.12")

    def validate(self, descriptor):
        if type(descriptor.get("schema_version")) is not int or dict(descriptor) != entry_descriptor():
            raise SemanticNodeError("Linked loyalty emblem requires its intrinsic entry declaration")

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        self.validate(descriptor)
        if (subject.origin == "battlefield" or subject.destination != "battlefield"
                or subject.destination_controller is None):
            return ()
        program_key, separator, index = component_id.rpartition(":")
        if not separator or not program_key or not index.isascii() or not index.isdecimal():
            raise SemanticNodeError("Linked loyalty emblem lost its original entry component")
        return (ReplacementEffect(
            effect_id=f"{ENTRY_HANDLER}:{subject.object_ref}:{component_id}", source_id=subject.object_ref,
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "battlefield"}, "origin": {"not_in": ("battlefield",)},
                        "object_ref": {"eq": subject.object_ref},
                        ENTRY_FIELD: {"eq": None}},
            operations=(SetField(ENTRY_FIELD, {"schema_version": 1, "program": program_key}),),
            label="Create the original linked exile emblem as this planeswalker enters",
        ),)
