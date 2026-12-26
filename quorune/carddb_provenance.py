"""Catalog provenance, source-pin verification, frame review, and text diffs."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import difflib
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from .carddb_models import CardRecord, Ruling
from .prototype_model import PrototypeSpec
from .util import iter_jsonl, normalize_card_name, stable_json


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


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


def _oracle_projection_sha256(connection: sqlite3.Connection) -> str:
    """Bind imported SQLite values to the build, including per-face Oracle text."""
    digest = hashlib.sha256()
    for row in connection.execute("SELECT * FROM cards ORDER BY oracle_id"):
        # Use one encoder across native and Python readers. Newlines in text
        # are escaped by JSON, so a row cannot absorb a neighboring row.
        digest.update(json.dumps(tuple(row), separators=(",", ":"), allow_nan=False).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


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
        from .carddb import _combined_faces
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


__all__ = [
    "CARD_SET_ARCHIVE",
    "ExpansionSymbolReview",
    "FrameDescription",
    "OriginalExpansion",
    "PrintingReference",
    "_changed_oracle_text",
    "_changed_rulings",
    "_configured_oracle_pin",
    "_oracle_projection_sha256",
    "_original_expansions",
    "_require_source_pin",
    "_ruling_text",
    "_verify_frame_batch",
    "_verify_frame_review",
    "_wording",
    "file_sha256",
]
