from __future__ import annotations

"""Canonical face binding for compiler-pinned runtime programs."""

from typing import Any
from dataclasses import replace
from .rules.copied_flip_faces import current_flip_copy_values
from .defined_token_faces import DEFINED_TOKEN_FACES_FIELD,defined_token_current_characteristics


def prospective_face_view(record: Any, card: Any, prospective_name: str | None) -> Any:
    """Select an existing face on an isolated view for prospective rules queries."""
    if not prospective_name or not any(str(face.get('name') or '') == prospective_name
            for face in getattr(record, 'faces', ())):
        return card
    annotations = dict(card.annotations)
    if _double_face(record):
        annotations.update(prospective_cast_face=True, prospective_dfc_name=prospective_name)
    elif getattr(record, "layout", "") == "flip":
        annotations["prospective_cast_face"] = True
    return replace(card, active_face=prospective_name, annotations=annotations)


def _double_face(record):
    from .carddb import PhysicalLayout
    return (PhysicalLayout.read(getattr(record, "layout", "")).double_faced
            and len(getattr(record, "faces", ())) == 2)


def retained_printed_flip_face(record, card):
    """Resolve the printed half for current objects, leaving explicit queries alone."""
    if (getattr(record, "layout", "") != "flip" or len(record.faces) != 2
            or getattr(card, "zone", None) is None
            or card.annotations.get("prospective_cast_face") is True):
        return None
    from .rules.copied_flip_faces import _retained_flip_status

    flipped = _retained_flip_status(card)
    if flipped is None:
        flipped = card.active_face == record.faces[1]["name"]
    return record.faces[int(flipped)]


def active_printed_face(record, card):
    """Ignore residual orientation outside play, preserving detached query choices."""
    flip = retained_printed_flip_face(record, card)
    if flip is not None:
        return flip["name"]
    if (_double_face(record) and getattr(card, "zone", None) not in {None, "stack", "battlefield"}
            and (getattr(card, "annotations", {}) or {}).get("prospective_cast_face") is not True):
        return None
    return getattr(card, "active_face", None)


def printed_face_id(record: Any, card: Any | None = None, *, face_name: str | None = None) -> str:
    """Read a printed face without applying copy overrides or door state."""
    active = face_name or active_printed_face(record, card)
    if active:
        return str(active)
    faces = getattr(record, "faces", ())
    return str(faces[0].get("name") or "front") if faces else "front"


def selected_face_id(
    record: Any,
    card: Any | None = None,
    *,
    prospective_name: str | None = None,
) -> str:
    if prospective_name:
        if getattr(record, "faces", ()):
            for face in record.faces:
                name = str(face.get("name") or "")
                if name == prospective_name:
                    return name
        elif prospective_name == str(getattr(record, "name", "")):
            return "front"
    copied_values = (getattr(card, 'annotations', {}) or {}).get('copy_overrides', {})
    if DEFINED_TOKEN_FACES_FIELD in copied_values:
        copied_values=defined_token_current_characteristics(card,copied_values)
    copied_values = current_flip_copy_values(card, copied_values)
    copied_face = copied_values.get('_copiable_face_id')
    return copied_face if copied_face else printed_face_id(record, card)


def normalized_program_face_id(record: Any, program: Any) -> str:
    face_id = str(program.provenance.get("face_id") or "").strip()
    faces = tuple(getattr(record, "faces", ()))
    if face_id == "front" and faces:
        return printed_face_id(record)
    if face_id == "back" and len(faces) == 2:
        return str(faces[1].get("name") or "back")
    return face_id or "front"


def current_shared_type_doors(card: Any):
    """Return the printed door state when its shared type line is current."""
    if card is None:
        return None
    doors = getattr(card, "shared_type_doors", None)
    overrides = (getattr(card, "annotations", {}) or {}).get("copy_overrides")
    if overrides is None:
        return doors if doors is not None and doors.printed else None
    from .shared_type_doors import SharedTypeDoors, copied_room_door_ids
    copied = copied_room_door_ids(overrides)
    if copied is None or (card.zone != "battlefield" and doors is None):
        return None
    return doors.rebind(copied) if doors is not None else SharedTypeDoors(copied, printed=False)


def controlled_unlocked_room_door_count(state, controller, public_object):
    """Count current unlocked doors of the controller's public Rooms."""
    from .shared_type_doors import shared_type_doors_enabled

    if not shared_type_doors_enabled(state):
        return None
    player = state.players.get(controller)
    if player is None or not player.in_game:
        return None
    total = 0
    for object_id in player.zones["battlefield"]:
        card = state.cards.get(object_id)
        if card is None:
            return None
        if card.zone != "battlefield" or card.controller != controller or card.phased_out or card.face_down:
            continue
        doors = current_shared_type_doors(card)
        if doors is None or not doors.unlocked:
            continue
        visible = public_object(card)
        if visible is None:
            return None
        if "room" in visible.subtypes and "enchantment" in visible.types:
            total += len(doors.unlocked)
    return total


def room_program_face_is_active(card: Any, program: Any) -> bool:
    doors = current_shared_type_doors(card)
    if doors is None:
        return True
    face = program.provenance.get("face_id")
    if face == "front":
        face = doors.faces[0]
    elif face == "back":
        face = doors.faces[1]
    return face in doors.unlocked


def program_matches_face(
    record: Any,
    program: Any,
    card: Any | None = None,
    *,
    prospective_name: str | None = None,
) -> bool:
    if current_shared_type_doors(card) is not None:
        return room_program_face_is_active(card, program)
    return normalized_program_face_id(record, program) == selected_face_id(
        record,
        card,
        prospective_name=prospective_name,
    )


__all__ = [
    "printed_face_id",
    "normalized_program_face_id",
    "program_matches_face",
    "selected_face_id",
    "prospective_face_view",
]
