from __future__ import annotations

import json
import re
import tempfile
import time
from collections import Counter
from collections.abc import Mapping
from datetime import date
import urllib.error
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Iterator, Literal

from .carddb import CardDatabase, CardRecord, catalog_read_epoch, pinned_catalog_reads
from .commander_pairing_model import CommanderPairingKind, pairing_fields
from .card_printing import CardPrinting, normalized_printing_name
from .designated_construction import (
    ConstructionGrant, DesignatedConstructionSpec, commander_identity, printed_identity,
    IdentitySnapshot, requires_pregame_color,
)
from .https_fetch import (
    HttpsFetchBudget, HttpsFetchBudgetExpired, HttpsFetchPolicyError, open_public_https_get,
)
from .native_rules import native as _native
from .util import stable_json, unique_preserving_order
from .version import __version__

MOXFIELD_ID_RE = re.compile(r"[A-Za-z0-9_-]{10,64}")
MOXFIELD_HOSTS = frozenset({"moxfield.com", "www.moxfield.com"})
_MOXFIELD_API_HOSTS = frozenset({"api.moxfield.com", "api2.moxfield.com"})
_MAX_DECK_EXPORT_BYTES = 8 * 1024 * 1024
QUANTITY_RE = re.compile(r"^\s*(?P<qty>\d+)\s*[xX]?\s+(?P<rest>.+?)\s*$")
SET_SUFFIX_RE = re.compile(
    r"\s+(?:\([A-Za-z0-9_]+\)|\[[A-Za-z0-9_]+\])(?:\s+[^#]+)?$"
)
TAG_RE = re.compile(r"\s+#!?[-\w]+")
_LINE_MARKERS_RE = re.compile(r"(?:\s+\*(?:CMDR|F|E)\*)+$", re.IGNORECASE)
DeckBoard = Literal["commander", "mainboard", "sideboard", "companion", "maybeboard", "tokens"]


@dataclass(slots=True)
class DeckEntry:
    name: str
    quantity: int = 1
    board: str = "mainboard"
    tags: list[str] = field(default_factory=list)
    printing: CardPrinting | None = None
    token_oracle_id: str | None = None
    circled: tuple[str, ...] = ()

    def printed_record(self, db: CardDatabase) -> CardRecord:
        replace(self)  # Revalidate a possibly mutated slot without changing the submission.
        card = db.lookup(self.name)
        if card.name == "Cryptic Spires":
            if not self.circled or self.quantity != 1:
                raise ValueError("Cryptic Spires requires two circled colors per physical entry")
            symbols = "".join("{" + c + "}" for c in self.circled)
            return replace(card, oracle_text=(card.oracle_text or "") + "\n" + symbols)
        if self.circled:
            raise ValueError("Only Cryptic Spires has circled colors")
        return card

    def __post_init__(self) -> None:
        if not isinstance(self.board, str) or not self.board.strip():
            raise ValueError("Deck board must be a nonempty name")
        if type(self.circled) not in (tuple, list) or (self.circled and (
                len(self.circled) != 2 or any(c not in tuple("WUBRG") for c in self.circled)
                or self.circled[0] == self.circled[1])):
            raise ValueError("Expected two distinct circled colors")
        self.circled = tuple(self.circled)
        self.board = self.board.strip().casefold()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "quantity": self.quantity,
            "board": self.board,
            "tags": list(self.tags),
            **({"circled": list(self.circled)} if self.circled else {}),
            **({"printing": self.printing.to_dict()} if self.printing else {}),
            **({"token_oracle_id": self.token_oracle_id} if self.token_oracle_id else {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckEntry":
        return cls(**{**data, "printing": CardPrinting.from_dict(data.get("printing"))})


@dataclass(frozen=True, slots=True)
class CommanderColorDeclaration:
    """Deck registration and proposed public reveal, never a runtime grant."""

    binding: IdentitySnapshot
    revealed: str

    def __post_init__(self):
        if type(self.binding) is not IdentitySnapshot:
            raise ValueError("Expected a commander color binding")
        self.binding.reveal(self.binding.designation, self.revealed)

    def verified_binding(self, record: CardRecord, physical: str) -> IdentitySnapshot:
        color = self.binding.reveal(physical, self.revealed)
        if self.binding != IdentitySnapshot.declare(record, physical, color):
            raise ValueError("Stale commander color declaration")
        return self.binding

    def to_dict(self):
        return {
            "oracle_id": self.binding.oracle_id,
            "printed": list(self.binding.printed),
            "designation": self.binding.designation,
            "chosen": self.binding.chosen,
            "paragraph": self.binding.paragraph,
            "revealed": self.revealed,
        }

    @classmethod
    def from_dict(cls, data):
        fields = {"oracle_id", "printed", "designation", "chosen", "paragraph", "revealed"}
        if type(data) is not dict or set(data) != fields or type(data["printed"]) is not list:
            raise ValueError("Malformed commander color declaration")
        return cls(IdentitySnapshot(data["oracle_id"], tuple(data["printed"]),
                                    data["designation"], data["chosen"], data["paragraph"]),
                   data["revealed"])


@dataclass(frozen=True, slots=True)
class ReviewedCommanderColor:
    """Host-only review sidecar. Never attach it to a game or a public view."""

    seat: str
    ref: str
    declaration: CommanderColorDeclaration = field(repr=False)

    def _read(self, card, record):
        from .model import CardInstance

        if (type(card) is not CardInstance or card.is_token or not card.is_commander
                or card.owner != self.seat or card.ref != self.ref
                or card.oracle_id != record.oracle_id or card.printed_name != record.name
                or card.initial_identity != IdentitySnapshot.capture(record)):
            raise ValueError("Wrong physical commander for color review")
        return self.declaration.verified_binding(record, card.commander_designation_id)

    def reveal(self, card, record):
        binding = self._read(card, record)
        if (card.zone != "command" or card.controller != self.seat
                or type(card.zone_change_counter) is not int or card.zone_change_counter != 0
                or type(card.object_id) is not str or not card.object_id.strip()):
            raise ValueError("Expected initial command zone placement")
        return RevealedCommanderColor(self, card.object_id, binding.chosen)


@dataclass(frozen=True, slots=True)
class RevealedCommanderColor:
    review: ReviewedCommanderColor
    object_id: str
    color: str

    def linked_color(self, card, record, paragraph: str):
        """Read the original choice across incarnations, never a copied CDA."""
        binding = self.review._read(card, record)
        if card.object_id != self.object_id or self.color != binding.chosen:
            raise ValueError("Mismatched physical reveal")
        if type(paragraph) is not str or paragraph != binding.paragraph:
            raise ValueError("Wrong commander color paragraph")
        subjects = (record.name.casefold(), "this", "this creature", "this card")
        if not any(paragraph == f"if {a} is your commander, choose a color before the game begins. {b} is the chosen color."
                   for a in subjects for b in subjects):
            raise ValueError("Unsupported linked commander color instruction")
        return binding.chosen


@dataclass(slots=True)
class DeckDefinition:
    name: str
    entries: list[DeckEntry]
    commanders: list[str]
    source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    commander_pairing: CommanderPairingKind | None = None

    color_declaration: CommanderColorDeclaration | None = field(default=None, kw_only=True)

    # Private submission positions, never separate playable objects.
    represented_slots: tuple[int, ...] = field(default=(), kw_only=True, repr=False)

    def starting_originals(self, card_db, slots=None):
        from .carddb import PhysicalLayout

        if slots is not None and self.represented_slots:
            raise ValueError("Conflicting substitute registrations")
        slots = self.represented_slots if slots is None else slots
        if (type(slots) is not tuple or any(type(i) is not int or i < 0 for i in slots)
                or len(set(slots)) != len(slots)):
            raise ValueError("Expected distinct zero-based starting deck slots")
        ordered = tuple(sorted(slots))
        cursor = offset = 0
        for entry in self.entries:
            if entry.board not in {"mainboard", "commander"}:
                continue
            if type(entry.quantity) is not int or entry.quantity < 1:
                raise ValueError("Invalid starting quantity")
            offset += entry.quantity
            if cursor < len(ordered) and ordered[cursor] < offset:
                original = entry.printed_record(card_db)
                if (original.oracle_id != card_db.lookup(entry.name).oracle_id
                        or not PhysicalLayout.read(original.layout).full_or_partial_reverse):
                    raise ValueError("Expected the original double-faced or meld card")
                while cursor < len(ordered) and ordered[cursor] < offset:
                    cursor += 1
        if cursor != len(ordered):
            raise ValueError("Substitute outside starting deck")
        return ordered

    def commander_format_issue(self, *, brawl: bool = False) -> str | None:
        """Validate optional import metadata at review and trusted setup."""
        value = self.metadata.get("format")
        if value is None:
            return None
        if not isinstance(value, str):
            return "Deck source declares format metadata of the wrong type"
        declared = value.strip().casefold()
        if declared and declared != "commander" and not (brawl and declared == "brawl"):
            return f"Deck source declares format {declared!r}; expected 'commander'"
        return None

    def total_cards(self, *, include_sideboard: bool = False) -> int:
        boards = {"mainboard", "commander"}
        if include_sideboard:
            boards.update({"sideboard", "companion"})
        return sum(entry.quantity for entry in self.entries if entry.board in boards)

    def expanded(self, boards: Iterable[str] = ("mainboard", "commander")) -> list[str]:
        allowed = set(boards)
        result: list[str] = []
        for entry in self.entries:
            if entry.board in allowed:
                result.extend([entry.name] * entry.quantity)
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "entries": [entry.to_dict() for entry in self.entries],
            "commanders": list(self.commanders),
            "source": self.source,
            "metadata": self.metadata,
            **pairing_fields(self.commander_pairing),
            **({"represented_slots": list(self.represented_slots)} if self.represented_slots else {}),
            **({"color_declaration": self.color_declaration.to_dict()}
               if self.color_declaration is not None else {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckDefinition":
        slots = data.get("represented_slots", [])
        if (type(slots) is not list or any(type(i) is not int or i < 0 for i in slots)
                or len(set(slots)) != len(slots)):
            raise ValueError("Invalid substitute registration")
        metadata = dict(data.get("metadata") or {})
        if "format" in data:
            metadata = _merge_format_declaration(data["format"], metadata)
        return cls(
            represented_slots=tuple(slots),
            name=str(data.get("name") or "Unnamed Deck"),
            entries=[DeckEntry.from_dict(entry) for entry in data.get("entries", [])],
            commanders=list(data.get("commanders") or []),
            color_declaration=(CommanderColorDeclaration.from_dict(data["color_declaration"])
                               if "color_declaration" in data else None),
            source=data.get("source"),
            metadata=metadata,
            commander_pairing=CommanderPairingKind(data["commander_pairing"]) if "commander_pairing" in data else None,
        )


@dataclass(frozen=True, slots=True)
class CommanderDeckConstraints:
    """Shared construction checks for canonical card records and proposed additions."""

    colors: frozenset[str]
    permissions: tuple[DesignatedConstructionSpec, ...] = ()

    @property
    def unbounded_maximum(self) -> bool:
        return any(spec.grant == ConstructionGrant.UNBOUNDED_MAXIMUM for spec in self.permissions)

    def permits_size(self, count: int, expected: int = 100) -> bool:
        return count == expected or (expected == 100 and count > expected and self.unbounded_maximum)

    def permits_progress(self, current: int, proposed: int) -> bool:
        if self.unbounded_maximum:
            return proposed >= min(current, 100)
        return min(current, 100) <= proposed <= max(current, 100)

    @classmethod
    def from_commanders(cls, commanders: Iterable[CardRecord]) -> CommanderDeckConstraints:
        from .compiler.designated_construction import compiled_designated_construction

        records = tuple(commanders)
        # No supported declaration authorizes a second commander.
        spec = compiled_designated_construction(records[0]) if len(records) == 1 else None
        return cls(commander_identity(records), (spec,) if spec is not None else ())

    @classmethod
    def preview_declared_color(cls, commander: CardRecord, designation: str, color: str):
        """Check a proposed single commander without granting setup permission."""
        snapshot = IdentitySnapshot.declare(commander, designation, color)
        constraints = cls.from_commanders((commander,))
        return cls(commander_identity((snapshot,)), constraints.permissions), snapshot

    def permits_identity(self, card: CardRecord) -> bool:
        return self.colors.issuperset(self.required_colors(card))

    def invalid_inclusions(self, cards: Iterable[CardRecord]) -> tuple[CardRecord, ...]:
        """A single extra spell color must satisfy the whole proposed list."""
        from .characteristic_evaluation import type_parts

        rejected = []
        spells = []
        extra = set()
        for card in cards:
            required = self.required_colors(card)
            if self.colors.issuperset(required):
                continue
            types, subtypes, supertypes = type_parts(card.type_line.partition(" // ")[0])
            if any(spec.grant in (ConstructionGrant.ANGEL, ConstructionGrant.PHYREXIAN)
                   for spec in self.permissions):
                from .compiler.characteristic_definition_nodes import has_compiled_changeling

                if has_compiled_changeling(card):
                    continue
            if any(spec.permits_off_color(types, subtypes, supertypes, card.mana_value)
                   for spec in self.permissions):
                continue
            if (types.intersection({"instant", "sorcery"})
                    and any(spec.grant == ConstructionGrant.SHARED_SPELL_COLOR for spec in self.permissions)):
                extra.update(required - self.colors)
                spells.append(card)
            else:
                rejected.append(card)
        if len(extra) > 1:
            rejected.extend(spells)
        return tuple(rejected)

    @staticmethod
    def required_colors(card: CardRecord) -> frozenset[str]:
        """Keep printed identity separate from the additional CR 903.5d land restriction."""
        from .basic_land_types import BASIC_LAND_MANA
        from .characteristic_evaluation import type_parts

        identity = printed_identity(card)
        types, subtypes, _ = type_parts(card.type_line.partition(" // ")[0])
        basic = subtypes.intersection(BASIC_LAND_MANA)
        if "land" not in types or not basic:
            return identity
        produced = set(card.produced_mana).intersection(BASIC_LAND_MANA.values())
        return identity.union(produced, (BASIC_LAND_MANA[subtype] for subtype in basic))

    @staticmethod
    def copy_issue(card: CardRecord, count: int, *, maximum: int = 1) -> str | None:
        if count <= 1:
            return None
        from .characteristic_evaluation import type_parts

        types, _, supertypes = type_parts(card.type_line.partition(" // ")[0])
        if "basic" in supertypes and "land" in types:
            return None
        from .compiler.deck_copy_limits import compiled_deck_copy_limit

        limit = compiled_deck_copy_limit(card)
        if limit is None:
            if count <= maximum:
                return None
            if maximum != 1:
                return f"{card.name} exceeds {maximum} combined copies"
            return f"Singleton warning: {count} copies of {card.name}"
        if limit.maximum is not None and count > limit.maximum:
            return f"Deck has {count} copies of {card.name}. Its printed limit is {limit.maximum}."
        return None


def is_conspiracy(card: CardRecord) -> bool:
    return card.type_line.strip().casefold() == "conspiracy"


def _construction_issue(card: CardRecord, *, supplemental=False, circled=False, draft_reserve=False) -> str | None:
    """Check the actual printed forms before legality or preview overrides."""
    from .characteristic_evaluation import type_parts

    # A printed choice cannot be inferred from produced_mana or deck metadata.
    oracle_lines = (getattr(card, "oracle_text", None) or "").splitlines()
    requires_circled = (
        "As you create your deck, circle two of the colors below." in oracle_lines
        or any(
            len(line) == 6
            and line[0] == "{" and line[2] == "}" and line[3] == "{" and line[5] == "}"
            and line[1] in "WUBRG" and line[4] in "WUBRG" and line[1] != line[4]
            for line in oracle_lines
        )
    )
    if requires_circled and not circled:
        return "Cryptic Spires requires unsupported circled colors during deck construction"
    lines = card.type_line.split("//")
    lines.extend(face.get("type_line") or "" for face in card.faces)
    from .carddb import supplementary_card

    from .cast_timing import unpaired_kindred

    special = supplementary_card(card)
    for line in lines:
        types = type_parts(line.partition("—")[0])[0]
        if "conspiracy" in types and not (draft_reserve and is_conspiracy(card)):
            return f"{card.name} is a conspiracy and cannot occupy a deck slot"
        if unpaired_kindred(types):
            return f"{card.name} requires another card type alongside Kindred"
    if special and not supplemental:
        return f"{card.name} is a nontraditional card and cannot occupy a Commander deck slot"
    if supplemental and not special:
        return "Supplementary decks require nontraditional cards"
    return None


@dataclass(frozen=True, slots=True)
class MatchPool:
    """Organizer-supplied physical slots in stable order. Owners index seats."""
    profile: Literal["constructed", "limited", "giant", "team", "conspiracy"]
    cards: tuple[str, ...]
    owners: tuple[int, ...] = ()
    product_counts: tuple[int, ...] = ()
    added_basics: tuple[int, ...] = ()
    # Original card slots represented by physical substitutes. A substitute
    # consumes the original slot, never a second playable or reserve slot.
    represented: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class MatchBoards:
    pool: MatchPool
    mains: tuple[tuple[int, ...], ...]
    sides: tuple[tuple[int, ...], ...]

    @staticmethod
    def reserve_slots(pool: MatchPool, mains: tuple[tuple[int, ...], ...]):
        """Derive the ordered reserve once from original physical slots."""
        constructed = pool.profile == "constructed"
        team = pool.profile == "team"
        size = len(mains)
        slots = range(len(pool.cards))
        used = set()
        minimum = 60 if constructed else 40
        for seat, row in enumerate(mains):
            if len(row) < minimum:
                raise ValueError(f"Minimum deck size is {minimum}")
            for i in row:
                if type(i) is not int or i not in slots or i in used or (team and pool.owners[i] != seat):
                    raise ValueError("Unavailable physical card")
                used.add(i)
        spare = tuple(i for i in slots if i not in used)
        if constructed and len(spare) > 15:
            raise ValueError("Sideboard exceeds 15")
        sides = tuple(tuple(i for i in spare if pool.owners[i] == seat)
                      for seat in range(size)) if team else (spare,)
        return sides

    def __post_init__(self):
        if (type(self.pool) is not MatchPool
                or any(type(rows) is not tuple or any(type(row) is not tuple for row in rows)
                       for rows in (self.mains, self.sides))
                or any(type(slot) is not int for row in self.sides for slot in row)
                or self.sides != self.reserve_slots(self.pool, self.mains)):
            raise ValueError("Inconsistent physical reserve slots")

    def exchange(self, loader: DeckLoader, mains, *, between_games: bool, tournament=None):
        if between_games is not True or len(mains) != len(self.mains):
            raise ValueError("Sideboarding requires the same roster between games")
        updated = loader.validate_match(self.pool, mains)
        if tournament is not None and tournament(self, updated) is not True:
            raise ValueError("Tournament policy rejected exchange")
        return updated


@dataclass(frozen=True, slots=True)
class MatchSetup:
    """Private registration. Keep reserve slots out of all in-game zones."""
    roster: tuple[tuple[str, ...], ...]
    boards: tuple[MatchBoards, ...]

    @staticmethod
    def validate_roster(roster):
        if type(roster) is not tuple or len(roster) < 2 or any(
                type(group) is not tuple or not group for group in roster):
            raise ValueError("Expected opposing players or teams")
        seats = tuple(seat for group in roster for seat in group)
        if (any(type(seat) is not str or not seat or seat != seat.strip() for seat in seats)
                or len(set(seats)) != len(seats)):
            raise ValueError("Expected unique seats")

    def __post_init__(self):
        self.validate_roster(self.roster)
        if type(self.boards) is not tuple or len(self.roster) != len(self.boards):
            raise ValueError("Expected opposing registered pools")
        for seats, board in zip(self.roster, self.boards, strict=True):
            if (type(board) is not MatchBoards or board.pool.profile != self.profile
                    or len(seats) != len(board.mains)):
                raise ValueError("Inconsistent registered seats")

    @property
    def profile(self) -> str:
        return self.boards[0].pool.profile

    @property
    def decks(self) -> dict[str, DeckDefinition]:
        return self.review_decks({})

    def reserve_owner(self, seat: str, slot: int, *, legal_owner: str | None = None) -> str:
        """Resolve a borrowed card by original pool slot, never by printed name."""
        from .model import CardInstance

        if type(slot) is not int or type(seat) is not str:
            raise ValueError("Invalid physical reserve selection")
        for seats, board in zip(self.roster, self.boards, strict=True):
            if seat not in seats:
                continue
            if len(board.sides) != len(seats):
                raise ValueError("Shared reserve has no individual starter")
            if slot in board.sides[seats.index(seat)]:
                return CardInstance.outside_owner(sideboard_starter=seat, legal_owner=legal_owner)
            break
        raise ValueError("Companion must occupy an owned sideboard slot")

    def review_decks(self, companions: Mapping[str, int]) -> dict[str, DeckDefinition]:
        """Companions use original pool indices. Draft selections use ordered reserve indices."""
        if not isinstance(companions, Mapping):
            raise ValueError("Expected companion pool slots by seat")
        choices = {}
        for owner, slot in companions.items():
            if type(owner) is not str or owner in choices or type(slot) is not int:
                raise ValueError("Expected one physical companion slot per owner")
            choices[self.reserve_owner(owner, slot)] = slot
        if choices and self.profile not in {"constructed", "limited", "conspiracy"}:
            raise ValueError("Individual pools required for companion selection")
        decks = {}
        for seats, board in zip(self.roster, self.boards, strict=True):
            for seat, main in zip(seats, board.mains, strict=True):
                entries = [DeckEntry(board.pool.cards[i]) for i in main]
                if self.profile == "conspiracy" or seat in choices:
                    reserve, = board.sides
                    for slot in reserve:
                        if slot == choices.get(seat):
                            entries.append(DeckEntry(board.pool.cards[slot], board="companion"))
                        elif self.profile == "conspiracy":
                            entries.append(DeckEntry(board.pool.cards[slot], board="sideboard"))
                # Translate physical pool indices once, after each sideboarding.
                # Reserve cards (including a companion) have no starting slot.
                represented = tuple(index for index, slot in enumerate(main)
                                    if slot in board.pool.represented)
                decks[seat] = DeckDefinition(seat, entries, [], represented_slots=represented)
        return decks


@dataclass(slots=True)
class CommanderDeckInventory:
    """Canonical playable copies and physical designations for review and setup."""

    records: dict[str, CardRecord]
    counts: Counter[str]
    board: Counter[str]
    declared: tuple[CardRecord, ...]
    declaration: CommanderColorDeclaration | None = None
    physical_entries: tuple[tuple[str, str, int], ...] = ()

    @staticmethod
    def take_commander(board: str, name: str, remaining: dict[str, int]) -> bool:
        """Explicit board copies are reserved before allocating mainboard copies."""
        if board == "commander":
            return True
        if remaining.get(name, 0) <= 0:
            return False
        remaining[name] -= 1
        return True

    @classmethod
    def resolve(cls, card_db: CardDatabase, deck: DeckDefinition, *, preview=False) -> CommanderDeckInventory:
        records: dict[str, CardRecord] = {}
        counts: Counter[str] = Counter()
        board: Counter[str] = Counter()
        physical = []
        if deck.represented_slots:
            deck.starting_originals(card_db)
        for entry in deck.entries:
            if entry.board not in {"commander", "mainboard"}:
                continue
            if type(entry.quantity) is not int or entry.quantity <= 0:
                raise ValueError("Playable deck entries must have positive integer quantities")
            card = entry.printed_record(card_db) if entry.circled else card_db.lookup(entry.name)
            if issue := _construction_issue(card, circled=preview and bool(entry.circled)):
                raise ValueError(issue)
            records[card.name] = card
            physical.append((entry.board, card.name, entry.quantity))
            counts[card.name] += entry.quantity
            if entry.board == "commander":
                board[card.name] += entry.quantity
        # An explicit list defines the designations. Extra board entries then
        # fail the physical match check below, before any pairing is attempted.
        if len(deck.commanders) > 2 or (not deck.commanders and board.total() > 2):
            raise ValueError("Commander setup permits at most two designated commanders")
        if deck.commander_pairing is not None and (
            (len(deck.commanders) or board.total()) != 2
            or not isinstance(deck.commander_pairing, CommanderPairingKind)
        ):
            raise ValueError("A pairing choice requires two designated commanders and one valid permission")
        declared = tuple(card_db.lookup(name) for name in deck.commanders)
        return cls(records, counts, board, declared, deck.color_declaration, tuple(physical))

    def preview_identity(self, *, seat: str):
        return self.preview_designation(seat=seat)[1]

    def preview_designation(self, *, seat: str, declarations=()):
        records, constraints, _ = self.review_designation(seat=seat, declarations=declarations)
        return records, constraints

    def review_designation(self, *, seat: str, declarations=()):
        """Allocate physical references in the registration order."""
        from .commander import commander_designation_id

        if type(seat) is not str or not seat or seat != seat.strip():
            raise ValueError("Expected an exact physical seat")
        records = self._designations(required=True, seat=seat, preview=True)
        if type(declarations) is not tuple or (declarations and self.declaration is not None):
            raise ValueError("Conflicting color declarations")
        proposed = declarations or ((self.declaration,) if self.declaration is not None else ())
        if self.declaration is not None and len(records) != 1:
            raise ValueError("Color declaration requires one designated commander")
        if not proposed or not 1 <= len(records) <= 2:
            raise ValueError("Expected a commander declaration")
        identities = []
        used = 0
        # Use the same order as actual registration, even when the explicit
        # commander list is reversed relative to the physical deck entries.
        remaining = Counter(record.name for record in records) - self.board
        physical_records = []
        reviews = []
        serial = 0
        for board, name, quantity in self.physical_entries:
            for offset in range(1, min(quantity, len(records)) + 1):
                if self.take_commander(board, name, remaining):
                    physical_records.append((self.records[name], f"{seat}{serial + offset:02d}"))
            serial += quantity
        if Counter(r.oracle_id for r, _ in physical_records) != Counter(r.oracle_id for r in records):
            raise ValueError("Commander physical copies disagree with the designation")
        for index, (record, ref) in enumerate(physical_records, 1):
            if not requires_pregame_color(record):
                identities.append(record)
                continue
            if used >= len(proposed) or type(proposed[used]) is not CommanderColorDeclaration:
                raise ValueError("Missing physical commander declaration")
            declaration = proposed[used]
            physical = commander_designation_id(seat, index)
            identities.append(declaration.verified_binding(record, physical))
            reviews.append(ReviewedCommanderColor(seat, ref, declaration))
            used += 1
        if used != len(proposed):
            raise ValueError("Unexpected commander declaration")
        constraints = CommanderDeckConstraints(commander_identity(identities),
                                               CommanderDeckConstraints.from_commanders(records).permissions)
        if constraints.invalid_inclusions(self.records.values()):
            raise ValueError("Declared commander color identity violation")
        return records, constraints, tuple(reviews)

    def commanders(self, *, required: bool, seat: str | None = None) -> tuple[CardRecord, ...]:
        return self._designations(required=required, seat=seat, preview=False)

    def _designations(self, *, required: bool, seat: str | None, preview: bool) -> tuple[CardRecord, ...]:
        records = self.declared or tuple(self.records[name] for name in self.board.elements())
        if required and not records:
            raise ValueError("No commander was identified")
        designated = Counter(record.name for record in records)
        if designated - self.counts:
            raise ValueError("Every designated commander must exist in the submitted deck")
        if self.board - designated:
            raise ValueError("Commander-board entries must match the designated commander list")
        if self.declaration is not None and not preview:
            from .commander import commander_designation_id

            # The existing construction preview covers only a single commander.
            if type(self.declaration) is not CommanderColorDeclaration or len(records) != 1:
                raise ValueError("Color declaration requires one designated commander")
            binding = self.declaration.binding
            prefix, separator, suffix = binding.designation.rpartition(":")
            proposed = prefix.removeprefix("commander:")
            if not separator or suffix != "1" or not proposed.strip():
                raise ValueError("Invalid commander color designation")
            physical = commander_designation_id(proposed if seat is None else seat, 1)
            self.declaration.verified_binding(records[0], physical)
        # Both deck review and validated_commander_counts reach this boundary.
        # An arbitrary metadata color cannot stand in for setup revelation.
        for record in records:
            if requires_pregame_color(record) and not preview:
                raise ValueError(f"{record.name} requires an unsupported pregame commander color choice")
        return records


class DeckParseError(ValueError):
    pass


class MoxfieldFetchError(RuntimeError):
    pass


class _DeckExportError(RuntimeError):
    pass


def _read_public_deck_export(
    endpoint: str, *, headers: dict[str, str], allowed_hosts: frozenset[str], timeout: float,
    budget: HttpsFetchBudget,
) -> tuple[str, str]:
    try:
        with open_public_https_get(
            endpoint, headers=headers, allowed_hosts=allowed_hosts, timeout=timeout,
            provider="The deck provider", budget=budget,
        ) as response:
            raw = budget.read(response, _MAX_DECK_EXPORT_BYTES + 1)
            if len(raw) > _MAX_DECK_EXPORT_BYTES:
                raise _DeckExportError("The public deck export is too large")
            return raw.decode("utf-8-sig"), response.headers.get("Content-Type", "")
    except HttpsFetchPolicyError as exc:
        raise _DeckExportError(str(exc)) from exc


def _write_public_deck_cache(path: Path, payload: dict[str, Any], budget: HttpsFetchBudget) -> None:
    serialized = stable_json(payload)
    pending: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            pending = Path(handle.name)
            handle.write(serialized)
        budget.remaining()
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _strip_line_annotations(value: str) -> tuple[str, list[str], CardPrinting | None, bool]:
    tags = [match.group(0).strip() for match in TAG_RE.finditer(value)]
    value = TAG_RE.sub("", value).strip()
    suffix = _LINE_MARKERS_RE.search(value)
    markers = suffix.group().upper().split() if suffix else []
    value = value[:suffix.start()] if suffix else value
    if "*E*" in markers and "*F*" in markers:
        raise DeckParseError("A printing cannot be both foil and etched")
    finish = "etched" if "*E*" in markers else "foil" if "*F*" in markers else None
    commander = "*CMDR*" in markers
    match = re.fullmatch(r"(.*?)\s+\(([A-Za-z0-9_]+)\)\s+(\S+)", value)
    if not match:
        return value.strip(), tags, CardPrinting(finish=finish) if finish else None, commander
    name, set_code, collector = match.groups()
    return name.strip(), tags, CardPrinting.from_dict({
        "set_code": set_code.casefold(), "collector_number": collector,
        "finish": finish,
    }), commander


def _parse_text_entries(text: str) -> list[DeckEntry]:
    entries: list[DeckEntry] = []
    board = "mainboard"
    section_aliases = {
        "commander": "commander",
        "commanders": "commander",
        "mainboard": "mainboard",
        "deck": "mainboard",
        "maindeck": "mainboard",
        "sideboard": "sideboard",
        "maybeboard": "maybeboard",
        "considering": "maybeboard",
        "companion": "companion",
        "tokens": "tokens",
    }

    type_groups = {
        "creatures", "artifacts", "enchantments", "instants", "sorceries", "lands", "planeswalkers", "battles",
    }
    section_start = 0
    blank_ends_section = False
    for raw_line in text.removeprefix("\ufeff").splitlines():
        line = raw_line.strip()
        if not line:
            # A slash-prefixed leader block precedes an unlabelled main deck.
            # Bracketed groups and bare headings may have blank lines between cards.
            if blank_ends_section and len(entries) > section_start:
                board = "mainboard"
                blank_ends_section = False
            continue
        if line.startswith(";"):
            continue
        slash = line.startswith("//")
        heading = line.removeprefix("//").rstrip(":").strip()
        group = None if slash else re.fullmatch(r"\[([^\[\]]+)\]", heading)
        label = (group[1].strip() if group else heading).casefold()
        if label in section_aliases:
            board = section_aliases[label]
            section_start = len(entries)
            blank_ends_section = slash and board in {"commander", "companion"}
            continue
        if slash or group:
            # Custom groups subdivide a board. Ordinary // comments between
            # partners do not assign either card a different role.
            if board in {"commander", "companion"} and (group or label in type_groups):
                board = "mainboard"
                blank_ends_section = False
            continue
        quantity_match = QUANTITY_RE.match(line)
        if quantity_match:
            quantity = int(quantity_match.group("qty"))
            rest = quantity_match.group("rest")
        else:
            # Permissive mode: a lone card name defaults to one.
            quantity = 1
            rest = line
        card_name, tags, printing, is_commander_marker = _strip_line_annotations(rest)
        if not card_name:
            continue
        if is_commander_marker and board not in {"mainboard", "commander"}:
            raise DeckParseError(f"A commander marker conflicts with the {board} section")
        entry_board = "commander" if is_commander_marker else board
        entries.append(DeckEntry(name=card_name, quantity=quantity, board=entry_board, tags=tags, printing=printing))
    return entries


def _select_text_commander(entries: list[DeckEntry], commander: str, card_db: CardDatabase | None) -> None:
    # A room's primary name confirms a declared leader, including either half
    # of a pair. Never promote another copy when the export already assigned roles.
    declared = [entry for entry in entries if entry.board == "commander"]
    candidates = declared or [entry for entry in entries if entry.board == "mainboard"]
    key = normalized_printing_name(commander)
    match = next((entry for entry in candidates if normalized_printing_name(entry.name) == key), None)
    if match is None and card_db is not None:
        try:
            oracle_id = card_db.lookup(commander, fuzzy=False).oracle_id
            match = next((entry for entry in candidates
                          if card_db.lookup(entry.name, fuzzy=False).oracle_id == oracle_id), None)
        except KeyError as exc:
            raise DeckParseError("Could not resolve the commander or card name in the supplied deck") from exc
    if declared:
        if match is None:
            raise DeckParseError("The selected commander does not match a declared commander")
        return
    if match is None:
        entries.append(DeckEntry(commander, 1, "commander"))
    elif match.quantity > 1:
        match.quantity -= 1
        entries.append(replace(match, quantity=1, board="commander", tags=match.tags.copy()))
    else:
        match.board = "commander"


def parse_deck_text(
    text: str,
    *,
    name: str = "Imported Deck",
    commander: str | None = None,
    source: str | None = None,
    card_db: CardDatabase | None = None,
) -> DeckDefinition:
    from .deck_imports import parse_manabox_csv_entries

    entries = parse_manabox_csv_entries(text)
    if entries is None:
        entries = _parse_text_entries(text)
    if commander:
        _select_text_commander(entries, commander, card_db)
    commanders = unique_preserving_order(
        entry.name for entry in entries if entry.board == "commander" and entry.quantity > 0
    )
    if not entries:
        raise DeckParseError("No card lines were found")
    return DeckDefinition(name=name, entries=entries, commanders=commanders, source=source)


def _moxfield_card_printing(card: dict[str, Any], entry: dict[str, Any]) -> CardPrinting | None:
    faces = card.get("card_faces")
    return CardPrinting.from_dict({
        "scryfall_id": card.get("scryfall_id") or card.get("scryfallId"),
        "set_code": card.get("set"),
        "collector_number": card.get("cn") or card.get("collector_number"),
        "language": card.get("lang"),
        "finish": entry.get("finish") or ("foil" if entry.get("isFoil") is True else card.get("defaultFinish")),
        "provider_id": card.get("id"),
        "faces": [row.get("name") for row in faces if isinstance(row, dict)] if isinstance(faces, list) else (),
    })


def _extract_moxfield_board(
    board_value: Any,
    board_name: str,
) -> list[DeckEntry]:
    entries: list[DeckEntry] = []

    def visit(value: Any, inferred_name: str | None = None) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return

        card_obj = value.get("card") if isinstance(value.get("card"), dict) else None
        card_name = None
        if card_obj:
            card_name = card_obj.get("name") or card_obj.get("faceName")
        card_name = card_name or value.get("cardName") or value.get("name") or inferred_name
        quantity_key = next((key for key in ("quantity", "count", "qty") if key in value), None)
        if card_name and quantity_key is not None:
            quantity_int = value[quantity_key]
            if isinstance(quantity_int, str) and quantity_int.strip().isdecimal():
                quantity_int = int(quantity_int)
            if type(quantity_int) is not int or quantity_int <= 0:
                raise DeckParseError("Moxfield card quantities must be positive integers")
            tags_raw = value.get("tags") or value.get("categories") or []
            if isinstance(tags_raw, dict):
                tags = [str(tag) for tag, enabled in tags_raw.items() if enabled]
            elif isinstance(tags_raw, list):
                tags = [str(tag) for tag in tags_raw]
            else:
                tags = []
            entries.append(
                DeckEntry(
                    name=str(card_name),
                    quantity=quantity_int,
                    board=board_name,
                    tags=tags,
                    printing=_moxfield_card_printing(card_obj or value, value),
                )
            )
            return

        # The common Moxfield shape is a mapping keyed by card name.
        for key, child in value.items():
            if key in {
                "card",
                "quantity",
                "count",
                "qty",
                "tags",
                "categories",
                "boards",
            }:
                continue
            if isinstance(child, dict):
                visit(child, inferred_name=str(key))
            elif isinstance(child, list):
                visit(child)

    visit(board_value)
    # Each JSON row is visited once. The inventory counts canonical names
    # across rows while preserving each printing and its tags on import.
    return entries


def _is_neutral_format(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().casefold() in ("", "commander"))


def _merge_format_declaration(outer: Any, metadata: dict[str, Any]) -> dict[str, Any]:
    if _is_neutral_format(outer):
        if "format" not in metadata and isinstance(outer, str) and outer.strip():
            return {**metadata, "format": outer}
        return metadata
    return {**metadata, "format": outer}


def parse_moxfield_json(data: dict[str, Any], *, source: str | None = None) -> DeckDefinition:
    deck_name = str(data.get("name") or data.get("deckName") or "Moxfield Deck")
    entries: list[DeckEntry] = []
    board_candidates: list[tuple[str, Any]] = []

    boards = data.get("boards")
    if isinstance(boards, dict):
        for board_name, board_value in boards.items():
            board_candidates.append((str(board_name).strip().casefold(), board_value))

    for key in (
        "mainboard",
        "commanders",
        "commander",
        "sideboard",
        "companions",
        "companion",
        "maybeboard",
        "stickers",
    ):
        if key in data:
            board_candidates.append((key, data[key]))

    aliases = {
        "commanders": "commander",
        "commander": "commander",
        "mainboard": "mainboard",
        "sideboard": "sideboard",
        "companions": "companion",
        "companion": "companion",
        "maybeboard": "maybeboard",
    }
    for raw_name, value in board_candidates:
        board_name = aliases.get(raw_name, raw_name)
        entries.extend(_extract_moxfield_board(value, board_name))

    # Some API versions wrap cards under a top-level deck object.
    if not entries:
        for wrapper in ("deck", "data"):
            nested = data.get(wrapper)
            if isinstance(nested, dict):
                try:
                    parsed = parse_moxfield_json(nested, source=source)
                except DeckParseError:
                    pass
                else:
                    if "format" in data:
                        parsed.metadata = _merge_format_declaration(data["format"], parsed.metadata)
                    return parsed

    if not entries:
        raise DeckParseError("Could not identify card boards in Moxfield JSON")
    commanders = unique_preserving_order(
        entry.name for entry in entries if entry.board == "commander"
    )
    return DeckDefinition(
        name=deck_name,
        entries=entries,
        commanders=commanders,
        source=source,
        metadata={
            key: data.get(key)
            for key in ("id", "publicId", "format", "createdAtUtc", "lastUpdatedAtUtc")
            if data.get(key) is not None
        },
    )


def extract_moxfield_id(value: str) -> str:
    candidate = value.strip()
    if MOXFIELD_ID_RE.fullmatch(candidate):
        return candidate

    parsed = urllib.parse.urlparse(candidate)
    if not parsed.scheme and candidate.casefold().startswith(("moxfield.com/", "www.moxfield.com/")):
        parsed = urllib.parse.urlparse("https://" + candidate)
    if parsed.scheme.casefold() not in {"http", "https"} or (parsed.hostname or "").casefold() not in MOXFIELD_HOSTS:
        raise ValueError(f"Expected a Moxfield deck URL or public id, got {value!r}")
    path_parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    if len(path_parts) < 2 or path_parts[0].casefold() != "decks":
        raise ValueError(f"Moxfield URL does not identify a deck: {value!r}")
    deck_id = path_parts[1]
    if not MOXFIELD_ID_RE.fullmatch(deck_id):
        raise ValueError(f"Invalid Moxfield public deck id in {value!r}")
    return deck_id


def is_moxfield_source(value: str) -> bool:
    try:
        extract_moxfield_id(value)
    except ValueError:
        return False
    return True


def fetch_moxfield_deck(
    url_or_id: str,
    *,
    cache_dir: str | Path | None = None,
    timeout: float = 30,
    force_refresh: bool = False,
) -> DeckDefinition:
    """
    Fetch a public Moxfield deck through its unofficial public endpoints.

    Moxfield does not publish a supported public deck API, so this function is
    deliberately defensive and caches successful responses. If Cloudflare or a
    future API change blocks access, export the deck as Plain Text and load the
    resulting file instead.
    """
    deck_id = extract_moxfield_id(url_or_id)
    source_url = f"https://www.moxfield.com/decks/{deck_id}"
    cache_path: Path | None = None
    if cache_dir is not None:
        cache_path = Path(cache_dir) / f"moxfield-{deck_id}.json"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if cache_path.exists() and not force_refresh:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("kind") == "json":
                return parse_moxfield_json(cached["payload"], source=source_url)
            return parse_deck_text(
                str(cached["payload"]),
                name=str(cached.get("name") or f"Moxfield {deck_id}"),
                source=source_url,
            )

    endpoint_candidates = [
        # Current public-deck consumers prefer v3, with v2 and the older host
        # retained as compatibility fallbacks. These routes are unofficial.
        (f"https://api2.moxfield.com/v3/decks/all/{deck_id}", "json"),
        (f"https://api2.moxfield.com/v2/decks/all/{deck_id}", "json"),
        (f"https://api.moxfield.com/v2/decks/all/{deck_id}", "json"),
        (f"https://api2.moxfield.com/v2/decks/all/{deck_id}/export", "text"),
    ]
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            f"AppleWebKit/537.36 Chrome/126 Safari/537.36 quorune/{__version__}"
        ),
        "Accept": "application/json,text/plain;q=0.9,*/*;q=0.8",
        "Referer": source_url,
        "Origin": "https://www.moxfield.com",
    }
    budget = HttpsFetchBudget(timeout * len(endpoint_candidates))
    errors: list[str] = []
    for endpoint, expected in endpoint_candidates:
        try:
            budget.remaining()
            raw, content_type = _read_public_deck_export(
                endpoint, headers=headers, allowed_hosts=_MOXFIELD_API_HOSTS, timeout=timeout, budget=budget,
            )
        except (urllib.error.URLError, TimeoutError, _DeckExportError) as exc:
            errors.append(f"{endpoint}: {exc}")
            if isinstance(exc, HttpsFetchBudgetExpired):
                break
            continue
        try:
            if expected == "json" or "json" in content_type:
                payload = json.loads(raw)
                deck = parse_moxfield_json(payload, source=source_url)
                cache_payload = {"kind": "json", "payload": payload, "fetched_at": time.time()}
            else:
                # Some export endpoints return a JSON string containing text.
                try:
                    decoded = json.loads(raw)
                    if isinstance(decoded, str):
                        raw = decoded
                    elif isinstance(decoded, dict):
                        deck = parse_moxfield_json(decoded, source=source_url)
                        cache_payload = {
                            "kind": "json",
                            "payload": decoded,
                            "fetched_at": time.time(),
                        }
                        budget.remaining()
                        if cache_path:
                            _write_public_deck_cache(cache_path, cache_payload, budget)
                        deck.metadata["moxfield_endpoint"] = endpoint
                        return deck
                except json.JSONDecodeError:
                    pass
                deck = parse_deck_text(raw, name=f"Moxfield {deck_id}", source=source_url)
                cache_payload = {
                    "kind": "text",
                    "payload": raw,
                    "name": deck.name,
                    "fetched_at": time.time(),
                }
            budget.remaining()
            if cache_path:
                _write_public_deck_cache(cache_path, cache_payload, budget)
            deck.metadata["moxfield_endpoint"] = endpoint
            return deck
        except HttpsFetchBudgetExpired as exc:
            errors.append(f"{endpoint}: {exc}")
            break
        except (DeckParseError, json.JSONDecodeError) as exc:
            errors.append(f"{endpoint}: response could not be parsed ({exc})")

    raise MoxfieldFetchError(
        "Unable to fetch this public Moxfield deck. Moxfield's endpoints are "
        "unofficial and may be blocked. Use More → Export → Plain Text, save "
        "that text locally, and pass the file path instead. Attempts: "
        + " | ".join(errors)
    )


class DeckLoader:
    def __init__(
        self,
        card_db: CardDatabase,
        *,
        cache_dir: str | Path | None = None,
    ):
        self.card_db = card_db
        self.cache_dir = Path(cache_dir) if cache_dir else None

    def load(
        self,
        source: str | Path,
        *,
        commander: str | None = None,
        deck_name: str | None = None,
        force_refresh: bool = False,
    ) -> DeckDefinition:
        from .deck_imports import fetch_public_deck, public_deck_source

        source_str = str(source)
        if is_moxfield_source(source_str):
            deck = fetch_moxfield_deck(
                source_str,
                cache_dir=self.cache_dir,
                force_refresh=force_refresh,
            )
        elif public_deck_source(source_str):
            deck = fetch_public_deck(source_str, cache_dir=self.cache_dir, force_refresh=force_refresh)
        else:
            path = Path(source)
            if not path.exists():
                raise FileNotFoundError(path)
            raw = path.read_text(encoding="utf-8-sig")
            if path.suffix.casefold() == ".json":
                data = json.loads(raw)
                if isinstance(data, dict) and "entries" in data:
                    deck = DeckDefinition.from_dict(data)
                elif isinstance(data, dict):
                    deck = parse_moxfield_json(data, source=str(path))
                else:
                    raise DeckParseError("JSON deck files must contain an object")
            else:
                deck = parse_deck_text(
                    raw,
                    name=deck_name or path.stem,
                    commander=commander,
                    source=str(path),
                    card_db=self.card_db,
                )
        if deck_name:
            deck.name = deck_name
        if commander and not deck.commanders:
            deck.commanders = [commander]
        self.resolve_names(deck)
        return deck

    def resolve_names(self, deck: DeckDefinition) -> None:
        """Canonicalize card names while keeping accessory tokens as listed."""
        unresolved: list[str] = []
        for entry in deck.entries:
            if entry.board == "tokens":
                continue
            try:
                card = self.card_db.lookup(entry.name)
            except KeyError:
                unresolved.append(entry.name)
                continue
            entry.name = card.name
        canonical_commanders: list[str] = []
        for name in deck.commanders:
            try:
                canonical_commanders.append(self.card_db.lookup(name).name)
            except KeyError:
                unresolved.append(name)
        deck.commanders = unique_preserving_order(canonical_commanders)
        if unresolved:
            raise DeckParseError(
                "The following names were not found in the local Scryfall data: "
                + ", ".join(unique_preserving_order(unresolved))
            )

    def prepare_match(self, groups, *, previous: MatchSetup | None = None, tournament=None) -> MatchSetup:
        """One physical pool per individual or team, in organizer seating order."""
        entries = tuple(groups.items())
        roster = tuple(group for group, _ in entries)
        MatchSetup.validate_roster(roster)
        if previous is not None and (type(previous) is not MatchSetup or previous.roster != roster
                                     or len(previous.boards) != len(roster)):
            raise ValueError("Match roster changed")
        boards = []
        for index, (group, (pool, rows)) in enumerate(entries):
            mains = tuple(tuple(row) for row in rows)
            if (type(pool) is not MatchPool or len(mains) != len(group)
                    or len(group) != len(roster[0])):
                raise ValueError("Expected one main deck per seat and equal team sizes")
            if boards and (pool.profile != boards[0].pool.profile
                           or pool.product_counts != boards[0].pool.product_counts):
                raise ValueError("Inconsistent format or product allocation")
            if previous is None:
                board = self.validate_match(pool, mains)
            else:
                old = previous.boards[index]
                # Revalidate submitted indices before equality (True == 1).
                if (type(old) is not MatchBoards or pool != old.pool
                        or old != self.validate_match(old.pool, old.mains)
                        or old != self.validate_match(pool, old.mains)):
                    raise ValueError("Match registration changed")
                board = old.exchange(self, mains, between_games=True, tournament=tournament)
            boards.append(board)
        return MatchSetup(roster, tuple(boards))

    def validate_match(self, pool: MatchPool, mains: Iterable[Iterable[int]]) -> MatchBoards:
        """Review ordinary decks without enabling any server profile."""
        from .characteristic_evaluation import type_parts

        mains = tuple(tuple(row) for row in mains)
        size = len(mains)
        if any(type(v) is not tuple for v in (pool.cards, pool.owners, pool.product_counts, pool.added_basics, pool.represented)):
            raise ValueError("Immutable pool required")
        if any(type(name) is not str or not name.strip() for name in pool.cards):
            raise ValueError("Expected physical card names")
        if type(pool.profile) is not str or pool.profile not in ("constructed", "limited", "team", "giant", "conspiracy"):
            raise ValueError("Unknown profile")
        constructed = pool.profile == "constructed"
        team = pool.profile == "team"
        if (size < 2 if team else size != (2 if pool.profile == "giant" else 1)):
            raise ValueError("Wrong roster size")
        slots = range(len(pool.cards))
        if team:
            if len(pool.owners) != len(slots) or any(type(i) is not int or i not in range(size)
                                                   for i in pool.owners):
                raise ValueError("Assign each team card once")
        elif pool.owners:
            raise ValueError("Unexpected assignments")
        if constructed:
            if pool.product_counts or pool.added_basics:
                raise ValueError("Unexpected Limited facts")
        elif (len(pool.product_counts) < max(size, 2)
              or any(type(n) is not int or n <= 0 for n in pool.product_counts)
              or len(set(pool.product_counts)) != 1):
            raise ValueError("Equal unopened product allotments required")
        if (any(type(i) is not int or i not in slots for i in pool.added_basics)
                or len(set(pool.added_basics)) != len(pool.added_basics)):
            raise ValueError("Invalid basic land supplement")
        from .carddb import PhysicalLayout

        if (any(type(i) is not int or i not in slots for i in pool.represented)
                or len(set(pool.represented)) != len(pool.represented)):
            raise ValueError("Each substitute requires a distinct original")
        sides = MatchBoards.reserve_slots(pool, mains)
        used = {slot for row in mains for slot in row}
        records = []
        for i, name in enumerate(pool.cards):
            card = self.card_db.lookup(name)
            reserve = pool.profile == "conspiracy" and i not in used
            if issue := _construction_issue(card, draft_reserve=reserve):
                raise ValueError(issue)
            if i in pool.represented and not PhysicalLayout.read(card.layout).full_or_partial_reverse:
                raise ValueError("Only double-faced or meld originals may use substitutes")
            if i in pool.added_basics:
                types, _, supers = type_parts(card.type_line.split("//")[0])
                if "basic" not in supers or "land" not in types:
                    raise ValueError("Only basic lands may supplement product")
            records.append(card)
        if constructed:
            # English names and catalog aliases can bridge several printings.
            # Count the transitive groups across both boards before checking caps.
            parents = {}

            def root(key):
                while parents.setdefault(key, key) != key:
                    parents[key] = parents[parents[key]]
                    key = parents[key]
                return key

            for card in records:
                if card.oracle_id:
                    parents[root(("id", card.oracle_id))] = root(("name", card.name))
            counts = Counter(root(("name", card.name)) for card in records)
            for card in records:
                if issue := CommanderDeckConstraints.copy_issue(
                        card, counts[root(("name", card.name))], maximum=4):
                    raise ValueError(issue)
        return MatchBoards(pool, mains, sides)

    def validate_supplement(self, deck: DeckDefinition):
        for entry in deck.entries:
            if entry.board != "supplemental" or type(entry.quantity) is not int or entry.quantity < 1:
                raise ValueError("Invalid supplementary slot")
            card = entry.printed_record(self.card_db)
            # CR 309.2. Dungeons are supplementary cards, never deck slots.
            from .carddb import dungeon_card

            if dungeon_card(card):
                raise ValueError("Dungeon cards cannot occupy supplementary deck slots")
            if issue := _construction_issue(card, supplemental=True):
                raise ValueError(issue)

    def validate_commander_deck(
        self,
        deck: DeckDefinition,
        *,
        expected_size: int = 100,
        require_commander: bool = True,
        check_color_identity: bool = True,
        check_legality: bool = True,
        brawl=None,
        draft_pool=None,
        registry=None,
    ) -> list[str]:
        if brawl is not None or draft_pool is not None:
            from .commander_pairing import validated_commander_counts

            try:
                validated_commander_counts(self.card_db, registry, deck, brawl=brawl, draft_pool=draft_pool)
            except ValueError as exc:
                return [str(exc)]
            return []
        issues, _ = self._commander_review(
            deck, expected_size=expected_size, require_commander=require_commander,
            check_color_identity=check_color_identity, check_legality=check_legality,
        )
        return issues

    def check_commander_deck(
        self, deck: DeckDefinition, *, as_of: date | None = None,
    ) -> tuple[list[str], list[dict[str, Any]]]:
        """Return construction and catalog issues separately from one snapshot."""
        if _can_review_inventory(self, deck):
            with pinned_catalog_reads(self.card_db):
                issues, inventory = self._commander_review(deck, check_legality=False)
                if inventory is not None and catalog_read_epoch(self.card_db) is not None:
                    slots = [(e.board, e.name, e.quantity, e.circled) for e in deck.entries]
                    if _INVENTORY_LEGAL(slots, inventory.physical_entries, inventory.records) is True:
                        return issues, []
                return issues, self.commander_legality_issues(deck, as_of=as_of)
        issues = self.validate_commander_deck(deck, check_legality=False)
        if as_of is None:
            return issues, self.commander_legality_issues(deck)
        return issues, self.commander_legality_issues(deck, as_of=as_of)

    def _commander_review(
        self, deck: DeckDefinition, *, expected_size: int = 100,
        require_commander: bool = True, check_color_identity: bool = True, check_legality: bool,
    ) -> tuple[list[str], CommanderDeckInventory | None]:
        issues: list[str] = []
        if issue := deck.commander_format_issue():
            issues.append(issue)
        if any(entry.board == "sideboard" for entry in deck.entries):
            issues.append("Commander decks cannot use a sideboard")
        try:
            inventory = CommanderDeckInventory.resolve(self.card_db, deck, preview=True)
        except ValueError as exc:
            return [*issues, str(exc)], None
        counts, records = inventory.counts, inventory.records
        total = counts.total()
        try:
            commanders = inventory.commanders(required=require_commander)
        except ValueError as exc:
            issues.append(str(exc))
            commanders = ()

        constraints = CommanderDeckConstraints.from_commanders(commanders)
        if not constraints.permits_size(total, expected_size):
            issues.append(f"Deck contains {total} cards; expected {expected_size}")
        for name, count in sorted(counts.items()):
            if issue := constraints.copy_issue(records[name], count):
                issues.append(issue)

        if check_legality:
            issues.extend(
                issue["message"]
                for issue in self.commander_legality_issues(deck)
            )

        from .rules.commander_companion_roles import companion_starting_name_issue

        for entry in deck.entries:
            if entry.board == "companion":
                if issue := companion_starting_name_issue(self.card_db.lookup(entry.name), records.values()):
                    issues.append(issue)

        if check_color_identity and commanders:
            identity = sorted(constraints.colors)
            for entry in deck.entries:
                if entry.board == "companion" and not constraints.permits_identity(self.card_db.lookup(entry.name)):
                    issues.append(f"Color identity warning: companion {entry.name} is outside commander identity {identity}")
            for card in constraints.invalid_inclusions(records.values()):
                card_identity = constraints.required_colors(card)
                issues.append(
                    f"Color identity warning: {card.name} has {sorted(card_identity)}, "
                    f"outside commander identity {identity}"
                )
        return issues, inventory

    def commander_legality_issues(
        self,
        deck: DeckDefinition,
        *,
        as_of: date | None = None,
    ) -> list[dict[str, Any]]:
        """Return structured Commander-legality issues for an exact snapshot.

        A card that is present in the Oracle snapshot but has a future release
        date may be explicitly acknowledged as preview content. Banned,
        unknown, and already-released illegal cards remain non-overridable.
        """

        today = as_of or date.today()
        legality_entries = {
            (entry.name, entry.board)
            for entry in deck.entries
            if entry.board
            in {"mainboard", "commander", "companion", "sideboard"}
        }
        issues: list[dict[str, Any]] = []
        from .rules.commander_companion_roles import commander_companion_is_banned

        for name, board in sorted(legality_entries):
            card = self.card_db.lookup(name)
            if issue := _construction_issue(card):
                issues.append({
                    "code": "commander_invalid_card_type", "message": issue,
                    "card": name, "board": board, "legality": "not_legal",
                    "released_at": card.released_at or None, "confirmable": False,
                })
                continue
            if board == "companion" and commander_companion_is_banned(card.oracle_id):
                issues.append({
                    "code": "commander_companion_banned", "message": f"Commander legality: {name} is banned as a companion",
                    "card": name, "board": board, "legality": "banned", "released_at": card.released_at or None,
                })
                continue
            # Only an actual catalog status can establish legality. Neither
            # construction permissions nor a display string grants it.
            status = card.legalities.get("commander") if isinstance(card.legalities, Mapping) else None
            legality = status.casefold() if type(status) is str and status else "unknown"
            if legality == "legal":
                continue
            try:
                release_date = date.fromisoformat(card.released_at)
            except (TypeError, ValueError):
                release_date = None
            preview = (
                legality == "not_legal"
                and release_date is not None
                and release_date > today
            )
            issues.append(
                {
                    "code": (
                        "preview_not_yet_legal"
                        if preview
                        else "commander_illegal"
                    ),
                    "message": (
                        f"Commander legality: {name} is {legality} "
                        f"on the {board}"
                    ),
                    "card": name,
                    "board": board,
                    "legality": legality,
                    "released_at": card.released_at or None,
                    "confirmable": preview,
                }
            )
        return issues


_INVENTORY_LEGAL = getattr(_native, "commander_inventory_legal", None)
_REVIEW_METHODS = tuple(
    (method, method.__code__) for method in (
        DeckLoader.validate_commander_deck, DeckLoader.commander_legality_issues, DeckLoader._commander_review,
    )
)
_CATALOG_LOOKUP = CardDatabase.lookup
_CATALOG_LOOKUP_CODE = _CATALOG_LOOKUP.__code__


def _can_review_inventory(loader: DeckLoader, deck: DeckDefinition) -> bool:
    """Only the stock catalog and review methods can share the resolved slots."""
    if (_INVENTORY_LEGAL is None or type(loader) is not DeckLoader or type(loader.card_db) is not CardDatabase
            or getattr(loader.card_db.lookup, "__func__", None) is not _CATALOG_LOOKUP
            or _CATALOG_LOOKUP.__code__ is not _CATALOG_LOOKUP_CODE
            or type(deck) is not DeckDefinition or type(deck.entries) is not list
            or not all(type(entry) is DeckEntry for entry in deck.entries)):
        return False
    for method, code in _REVIEW_METHODS:
        if (getattr(getattr(loader, method.__name__), "__func__", None) is not method
                or method.__code__ is not code):
            return False
    return True
