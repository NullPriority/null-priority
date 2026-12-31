"""Immutable card catalog records, layout classifiers, and type-line helpers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from .external_entry_state_model import PERMANENT_CARD_TYPES
from .util import stable_json

SCHEMA_VERSION = 2
_PERMANENT_SPELL_TYPES = PERMANENT_CARD_TYPES - {"land"}

# Oracle choices and autocomplete must exclude the same non-card records.
_NONCARD_LAYOUTS = ("token", "double_faced_token", "emblem", "art_series", "front_card")
_NONCARD_LAYOUTS_JSON = stable_json(_NONCARD_LAYOUTS)
# Alias precedence only. Supplementary cards remain available to name choices.
_SUPPLEMENTARY_LAYOUTS = (
    "planar", "plane", "phenomenon", "scheme", "vanguard", "dungeon", "attraction", "contraption",
)
_NONDECK_LAYOUTS_JSON = stable_json((*_NONCARD_LAYOUTS, *_SUPPLEMENTARY_LAYOUTS))


@dataclass(frozen=True, slots=True)
class PrintedCardFace:
    """Canonical display values for comparing a presented face, outside game rules."""

    name: str
    mana_cost: str
    type_line: str
    rules: str
    power: str | None
    toughness: str | None
    loyalty: str | None
    defense: str | None
    colors: tuple[str, ...]
    index: int
    count: int
    layout: str = "normal"
    related: tuple[PrintedCardFace, ...] = ()

    @classmethod
    def from_view(cls, fields: dict[str, Any]) -> PrintedCardFace:
        return cls(
            fields["name"], fields["mana_cost"], fields["type_line"], fields["oracle_text"],
            fields["power"], fields["toughness"], fields["loyalty"], fields["defense"],
            tuple(fields["colors"]), fields["index"], fields["count"],
            fields.get("layout", "normal"),
            tuple(cls.from_view(other) for other in fields.get("related_faces", ())),
        )


@dataclass(frozen=True, slots=True)
class Ruling:
    oracle_id: str
    published_at: str
    source: str
    comment: str


def dungeon_card(card: CardRecord) -> bool:
    from .characteristic_evaluation import type_parts

    return (
        getattr(card, "layout", None) == "dungeon"
        or any("dungeon" in type_parts(line.partition("—")[0])[0] for line in card.type_line.split("//"))
        or any(
            "dungeon" in type_parts((face.get("type_line") or "").partition("—")[0])[0]
            for face in card.faces
        )
    )


def supplementary_card(card: CardRecord, *, allow_dungeon: bool = False) -> bool:
    """CR 108.2a. Use Oracle form data, including older exports with a generic layout."""
    from .characteristic_evaluation import type_parts

    layout = getattr(card, "layout", None)
    if not allow_dungeon and dungeon_card(card):
        return True
    if layout in _SUPPLEMENTARY_LAYOUTS and layout != "dungeon":
        return True
    lines = card.type_line.split("//")
    lines.extend(face.get("type_line") or "" for face in card.faces)
    for line in lines:
        if type_parts(line.partition("—")[0])[0].intersection({"plane", "phenomenon", "scheme", "vanguard"}):
            return True
        _, subtypes, _ = type_parts(line)
        if subtypes.intersection({"attraction", "contraption"}):
            return True
    return False


class PhysicalLayout(Enum):
    """CR 712.1 and 713.1 classify printed construction, independent of orientation."""

    NONMODAL = "transform"
    MODAL = "modal_dfc"
    MELD = "meld"
    OTHER = "other"

    @classmethod
    def read(cls, layout: str) -> PhysicalLayout:
        try:
            return cls(layout)
        except ValueError:
            return cls.OTHER

    @property
    def double_faced(self) -> bool:
        return self in (PhysicalLayout.NONMODAL, PhysicalLayout.MODAL)

    @property
    def full_or_partial_reverse(self) -> bool:
        return self.double_faced or self is PhysicalLayout.MELD


def library_uses_front(layout: str) -> bool:
    return PhysicalLayout.read(layout).full_or_partial_reverse or layout in ("adventure", "flip", "prepare")


def _oracle_type_line(value: str) -> str:
    """CR 308.3. Preserve subtype text and raw printing provenance."""
    halves = []
    for half in value.split(" // "):
        types, separator, subtypes = half.partition(" — ")
        halves.append(
            " ".join("Kindred" if token == "Tribal" else token for token in types.split(" "))
            + separator
            + subtypes
        )
    return " // ".join(halves)


def split_rules_fields(faces, type_line: str, text: str) -> tuple[str, str]:
    """Repair incomplete aggregate indexes without rewriting intact display formats."""
    lines = tuple(dict.fromkeys(face["type_line"] for face in faces if face.get("type_line")))
    if lines and all(face.get("type_line") for face in faces):
        if not set(lines).issubset(part.strip() for part in type_line.split("//")):
            type_line = " // ".join(lines)
    elif not type_line:
        type_line = " // ".join(lines)
    abilities = [face["oracle_text"] for face in faces if face.get("oracle_text")]
    offset = 0
    for ability in abilities:
        index = text.find(ability, offset)
        if index < 0:
            text = "\n".join(abilities)
            break
        offset = index + len(ability)
    return type_line, text


@dataclass(frozen=True, slots=True)
class CardRecord:
    oracle_id: str
    name: str
    mana_cost: str
    mana_value: float
    type_line: str
    oracle_text: str
    power: str | None
    toughness: str | None
    loyalty: str | None
    defense: str | None
    colors: tuple[str, ...]
    color_identity: tuple[str, ...]
    keywords: tuple[str, ...]
    produced_mana: tuple[str, ...]
    layout: str
    released_at: str
    legalities: dict[str, str]
    faces: tuple[dict[str, Any], ...]
    raw: dict[str, Any]

    def has_type(self, card_type: str) -> bool:
        # Printed membership only. Runtime changes belong to the layers.
        from .characteristic_evaluation import type_parts

        return card_type.casefold() in type_parts(self.type_line)[0]

    @property
    def is_land(self) -> bool:
        return self.has_type("land")

    @property
    def is_creature(self) -> bool:
        return self.has_type("creature")

    @property
    def is_instant(self) -> bool:
        return self.has_type("instant")

    @property
    def is_sorcery(self) -> bool:
        return self.has_type("sorcery")

    @property
    def is_permanent_spell(self) -> bool:
        from .characteristic_evaluation import type_parts

        return not _PERMANENT_SPELL_TYPES.isdisjoint(type_parts(self.type_line)[0])

    @property
    def has_haste(self) -> bool:
        return "Haste" in self.keywords

    @property
    def has_vigilance(self) -> bool:
        return "Vigilance" in self.keywords

    def presentation_face(self, index: int) -> dict[str, Any]:
        """Return full printed fields for a single face in a card viewer."""
        count = len(self.faces) or 1
        if not 0 <= index < count:
            raise IndexError("Card face is unavailable.")
        from .rules.face_characteristic_values import printed_face_colors

        shown = self.faces[index] if self.faces else self.compact()
        raw_faces = self.raw.get("card_faces") or []
        raw_face = raw_faces[index] if index < len(raw_faces) else {}
        return {
            "name": shown.get("name") or self.name,
            "type_line": shown.get("type_line") or "",
            "mana_cost": shown.get("mana_cost") or "",
            "oracle_text": shown.get("oracle_text") or "",
            "colors": printed_face_colors(shown) if self.faces else list(self.colors),
            "power": shown.get("power"),
            "toughness": shown.get("toughness"),
            "loyalty": shown.get("loyalty", raw_face.get("loyalty")),
            "defense": shown.get("defense", raw_face.get("defense")),
            "index": index,
            "count": count,
        }

    def compact(self, include_raw: bool = False) -> dict[str, Any]:
        result: dict[str, Any] = {
            "oracle_id": self.oracle_id,
            "name": self.name,
            "mana_cost": self.mana_cost,
            "mana_value": self.mana_value,
            "type_line": self.type_line,
            "oracle_text": self.oracle_text,
            "power": self.power,
            "toughness": self.toughness,
            "loyalty": self.loyalty,
            "defense": self.defense,
            "colors": list(self.colors),
            "color_identity": list(self.color_identity),
            "keywords": list(self.keywords),
            "produced_mana": list(self.produced_mana),
            "layout": self.layout,
            "released_at": self.released_at,
            "faces": list(self.faces),
        }
        if include_raw:
            result["raw"] = self.raw
        return result


__all__ = [
    "CardRecord",
    "PhysicalLayout",
    "PrintedCardFace",
    "Ruling",
    "SCHEMA_VERSION",
    "_NONCARD_LAYOUTS",
    "_NONCARD_LAYOUTS_JSON",
    "_NONDECK_LAYOUTS_JSON",
    "_PERMANENT_SPELL_TYPES",
    "_SUPPLEMENTARY_LAYOUTS",
    "_oracle_type_line",
    "dungeon_card",
    "library_uses_front",
    "split_rules_fields",
    "supplementary_card",
]
