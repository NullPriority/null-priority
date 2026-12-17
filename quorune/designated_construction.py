"""Closed construction permissions of the designated commander, never its identity."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Protocol

if TYPE_CHECKING:
    from .carddb import CardRecord


CAPABILITY = "format.commander.designated_construction"
HANDLER = "deck.construction.designated.v1"
TEMPLATE = "designated-construction-v1"


class ConstructionGrant(str, Enum):
    UNBOUNDED_MAXIMUM = "unbounded_maximum"
    LAND = "land"
    ANGEL = "angel"
    PHYREXIAN = "phyrexian"
    AURA = "aura"
    ARTIFACT_CREATURE_OR_EQUIPMENT = "artifact_creature_or_equipment"
    LARGE_CREATURE = "large_creature"
    SHARED_SPELL_COLOR = "shared_spell_color"


@dataclass(frozen=True, slots=True)
class DesignatedConstructionSpec:
    grant: ConstructionGrant

    def __post_init__(self) -> None:
        if type(self.grant) is not ConstructionGrant:
            raise ValueError("Unknown construction permission")

    def to_dict(self) -> dict[str, str]:
        return {"grant": self.grant.value}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> DesignatedConstructionSpec:
        if not isinstance(value, Mapping) or set(value) != {"grant"} or type(value["grant"]) is not str:
            raise ValueError("Malformed construction permission")
        return cls(ConstructionGrant(value["grant"]))

    def permits_off_color(self, types: set[str], subtypes: set[str], supertypes: set[str],
                          mana_value: float) -> bool:
        grant = self.grant
        if grant == ConstructionGrant.UNBOUNDED_MAXIMUM:
            return False
        if grant == ConstructionGrant.LAND:
            return "land" in types
        if "basic" in supertypes and "land" in types:
            return True
        if grant == ConstructionGrant.LARGE_CREATURE:
            return "creature" in types and mana_value >= 7
        if grant == ConstructionGrant.ARTIFACT_CREATURE_OR_EQUIPMENT:
            return {"artifact", "creature"} <= types or "equipment" in subtypes
        if grant in (ConstructionGrant.ANGEL, ConstructionGrant.PHYREXIAN, ConstructionGrant.AURA):
            return grant.value in subtypes
        return False


class CommanderColors(Protocol):
    @property
    def color_identity(self) -> tuple[str, ...]: ...


_COLOR_CHOICE = "choose a color before the game begins"


def _front_paragraphs(record: CardRecord) -> tuple[str, ...]:
    from .compiler.oracle_source_text import without_parenthetical_reminder

    front = record.faces[0] if record.faces else {}
    text = front.get("oracle_text", record.oracle_text) or ""
    return tuple(" ".join(line.casefold().split())
                 for line in without_parenthetical_reminder(text).splitlines())


def requires_pregame_color(record: CardRecord) -> bool:
    """Keep ambiguous material blocked at registration too."""
    return _COLOR_CHOICE in " ".join(_front_paragraphs(record))


def _color_paragraph(record: CardRecord) -> str:
    # A construction-only clause may lack a CDA. Never infer linkage to
    # a separate paragraph or collapse multiple choices into one binding.
    paragraphs = _front_paragraphs(record)
    choices = [line for line in paragraphs if _COLOR_CHOICE in line]
    if (len(choices) != 1 or choices[0].count(_COLOR_CHOICE) != 1
            or sum(line.count("is the chosen color") for line in paragraphs) > 1
            or any("is the chosen color" in line and line != choices[0] for line in paragraphs)):
        raise ValueError("Unexpected pregame commander color declaration")
    return choices[0]


def printed_identity(record: CommanderColors) -> frozenset[str]:
    """CR 903.4. Use original card facts, never current object characteristics.

    Preserve the database's adjudicated identity (including color CDAs).
    Supplement incomplete imports using all printed faces, including Adventure.
    """
    from .carddb import CardRecord
    from .compiler.oracle_source_text import without_parenthetical_reminder
    from .util import parse_mana_symbols

    colors = set(record.color_identity)
    if isinstance(record, CardRecord):
        def include(cost: str, text: str, indicators: Iterable[str]) -> None:
            colors.update(color for color in indicators if color in {"W", "U", "B", "R", "G"})
            # A cost and a text box are separate token streams.
            for field in (cost, without_parenthetical_reminder(text)):
                for symbol in parse_mana_symbols(field):
                    colors.update(set(symbol.split("/")).intersection("WUBRG"))

        # Compact imports concatenate named face text. Consume each complete
        # face separately so a label or a reminder cannot affect another face.
        aggregate = "\n//\n".join(
            f"{face.get('name')}: {face['oracle_text']}" for face in record.faces if face.get("oracle_text")
        )
        text = record.oracle_text or ""
        include(record.mana_cost or "", "" if text == aggregate else text,
                record.raw.get("color_indicator") or ())
        raw_faces = record.raw.get("card_faces") or ()
        for index, face in enumerate(record.faces):
            raw_face = raw_faces[index] if isinstance(raw_faces, (tuple, list)) and index < len(raw_faces) else {}
            if not isinstance(raw_face, Mapping) or not face.get("name") or raw_face.get("name") != face["name"]:
                raw_face = {}
            indicators = face.get("color_indicator") or raw_face.get("color_indicator") or ()
            include(face.get("mana_cost") or "", face.get("oracle_text") or "", indicators)
    return frozenset(colors)


def commander_identity(records: Iterable[CommanderColors]) -> frozenset[str]:
    """Combine commander identities without importing any deck-only permissions."""
    return frozenset(color for record in records for color in printed_identity(record))


@dataclass(frozen=True, slots=True)
class IdentitySnapshot:
    """Original printed colors and, for a reviewed declaration, its binding."""

    oracle_id: str
    printed: tuple[str, ...]
    designation: str | None = None
    chosen: str | None = None
    paragraph: str | None = None

    def __post_init__(self):
        if (type(self.oracle_id) is not str or not self.oracle_id
                or type(self.printed) is not tuple
                or any(type(c) is not str or c not in set("WUBRG") for c in self.printed)
                or tuple(sorted(set(self.printed))) != self.printed):
            raise ValueError("Invalid printed identity")
        if self.chosen is None and self.designation is None and self.paragraph is None:
            return
        if (type(self.designation) is not str or not self.designation.strip()
                or type(self.paragraph) is not str or _COLOR_CHOICE not in self.paragraph
                or type(self.chosen) is not str or self.chosen not in set("WUBRG")):
            raise ValueError("Invalid pregame commander color declaration")

    @property
    def color_identity(self):
        return self.printed + ((self.chosen,) if self.chosen else ())

    @classmethod
    def capture(cls, record: CardRecord):
        return cls(record.oracle_id, tuple(sorted(printed_identity(record))))

    @classmethod
    def declare(cls, record: CardRecord, designation: str, color: str):
        # Construction preview only. Recognition of this clause does not
        # authorize the card's linked ability or its runtime producer.
        if designation is None or color is None:
            raise ValueError("Unexpected pregame commander color declaration")
        return cls(record.oracle_id, cls.capture(record).printed, designation, color,
                   _color_paragraph(record))

    def reveal(self, designation: str, color: str) -> str:
        if (self.chosen is None or type(color) is not str or color != self.chosen
                or type(designation) is not str or designation != self.designation):
            raise ValueError("Mismatched pregame commander color reveal")
        return self.chosen

    def to_dict(self):
        if self.chosen is not None:
            raise ValueError("Unsupported pregame commander color producer")
        return {"oracle_id": self.oracle_id, "printed": list(self.printed)}

    @classmethod
    def from_dict(cls, data):
        # No choice producer is admitted. Reject injected declarations.
        if type(data) is not dict or set(data) != {"oracle_id", "printed"} or type(data["printed"]) is not list:
            raise ValueError("Malformed initial identity")
        return cls(data["oracle_id"], tuple(data["printed"]))


def registered_identity_version(value: object) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Invalid registered identity version")
    return value


def registered_reveals(state):
    """Verify the entire opening set, including omissions before seat filtering."""
    reveals = getattr(state, "_draft_colors", ())
    manifest = getattr(state, "_registered_reveals", ())
    if reveals == () and manifest == ():
        return ()
    from .deck import RevealedCommanderColor

    if (type(reveals) is not tuple or type(manifest) is not tuple
            or any(type(r) is not RevealedCommanderColor for r in reveals)
            or tuple((r.object_id, r.review, r.color) for r in reveals) != manifest
            or len({r.object_id for r in reveals}) != len(reveals)):
        raise ValueError("Changed commander color registration")
    return reveals


def registered_color(state, card_db, object_id: str) -> str | None:
    """Resolve the sealed choice against the current physical card across zones."""
    matches = [r for r in registered_reveals(state) if r.object_id == object_id]
    if not matches:
        return None
    card = state.cards.get(object_id)
    if card is None or len(matches) != 1:
        raise ValueError("Missing or ambiguous declared draft commander")
    reveal = matches[0]
    binding = reveal.review.declaration.binding
    return reveal.linked_color(card, card_db.by_oracle_id(binding.oracle_id), binding.paragraph)


def registered_identity(state, card_db, seat: str) -> frozenset[str] | None:
    """Undefined is distinct from an empty union (CR 903.4f)."""
    reveals = registered_reveals(state)
    registrations = state.commander_oracle_ids
    if not isinstance(registrations, Mapping):
        raise ValueError("Invalid commander registration")
    ids = registrations.get(seat, ())
    if type(ids) not in (list, tuple) or any(type(key) is not str or not key.strip() for key in ids):
        raise ValueError("Invalid commander registration")
    from .commander import physical_registration

    records = physical_registration(state, seat)
    if not ids:
        if records:
            raise ValueError("Incomplete physical commander registration")
        return None
    if records is None:
        # Historical records have no snapshot version marker.
        return commander_identity(card_db.by_oracle_id(key) for key in ids)
    if sorted(record.oracle_id for record in records) != sorted(ids):
        raise ValueError("Incomplete physical commander registration")
    colors = commander_identity(records)
    # Private draft choices live outside the generic Game Record codec.
    for reveal in reveals:
        if reveal.review.seat == seat:
            chosen = registered_color(state, card_db, reveal.object_id)
            colors = colors.union((chosen,))
    return colors
