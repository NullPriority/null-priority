"""Reusable stub/fake state, player, card, stack-item, and host doubles for tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fake_query_host_support import TupleLogHost
from fixture_event_log import append_mapping_fixture_event

from quorune.characteristic_evaluation import type_parts
from quorune.model import Event


def default_four_zones() -> dict[str, list[str]]:
    """Return empty hand, graveyard, exile, and library zone lists."""
    return {"hand": [], "graveyard": [], "exile": [], "library": []}


def default_five_zones() -> dict[str, list[str]]:
    """Return empty library, hand, battlefield, graveyard, and exile zone lists."""
    return {
        "library": [],
        "hand": [],
        "battlefield": [],
        "graveyard": [],
        "exile": [],
    }


def _frozen_type_parts(
    type_line: str,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    types, subtypes, supertypes = type_parts(type_line)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


class MappingFixtureHost:
    """Host double that records mapping events via ``append_mapping_fixture_event``."""

    def __init__(
        self,
        state: Any,
        active_seats: tuple[str, ...] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = (
            active_seats if active_seats is not None else tuple(state.turn_order)
        )
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        append_mapping_fixture_event(self, actor, code, summary, details)


class TupleEventHost:
    """Host double appending ``(actor, code, summary, dict(details))`` to ``events``."""

    def __init__(self, state: Any) -> None:
        self.state = state
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.events.append((actor, code, summary, dict(details)))


class NameTypeLogHost(TupleLogHost):
    """Tuple-log host double providing basic ``_effective_card_data``."""

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return {"type_line": card.type_line, "name": card.printed_name}


class NameTypePartsLogHost(NameTypeLogHost):
    """Tuple-log host double providing ``_effective_card_data`` and ``_type_parts``."""

    def _type_parts(self, type_line: str) -> tuple[Any, Any, Any]:
        return type_parts(type_line)


class NameTypePartsEventHost(TupleEventHost):
    """Tuple-event host double providing ``_effective_card_data`` and frozen ``_type_parts``."""

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return {"type_line": card.type_line, "name": card.printed_name}

    def _type_parts(
        self, type_line: str
    ) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return _frozen_type_parts(type_line)


class StateEventHost:
    """Host double appending model ``Event`` objects onto ``state.events``."""

    def __init__(self, state: Any, card_db: Any = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
    ) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase=str(getattr(self.state, "phase", "main1") or "main1"),
                step=str(getattr(self.state, "step", "main1") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


class ZoneTrackingFakeHost:
    """Minimal host double tracking zone removals and resets for card lists."""

    def __init__(self, cards: list[Any]) -> None:
        from types import SimpleNamespace

        self.state = SimpleNamespace(cards={card.object_id: card for card in cards})
        self.zone_removals: list[str] = []
        self.zone_resets: list[tuple[str, str]] = []

    def _effective_card_data(self, card: Any) -> dict[str, object]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_value": card.mana_value,
        }

    def _remove_from_zone(self, card: Any) -> None:
        self.zone_removals.append(card.ref)

    def _reset_zone_change(self, card: Any, destination: str) -> None:
        self.zone_resets.append((card.ref, destination))


@dataclass
class StubStackItem:
    """Standard stack-item dataclass shared across spell/ability unit tests."""

    stack_id: str
    ref: str
    controller: str
    label: str
    kind: str = "spell"
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


@dataclass
class StubPlayer:
    """Reusable player dataclass with default four-zone mapping."""

    seat: str = ""
    life: int = 20
    in_game: bool = True
    lost: bool = False
    eliminated: bool = False
    zones: dict[str, list[str]] = field(default_factory=default_four_zones)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubFiveZonePlayer:
    """Reusable player dataclass with default five-zone mapping and 40 life."""

    seat: str = ""
    life: int = 40
    in_game: bool = True
    eliminated: bool = False
    zones: dict[str, list[str]] = field(default_factory=default_five_zones)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubAnnotatedPlayer:
    """Reusable player dataclass with annotations instead of zone lists."""

    seat: str
    life: int = 20
    in_game: bool = True
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubState:
    """Minimal state dataclass holding players, cards, stats, and events."""

    players: dict[str, Any]
    cards: dict[str, Any]
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class StubTurnState:
    """Minimal turn-aware state dataclass with annotations and stack."""

    players: dict[str, Any]
    cards: dict[str, Any]
    turn_order: tuple[str, ...] = ("p1", "p2")
    turn_sequence: int = 1
    annotations: list[dict[str, Any]] = field(default_factory=list)
    stack: list[Any] = field(default_factory=list)


@dataclass
class StubCard:
    """General-purpose keyword-constructed card stub without ``__post_init__``."""

    ref: str = ""
    object_id: str = ""
    name: str = ""
    printed_name: str = ""
    owner: str = ""
    controller: str = ""
    zone: str = "battlefield"
    type_line: str = ""
    mana_cost: str = ""
    oracle_id: str = ""
    tapped: bool = False
    phased_out: bool = False
    face_down: bool = False
    summoning_sick: bool = False
    marked_damage: int = 0
    damage: int = 0
    is_token: bool = False
    entered_battlefield_turn_sequence: int = 1
    keywords: tuple[str, ...] = ()
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubKindFirstStackItem:
    """Stack-item stub with ``(stack_id, ref, kind, controller, label, ...)`` order."""

    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str | None = ""
    source_object_id: str | None = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


@dataclass
class StubCardRecord:
    """Minimal card-record stub carrying core identity and stat fields."""

    name: str
    type_line: str = "Creature"
    oracle_id: str = ""
    power: str | None = None
    toughness: str | None = None
    keywords: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()


class StubCardDB:
    """In-memory card-record stub keyed by casefolded name and oracle ID."""

    def __init__(self, records: dict[str, Any] | None = None) -> None:
        items = records or {}
        self._by_name = {k.strip().casefold(): v for k, v in items.items()}
        self._by_oid = {
            v.oracle_id: v for v in items.values() if getattr(v, "oracle_id", "")
        }

    def lookup(self, name: str) -> Any | None:
        return self._by_name.get(name.strip().casefold())

    def by_oracle_id(self, oracle_id: str) -> Any | None:
        return self._by_oid.get(oracle_id)


@dataclass
class StubStatCard(StubCard):
    """Keyword-constructed card stub adding P/T, colors, and logical/zone metadata."""

    power: int | None = None
    toughness: int | None = None
    colors: list[str] = field(default_factory=list)
    logical_object_id: str = ""
    zone_change_counter: int = 0

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = self.object_id


@dataclass
class StubFlatZonePlayer:
    """Player stub exposing flat zone lists instead of a nested ``zones`` dict."""

    seat: str
    life: int = 40
    in_game: bool = True
    battlefield: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    graveyard: list[str] = field(default_factory=list)
    mana_pool: dict[str, int] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubMinimalStackItem:
    """Flexible stack-item stub whose fields all default for keyword construction."""

    ref: str = ""
    controller: str = ""
    stack_id: str = ""
    label: str = ""
    kind: str = "spell"
    card_object_id: str | None = None
    source_object_id: str = ""
    card_ref: str = ""
    x_value: int | None = None
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: dict[str, int] | None = None


@dataclass
class StubExtendedState:
    """Defaulted state stub covering turn, zone-list, stack, effect, and seq fields."""

    players: dict[str, Any] = field(default_factory=dict)
    cards: dict[str, Any] = field(default_factory=dict)
    turn_order: list[str] = field(default_factory=list)
    turn_sequence: int = 1
    turn_number: int = 1
    active_player: str = "P1"
    revision: int = 1
    phase: str = "main1"
    step: str = "main1"
    rng_seed: int = 42
    battlefield: list[str] = field(default_factory=list)
    graveyard: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    exile: list[str] = field(default_factory=list)
    stack: list[Any] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    continuous_effects: list[Any] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[Any] = field(default_factory=list)
    next_timestamp: int = 1
    timestamp_sequence: int = 0
    next_object_seq: int = 100
    next_effect_seq: int = 1

    def record_event(
        self, kind: str, *, actor: str = "", summary: str = "", data: Any = None
    ) -> None:
        self.events.append(
            {"kind": kind, "actor": actor, "summary": summary, "data": data}
        )


class StubMutableCardDB(StubCardDB):
    """Mutable in-memory CardDatabase stub supporting ``put`` and ``register``."""

    def __init__(self, records: dict[str, Any] | None = None) -> None:
        super().__init__(records)
        self.db_path = Path("stub.sqlite3")
        self.source_sha256 = "0" * 64

    def put(self, rec: Any) -> Any:
        self._by_oid[rec.oracle_id] = rec
        self._by_name[rec.name.strip().casefold()] = rec
        return rec

    def register(
        self,
        oracle_id: str,
        name: str,
        type_line: str,
        power: str | None = None,
        toughness: str | None = None,
    ) -> Any:
        return self.put(
            SimpleNamespace(
                oracle_id=oracle_id,
                name=name,
                type_line=type_line,
                power=power,
                toughness=toughness,
            )
        )

    def get_by_oracle_id(self, oracle_id: str) -> Any | None:
        return self.by_oracle_id(oracle_id)

    def get_by_name(self, name: str) -> Any | None:
        return self.lookup(name)

    def by_name(self, name: str) -> Any | None:
        return self.lookup(name)

    def rulings_for_oracle(self, oracle_id: str) -> tuple[object, ...]:
        return ()


class NoRulingsDatabase:
    """Minimal rulings database stub returning no rulings for any record."""

    @staticmethod
    def rulings(record: Any) -> tuple[object, ...]:
        del record
        return ()


class DrawCardsHost:
    """Host double implementing minimal ``draw_cards`` over ``state.players`` zones."""

    def __init__(self, state: Any, card_db: Any) -> None:
        self.state = state
        self.card_db = card_db

    def draw_cards(self, seat: str, count: int = 1, *, reason: str = "") -> list[str]:
        pstate = self.state.players.get(seat)
        if pstate is None:
            return []
        lib = pstate.zones.setdefault("library", [])
        hand = pstate.zones.setdefault("hand", [])
        drawn: list[str] = []
        for _ in range(max(0, int(count))):
            if not lib:
                break
            oid = lib.pop(0)
            card = self.state.cards.get(oid)
            if card is not None:
                card.zone = "hand"
                card.controller = seat
            hand.append(oid)
            drawn.append(oid)
        return drawn
