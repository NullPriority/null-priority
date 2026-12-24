"""Optional replacement sending an effect-caused discard to the top of its owner's library (CR 701.8, 614.15)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import thaw_value
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import SetField
from ..self_graveyard_exile_model import SELF_DEATH_LIBRARY_POSITION_FIELD
from ..zone_trigger_events import ZoneTransitionKind


EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY = "zone.discard.optional_effect_to_library_top"
EFFECT_DISCARD_LIBRARY_TOP_HANDLER = "replacement.zone.effect-discard-library-top.v1"
EFFECT_DISCARD_LIBRARY_TOP_FIELD = "effect_discard_library_top_choice"
EFFECT_DISCARD_LIBRARY_TOP_DEPENDENCIES = (
    EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY,
    "zone.change.destination_replacement",
)


def effect_discard_library_top_descriptor() -> dict[str, object]:
    return {
        "handler_id": EFFECT_DISCARD_LIBRARY_TOP_HANDLER,
        "schema_version": 1,
        "event": "zone.change",
    }


@dataclass(frozen=True, slots=True)
class EffectDiscardLibraryTopHandler:
    handler_id: str = EFFECT_DISCARD_LIBRARY_TOP_HANDLER
    schema_version: int = 1
    family: str = "replacement.zone.effect_discard_library_top"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = ("400.6", "614.1a", "614.15", "616.1", "701.8a", "701.8b", "701.8c")
    capability_dependencies: tuple[str, ...] = EFFECT_DISCARD_LIBRARY_TOP_DEPENDENCIES

    def validate(self, descriptor):
        from ..semantic_runtime.component_registry import exact_fields
        from ..semantic_runtime.context import SemanticNodeError

        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event"},
            field="effect discard library-top replacement",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
            or thaw_value(descriptor) != effect_discard_library_top_descriptor()
        ):
            raise SemanticNodeError("Effect discard library-top replacement identity changed")

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def source_replacement_effects(self, descriptor, *, source_ref, source_controller, component_id, source_context=None):
        self.validate(descriptor)
        return ()


def effect_discard_library_top_effects(
    *,
    source_ref: str,
    source_controller: str,
    component_id: str,
    subject,
) -> tuple[ReplacementEffect, ...]:
    """Emit the optional library-top vs graveyard choice only for effect-caused discards."""
    if (
        subject.origin != "hand"
        or subject.destination != "graveyard"
        or not subject.is_card_object
        or subject.transition_kind is not ZoneTransitionKind.DISCARD
        or subject.owner != source_controller
        or subject.discard_effect_origin is None
    ):
        return ()
    conditions = {
        "origin": {"eq": "hand"},
        "destination": {"eq": "graveyard"},
        "transition_kind": {"eq": ZoneTransitionKind.DISCARD.value},
        "logical_object_id": {"eq": subject.logical_object_id},
        EFFECT_DISCARD_LIBRARY_TOP_FIELD: {"eq": None},
    }
    base_id = f"{EFFECT_DISCARD_LIBRARY_TOP_HANDLER}:{source_ref}:{component_id}:{subject.logical_object_id}"
    # Generic labels avoid leaking concealed card identities before the move commits.
    return (
        ReplacementEffect(
            effect_id=f"{base_id}:library_top",
            source_id=source_ref,
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=(
                SetField(EFFECT_DISCARD_LIBRARY_TOP_FIELD, "library_top"),
                SetField("destination", "library"),
                SetField(SELF_DEATH_LIBRARY_POSITION_FIELD, "top"),
            ),
            label="Put discarded card on top of your library",
        ),
        ReplacementEffect(
            effect_id=f"{base_id}:graveyard",
            source_id=source_ref,
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=(SetField(EFFECT_DISCARD_LIBRARY_TOP_FIELD, "graveyard"),),
            label="Put discarded card into your graveyard",
        ),
    )


def collect_effect_discard_library_top_effects(host, subjects) -> tuple[ReplacementEffect, ...]:
    from ..card_program_faces import program_matches_face
    from ..semantic_runtime.self_entry_counters import program_static_component_is_applicable

    qualifying = [
        subject for subject in subjects
        if (
            subject.origin == "hand"
            and subject.destination == "graveyard"
            and subject.is_card_object
            and subject.transition_kind is ZoneTransitionKind.DISCARD
            and subject.discard_effect_origin is not None
        )
    ]
    if not qualifying:
        return ()
    owners = {subject.owner for subject in qualifying}
    handler = EffectDiscardLibraryTopHandler()
    effects: list[ReplacementEffect] = []
    for owner in sorted(owners):
        player = host.state.players.get(owner)
        if player is None or owner not in host.active_seats:
            continue
        owner_subjects = [subject for subject in qualifying if subject.owner == owner]
        for object_id in player.zones["battlefield"]:
            source = host.state.cards.get(object_id)
            if source is None or source.phased_out or source.controller != owner:
                continue
            record = host.card_record(source)
            if record is None:
                continue
            for program in host.semantics.runtime_handler_programs_for_oracle(
                record.oracle_id, active_zone="battlefield", event="zone.change",
            ):
                if (
                    not host.semantic_program_is_current_trusted(program)
                    or not program_matches_face(record, program, source)
                    or not program_static_component_is_applicable(host, program, source)
                ):
                    continue
                for index, descriptor in enumerate(program.handlers):
                    if descriptor.get("handler_id") != EFFECT_DISCARD_LIBRARY_TOP_HANDLER:
                        continue
                    handler.validate(descriptor)
                    for subject in owner_subjects:
                        effects.extend(effect_discard_library_top_effects(
                            source_ref=source.ref,
                            source_controller=source.controller,
                            component_id=f"{program.key}:{index}",
                            subject=subject,
                        ))
    return tuple(effects)
