from __future__ import annotations

"""A current source-local replacement, independent of its casting history."""

from dataclasses import dataclass, replace
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField
from ..self_graveyard_exile_model import (
    SELF_DEATH_LIBRARY_DEPENDENCIES, SELF_DEATH_LIBRARY_HANDLER, SELF_DEATH_LIBRARY_POSITION_FIELD,
    SELF_GRAVEYARD_EXILE_CAPABILITY, SELF_GRAVEYARD_EXILE_HANDLER,
    SELF_GRAVEYARD_SHUFFLE_DEPENDENCIES, SELF_GRAVEYARD_SHUFFLE_HANDLER, RevealForOwnerLibraryShuffle,
)
from .component_registry import exact_fields
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class SelfGraveyardExileHandler:
    handler_id: str = SELF_GRAVEYARD_EXILE_HANDLER
    schema_version: int = 1
    family: str = SELF_GRAVEYARD_EXILE_CAPABILITY
    event: str = 'zone.change'
    rule_references: tuple[str, ...] = ('113.6', '614.1a', '614.15', '616.1')
    capability_dependencies: tuple[str, ...] = (SELF_GRAVEYARD_EXILE_CAPABILITY,)

    def validate(self, descriptor):
        exact_fields(descriptor, {'handler_id', 'schema_version', 'event',
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD}, field='source graveyard exile')
        if (descriptor['handler_id'] != self.handler_id or type(descriptor['schema_version']) is not int
                or descriptor['schema_version'] != 1 or descriptor['event'] != self.event
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError('Source graveyard-exile identity changed')

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        self.validate(descriptor)
        if subject.destination != 'graveyard':
            return ()
        return (ReplacementEffect(
            effect_id=f'{self.handler_id}:{subject.logical_object_id}:{component_id}',
            source_id=subject.object_ref, event_kind='zone.change', replacement_class=ReplacementClass.OTHER,
            conditions={'destination': {'eq': 'graveyard'}, 'object_ref': {'eq': subject.object_ref},
                'logical_object_id': {'eq': subject.logical_object_id}},
            operations=(SetField('destination', 'exile'),),
            label=f'{subject.object_ref}: exile instead of putting this object in a graveyard'),)


@dataclass(frozen=True, slots=True)
class SelfGraveyardShuffleHandler(SelfGraveyardExileHandler):
    handler_id: str = SELF_GRAVEYARD_SHUFFLE_HANDLER
    family: str = "replacement.zone.self-graveyard-library-shuffle"
    rule_references: tuple[str, ...] = ("400.6", "614.1a", "701.20", "701.24")
    capability_dependencies: tuple[str, ...] = SELF_GRAVEYARD_SHUFFLE_DEPENDENCIES

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        self.validate(descriptor)
        if subject.destination != "graveyard":
            return ()
        obligation = RevealForOwnerLibraryShuffle(
            subject.object_id, subject.logical_object_id, subject.object_ref, subject.owner, subject.is_commander,
        )
        return (ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.logical_object_id}:{component_id}",
            source_id=subject.object_ref, event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "graveyard"}, "object_ref": {"eq": subject.object_ref},
                        "logical_object_id": {"eq": subject.logical_object_id}},
            operations=(SetField("destination", "library"), obligation),
            label=f"{subject.object_ref}: reveal and shuffle into its owner's library",
        ),)


@dataclass(frozen=True, slots=True)
class SelfDeathLibraryHandler(SelfGraveyardExileHandler):
    handler_id: str = SELF_DEATH_LIBRARY_HANDLER
    family: str = "replacement.zone.self-death-owner-library"
    rule_references: tuple[str, ...] = ("113.6", "614.1a", "614.15", "616.1", "700.4")
    capability_dependencies: tuple[str, ...] = SELF_DEATH_LIBRARY_DEPENDENCIES

    def validate(self, descriptor):
        exact_fields(descriptor, {
            "handler_id", "schema_version", "event", "position", REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
        }, field="source death library replacement")
        if (descriptor["handler_id"] != self.handler_id or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != 1 or descriptor["event"] != self.event
                or descriptor["position"] not in {"top", "bottom"}
                or descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True):
            raise SemanticNodeError("Source death library replacement identity changed")
        return descriptor["position"]

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        position = self.validate(descriptor)
        if subject.origin != "battlefield" or subject.destination != "graveyard":
            return ()
        return (ReplacementEffect(
            effect_id=f"{self.handler_id}:{subject.logical_object_id}:{component_id}",
            source_id=subject.object_ref, event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={
                "origin": {"eq": "battlefield"},
                "destination": {"eq": "graveyard"},
                "object_ref": {"eq": subject.object_ref},
                "logical_object_id": {"eq": subject.logical_object_id},
            },
            operations=(
                SetField("destination", "library"),
                SetField(SELF_DEATH_LIBRARY_POSITION_FIELD, position),
            ),
            label=f"{subject.object_ref}: put on {position} of its owner's library instead of dying",
        ),)


SELF_GRAVEYARD_REPLACEMENT_HANDLERS = frozenset({
    SELF_GRAVEYARD_EXILE_HANDLER, SELF_GRAVEYARD_SHUFFLE_HANDLER, SELF_DEATH_LIBRARY_HANDLER,
})


def prepare_commander_zone_replacements(subjects, effects):
    from ..commander_zones import commander_hand_library_replacement_effects

    operations = tuple(operation for effect in effects if effect.event_kind == "zone.change"
                       for operation in effect.operations)
    anticipated_libraries = {operation.object_id for operation in operations
                             if isinstance(operation, RevealForOwnerLibraryShuffle) and operation.is_commander}
    transitions = sum(isinstance(operation, SetField) and operation.field == "destination" for operation in operations)
    return tuple(
        effect for subject in subjects
        for effect in commander_hand_library_replacement_effects(
            replace(subject, destination="library") if subject.object_id in anticipated_libraries else subject,
            maximum_destination_changes=transitions,
        )
    )
