"""Current attached restrictions on turning a battlefield object face up."""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError
from .current_ability_components import battlefield_program_sources, program_is_current_on_source


FACE_UP_ADMISSION_CAPABILITY = "attachment.restriction.attached_face_up"
FACE_UP_ADMISSION_EVENT = "permanent.face_up.admission"
FACE_UP_ADMISSION_HANDLER = "rule.permanent-face-up.attached-prohibition.v1"


def attached_face_up_prohibition_descriptor():
    return {"handler_id": FACE_UP_ADMISSION_HANDLER, "schema_version": 1,
            "event": FACE_UP_ADMISSION_EVENT}


@dataclass(frozen=True, slots=True)
class AttachedFaceUpProhibitionHandler:
    handler_id: str = FACE_UP_ADMISSION_HANDLER
    schema_version: int = 1
    family: str = "rule.attachment.face-up-prohibition"
    event: str = FACE_UP_ADMISSION_EVENT
    rule_references: tuple[str, ...] = ("101.2", "611.3b", "702.37e", "708.8")
    capability_dependencies: tuple[str, ...] = (FACE_UP_ADMISSION_CAPABILITY,)

    def validate(self, descriptor):
        if (not isinstance(descriptor, Mapping) or type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != attached_face_up_prohibition_descriptor()):
            raise SemanticNodeError("Turning face-up prohibition requires its exact current attachment rule")

    def may_affect_static_components(self, descriptor):
        return False

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()


@lru_cache(maxsize=1)
def default_face_up_admission_registry():
    return RuntimeComponentRegistry((AttachedFaceUpProhibitionHandler(),)).freeze()


def attached_face_up_is_prohibited(host, card):
    if card.zone != "battlefield" or not card.face_down:
        return False
    semantics = getattr(host, "semantics", None)
    if semantics is None or not semantics.programs_for_event(FACE_UP_ADMISSION_EVENT):
        return False
    handler = AttachedFaceUpProhibitionHandler()
    for source, record, programs, attached in battlefield_program_sources(
        host, FACE_UP_ADMISSION_EVENT, attachment_subject=card, active_controllers_only=True,
    ):
        if not attached or record is None:
            continue
        for program in programs:
            if not program_is_current_on_source(host, source, record, program):
                continue
            for descriptor in program.handlers:
                handler.validate(descriptor)
                return True
    return False
