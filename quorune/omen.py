from __future__ import annotations

"""Intrinsic Omen face identity and successful resolution."""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from .cast_face_offers import (
    CURRENT_CAST_FACE_OFFERS_VERSION,
    OMEN_CONTEXT,
    OmenResolution,
    omen_resolution_binding,
)
from .characteristic_evaluation import type_parts

if TYPE_CHECKING:
    from .model import CardInstance, StackItem


OMEN_CAPABILITY = "casting.lifecycle.omen"


class OmenCardRecord(Protocol):
    @property
    def oracle_id(self) -> str: ...

    @property
    def layout(self) -> str: ...

    @property
    def faces(self) -> tuple[Mapping[str, Any], ...]: ...


class OmenFrame(NamedTuple):
    """CR 721.2. Keep normal (right) and inset (left) independent of storage order."""

    main: Mapping[str, Any]
    text_box_inset: Mapping[str, Any]

    def selected_face(self, card: CardInstance) -> Mapping[str, Any]:
        # The cast owner marks detached views explicitly. A stale face name
        # alone must never turn a physical card outside the stack into a spell.
        spell = card.zone == "stack" or card.annotations.get("prospective_cast_face") is True
        if spell and card.active_face == self.text_box_inset["name"]:
            return self.text_box_inset
        return self.main


def omen_faces(record: OmenCardRecord) -> OmenFrame | None:
    """Return the validated normal and alternative faces of an Omen card."""
    if record.layout != "adventure":
        return None
    faces = [
        (face, type_parts(str(face.get("type_line") or "")))
        for face in record.faces
    ]
    alternatives = [(face, types) for face, (types, subtypes, _) in faces if "omen" in subtypes]
    if not alternatives:
        return None
    alternative, types = alternatives[0]
    names = [face.get("name") for face in record.faces]
    if (
        len(names) != 2 or len(alternatives) != 1 or names[0] == names[1]
        or any(type(name) is not str or not name for name in names)
        or not types.intersection({"instant", "sorcery"})
    ):
        raise ValueError("Omen requires one instant or sorcery alternative and a distinct normal face")
    normal = next(face for face in record.faces if face is not alternative)
    return OmenFrame(normal, alternative)


def _omen_oracle_id(card: CardInstance) -> str | None:
    """Identify the effective printing before any face selection or lookup."""
    from .entry_copy import COPIABLE_ORACLE_FIELD, copiable_oracle_id

    if card.face_down:
        return None
    overrides = card.annotations.get("copy_overrides")
    if overrides is None:
        overrides = card.annotations.get("token_characteristics")
    if overrides is not None and not isinstance(overrides, Mapping):
        raise ValueError("Omen copy characteristics must be a mapping")
    if overrides is not None and COPIABLE_ORACLE_FIELD not in overrides:
        # A single-faced copy can have no retained face record. Falling back
        # to the physical Dragon here would restore its overwritten Omen.
        return None
    oracle_id = copiable_oracle_id(card, overrides)
    if oracle_id.startswith(("custom-copy:", "custom-token:", "custom-emblem:")):
        return None
    return oracle_id


def copiable_omen(
    card: CardInstance, lookup: Callable[[str], OmenCardRecord],
) -> OmenFrame | None:
    """Read the dormant alternative via retained copy provenance (CR 721.2b)."""
    oracle_id = _omen_oracle_id(card)
    if oracle_id is None:
        return None
    record = lookup(oracle_id)
    if record is None or getattr(record, "oracle_id", None) != oracle_id:
        raise ValueError("Omen lookup lost the retained printing")
    return omen_faces(record)


def _bound_omen(card: CardInstance, record: OmenCardRecord) -> OmenFrame | None:
    """A caller holding only a physical printing cannot project a different copy."""
    if record.layout != "adventure":
        return None
    oracle_id = _omen_oracle_id(card)
    if oracle_id is None or getattr(record, "oracle_id", None) != oracle_id:
        return None
    return omen_faces(record)


def has_omen(card: CardInstance, lookup: Callable[[str], OmenCardRecord]) -> bool:
    """CR 721.2a asks whether the alternative exists, even while dormant."""
    return copiable_omen(card, lookup) is not None


def omen_stack_context(
    record: OmenCardRecord, card: CardInstance, *, cast_face_version: int | None,
) -> dict[str, dict[str, str | int]]:
    if cast_face_version != CURRENT_CAST_FACE_OFFERS_VERSION:
        return {}
    faces = _bound_omen(card, record)
    if faces is None or card.zone != "stack" or faces.selected_face(card) is not faces.text_box_inset:
        return {}
    return {OMEN_CONTEXT: OmenResolution(faces.text_box_inset["name"]).to_dict()}


def omen_characteristic_face(
    card: CardInstance, record: OmenCardRecord, *, cast_face_version: int | None,
) -> Mapping[str, Any] | None:
    if cast_face_version != CURRENT_CAST_FACE_OFFERS_VERSION:
        return None
    faces = _bound_omen(card, record)
    if faces is None:
        return None
    return faces.selected_face(card)


def omen_resolution_destination(item: StackItem, destination: str | None) -> str | None:
    if omen_resolution_binding(item) is not None and destination in {None, "graveyard"}:
        return "library"
    return destination
