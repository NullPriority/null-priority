"""Choice and incarnation identity for an opponent named as a face transforms."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..card_program_faces import program_matches_face, prospective_face_view, selected_face_id
from ..continuous_effect_model import ContinuousObjectIdentity, Layer


CAPABILITY = "permanent.transform.opponent_designation"
EVENT = "permanent.transform.opponent_designation"
HANDLER = "rule.transform.opponent-designation.v1"
TEMPLATE = "as-transform-into-face-choose-opponent-v1"
ANNOTATION = "transform_opponent_designation"


def descriptor_for_face(face):
    return {"handler_id": HANDLER, "schema_version": 1, "event": EVENT, "face": face}


def validate_descriptor(descriptor):
    if (not isinstance(descriptor, Mapping) or set(descriptor) != {"handler_id", "schema_version", "event", "face"}
            or descriptor["handler_id"] != HANDLER or descriptor["event"] != EVENT
            or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != 1
            or type(descriptor["face"]) is not str or not descriptor["face"]):
        raise ValueError("Transform designation requires one exact prospective face")
    return descriptor["face"]


@dataclass(frozen=True, slots=True)
class TransformOpponentSubject:
    identity: ContinuousObjectIdentity
    reference: str
    controller: str
    previous_face: str
    next_face: str
    transform_count: int
    program_key: str
    opponents: tuple[str, ...]

    def __post_init__(self):
        texts = (self.reference, self.controller, self.previous_face, self.next_face, self.program_key)
        if (not isinstance(self.identity, ContinuousObjectIdentity)
                or any(type(value) is not str or not value for value in texts)
                or self.previous_face == self.next_face or type(self.transform_count) is not int
                or self.transform_count < 0 or not isinstance(self.opponents, (list, tuple))
                or not self.opponents or any(type(seat) is not str or not seat for seat in self.opponents)
                or self.controller in self.opponents or len(set(self.opponents)) != len(self.opponents)):
            raise ValueError("Transform opponent choice has invalid subject or options")
        object.__setattr__(self, "opponents", tuple(self.opponents))

    def to_dict(self):
        return {
            "identity": self.identity.to_dict(), "reference": self.reference, "controller": self.controller,
            "previous_face": self.previous_face, "next_face": self.next_face, "transform_count": self.transform_count,
            "program_key": self.program_key, "opponents": list(self.opponents),
        }

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {
                "identity", "reference", "controller", "previous_face", "next_face",
                "transform_count", "program_key", "opponents",
        }):
            raise ValueError("Saved transform opponent choice has a closed schema")
        return cls(**{**value, "identity": ContinuousObjectIdentity.from_dict(value["identity"])})


def _prospective_transform(host, card, faces):
    from .composition_faces import PreparedCompositionTransform

    if isinstance(faces, tuple):
        previous, destination = faces
        record = host.card_record(card)
        return record, prospective_face_view(record, card, destination), previous, destination
    if isinstance(faces, PreparedCompositionTransform) and faces.before.parts[0] != faces.after.parts[0]:
        previous_top = faces.before.parts[0].detached_card()
        next_top = faces.after.parts[0].detached_card()
        record = host.card_record(previous_top)
        if record is None:
            return None
        previous = selected_face_id(record, previous_top)
        destination = selected_face_id(record, next_top)
        return record, replace(card, permanent_composition=faces.after), previous, destination
    return None


def _current_face(card):
    if card.permanent_composition is None:
        return card.active_face
    return card.permanent_composition.parts[0].card_state.get("active_face")


def opponent_subject(host, card, faces):
    """Read the incoming face of an ordinary permanent or the top physical part."""
    prospective = _prospective_transform(host, card, faces)
    if prospective is None:
        return None
    record, view, previous, destination = prospective
    candidates = []
    for program in host.semantics.programs_for_event(EVENT):
        if (record is None or program.oracle_id != record.oracle_id or program.active_zone != "battlefield"
                or not program_matches_face(record, program, prospective_name=destination)
                or not host.semantic_program_is_current_trusted(program)):
            continue
        if len(program.handlers) != 1 or validate_descriptor(program.handlers[0]) != destination:
            raise ValueError("The prospective transform designation refers to a different face")
        candidates.append(program.key)
    if not candidates:
        return None
    keys = host._static_component_keys_at_layer(view, Layer.ABILITY)
    matched = [key for key in candidates if key in keys]
    if not matched:
        return None
    if len(matched) != 1:
        raise ValueError("A prospective face requires one original transform designation")
    opponents = tuple(seat for seat in host.apnap_order() if seat != card.controller)
    if not opponents:
        return None
    return TransformOpponentSubject(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id), card.ref, card.controller,
        previous, destination, card.transform_count, matched[0], opponents,
    )


def commit_opponent_designation(card, subject, opponent):
    if (subject.identity != ContinuousObjectIdentity(card.object_id, card.logical_object_id)
            or subject.reference != card.ref or subject.controller != card.controller
            or subject.next_face != _current_face(card) or subject.transform_count + 1 != card.transform_count
            or opponent not in subject.opponents):
        raise ValueError("The chosen opponent lost its committed transformation")
    card.annotations[ANNOTATION] = {
        "schema_version": 1, "identity": subject.identity.to_dict(),
        "face": subject.next_face, "transform_count": card.transform_count, "opponent": opponent,
    }


def current_transform_opponent(card):
    """Read a committed designation without replacing it after a control change."""
    data = card.annotations.get(ANNOTATION)
    if data is None:
        return None
    if (not isinstance(data, Mapping) or set(data) != {"schema_version", "identity", "face", "transform_count", "opponent"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or type(data["transform_count"]) is not int or data["transform_count"] < 1
            or any(type(data[key]) is not str or not data[key] for key in ("face", "opponent"))):
        raise ValueError("Committed transform designation is malformed")
    identity = ContinuousObjectIdentity.from_dict(data["identity"])
    if (card.zone != "battlefield" or card.phased_out or data["face"] != _current_face(card)
            or data["transform_count"] != card.transform_count
            or identity != ContinuousObjectIdentity(card.object_id, card.logical_object_id)):
        return None
    return data["opponent"]
