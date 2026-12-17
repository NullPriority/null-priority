"""CR 718.1–2. Private setup proposals, independent of main-deck counts."""

from __future__ import annotations

from collections import Counter
from dataclasses import InitVar, dataclass, field
from random import Random
from typing import Mapping

from ..carddb import CardRecord, PrintingReference
from ..characteristic_evaluation import type_parts


def _identity(value: str) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _attraction_type(line: str) -> bool:
    types, subtypes, _ = type_parts(line)
    return "artifact" in types and "attraction" in subtypes


@dataclass(frozen=True, slots=True, init=False)
class AttractionPrinting:
    reference: PrintingReference
    english_name: str
    lights: frozenset[int]

    def __init__(self, record: CardRecord, reference: PrintingReference, source: bytes, *,
                    back: str, column: str, circled: tuple[int, ...],
                    white: frozenset[int], bright: frozenset[int]) -> None:
        if type(reference) is not PrintingReference or not isinstance(record, CardRecord):
            raise ValueError("Expected a catalog record and printing citation")
        reference.verify(record, source)
        if (not _attraction_type(record.type_line)
                or record.raw.get("name", record.name) != record.name
                or record.raw.get("type_line", record.type_line) != record.type_line
                or record.raw.get("lang", "en") != "en"
                or type(back) is not str or type(column) is not str
                or back != "Astrotorium" or column != "text-right"
                or type(circled) is not tuple
                or any(type(n) is not int or not 1 <= n <= 6 for n in circled)
                or sorted(circled) != [1, 2, 3, 4, 5, 6]
                or any(type(values) is not frozenset
                       or any(type(n) is not int or n not in circled for n in values)
                       for values in (white, bright))):
            raise ValueError("Invalid Attraction back, type or light column")
        lights = white & bright
        if "attraction_lights" in record.raw:
            printed = record.raw["attraction_lights"]
            if (type(printed) is not list or any(type(n) is not int for n in printed)
                    or len(printed) != len(lights) or frozenset(printed) != lights):
                raise ValueError("Light column disagrees with catalog printing")
        if not _identity(record.name) or not lights:
            raise ValueError("Missing English name or lit numbers")
        object.__setattr__(self, "reference", reference)
        object.__setattr__(self, "english_name", record.name)
        object.__setattr__(self, "lights", lights)


class _PrintingFacts:
    """Share one consistency check across standalone lists and the entire table."""

    def __init__(self, main_ids: frozenset[str]):
        self.main_ids = main_ids
        self.printings: dict[str, AttractionPrinting] = {}
        self.names: dict[str, str] = {}

    def check(self, cards: tuple[AttractionPrinting, ...]) -> None:
        if type(cards) is not tuple or any(type(c) is not AttractionPrinting for c in cards):
            raise ValueError("Expected Attraction printings")
        for card in cards:
            key = card.reference.printing_id
            if key in self.main_ids or self.printings.setdefault(key, card) != card:
                raise ValueError("Main-deck overlap or conflicting printing facts")
            oracle = card.reference.oracle_id
            if self.names.setdefault(oracle, card.english_name) != card.english_name:
                raise ValueError("Conflicting English names for one Oracle identity")


@dataclass(frozen=True, slots=True)
class AttractionDeckSpec:
    owner: str
    mode: str
    entries: tuple[AttractionPrinting, ...] = field(repr=False)

    def validate(self, pool: tuple[AttractionPrinting, ...] | None) -> None:
        facts = _PrintingFacts(frozenset())
        if pool is not None:
            facts.check(pool)
        self._validate(pool, facts)

    def _validate(self, pool: tuple[AttractionPrinting, ...] | None, facts: _PrintingFacts) -> None:
        if not _identity(self.owner) or type(self.mode) is not str:
            raise ValueError("Expected Attraction owner")
        facts.check(self.entries)
        if self.mode == "constructed":
            names = {p.english_name.casefold() for p in self.entries}
            if pool is not None or len(names) != len(self.entries) or len(names) < 10:
                raise ValueError("Constructed requires at least ten distinct English names")
        elif self.mode == "limited":
            if (type(pool) is not tuple or len(self.entries) < 3
                    or Counter(self.entries) - Counter(pool)):
                raise ValueError("Limited requires three or more copies from the owner's pool")
        else:
            raise ValueError("Unknown Attraction format")


def partition_attractions(
    owner: str, mode: str, copies: tuple[CardRecord | AttractionPrinting, ...],
) -> tuple[tuple[CardRecord, ...], AttractionDeckSpec | None]:
    """Split expanded copies before applying the existing main-deck constraints.

    Raw Attraction records lack a reviewed light column. Refuse to count them
    in either pile until the importer supplies the corresponding printing.
    """
    if (type(copies) is not tuple or not _identity(owner)
            or type(mode) is not str or mode not in ("constructed", "limited")):
        raise ValueError("Invalid Attraction partition owner or format")
    main = []
    supplementary = []
    for copy in copies:
        if type(copy) is AttractionPrinting:
            supplementary.append(copy)
        elif isinstance(copy, CardRecord):
            raw_line = copy.raw.get("type_line")
            if ("attraction" in type_parts(copy.type_line)[1]
                    or (isinstance(raw_line, str) and "attraction" in type_parts(raw_line)[1])
                    or copy.raw.get("attraction_lights") is not None):
                raise ValueError("Unverified Attraction printing")
            main.append(copy)
        else:
            raise ValueError("Unknown deck entry")
    spec = AttractionDeckSpec(owner, mode, tuple(supplementary)) if supplementary else None
    if spec:
        main_ids = frozenset(record.raw.get("id") for record in main)
        main_oracles = {oid for record in main
                        for oid in (record.oracle_id, record.raw.get("oracle_id"))}
        _PrintingFacts(main_ids).check(spec.entries)
        if any(entry.reference.oracle_id in main_oracles for entry in supplementary):
            raise ValueError("Attraction Oracle identity in main deck")
    return tuple(main), spec


@dataclass(frozen=True, slots=True)
class OpponentAction:
    actor: str
    owner: str
    # None selects a shuffle. Otherwise move this many top cards to the bottom.
    cut: int | None = field(default=None, repr=False)


# Only release piles after all owners, pool multiplicities and cuts passed
# validation. Do not persist this construction sentinel in the private snapshot.
_PREPARED = object()


@dataclass(frozen=True, slots=True)
class CommandPile:
    owner: str
    cards: tuple[AttractionPrinting, ...] = field(repr=False)

    mode: str = field(repr=False, default="")
    prepared: InitVar[object] = None

    def __post_init__(self, prepared):
        if prepared is not _PREPARED:
            raise ValueError("Use prepare_attractions to register a validated deck")

    def public_view(self) -> dict:
        return {"owner": self.owner, "zone": "command", "face_down": True,
                "count": len(self.cards)}


def check_pile_set(piles: tuple[CommandPile, ...]) -> None:
    """Reconcile independently prepared seats before binding any private order."""
    if type(piles) is not tuple or any(type(p) is not CommandPile for p in piles):
        raise ValueError("Invalid Attraction piles")
    if len({p.mode for p in piles}) > 1 or len({p.owner for p in piles}) != len(piles):
        raise ValueError("Inconsistent Attraction owners or formats")
    facts = _PrintingFacts(frozenset())
    for pile in piles:
        facts.check(pile.cards)


def prepare_attractions(
    *, players: tuple[str, ...], decks: tuple[AttractionDeckSpec, ...],
    pools: Mapping[str, tuple[AttractionPrinting, ...]], main_ids: frozenset[str],
    opponents: Mapping[str, frozenset[str]], actions: tuple[OpponentAction, ...],
    rng: Random,
) -> tuple[CommandPile, ...]:
    """Validate the entire table before consuming the caller's replay RNG.

    main_ids are main-deck printing IDs. The caller supplies trusted pools and
    opponent relationships, and persists private inputs for deterministic replay.
    """
    if (type(players) is not tuple or not players or not all(map(_identity, players))
            or len(set(players)) != len(players) or type(decks) is not tuple
            or type(actions) is not tuple or type(main_ids) is not frozenset
            or not all(map(_identity, main_ids)) or not set(pools) <= set(players)):
        raise ValueError("Invalid table")
    by_owner = {}
    facts = _PrintingFacts(main_ids)
    for pool in pools.values():
        facts.check(pool)
    for spec in decks:
        if (type(spec) is not AttractionDeckSpec or spec.owner not in players
                or spec.owner in by_owner):
            raise ValueError("Expected one deck per participating owner")
        spec._validate(pools.get(spec.owner), facts)
        by_owner[spec.owner] = spec
    if len({deck.mode for deck in decks}) > 1 or (pools and any(
            deck.mode == "constructed" for deck in decks)):
        raise ValueError("Inconsistent Attraction formats")
    seen = set()
    for action in actions:
        if (type(action) is not OpponentAction or action.owner not in by_owner
                or action.actor not in players or action.actor == action.owner
                or action.actor not in opponents.get(action.owner, ())
                or (action.actor, action.owner) in seen):
            raise ValueError("Expected an opponent's optional shuffle or cut")
        seen.add((action.actor, action.owner))
        if action.cut is not None and (type(action.cut) is not int
                                       or not 0 < action.cut < len(by_owner[action.owner].entries)):
            raise ValueError("Invalid cut")

    orders = {owner: list(by_owner[owner].entries) for owner in players if owner in by_owner}
    for cards in orders.values():
        rng.shuffle(cards)
    for action in actions:
        cards = orders[action.owner]
        if action.cut is None:
            rng.shuffle(cards)
        else:
            cards[:] = cards[-action.cut:] + cards[:-action.cut]
    return tuple(CommandPile(owner, tuple(cards), by_owner[owner].mode, _PREPARED) for owner, cards in orders.items())
