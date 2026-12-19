from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import difflib
import hashlib
import json
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from enum import Enum
from itertools import product
from pathlib import Path
from typing import Any, Mapping, Iterable, Iterator, Sequence

from .card_printing import english_printing_aliases
from .characteristic_read_frames import characteristic_card_row_cache
from .external_entry_state_model import PERMANENT_CARD_TYPES
from .native_rules import native as _native
from .prototype_model import PrototypeSpec
from .util import iter_jsonl, normalize_card_name, stable_json, truncate

SCHEMA_VERSION = 2
_PERMANENT_SPELL_TYPES = PERMANENT_CARD_TYPES - {"land"}


def _image_prefix_bounds(oracle_id_or_prefix: str) -> tuple[tuple[str, str], ...]:
    prefix = oracle_id_or_prefix[:4]
    if len(prefix) < 4 or any(char not in "0123456789abcdefABCDEF-" for char in prefix):
        return ()
    cases = [(char.lower(), char.upper()) if char.isalpha() else (char,) for char in prefix]
    variants = ("".join(characters) for characters in product(*cases))
    return tuple((variant, variant[:-1] + chr(ord(variant[-1]) + 1)) for variant in variants)


def token_art_key(type_line: str, power: str | int | None, toughness: str | int | None,
                  colors: Sequence[str], keywords: Sequence[str]) -> str:
    shape = (type_line.removeprefix("Token "), str(power), str(toughness), sorted(colors),
             sorted({keyword.strip().casefold() for keyword in keywords if keyword.strip()}))
    return hashlib.sha256(stable_json(shape).encode()).hexdigest()[:24]


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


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


def _ruling_text(row: Ruling) -> dict[str, str]:
    return {"text": row.comment, "published_at": row.published_at, "source": row.source}


def _wording(text: str) -> str:
    return " ".join(text.translate(str.maketrans("‘’“”", "''\"\"")).split())


def _changed_rulings(earlier: list[Ruling], current: list[Ruling]) -> list[dict[str, Any]]:
    def key(ruling: Ruling) -> tuple[str, str, str]:
        return ruling.published_at, ruling.source, ruling.comment

    earlier_counts, current_counts = Counter(earlier), Counter(current)
    removed = sorted((earlier_counts - current_counts).elements(), key=key)
    added = sorted((current_counts - earlier_counts).elements(), key=key)
    changes: list[dict[str, Any]] = []
    for before in removed:
        after = next((row for row in added if (
            before.source == row.source
            and before.published_at == row.published_at
            and _wording(before.comment) == _wording(row.comment)
        )), None)
        if after is None:
            changes.append({"kind": "removed", "before": _ruling_text(before)})
        else:
            added.remove(after)
            changes.append({"kind": "formatting", "before": _ruling_text(before), "after": _ruling_text(after)})
    changes.extend({"kind": "added", "after": _ruling_text(row)} for row in added)
    return changes


def _changed_oracle_text(earlier: str, current: str) -> list[dict[str, Any]]:
    before, after = earlier.split("\n"), current.split("\n")
    changes: list[dict[str, Any]] = []
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        removed, added = "\n".join(before[old_start:old_end]), "\n".join(after[new_start:new_end])
        if tag == "insert":
            changes.append({"kind": "added", "after": {"text": added}})
        elif tag == "delete":
            changes.append({"kind": "removed", "before": {"text": removed}})
        else:
            same_line_count = old_end - old_start == new_end - new_start
            kind = "formatting" if same_line_count and _wording(removed) == _wording(added) else "changed"
            changes.append({"kind": kind, "before": {"text": removed}, "after": {"text": added}})
    return changes


# Oracle choices and autocomplete must exclude the same non-card records.
_NONCARD_LAYOUTS = ("token", "double_faced_token", "emblem", "art_series", "front_card")
_NONCARD_LAYOUTS_JSON = stable_json(_NONCARD_LAYOUTS)
# Alias precedence only. Supplementary cards remain available to name choices.
_SUPPLEMENTARY_LAYOUTS = ("planar", "plane", "phenomenon", "scheme", "vanguard", "dungeon", "attraction", "contraption")
_NONDECK_LAYOUTS_JSON = stable_json((*_NONCARD_LAYOUTS, *_SUPPLEMENTARY_LAYOUTS))


def dungeon_card(card: CardRecord) -> bool:
    from .characteristic_evaluation import type_parts

    return (getattr(card, "layout", None) == "dungeon"
            or any("dungeon" in type_parts(line.partition("—")[0])[0] for line in card.type_line.split("//"))
            or any("dungeon" in type_parts((face.get("type_line") or "").partition("—")[0])[0] for face in card.faces))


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


def _configured_oracle_pin(path: Path, explicit: str | None) -> str | None:
    """Bind one local database to an independently supplied source, leaving fixtures alone."""
    target = os.environ.get("QUORUNE_PINNED_CARD_DB")
    digest = os.environ.get("QUORUNE_PINNED_ORACLE_SHA256")
    if target is None and digest is None:
        return explicit
    if not target or not Path(target).is_absolute() or digest is None:
        raise ValueError("Set QUORUNE_PINNED_CARD_DB (absolute) and QUORUNE_PINNED_ORACLE_SHA256 together")
    configured = Path(target)
    if configured.resolve() != path.resolve():
        # Alternate hard links have different resolved paths but read the same database.
        try:
            if not configured.samefile(path):
                return explicit
        except FileNotFoundError:
            return explicit
    _require_source_pin(digest, digest if explicit is None else explicit)
    return digest


def _require_source_pin(actual: str, expected: str) -> None:
    if (type(expected) is not str or len(expected) != 64
            or any(c not in "0123456789abcdef" for c in expected)
            or actual != expected):
        raise ValueError("Missing, malformed or stale source digest")


@dataclass(frozen=True, slots=True)
class ExpansionSymbolReview:
    """CR 206.2. Reviewed printing context, never inferred from an Oracle representative."""

    color: str
    before_exodus: bool
    core_before_sixth: bool

    def verify(self, record: CardRecord) -> None:
        from .characteristic_evaluation import type_parts

        raw = record.raw
        if (type(self.before_exodus) is not bool or type(self.core_before_sixth) is not bool
                or not all(type(raw.get(k)) is str and raw[k] and raw[k] == raw[k].strip()
                           for k in ("set", "lang", "rarity", "type_line"))):
            raise ValueError("Incomplete expansion symbol review")
        edition = raw["set"].casefold()
        lang = raw["lang"].casefold()
        rarity = raw["rarity"].casefold()
        if "released_at" in raw:
            from datetime import date

            released = raw["released_at"]
            if type(released) is not str or date.fromisoformat(released).isoformat() != released:
                raise ValueError("Malformed printing release date")
            # The transition year requires the printing-specific review.
            year = int(released[:4])
            if year != 1998 and self.before_exodus != (year < 1998):
                raise ValueError("Printing release contradicts expansion symbol era")
        if self.before_exodus and edition in {"exo", "tsb", "6ed", "usg"}:
            raise ValueError("Contradictory pre-Exodus review")
        if self.core_before_sixth != (edition in {"lea", "leb", "2ed", "3ed", "4ed", "5ed"}):
            raise ValueError("Contradictory core edition review")
        # CR 206.3a-c identify these historical sets independently of
        # whichever modern printing represents the Oracle card.
        if edition in {"arn", "atq", "hml", "sth"} and not self.before_exodus:
            raise ValueError("Contradictory modern symbol for early expansion")
        types, _, supertypes = type_parts(raw["type_line"])
        if self.core_before_sixth:
            if not self.before_exodus:
                raise ValueError("Invalid historical core edition")
            allowed = ("black",) if edition == "5ed" and lang == "zhs" else ("absent",)
        elif self.before_exodus:
            allowed = ("black",)
        elif edition == "tsb":
            allowed = ("purple",)
        elif "basic" in supertypes and "land" in types:
            allowed = ("black", "white")
        else:
            allowed = {"mythic": ("red-orange",), "rare": ("gold",),
                       "uncommon": ("silver",), "common": ("black", "white")}.get(rarity, ())
        if self.color not in allowed:
            raise ValueError("Expansion symbol disagrees with reviewed printing")


@dataclass(frozen=True, slots=True)
class PrintingReference:
    """A citation for a particular printing, independent of the Oracle identity."""

    printing_id: str
    oracle_id: str
    source_sha256: str
    symbol: ExpansionSymbolReview | None = None

    def verify(self, record: CardRecord, source: bytes) -> None:
        if (not all(type(v) is str and v and v.strip() == v
                    for v in (self.printing_id, self.oracle_id))
                or self.oracle_id != record.oracle_id
                or record.raw.get("id") != self.printing_id
                or record.raw.get("oracle_id") != self.oracle_id):
            raise ValueError("Printing citation does not match the catalog record")
        if type(source) is not bytes or not source:
            raise ValueError("Missing printing source")
        _require_source_pin(hashlib.sha256(source).hexdigest(), self.source_sha256)
        if self.symbol is not None:
            # A matching digest alone does not bind the symbol inputs to this printing.
            if type(self.symbol) is not ExpansionSymbolReview:
                raise ValueError("Invalid expansion symbol review")
            def unique_fields(pairs):
                fields = dict(pairs)
                if len(fields) != len(pairs):
                    raise ValueError("Duplicate printing source field")
                return fields

            printing = json.loads(source, object_pairs_hook=unique_fields)
            if type(printing) is not dict or any(
                (key in printing) != (key in record.raw) or printing.get(key) != record.raw.get(key)
                for key in ("id", "oracle_id", "set", "lang", "type_line", "rarity", "released_at")
            ):
                raise ValueError("Expansion symbol inputs disagree with cited printing")
            self.symbol.verify(record)


@dataclass(frozen=True, slots=True)
class FrameDescription:
    """External review data only. Never persist on a program or game object."""

    reference: PrintingReference
    kind: str
    art: str = ""
    type_position: str = ""
    striated: bool = False
    level_bars: int = 0
    smaller_inset: str = ""
    inset_keyword: str = ""
    inset_face: str = ""
    prototype: PrototypeSpec | None = None
    printed_stats: tuple[str, str] | None = None
    lower_text: tuple[str, ...] = ()

    def verify(self, record: CardRecord, source: bytes, *,
               compiled_prototype: PrototypeSpec | None = None) -> None:
        from .characteristic_evaluation import type_parts
        from .omen import omen_faces

        self.reference.verify(record, source)
        # A retained printing must describe this exact row, including inset
        # ordering. Bare citations can still be used for geometry-only review.
        raw = record.raw
        for field_name in ("name", "layout", "type_line"):
            if field_name in raw and raw[field_name] != getattr(record, field_name):
                raise ValueError("Stale printing field: " + field_name)
        if "card_faces" in raw or "oracle_text" in raw:
            cost, text, faces = _combined_faces(raw)
            if (tuple(faces) != record.faces or text != record.oracle_text
                    or cost != record.mana_cost):
                raise ValueError("Printing does not describe the reviewed faces")
        if type(self.level_bars) is not int or type(self.striated) is not bool:
            raise ValueError("Invalid Class geometry")
        if self.kind in ("Class", "Case"):
            types, subtypes, _ = type_parts(record.type_line)
            if "enchantment" not in types or self.kind.casefold() not in subtypes:
                raise ValueError("Frame does not match the enchantment subtype")
            expected = FrameDescription(
                self.reference, self.kind, art="vertical-left", type_position="bottom",
                striated=self.kind == "Class", level_bars=2 if self.kind == "Class" else 0,
            )
        elif self.kind == "Saga":
            from .read_ahead import saga_chapter_line, saga_chapter_numbers

            types, subtypes, _ = type_parts(record.type_line)
            lines = tuple(line.strip() for line in record.oracle_text.splitlines() if line.strip())
            stats = (record.power, record.toughness)
            if (record.faces or not {"creature", "enchantment"}.issubset(types)
                    or "saga" not in subtypes or not saga_chapter_numbers(lines)
                    or any(type(value) is not str or not value.strip()
                           or raw.get(key, value) != value
                           for key, value in zip(("power", "toughness"), stats))):
                raise ValueError("Expected a creature Saga with printed stats and chapters")
            # Review only the unambiguous single-face, chapter-then-abilities layout.
            last = max(index for index, line in enumerate(lines) if saga_chapter_line(line))
            lower = lines[last + 1:]
            if not lower or any(line.startswith("(") for line in lower):
                raise ValueError("Missing independent Saga text below the type line")
            expected = FrameDescription(self.reference, self.kind,
                                        printed_stats=stats, lower_text=lower)
        elif self.kind == "Prototype":
            if (type(compiled_prototype) is not PrototypeSpec
                    or record.layout not in ("normal", "prototype") or record.faces
                    or "Prototype" not in record.keywords):
                raise ValueError("Expected compiled Prototype characteristics")
            expected = FrameDescription(
                self.reference, self.kind, smaller_inset="below-type",
                inset_keyword="Prototype", prototype=compiled_prototype,
            )
        elif self.kind == "Omen":
            pair = omen_faces(record)
            if pair is None:
                raise ValueError("Expected Omen alternative")
            expected = FrameDescription(
                self.reference, self.kind, smaller_inset="within-text",
                inset_face=pair[1]["name"],
            )
        else:
            raise ValueError("Unknown frame description")
        if self != expected:
            raise ValueError("Frame facts disagree with the referenced layout")


# CR 206.3a-c, 2026-11-06. Reference lists concern current names,
# independently of the set code or expansion symbol on a physical printing.
CARD_SET_ARCHIVE = "https://magic.wizards.com/en/products/card-set-archive"


class OriginalExpansion(Enum):
    ARABIAN_NIGHTS = frozenset(normalize_card_name(name) for name in (
        "Abu Ja’far",
        "Aladdin",
        "Aladdin’s Lamp",
        "Aladdin’s Ring",
        "Ali Baba",
        "Ali from Cairo",
        "Army of Allah",
        "Bazaar of Baghdad",
        "Bird Maiden",
        "Bottle of Suleiman",
        "Brass Man",
        "Camel",
        "City in a Bottle",
        "City of Brass",
        "Cuombajj Witches",
        "Cyclone",
        "Dancing Scimitar",
        "Dandân",
        "Desert",
        "Desert Nomads",
        "Desert Twister",
        "Diamond Valley",
        "Drop of Honey",
        "Ebony Horse",
        "Elephant Graveyard",
        "El-Hajjâj",
        "Erg Raiders",
        "Erhnam Djinn",
        "Eye for an Eye",
        "Fishliver Oil",
        "Flying Carpet",
        "Flying Men",
        "Ghazbán Ogre",
        "Giant Tortoise",
        "Guardian Beast",
        "Hasran Ogress",
        "Hurr Jackal",
        "Ifh-Biff Efreet",
        "Island Fish Jasconius",
        "Island of Wak-Wak",
        "Jandor’s Ring",
        "Jandor’s Saddlebags",
        "Jeweled Bird",
        "Jihad",
        "Junún Efreet",
        "Juzám Djinn",
        "Khabál Ghoul",
        "King Suleiman",
        "Kird Ape",
        "Library of Alexandria",
        "Magnetic Mountain",
        "Merchant Ship",
        "Metamorphosis",
        "Mijae Djinn",
        "Moorish Cavalry",
        "Nafs Asp",
        "Oasis",
        "Old Man of the Sea",
        "Oubliette",
        "Piety",
        "Pyramids",
        "Repentant Blacksmith",
        "Ring of Ma’rûf",
        "Rukh Egg",
        "Sandals of Abdallah",
        "Sandstorm",
        "Serendib Djinn",
        "Serendib Efreet",
        "Shahrazad",
        "Sindbad",
        "Singing Tree",
        "Sorceress Queen",
        "Stone-Throwing Devils",
        "Unstable Mutation",
        "War Elephant",
        "Wyluli Wolf",
        "Ydwen Efreet",
    ))
    ANTIQUITIES = frozenset(normalize_card_name(name) for name in (
        "Amulet of Kroog",
        "Argivian Archaeologist",
        "Argivian Blacksmith",
        "Argothian Pixies",
        "Argothian Treefolk",
        "Armageddon Clock",
        "Artifact Blast",
        "Artifact Possession",
        "Artifact Ward",
        "Ashnod’s Altar",
        "Ashnod’s Battle Gear",
        "Ashnod’s Transmogrant",
        "Atog",
        "Battering Ram",
        "Bronze Tablet",
        "Candelabra of Tawnos",
        "Circle of Protection: Artifacts",
        "Citanul Druid",
        "Clay Statue",
        "Clockwork Avian",
        "Colossus of Sardia",
        "Coral Helm",
        "Crumble",
        "Cursed Rack",
        "Damping Field",
        "Detonate",
        "Drafna’s Restoration",
        "Dragon Engine",
        "Dwarven Weaponsmith",
        "Energy Flux",
        "Feldon’s Cane",
        "Gaea’s Avenger",
        "Gate to Phyrexia",
        "Goblin Artisans",
        "Golgothian Sylex",
        "Grapeshot Catapult",
        "Haunting Wind",
        "Hurkyl’s Recall",
        "Ivory Tower",
        "Jalum Tome",
        "Martyrs of Korlis",
        "Mightstone",
        "Millstone",
        "Mishra’s Factory",
        "Mishra’s War Machine",
        "Mishra’s Workshop",
        "Obelisk of Undoing",
        "Onulet",
        "Orcish Mechanics",
        "Ornithopter",
        "Phyrexian Gremlins",
        "Power Artifact",
        "Powerleech",
        "Priest of Yawgmoth",
        "Primal Clay",
        "The Rack",
        "Rakalite",
        "Reconstruction",
        "Reverse Polarity",
        "Rocket Launcher",
        "Sage of Lat-Nam",
        "Shapeshifter",
        "Shatterstorm",
        "Staff of Zegon",
        "Strip Mine",
        "Su-Chi",
        "Tablet of Epityr",
        "Tawnos’s Coffin",
        "Tawnos’s Wand",
        "Tawnos’s Weaponry",
        "Tetravus",
        "Titania’s Song",
        "Transmute Artifact",
        "Triskelion",
        "Urza’s Avenger",
        "Urza’s Chalice",
        "Urza’s Mine",
        "Urza’s Miter",
        "Urza’s Power Plant",
        "Urza’s Tower",
        "Wall of Spears",
        "Weakstone",
        "Xenic Poltergeist",
        "Yawgmoth Demon",
        "Yotian Soldier",
    ))
    HOMELANDS = frozenset(normalize_card_name(name) for name in (
        "Abbey Gargoyles",
        "Abbey Matron",
        "Aether Storm",
        "Aliban’s Tower",
        "Ambush",
        "Ambush Party",
        "Anaba Ancestor",
        "Anaba Bodyguard",
        "Anaba Shaman",
        "Anaba Spirit Crafter",
        "An-Havva Constable",
        "An-Havva Inn",
        "An-Havva Township",
        "An-Zerrin Ruins",
        "Apocalypse Chime",
        "Autumn Willow",
        "Aysen Abbey",
        "Aysen Bureaucrats",
        "Aysen Crusader",
        "Aysen Highway",
        "Baki’s Curse",
        "Baron Sengir",
        "Beast Walkers",
        "Black Carriage",
        "Broken Visage",
        "Carapace",
        "Castle Sengir",
        "Cemetery Gate",
        "Chain Stasis",
        "Chandler",
        "Clockwork Gnomes",
        "Clockwork Steed",
        "Clockwork Swarm",
        "Coral Reef",
        "Dark Maze",
        "Daughter of Autumn",
        "Death Speakers",
        "Didgeridoo",
        "Drudge Spell",
        "Dry Spell",
        "Dwarven Pony",
        "Dwarven Sea Clan",
        "Dwarven Trader",
        "Ebony Rhino",
        "Eron the Relentless",
        "Evaporate",
        "Faerie Noble",
        "Feast of the Unicorn",
        "Feroz’s Ban",
        "Folk of An-Havva",
        "Forget",
        "Funeral March",
        "Ghost Hounds",
        "Giant Albatross",
        "Giant Oyster",
        "Grandmother Sengir",
        "Greater Werewolf",
        "Hazduhr the Abbot",
        "Headstone",
        "Heart Wolf",
        "Hungry Mist",
        "Ihsan’s Shade",
        "Irini Sengir",
        "Ironclaw Curse",
        "Jinx",
        "Joven",
        "Joven’s Ferrets",
        "Joven’s Tools",
        "Koskun Falls",
        "Koskun Keep",
        "Labyrinth Minotaur",
        "Leaping Lizard",
        "Leeches",
        "Mammoth Harness",
        "Marjhan",
        "Memory Lapse",
        "Merchant Scroll",
        "Mesa Falcon",
        "Mystic Decree",
        "Narwhal",
        "Orcish Mine",
        "Primal Order",
        "Prophecy",
        "Rashka the Slayer",
        "Reef Pirates",
        "Renewal",
        "Retribution",
        "Reveka, Wizard Savant",
        "Root Spider",
        "Roots",
        "Roterothopter",
        "Rysorian Badger",
        "Samite Alchemist",
        "Sea Sprite",
        "Sea Troll",
        "Sengir Autocrat",
        "Sengir Bats",
        "Serra Aviary",
        "Serra Bestiary",
        "Serra Inquisitors",
        "Serra Paladin",
        "Serrated Arrows",
        "Shrink",
        "Soraya the Falconer",
        "Spectral Bears",
        "Timmerian Fiends",
        "Torture",
        "Trade Caravan",
        "Truce",
        "Veldrane of Sengir",
        "Wall of Kelp",
        "Willow Faerie",
        "Willow Priestess",
        "Winter Sky",
        "Wizards’ School",
    ))

    def matches(self, current_names: tuple[str, ...]) -> bool:
        from .carddb_characteristics import _rules_name_keys

        return not self.value.isdisjoint(_rules_name_keys(current_names))


def _original_expansions(card: CardRecord) -> list[str]:
    from .carddb_characteristics import library_card_rules_names

    names = library_card_rules_names(card)
    return [expansion.name for expansion in OriginalExpansion if expansion.matches(names)]


def _oracle_type_line(value: str) -> str:
    """CR 308.3. Preserve subtype text and raw printing provenance."""
    halves = []
    for half in value.split(" // "):
        types, separator, subtypes = half.partition(" — ")
        halves.append(" ".join("Kindred" if token == "Tribal" else token
                               for token in types.split(" ")) + separator + subtypes)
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


# Catalog-only printings. Casting still requires split_face_names (CR 709).
_NONLEGAL_MULTISPLITS = {
    "5db492f2-21c0-4eee-843a-509fa0d3a327": "Smelt // Herd // Saw",
    "a865ed92-d1aa-416a-b8cd-d4cef11b0fef": "There // They're // Their",
    "adfe1b07-dd82-4c39-a7a6-ded0b1c39761": "Who // What // When // Where // Why",
}


def _catalog_only_multisplit(card, faces) -> bool:
    expected = _NONLEGAL_MULTISPLITS.get(str(card.get("oracle_id")))
    legalities = card.get("legalities")
    return bool(expected and card.get("name") == expected
                and isinstance(legalities, dict) and "commander" in legalities
                and all(status == "not_legal" for status in legalities.values())
                and [face["name"] for face in faces] == expected.split(" // "))


def _combined_faces(card: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    faces = card.get("card_faces") or []
    if card.get("layout") == "split":
        if (not isinstance(faces, list)
                or any(not isinstance(face, dict)
                       or not isinstance(face.get("name"), str)
                       or not face["name"].strip() for face in faces)
                or (len(faces) != 2 and not _catalog_only_multisplit(card, faces))):
            raise ValueError("A split card requires two named faces")
        if "card_back_id" in card and card["card_back_id"] != "0aeebaf5-8c7d-4636-9e82-8c27447861f7":
            raise ValueError("A split card requires the normal Magic back")
    if not faces:
        return (
            str(card.get("mana_cost") or ""),
            str(card.get("oracle_text") or ""),
            [],
        )
    compact_faces: list[dict[str, Any]] = []
    mana_costs: list[str] = []
    texts: list[str] = []
    for face in faces:
        face_compact = {
            "name": face.get("name"),
            "mana_cost": face.get("mana_cost") or "",
            "type_line": _oracle_type_line(face.get("type_line") or ""),
            "oracle_text": face.get("oracle_text") or "",
            "power": face.get("power"),
            "toughness": face.get("toughness"),
            "loyalty": face.get("loyalty"),
            "defense": face.get("defense"),
        }
        # Never borrow whole-card identity, keywords or frame information.
        for field in ("colors", "color_indicator", "keywords"):
            if field in face:
                face_compact[field] = face[field]
        # Legacy split exports (including Fuse) serialize unknown colors
        # as []. Keep their cost fallback when importing those records.
        if "colors_explicit" in face:
            if type(face["colors_explicit"]) is not bool or (
                    face["colors_explicit"] and face.get("colors") != []):
                raise ValueError("Invalid explicit face colors")
        if face.get("colors") == [] and (
                card.get("layout") not in {"split", "prepare", "adventure"} or face.get("colors_explicit") is True):
            face_compact["colors_explicit"] = True
        compact_faces.append(face_compact)
        mana_costs.append(str(face_compact["mana_cost"]))
        text = str(face_compact["oracle_text"])
        if text:
            texts.append(f"{face_compact['name']}: {text}")
    return " // ".join(mana_costs), "\n//\n".join(texts), compact_faces


def _stored_card_raw(card: Mapping[str, Any], include_raw: bool) -> dict[str, Any]:
    if include_raw:
        return dict(card)
    meld = card.get("layout") == "meld"
    parts = []
    for part in card.get("all_parts") or ():
        if part.get("component") == "token":
            parts.append(part)
        elif meld:
            # Preserve identity and ambiguous matches for OracleNameIndex to validate.
            parts.append({key: part[key] for key in ("id", "name", "component") if key in part})
    stored = {"all_parts": parts} if parts else {}
    if meld and "id" in card:
        stored["id"] = card["id"]
    # CR 712.2. The release date alone cannot distinguish legacy marks.
    if card.get("layout") == "transform" and isinstance(card.get("set"), str) and card["set"]:
        stored["set"] = card["set"]
    return stored


def _catalog_mana_value(card: Mapping[str, Any], *, has_faces: bool) -> float:
    """Resolve one printed cost only when the catalog omits its total."""
    from .rules.face_characteristic_values import printed_face_mana_value

    if not has_faces or card.get("cmc") is not None:
        return printed_face_mana_value(card)
    if card.get("layout") == "split" and len(card.get("card_faces") or ()) == 2:
        return sum(printed_face_mana_value(face) for face in card["card_faces"])
    # Combined costs require layout-specific projection.
    return 0.0


def _oracle_projection_sha256(connection: sqlite3.Connection) -> str:
    """Bind imported SQLite values to the build, including per-face Oracle text."""
    digest = hashlib.sha256()
    for row in connection.execute("SELECT * FROM cards ORDER BY oracle_id"):
        # Use one encoder across native and Python readers. Newlines in text
        # are escaped by JSON, so a row cannot absorb a neighboring row.
        digest.update(json.dumps(tuple(row), separators=(",", ":"), allow_nan=False).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _verify_frame_review(database, record, row, review):
    source = stable_json(row).encode("utf8")
    prototype = None
    if review.kind == "Prototype":
        from .oracle_ir import compile_oracle_card
        from .prototype_model import PROTOTYPE_HANDLER
        from .rules.capabilities import load_default_capability_registry

        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry())
        specs = [PrototypeSpec.from_dict(handler["prototype"])
                 for face in ir.faces for node in face.nodes for handler in node.handlers
                 if handler.get("handler_id") == PROTOTYPE_HANDLER]
        if len(specs) != 1:
            raise ValueError("Expected one compiled Prototype inset")
        prototype = specs[0]
    review.verify(record, source, compiled_prototype=prototype)


def _verify_frame_batch(database, cards, reviews):
    """Bind external geometry to the canonical JSON bytes of one exact printing."""
    from dataclasses import replace

    pending = {}
    for review in reviews:
        if type(review) is not FrameDescription or type(review.reference) is not PrintingReference:
            raise ValueError("Expected a reviewed printing")
        key = review.reference.oracle_id
        if pending.get(key) is not None:
            raise ValueError("Duplicate frame review")
        pending[key] = review
    if not pending:
        raise ValueError("Empty frame review batch")
    seen = set()
    for row in iter_jsonl(cards):
        key = row.get("oracle_id")
        review = pending.get(key)
        if review is None:
            continue
        if key in seen:
            raise ValueError("Ambiguous reviewed printing")
        seen.add(key)
        record = replace(database.by_oracle_id(key), raw=row)
        _verify_frame_review(database, record, row, review)
    if pending.keys() != seen:
        raise ValueError("Missing reviewed printing")


def build_card_database(
    oracle_cards_path: str | Path,
    rulings_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
    batch_size: int = 1000,
    frame_reviews: Sequence[FrameDescription] | None = None,
    include_raw: bool = False,
    expected_oracle_sha256: str | None = None,
) -> dict[str, Any]:
    """Build a compact indexed SQLite database from Scryfall bulk JSONL files."""
    oracle_cards_path = Path(oracle_cards_path)
    rulings_path = Path(rulings_path)
    output_path = Path(output_path)
    expected_oracle_sha256 = _configured_oracle_pin(output_path, expected_oracle_sha256)
    oracle_digest = file_sha256(oracle_cards_path)
    if expected_oracle_sha256 is not None:
        _require_source_pin(oracle_digest, expected_oracle_sha256)
    if frame_reviews is not None:
        from tempfile import TemporaryDirectory

        if output_path.exists() and not overwrite:
            raise FileExistsError(f"Database already exists: {output_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output_path.parent) as directory:
            staged = Path(directory) / "review.sqlite"
            result = build_card_database(
                oracle_cards_path, rulings_path, staged, batch_size=batch_size,
                include_raw=include_raw, expected_oracle_sha256=oracle_digest,
            )
            with CardDatabase(staged, expected_oracle_sha256=oracle_digest) as database:
                _verify_frame_batch(database, oracle_cards_path, frame_reviews)
            _require_source_pin(file_sha256(oracle_cards_path), oracle_digest)
            if overwrite:
                staged.replace(output_path)
            else:
                os.link(staged, output_path)
            return dict(result, database=str(output_path))
    if output_path.exists():
        if not overwrite:
            raise FileExistsError(f"Database already exists: {output_path}")
        output_path.unlink()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(output_path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA temp_store=MEMORY")
    connection.executescript(
        """
        CREATE TABLE metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE cards (
            oracle_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            normalized_name TEXT NOT NULL,
            mana_cost TEXT NOT NULL,
            mana_value REAL NOT NULL,
            type_line TEXT NOT NULL,
            oracle_text TEXT NOT NULL,
            power TEXT,
            toughness TEXT,
            loyalty TEXT,
            defense TEXT,
            colors_json TEXT NOT NULL,
            color_identity_json TEXT NOT NULL,
            keywords_json TEXT NOT NULL,
            produced_mana_json TEXT NOT NULL,
            layout TEXT NOT NULL,
            released_at TEXT NOT NULL,
            legalities_json TEXT NOT NULL,
            faces_json TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE aliases (
            normalized_alias TEXT NOT NULL,
            alias TEXT NOT NULL,
            oracle_id TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (normalized_alias, oracle_id),
            FOREIGN KEY (oracle_id) REFERENCES cards(oracle_id)
        );

        CREATE TABLE rulings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            oracle_id TEXT NOT NULL,
            published_at TEXT NOT NULL,
            source TEXT NOT NULL,
            comment TEXT NOT NULL
        );

        CREATE TABLE card_images (
            oracle_id TEXT NOT NULL,
            face_index INTEGER NOT NULL DEFAULT 0,
            small_uri TEXT,
            normal_uri TEXT,
            large_uri TEXT,
            png_uri TEXT,
            art_crop_uri TEXT,
            PRIMARY KEY (oracle_id, face_index),
            FOREIGN KEY (oracle_id) REFERENCES cards(oracle_id)
        );

        CREATE INDEX idx_cards_normalized_name ON cards(normalized_name);
        CREATE INDEX idx_aliases_normalized_alias ON aliases(normalized_alias);
        CREATE INDEX idx_aliases_oracle_id ON aliases(oracle_id);
        CREATE INDEX idx_rulings_oracle_id ON rulings(oracle_id, published_at);
        """
    )

    connection.executemany(
        "INSERT INTO metadata(key, value) VALUES (?, ?)",
        [
            ("schema_version", str(SCHEMA_VERSION)),
            ("oracle_source", str(oracle_cards_path)),
            ("rulings_source", str(rulings_path)),
            ("rulings_source_sha256", file_sha256(rulings_path)),
            ("include_raw", "1" if include_raw else "0"),
        ],
    )

    card_rows: list[tuple[Any, ...]] = []
    alias_rows: list[tuple[str, str, str, int]] = []
    image_rows: list[tuple[Any, ...]] = []
    card_count = 0
    image_count = 0

    def flush_cards() -> None:
        nonlocal card_count, image_count
        if not card_rows:
            return
        connection.executemany(
            """
            INSERT INTO cards(
                oracle_id, name, normalized_name, mana_cost, mana_value,
                type_line, oracle_text, power, toughness, loyalty, defense,
                colors_json, color_identity_json, keywords_json,
                produced_mana_json, layout, released_at, legalities_json,
                faces_json, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            card_rows,
        )
        connection.executemany(
            """
            INSERT INTO aliases(normalized_alias, alias, oracle_id, priority)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(normalized_alias, oracle_id) DO UPDATE SET
                alias = excluded.alias, priority = excluded.priority
            WHERE excluded.priority > aliases.priority
            """,
            alias_rows,
        )
        connection.executemany(
            """
            INSERT OR REPLACE INTO card_images(
                oracle_id, face_index, small_uri, normal_uri, large_uri,
                png_uri, art_crop_uri
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            image_rows,
        )
        card_count += len(card_rows)
        image_count += len(image_rows)
        card_rows.clear()
        alias_rows.clear()
        image_rows.clear()

    for card in iter_jsonl(oracle_cards_path):
        oracle_id = str(card.get("oracle_id") or "")
        name = str(card.get("name") or "")
        if not oracle_id or not name:
            continue
        mana_cost, oracle_text, faces = _combined_faces(card)
        colors = card.get("colors")
        if colors is None and card.get("layout") == "split" and len(faces) == 2:
            from .rules.face_characteristic_values import printed_face_colors

            combined = {color for face in faces for color in printed_face_colors(face)}
            colors = [color for color in "WUBRG" if color in combined]
        elif not faces and (colors is None or card.get("color_indicator") is not None):
            from .rules.face_characteristic_values import printed_face_colors

            # A single face has no separate faces_json entry to resolve later.
            colors = printed_face_colors(dict(card, colors_explicit=colors == []))
        type_line = _oracle_type_line(str(card.get("type_line") or ""))
        if card.get("layout") == "split":
            type_line, oracle_text = split_rules_fields(faces, type_line, oracle_text)
        elif not type_line and faces:
            type_line = " // ".join(str(face.get("type_line") or "") for face in faces)
        if "Kindred" in type_line or any("Kindred" in face["type_line"] for face in faces):
            from .cast_timing import unpaired_kindred
            from .characteristic_evaluation import type_parts

            # Validate CR 300.2 card types only so not_legal playtest Kindred Planes
            # with unrecognized planar subtypes still index cleanly.
            if any(unpaired_kindred(type_parts(line.split("\u2014", 1)[0].split(" - ", 1)[0])[0])
                   for field in (type_line, *(face["type_line"] for face in faces))
                   for line in field.split("//")):
                connection.close()
                raise ValueError(f"{name} requires another card type alongside Kindred")
        card_rows.append(
            (
                oracle_id,
                name,
                normalize_card_name(name),
                mana_cost,
                _catalog_mana_value(card, has_faces=bool(faces)),
                type_line,
                oracle_text,
                card.get("power"),
                card.get("toughness"),
                card.get("loyalty"),
                card.get("defense"),
                stable_json(colors if colors is not None else []),
                stable_json(card.get("color_identity") or []),
                stable_json(card.get("keywords") or []),
                stable_json(card.get("produced_mana") or []),
                str(card.get("layout") or "normal"),
                str(card.get("released_at") or ""),
                stable_json(card.get("legalities") or {}),
                stable_json(faces),
                stable_json(_stored_card_raw(card, include_raw)),
            )
        )
        alias_rows.append((normalize_card_name(name), name, oracle_id, 100))
        if " // " in name:
            for face_name in name.split(" // "):
                alias_rows.append((normalize_card_name(face_name), face_name, oracle_id, 80))
        for face in faces:
            face_name = str(face.get("name") or "")
            if face_name:
                alias_rows.append((normalize_card_name(face_name), face_name, oracle_id, 90))
        raw_faces = card.get("card_faces") or []
        raw_image_sets = [
            face.get("image_uris") or {}
            for face in raw_faces
            if isinstance(face, dict) and face.get("image_uris")
        ]
        if not raw_image_sets and card.get("image_uris"):
            raw_image_sets = [card.get("image_uris") or {}]
        for face_index, image_uris in enumerate(raw_image_sets):
            image_rows.append(
                (
                    oracle_id,
                    face_index,
                    image_uris.get("small"),
                    image_uris.get("normal"),
                    image_uris.get("large"),
                    image_uris.get("png"),
                    image_uris.get("art_crop"),
                )
            )
        if len(card_rows) >= batch_size:
            flush_cards()
            connection.commit()
    flush_cards()
    alias_count = connection.execute("SELECT COUNT(*) FROM aliases").fetchone()[0]
    connection.commit()

    ruling_rows: list[tuple[str, str, str, str]] = []
    ruling_count = 0
    for ruling in iter_jsonl(rulings_path):
        oracle_id = str(ruling.get("oracle_id") or "")
        comment = str(ruling.get("comment") or "")
        if not oracle_id or not comment:
            continue
        ruling_rows.append(
            (
                oracle_id,
                str(ruling.get("published_at") or ""),
                str(ruling.get("source") or ""),
                comment,
            )
        )
        if len(ruling_rows) >= batch_size:
            connection.executemany(
                "INSERT INTO rulings(oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                ruling_rows,
            )
            ruling_count += len(ruling_rows)
            ruling_rows.clear()
            connection.commit()
    if ruling_rows:
        connection.executemany(
            "INSERT INTO rulings(oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
            ruling_rows,
        )
        ruling_count += len(ruling_rows)
    # A partial import must never advertise a complete pinned source.
    if expected_oracle_sha256 is not None and file_sha256(oracle_cards_path) != oracle_digest:
        connection.close()
        raise ValueError("Oracle source changed during import")
    connection.executemany(
        "INSERT INTO metadata(key, value) VALUES (?, ?)",
        [
            ("oracle_source_sha256", oracle_digest),
            ("oracle_projection_sha256", _oracle_projection_sha256(connection)),
            ("card_count", str(card_count)),
            ("ruling_count", str(ruling_count)),
            ("image_reference_count", str(image_count)),
        ],
    )
    connection.commit()

    fts_enabled = False
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE cards_fts USING fts5(name, oracle_text, oracle_id UNINDEXED)"
        )
        connection.execute(
            "INSERT INTO cards_fts(name, oracle_text, oracle_id) SELECT name, oracle_text, oracle_id FROM cards"
        )
        connection.execute(
            "INSERT INTO metadata(key, value) VALUES ('fts_enabled', '1')"
        )
        connection.commit()
        fts_enabled = True
    except sqlite3.OperationalError:
        connection.execute(
            "INSERT INTO metadata(key, value) VALUES ('fts_enabled', '0')"
        )
        connection.commit()

    connection.execute("PRAGMA optimize")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.close()
    return {
        "database": str(output_path),
        "cards": card_count,
        "aliases": alias_count,
        "image_references": image_count,
        "rulings": ruling_count,
        "fts_enabled": fts_enabled,
    }


@dataclass(slots=True)
class _CatalogRead:
    row: sqlite3.Row
    fields: dict[str, Any] | None = None
    prepared_record: Any = None
    program_source: _CatalogProgramSource | None = None


@dataclass(frozen=True, slots=True)
class _CatalogProgramSource:
    oracle_id: str
    name: str
    layout: str
    oracle_text: str
    oracle_hash: str


@dataclass(slots=True)
class _CatalogReadEpoch:
    database: CardDatabase
    connection: sqlite3.Connection
    changes: int
    rows: dict[str, _CatalogRead] = field(default_factory=dict)
    rulings: dict[tuple[Any, str], str] = field(default_factory=dict)
    ruling_rows: dict[str, tuple[sqlite3.Row, ...]] = field(default_factory=dict)
    version: int | None = None
    invalidated: bool = False
    transaction_ended: bool = False
    battlefield_loaded: bool = False


def _frame_oracle_row_key(connection: sqlite3.Connection, oracle_id: str) -> tuple:
    return (connection, connection.total_changes, oracle_id)


_CATALOG_READ_EPOCH: ContextVar[_CatalogReadEpoch | None] = ContextVar(
    "quorune_catalog_read_epoch", default=None,
)


def catalog_read_epoch(database: CardDatabase, connection: sqlite3.Connection | None = None) -> _CatalogReadEpoch | None:
    epoch = _CATALOG_READ_EPOCH.get()
    if epoch is None or epoch.database is not database:
        return None
    connection = database.connection if connection is None else connection
    if epoch.connection is connection:
        if not connection.in_transaction:
            epoch.transaction_ended = True
        elif (not epoch.invalidated and connection.row_factory is sqlite3.Row
                and connection.total_changes == epoch.changes):
            return epoch
    # A later BEGIN or restored row factory cannot revive a lease after an
    # observed break. A caller's replacement transaction remains caller-owned.
    epoch.invalidated = True
    return None


def _reuse_catalog_rows(epoch: _CatalogReadEpoch) -> None:
    """Reuse only immutable SQL rows after an authoritative trust-version check."""
    conn = epoch.connection
    cache = epoch.database._thread_local
    previous = getattr(cache, "catalog_rows", None)
    cache.catalog_rows = None
    if previous is None or conn.text_factory is not str:
        return
    schema = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    if previous[0] != (conn, epoch.changes, epoch.version, schema):
        return
    # Decoded fields and prepared records never cross a transaction.
    for oid, row in previous[1].items():
        if oid not in epoch.rows:
            epoch.rows[oid] = _CatalogRead(row)
    for oid, rows in previous[2].items():
        epoch.ruling_rows.setdefault(oid, rows)


def _retain_catalog_rows(epoch: _CatalogReadEpoch) -> None:
    if (epoch.version is None or epoch.invalidated or epoch.transaction_ended
            or getattr(epoch.database._thread_local, "connection", None) is not epoch.connection
            or catalog_read_epoch(epoch.database) is not epoch):
        return
    db = epoch.database
    conn = epoch.connection
    if conn.text_factory is not str or len(epoch.rows) > 512:
        return
    schema = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    key = (conn, epoch.changes, epoch.version, schema)
    db._thread_local.catalog_rows = key, {oid: record.row for oid, record in epoch.rows.items()}, dict(epoch.ruling_rows)


@contextmanager
def pinned_catalog_reads(database: CardDatabase | None) -> Iterator[None]:
    """Hold a read-only SQLite snapshot for one authoritative action."""
    if type(database) is not CardDatabase or _native is None:
        yield
        return
    connection = database.connection
    if (type(connection) is not sqlite3.Connection or connection.in_transaction
            or connection.row_factory is not sqlite3.Row):
        # A nested read can already use the current epoch, but never owns an
        # existing transaction or the connection's caller-selected row factory.
        yield
        return
    query_only = bool(connection.execute("PRAGMA query_only").fetchone()[0])
    if not query_only:
        connection.execute("PRAGMA query_only = ON")
    try:
        connection.execute("BEGIN")
        epoch = _CatalogReadEpoch(database, connection, connection.total_changes)
        token = _CATALOG_READ_EPOCH.set(epoch)
        try:
            yield
            _retain_catalog_rows(epoch)
        finally:
            _CATALOG_READ_EPOCH.reset(token)
            if (not epoch.transaction_ended and getattr(database._thread_local, "connection", None) is connection
                    and connection.in_transaction):
                connection.execute("ROLLBACK")
    finally:
        if not query_only and getattr(database._thread_local, "connection", None) is connection:
            connection.execute("PRAGMA query_only = OFF")


class CardDatabase:
    def __init__(self, path: str | Path, *, expected_oracle_sha256: str | None = None):
        self._expected_oracle_sha256 = _configured_oracle_pin(Path(path), expected_oracle_sha256)
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(self.path)
        self._connections: list[sqlite3.Connection] = []
        self._connections_lock = threading.Lock()
        self._thread_local = threading.local()
        self._projection_prefix_ambiguity: dict[str, bool] = {}

    @property
    def connection(self) -> sqlite3.Connection:
        connection = getattr(self._thread_local, "connection", None)
        if connection is None:
            # CardDatabase is an immutable snapshot reader.  Give each worker
            # thread its own SQLite handle so durable persistence and derived
            # review work can run off the event loop without sharing cursors.
            connection = sqlite3.connect(self.path, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            try:
                self._check_snapshot(connection)
            except (sqlite3.Error, ValueError):
                connection.close()
                raise
            with self._connections_lock:
                self._connections.append(connection)
            self._thread_local.connection = connection
        else:
            self._check_snapshot(connection)
        return connection

    def _check_snapshot(self, connection: sqlite3.Connection) -> None:
        if self._expected_oracle_sha256 is None:
            return
        # data_version observes other writers, total_changes our handle.
        version = (connection, connection.total_changes,
                   connection.execute("PRAGMA data_version").fetchone()[0])
        if getattr(self._thread_local, "verified_version", None) == version:
            return
        metadata = dict(connection.execute(
            "SELECT key, value FROM metadata WHERE key IN ('oracle_source_sha256', 'oracle_projection_sha256', 'card_count')"
        ))
        _require_source_pin(metadata.get("oracle_source_sha256", ""), self._expected_oracle_sha256)
        count = connection.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        if not count or metadata.get("card_count") != str(count):
            raise ValueError("Incomplete pinned Oracle catalog")
        # Source pin and cardinality alone miss in-place edits to rules text.
        _require_source_pin(_oracle_projection_sha256(connection),
                            metadata.get("oracle_projection_sha256", ""))
        if not connection.in_transaction:
            self._thread_local.verified_version = version

    def pinned_reads(self):
        """Provide the adapter-owned snapshot to a scoped catalog reader."""
        return pinned_catalog_reads(self)

    def trust_cache_version(self) -> tuple | None:
        """Identify the catalog inputs of a current-source trust decision."""
        connection = self.connection
        if connection.row_factory is not sqlite3.Row:
            return None
        epoch = catalog_read_epoch(self, connection)
        if epoch is not None:
            if epoch.version is None:
                # Resolve BEGIN's deferred read before assigning a version.
                # SQLite's data_version then refers to the pinned snapshot.
                connection.execute("SELECT rootpage FROM sqlite_schema LIMIT 1").fetchone()
                epoch.version = connection.execute("PRAGMA data_version").fetchone()[0]
                _reuse_catalog_rows(epoch)
            return connection, epoch.changes, epoch.version
        if not connection.in_transaction:
            return connection, connection.total_changes, connection.execute("PRAGMA data_version").fetchone()[0]
        return None

    def _unpinned_rulings_cache_key(self, read, oracle_id: str) -> tuple | None:
        connection = self.connection
        if connection.in_transaction or connection.row_factory is not sqlite3.Row:
            return None
        # Check outside commits and local writes before reusing a ruling digest.
        version = connection.execute("PRAGMA data_version").fetchone()[0]
        return connection, connection.total_changes, version, read, oracle_id

    def close(self) -> None:
        with self._connections_lock:
            connections = tuple(self._connections)
            self._connections.clear()
        for connection in connections:
            connection.close()
        self._thread_local = threading.local()

    def __enter__(self) -> "CardDatabase":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def metadata(self) -> dict[str, str]:
        return {
            str(row["key"]): str(row["value"])
            for row in self.connection.execute("SELECT key, value FROM metadata")
        }

    @staticmethod
    def _row_to_card(row: sqlite3.Row, *, prepare_fields: bool = False) -> CardRecord | dict[str, Any]:
        build = dict if prepare_fields else CardRecord
        return build(
            oracle_id=str(row["oracle_id"]),
            name=str(row["name"]),
            mana_cost=str(row["mana_cost"]),
            mana_value=float(row["mana_value"]),
            type_line=str(row["type_line"]),
            oracle_text=str(row["oracle_text"]),
            power=row["power"],
            toughness=row["toughness"],
            loyalty=row["loyalty"],
            defense=row["defense"],
            colors=tuple(json.loads(row["colors_json"])),
            color_identity=tuple(json.loads(row["color_identity_json"])),
            keywords=tuple(json.loads(row["keywords_json"])),
            produced_mana=tuple(json.loads(row["produced_mana_json"])),
            layout=str(row["layout"]),
            released_at=str(row["released_at"]),
            legalities=dict(json.loads(row["legalities_json"])),
            faces=tuple(json.loads(row["faces_json"])),
            raw=dict(json.loads(row["raw_json"])),
        )

    def _oracle_row(self, oracle_id: str, *, _lease: _CatalogReadEpoch | None = None) -> sqlite3.Row | _CatalogRead:
        connection = self.connection if _lease is None else _lease.connection
        rows = None if _lease is None else _lease.rows
        key = oracle_id
        if _lease is None and type(oracle_id) is str:
            epoch = catalog_read_epoch(self, connection)
            if epoch is not None:
                rows = epoch.rows
            elif not connection.in_transaction and connection.row_factory is sqlite3.Row:
                rows = characteristic_card_row_cache(self)
                # Ordinary read frames still exclude obsolete handles and writes.
                if rows is not None:
                    key = _frame_oracle_row_key(connection, oracle_id)
        row = rows.get(key) if rows is not None else None
        if row is None:
            row = connection.execute(
                "SELECT * FROM cards WHERE oracle_id = ?", (oracle_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown oracle_id: {oracle_id}")
            if rows is not None:
                row = rows[key] = _CatalogRead(row)
        return row

    def prepare_battlefield_rows(self, cards, card_type) -> None:
        """Warm raw printing rows under the existing catalog read lease."""
        collect = getattr(_native, "uncached_battlefield_catalog_ids", None)
        if (collect is None or type(self) is not CardDatabase or type(cards) is not dict
                or card_type.__getattribute__ is not object.__getattribute__
                or CardDatabase._oracle_row is not _STOCK_CATALOG_ROW
                or CardDatabase._oracle_row.__code__ is not _STOCK_CATALOG_ROW_CODE
                or "_oracle_row" in self.__dict__):
            return
        epoch = catalog_read_epoch(self)
        if epoch is None or epoch.battlefield_loaded:
            return
        epoch.battlefield_loaded = True
        missing = collect(cards, card_type, epoch.rows)
        if len(missing) < 4:
            return
        placeholders = ", ".join("?" for _ in missing)
        rows = epoch.connection.execute(
            f"SELECT * FROM cards WHERE oracle_id IN ({placeholders})", missing,
        )
        for row in rows:
            epoch.rows[row["oracle_id"]] = _CatalogRead(row)

    def require_oracle_id(self, oracle_id: str) -> None:
        """Raise KeyError if the pinned card row does not exist."""
        self._oracle_row(oracle_id)

    def by_oracle_id(self, oracle_id: str) -> CardRecord:
        row = self._oracle_row(oracle_id)
        if not isinstance(row, _CatalogRead):
            return self._row_to_card(row)
        if _native is None or type(self) is not CardDatabase or "_row_to_card" in self.__dict__:
            return self._row_to_card(row.row)
        fields = self._catalog_row_fields(row)
        if row.prepared_record is None and (prepare := getattr(_native, "prepare_catalog_record", None)) is not None:
            row.prepared_record = prepare(fields)
        if row.prepared_record is not None:
            return row.prepared_record.materialize(CardRecord, deepcopy)
        return _native.materialize_catalog_record(fields, CardRecord, deepcopy)

    def _catalog_row_fields(self, row: _CatalogRead) -> dict[str, Any]:
        if row.fields is None:
            row.fields = self._row_to_card(row.row, prepare_fields=True)
        return row.fields

    def _catalog_program_source(self, oracle_id: str) -> _CatalogProgramSource | None:
        """Read the source validation uses from an already owned catalog row."""
        if (_native is None or type(self) is not CardDatabase or type(oracle_id) is not str
                or CardRecord is not _STOCK_CARD_RECORD):
            return None
        for name, reader, code in _STOCK_CATALOG_PROGRAM_READERS:
            current = getattr(CardDatabase, name)
            if name in self.__dict__ or current is not reader or current.__code__ is not code:
                return None
        lease = catalog_read_epoch(self)
        if lease is None:
            rows = characteristic_card_row_cache(self, create=False)
            if (rows is None or CardDatabase.connection is not _STOCK_CATALOG_CONNECTION
                    or CardDatabase.connection.fget.__code__ is not _STOCK_CATALOG_CONNECTION_CODE):
                return None
            connection = self.connection
            if (type(connection) is not sqlite3.Connection or connection.in_transaction
                    or connection.row_factory is not sqlite3.Row):
                return None
            # Reuse only decoded frame rows. A first read or an invalidated row
            # still goes through the normal record reader and its error path.
            row = rows.get(_frame_oracle_row_key(connection, oracle_id))
            if type(row) is not _CatalogRead or row.fields is None:
                return None
        else:
            row = self._oracle_row(oracle_id, _lease=lease)
        if row.program_source is None:
            # Decode all columns once as for a full record. Narrow reads must
            # still see a malformed row without exposing its nested containers.
            fields = self._catalog_row_fields(row)
            oracle_text = fields["oracle_text"]
            row.program_source = _CatalogProgramSource(
                fields["oracle_id"], fields["name"], fields["layout"], oracle_text,
                hashlib.sha256(oracle_text.encode("utf-8")).hexdigest(),
            )
        return row.program_source

    def ambiguous_projection_prefixes(self, prefixes: set[str]) -> set[str]:
        """Find short definition collisions with bounded seeks on the catalog key."""
        cached = self._projection_prefix_ambiguity
        ambiguous = set()
        for prefix in prefixes:
            collision = cached.get(prefix)
            if collision is None:
                row = self.connection.execute(
                    "SELECT oracle_id FROM cards WHERE oracle_id >= ? ORDER BY oracle_id LIMIT 1 OFFSET 1",
                    (prefix,),
                ).fetchone()
                collision = row is not None and row[0][:8] == prefix
                if len(cached) < 1024:
                    cached[prefix] = collision
            if collision:
                ambiguous.add(prefix)
        return ambiguous

    def image_uris(self, oracle_id_or_prefix: str) -> tuple[dict[str, Any], ...]:
        """Return Scryfall CDN image references captured by the bulk import.

        Prefixes are accepted because projected clients receive an eight-character
        Oracle identifier. Ambiguous prefixes and databases created before schema
        version 2 fail closed instead of selecting the wrong art.
        """

        prefix_pattern = f"{oracle_id_or_prefix}%"
        bounds = _image_prefix_bounds(oracle_id_or_prefix)
        cte = ""
        source = "card_images"
        condition = "oracle_id LIKE ?"
        parameters = (prefix_pattern,)
        if bounds:
            # SQLite's case-insensitive LIKE cannot seek the existing binary
            # index. Seek the possible ASCII prefix ranges, then apply LIKE
            # to retain the same matching and ambiguity behavior.
            ranges = ", ".join("(?, ?)" for _ in bounds)
            cte = f"WITH prefixes(first, past_last) AS (VALUES {ranges})"
            source = "prefixes CROSS JOIN card_images"
            condition = f"oracle_id >= first AND oracle_id < past_last AND {condition}"
            parameters = (*(bound for pair in bounds for bound in pair), prefix_pattern)
        try:
            rows = self.connection.execute(
                f"""
                {cte}
                SELECT oracle_id, face_index, small_uri, normal_uri, large_uri,
                       png_uri, art_crop_uri
                FROM {source}
                WHERE {condition}
                ORDER BY oracle_id, face_index
                """,
                parameters,
            ).fetchall()
        except sqlite3.OperationalError:
            return ()
        oracle_ids = {str(row["oracle_id"]) for row in rows}
        if len(oracle_ids) > 1:
            raise KeyError(f"Ambiguous oracle_id prefix: {oracle_id_or_prefix}")
        return tuple(
            {
                "oracle_id": str(row["oracle_id"]),
                "face_index": int(row["face_index"]),
                "small": row["small_uri"],
                "normal": row["normal_uri"],
                "large": row["large_uri"],
                "png": row["png_uri"],
                "art_crop": row["art_crop_uri"],
            }
            for row in rows
        )

    def default_token_image(self, name: str, size: str, *, art_key: str | None = None) -> dict[str, Any] | None:
        """Find same-named pinned token art, optionally matching a creation shape."""
        normalized = normalize_card_name(name)
        without_suffix = normalized.removesuffix(" token")
        if not normalized or size not in {"small", "normal", "large", "png", "art_crop"}:
            return None
        try:
            rows = self.connection.execute(
                """
                SELECT c.layout, c.faces_json, c.type_line, c.power, c.toughness,
                       c.colors_json, c.keywords_json, a.normalized_alias, i.*
                FROM aliases a
                JOIN cards c ON c.oracle_id = a.oracle_id
                JOIN card_images i ON i.oracle_id = c.oracle_id
                WHERE a.normalized_alias IN (?, ?) AND c.layout IN ('token', 'double_faced_token')
                ORDER BY (a.normalized_alias = ?) DESC, c.released_at DESC, c.oracle_id, i.face_index
                """,
                (normalized, without_suffix, normalized),
            )
            for row in rows:
                uri = row[f"{size}_uri"]
                if not uri:
                    continue
                face = row["face_index"]
                if art_key is not None:
                    if row["layout"] != "token":
                        continue
                    if token_art_key(row["type_line"], row["power"], row["toughness"],
                                     json.loads(row["colors_json"]), json.loads(row["keywords_json"])) != art_key:
                        continue
                if row["layout"] == "double_faced_token":
                    faces = json.loads(row["faces_json"])
                    if face >= len(faces) or normalize_card_name(faces[face].get("name") or "") != row["normalized_alias"]:
                        continue
                return {"oracle_id": str(row["oracle_id"]), "face_index": face, size: uri}
        except sqlite3.OperationalError:
            return None
        return None

    def iter_cards(
        self,
        *,
        commander_legal_only: bool = False,
        limit: int | None = None,
    ) -> Iterable[CardRecord]:
        """Iterate the pinned Oracle corpus without loading it all in memory."""

        query = "SELECT * FROM cards ORDER BY oracle_id"
        parameters: tuple[Any, ...] = ()
        if commander_legal_only:
            query = (
                "SELECT * FROM cards "
                "WHERE json_extract(legalities_json, '$.commander') = 'legal' "
                "ORDER BY oracle_id"
            )
        if limit is not None:
            if int(limit) < 0:
                raise ValueError("limit must be nonnegative")
            query += " LIMIT ?"
            parameters = (int(limit),)
        cursor = self.connection.execute(query, parameters)
        for row in cursor:
            yield self._row_to_card(row)

    def lookup(
        self,
        name: str,
        *,
        fuzzy: bool = True,
        nameable_only: bool = False,
        prefer_deck_cards: bool = True,
    ) -> CardRecord:
        """Resolve an alias using starting-deck card precedence by default.

        In-game name choices and older rules lookups use the existing alias
        order. The fuzzy flag enables suggestions on a miss.
        """
        if nameable_only and "//" in name:
            raise KeyError("Choose a single Oracle name")
        normalized = normalize_card_name(name)
        # The compact catalog omits printing flags for playtest variants. Among
        # equally strong card aliases, recognize formats collectively, including
        # bans and restrictions. The caller validates the submitted format.
        row = self.connection.execute(
            """
            SELECT c.*
            FROM aliases a
            JOIN cards c ON c.oracle_id = a.oracle_id
            WHERE a.normalized_alias = :name
              AND (:nameable_only = 0 OR c.layout NOT IN (SELECT value FROM json_each(:noncards)))
            ORDER BY CASE WHEN :prefer_deck_cards THEN c.layout IN (
                         SELECT value FROM json_each(:nondeck)
                     ) END,
                     (c.layout = 'art_series') ASC,
                     a.priority DESC,
                     CASE WHEN :prefer_deck_cards THEN EXISTS (
                         SELECT 1 FROM json_each(c.legalities_json)
                         WHERE value IN ('legal', 'banned', 'restricted')
                     ) END DESC,
                     c.released_at DESC,
                     c.oracle_id
            LIMIT 1
            """,
            {
                "name": normalized,
                "noncards": _NONCARD_LAYOUTS_JSON,
                "nondeck": _NONDECK_LAYOUTS_JSON,
                "nameable_only": int(nameable_only),
                "prefer_deck_cards": int(prefer_deck_cards and not nameable_only),
            },
        ).fetchone()
        alternate = english_printing_aliases().get(normalized)
        if alternate is not None:
            oid, canonical, _ = alternate
            if self.connection.execute(
                "SELECT 1 FROM aliases WHERE normalized_alias = ? AND oracle_id != ? LIMIT 1",
                (normalized, oid),
            ).fetchone() is not None:
                raise KeyError(f"Ambiguous English printing name: {name}")
            card = self.by_oracle_id(oid)
            if card.name != canonical or card.layout in _NONCARD_LAYOUTS:
                raise KeyError(f"Stale English printing name: {name}")
            return card
        if row is not None:
            return self._row_to_card(row)
        if not fuzzy:
            raise KeyError(f"Card not found: {name}")
        suggestions = self.suggest(name, limit=8)
        if suggestions:
            raise KeyError(f"Card not found: {name}. Suggestions: {', '.join(suggestions)}")
        raise KeyError(f"Card not found: {name}")

    def _printing_matches(self, needle: str):
        for key, (_, _, spelling) in english_printing_aliases().items():
            if needle in key:
                try:
                    card = self.lookup(spelling, fuzzy=False)
                except KeyError:
                    continue
                yield key, spelling, card

    def suggest(self, name: str, *, limit: int = 8) -> list[str]:
        normalized = normalize_card_name(name)
        prefix = normalized[: max(2, min(8, len(normalized)))] + "%"
        rows = self.connection.execute(
            """
            SELECT DISTINCT alias, normalized_alias
            FROM aliases
            WHERE normalized_alias LIKE ?
            ORDER BY priority DESC, alias
            LIMIT 100
            """,
            (prefix,),
        ).fetchall()
        candidates = {str(row["normalized_alias"]): str(row["alias"]) for row in rows}
        if len(candidates) < 10:
            extra = self.connection.execute(
                "SELECT DISTINCT alias, normalized_alias FROM aliases LIMIT 50000"
            ).fetchall()
            for row in extra:
                candidates.setdefault(str(row["normalized_alias"]), str(row["alias"]))
        for key, spelling, _ in self._printing_matches(normalized[:4]):
            candidates.setdefault(key, spelling)
        matches = difflib.get_close_matches(normalized, candidates.keys(), n=limit, cutoff=0.45)
        return [candidates[match] for match in matches]

    def search_card_names(self, query: str, *, limit: int = 16) -> list[CardRecord]:
        """Find distinct Oracle cards by canonical name or face alias."""
        name = normalize_card_name(query)
        if not name:
            return []
        rows = self.connection.execute(
            """
            WITH matching AS (
                SELECT oracle_id, MIN(CASE
                    WHEN normalized_alias = ? THEN 0
                    WHEN instr(normalized_alias, ?) = 1 THEN 1
                    ELSE 2 END) AS relevance
                FROM aliases
                WHERE instr(normalized_alias, ?) > 0
                GROUP BY oracle_id
            )
            SELECT c.*, m.relevance
            FROM matching m JOIN cards c ON c.oracle_id = m.oracle_id
            WHERE c.layout NOT IN (SELECT value FROM json_each(?))
            ORDER BY m.relevance, c.normalized_name, c.oracle_id
            LIMIT ?
            """,
            (name, name, name, _NONCARD_LAYOUTS_JSON, limit),
        ).fetchall()
        ranked = {row["oracle_id"]: (row["relevance"], self._row_to_card(row)) for row in rows}
        for key, _, card in self._printing_matches(name):
            score = 0 if key == name else 1 if key.startswith(name) else 2
            if card.oracle_id not in ranked or score < ranked[card.oracle_id][0]:
                ranked[card.oracle_id] = (score, card)
        ordered = sorted(ranked.values(), key=lambda pair: (
            pair[0], normalize_card_name(pair[1].name), pair[1].oracle_id))
        return [card for _, card in ordered[:None if limit < 0 else limit]]

    def rulings(self, card_or_oracle_id: str | CardRecord) -> list[Ruling]:
        oracle_id = (
            card_or_oracle_id.oracle_id
            if isinstance(card_or_oracle_id, CardRecord)
            else card_or_oracle_id
        )
        connection = self.connection
        epoch = catalog_read_epoch(self, connection) if type(self) is CardDatabase and type(oracle_id) is str else None
        rows = epoch.ruling_rows.get(oracle_id) if epoch is not None else None
        if rows is None and epoch is not None:
            rows = self._batch_pinned_rulings(epoch, oracle_id)
        if rows is None:
            rows = connection.execute(
                """
                SELECT oracle_id, published_at, source, comment
                FROM rulings
                WHERE oracle_id = ?
                ORDER BY published_at, id
                """,
                (oracle_id,),
            ).fetchall()
            if epoch is not None and len(epoch.ruling_rows) < 512:
                epoch.ruling_rows[oracle_id] = tuple(rows)
        return [
            Ruling(
                oracle_id=str(row["oracle_id"]),
                published_at=str(row["published_at"]),
                source=str(row["source"]),
                comment=str(row["comment"]),
            )
            for row in rows
        ]

    @staticmethod
    def _batch_pinned_rulings(epoch: _CatalogReadEpoch, requested: str) -> tuple[sqlite3.Row, ...] | None:
        """Warm ruling rows for already selected catalog cards in the same read transaction."""
        capacity = 512 - len(epoch.ruling_rows)
        if requested not in epoch.rows or capacity < 4:
            return None
        missing = [requested, *(key for key in epoch.rows if key != requested and key not in epoch.ruling_rows)][:capacity]
        if len(missing) < 4:
            return None
        grouped: dict[str, list[sqlite3.Row]] = {key: [] for key in missing}
        placeholders = ", ".join("?" for _ in missing)
        for row in epoch.connection.execute(
            f"SELECT oracle_id, published_at, source, comment FROM rulings WHERE oracle_id IN ({placeholders}) "
            "ORDER BY oracle_id, published_at, id", missing,
        ):
            grouped[row["oracle_id"]].append(row)
        epoch.ruling_rows.update((key, tuple(rows)) for key, rows in grouped.items())
        return epoch.ruling_rows[requested]

    def search(
        self,
        query: str,
        *,
        limit: int = 20,
        oracle_text: bool = True,
    ) -> list[CardRecord]:
        metadata = self.metadata()
        rows: Sequence[sqlite3.Row]
        if metadata.get("fts_enabled") == "1":
            try:
                rows = self.connection.execute(
                    """
                    SELECT c.*
                    FROM cards_fts f
                    JOIN cards c ON c.oracle_id = f.oracle_id
                    WHERE cards_fts MATCH ?
                    LIMIT ?
                    """,
                    (query, limit),
                ).fetchall()
                return [self._row_to_card(row) for row in rows]
            except sqlite3.OperationalError:
                pass
        term = f"%{query}%"
        if oracle_text:
            rows = self.connection.execute(
                "SELECT * FROM cards WHERE name LIKE ? OR oracle_text LIKE ? LIMIT ?",
                (term, term, limit),
            ).fetchall()
        else:
            rows = self.connection.execute(
                "SELECT * FROM cards WHERE name LIKE ? LIMIT ?", (term, limit)
            ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def source_text_changes(
        self, earlier: CardDatabase, oracle_id: str, *, rulings: bool,
    ) -> list[dict[str, Any]]:
        """Return changed source excerpts for card-data review."""
        if rulings:
            return _changed_rulings(earlier.rulings(oracle_id), self.rulings(oracle_id))
        return _changed_oracle_text(
            earlier.by_oracle_id(oracle_id).oracle_text, self.by_oracle_id(oracle_id).oracle_text,
        )

    def rules_digest(
        self,
        names: Iterable[str],
        *,
        include_rulings: bool = True,
        max_rulings_per_card: int | None = None,
        format: str = "markdown",
    ) -> str | list[dict[str, Any]]:
        payload: list[dict[str, Any]] = []
        seen: set[str] = set()
        for name in names:
            card = self.lookup(name)
            if card.oracle_id in seen:
                continue
            seen.add(card.oracle_id)
            rulings = self.rulings(card) if include_rulings else []
            if max_rulings_per_card is not None:
                rulings = rulings[-max_rulings_per_card:]
            originals = _original_expansions(card)
            payload.append(
                {
                    "name": card.name,
                    "oracle_id": card.oracle_id,
                    "mana_cost": card.mana_cost,
                    "mana_value": card.mana_value,
                    "type_line": card.type_line,
                    "oracle_text": card.oracle_text,
                    "power": card.power,
                    "toughness": card.toughness,
                    "loyalty": card.loyalty,
                    "keywords": list(card.keywords),
                    "produced_mana": list(card.produced_mana),
                    "faces": list(card.faces),
                    "original_expansions_206_3": originals,
                    **({"card_set_archive_206_5": CARD_SET_ARCHIVE} if originals else {}),
                    "rulings": [
                        {
                            "published_at": ruling.published_at,
                            "source": ruling.source,
                            "comment": ruling.comment,
                        }
                        for ruling in rulings
                    ],
                }
            )
        if format == "json":
            return payload
        if format != "markdown":
            raise ValueError("format must be 'markdown' or 'json'")
        sections: list[str] = []
        for item in payload:
            heading = f"### {item['name']}"
            line = f"{item['mana_cost']} — {item['type_line']} — MV {item['mana_value']:g}"
            stats = []
            if item["power"] is not None or item["toughness"] is not None:
                stats.append(f"P/T {item['power']}/{item['toughness']}")
            if item["loyalty"] is not None:
                stats.append(f"Loyalty {item['loyalty']}")
            if item["keywords"]:
                stats.append("Keywords: " + ", ".join(item["keywords"]))
            body = item["oracle_text"] or "(No Oracle text.)"
            section = [heading, line]
            if stats:
                section.append("; ".join(stats))
            section.append(body)
            if item["original_expansions_206_3"]:
                expansions = ", ".join(code.replace("_", " ").title()
                                       for code in item["original_expansions_206_3"])
                section.append(f"Original names under CR 206.3 in {expansions} "
                               f"([Card Set Archive]({item['card_set_archive_206_5']}))")
            if item["rulings"]:
                section.append("Rulings:")
                for ruling in item["rulings"]:
                    section.append(
                        f"- {ruling['published_at']} [{ruling['source']}]: {ruling['comment']}"
                    )
            sections.append("\n\n".join(section))
        return "\n\n".join(sections)

    def compact_brief(self, name: str, *, max_text: int = 280) -> dict[str, Any]:
        card = self.lookup(name)
        return {
            "name": card.name,
            "mana_cost": card.mana_cost,
            "mana_value": card.mana_value,
            "type_line": card.type_line,
            "oracle_text": truncate(card.oracle_text, max_text),
            "power_toughness": (
                f"{card.power}/{card.toughness}"
                if card.power is not None or card.toughness is not None
                else None
            ),
            "keywords": list(card.keywords),
            "produced_mana": list(card.produced_mana),
        }


_STOCK_CARD_RECORD = CardRecord
_STOCK_CATALOG_ROW = CardDatabase._oracle_row
_STOCK_CATALOG_ROW_CODE = _STOCK_CATALOG_ROW.__code__
_STOCK_CATALOG_CONNECTION = CardDatabase.connection
_STOCK_CATALOG_CONNECTION_CODE = CardDatabase.connection.fget.__code__
_STOCK_CATALOG_PROGRAM_READERS = tuple(
    (name, reader, reader.__code__)
    for name in ("by_oracle_id", "_oracle_row", "_row_to_card", "_catalog_row_fields", "rulings")
    for reader in (getattr(CardDatabase, name),)
)
