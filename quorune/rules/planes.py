"""Single-turn-marker, per-player planar command sources (CR 311, 312, 901).

Private immutable snapshots. Only granted sources may be sent to ability
dispatch. A grant says nothing about costs, targets or activation timing.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import TYPE_CHECKING, Callable, Mapping

if TYPE_CHECKING:
    from ..variant_setup import VariantSetup


def _validate_timestamp(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value < 1):
        raise ValueError("Invalid planar timestamp")
    return value


def next_planar_timestamp(state) -> int:
    """Allocate the next monotonic CR 613.7h timestamp from a GameState clock."""
    clock = getattr(state, "timestamp_sequence", None)
    if type(clock) is not int or clock < 0:
        raise ValueError("Planar timestamp allocation requires a non-negative integer timestamp_sequence")
    next_value = clock + 1
    state.timestamp_sequence = next_value
    return next_value


class Position(Enum):
    DECK = auto()
    REVEALED_IN_DECK = auto()
    FACE_UP = auto()


class Ability(Enum):
    STATIC = auto()
    TRIGGERED = auto()
    ACTIVATED = auto()


@dataclass(frozen=True, slots=True)
class PlanarAbility:
    """An ordinary printed ability key supplied by the trusted catalog.

    The chaos trigger has its own reserved key. A slot identifies a program
    within a physical card and never authorizes execution by itself.
    """

    key: str
    path: Ability

    def __post_init__(self) -> None:
        if type(self.key) is not str or not self.key or self.key.strip() != self.key:
            raise ValueError("Missing planar ability key")
        if not isinstance(self.path, Ability):
            raise ValueError("Unknown planar ability")


# CR 311.7 provides this trigger on each plane, independently of the other
# printed slots. Keep it out of ordinary event matching to avoid double firing.
_CHAOS_TRIGGER = PlanarAbility("311.7", Ability.TRIGGERED)


class Chaos(Enum):
    SYMBOL_ROLLED = auto()
    INSTRUCTION = auto()
    FOR_OBJECT = auto()


@dataclass(frozen=True, slots=True)
class PlanarRef:
    uid: str
    generation: int = 0

    def __post_init__(self) -> None:
        if type(self.uid) is not str or not self.uid.strip():
            raise ValueError("Invalid planar identity")
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("Invalid planar generation")


@dataclass(frozen=True, slots=True, repr=False)
class CommandCard:
    ref: PlanarRef
    owner: str
    phenomenon: bool
    position: Position = Position.DECK
    printed: tuple[PlanarAbility, ...] | None = None
    timestamp: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ref, PlanarRef) or type(self.phenomenon) is not bool:
            raise ValueError("Invalid planar card")
        if not isinstance(self.position, Position):
            raise ValueError("Invalid command position")
        _validate_timestamp(self.timestamp)
        if self.position is not Position.FACE_UP and self.timestamp is not None:
            raise ValueError("Only face-up planar cards may carry a timestamp")
        if self.printed is None:
            return
        if type(self.printed) is not tuple or any(
            type(slot) is not PlanarAbility for slot in self.printed
        ):
            raise ValueError("Invalid printed planar abilities")
        keys = {slot.key for slot in self.printed}
        if len(keys) != len(self.printed) or _CHAOS_TRIGGER.key in keys:
            raise ValueError("Duplicate or reserved planar ability")

    def has_chaos_trigger(self, ability: PlanarAbility) -> bool:
        return not self.phenomenon and ability == _CHAOS_TRIGGER

    def transition(self, position: Position, *, timestamp: int | None = None) -> CommandCard:
        _validate_timestamp(timestamp)
        if self.position is position:
            raise ValueError("No planar transition")
        if self.position is Position.FACE_UP:
            if position is not Position.DECK:
                raise ValueError("Conceal before revealing in deck")
            if timestamp is not None:
                raise ValueError("Only face-up planar cards may carry a timestamp")
            # 311.6, 901.7a. A reveal ending is not a turn face down.
            renewed = replace(self.ref, generation=self.ref.generation + 1)
            return replace(self, ref=renewed, position=position, timestamp=None)
        if position is not Position.FACE_UP and timestamp is not None:
            raise ValueError("Only face-up planar cards may carry a timestamp")
        return replace(self, position=position, timestamp=timestamp)


@dataclass(frozen=True, slots=True)
class PlanarAbilitySource:
    ref: PlanarRef
    controller: str
    timestamp: int | None = None

    def __post_init__(self) -> None:
        _validate_timestamp(self.timestamp)


@dataclass(frozen=True, slots=True)
class PlanarGrant:
    """Snapshot for dispatch. Previously triggered abilities keep their source."""

    source: PlanarAbilitySource
    ability: PlanarAbility


@dataclass(frozen=True, slots=True)
class PlanarController:
    """Turn order includes only live seats, even during a departed turn."""

    order: tuple[str, ...]
    seat: str | None

    def __post_init__(self) -> None:
        if type(self.order) is not tuple or any(
            type(name) is not str or not name.strip() for name in self.order
        ):
            raise ValueError("Invalid turn order")
        if len(set(self.order)) != len(self.order):
            raise ValueError("Duplicate seat")
        if self.seat not in self.order and (self.order or self.seat is not None):
            raise ValueError("Invalid planar controller")

    def before_departure(self, seats: tuple[str, ...]) -> PlanarController:
        """Compute succession against the old ring before removing anyone."""
        if (
            type(seats) is not tuple or not seats
            or any(type(name) is not str or name not in self.order for name in seats)
            or len(set(seats)) != len(seats)
        ):
            raise ValueError("Invalid departure")
        leaving = frozenset(seats)
        successor = self.seat
        if successor is not None and successor in leaving:
            start = self.order.index(successor) + 1
            ring = self.order[start:] + self.order[:start]
            successor = next((name for name in ring if name not in leaving), None)
        return PlanarController(tuple(s for s in self.order if s not in leaving), successor)


@dataclass(frozen=True, slots=True)
class PlanarState:
    control: PlanarController
    # Membership only. The deck owner handles ordering, shuffles and choices.
    cards: tuple[CommandCard, ...] = field(repr=False)
    timestamp_sequence: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.control, PlanarController):
            raise ValueError("Missing planar designation")
        if type(self.timestamp_sequence) is not int or self.timestamp_sequence < 0:
            raise ValueError("Invalid planar timestamp sequence")
        if type(self.cards) is not tuple or any(
            not isinstance(c, CommandCard) or c.owner not in self.control.order
            for c in self.cards
        ):
            raise ValueError("Invalid planar membership")
        if len({card.ref.uid for card in self.cards}) != len(self.cards):
            raise ValueError("Duplicate planar identity")
        seen_stamps: set[int] = set()
        for card in self.cards:
            if card.timestamp is not None:
                if card.timestamp in seen_stamps:
                    raise ValueError("Duplicate face-up planar timestamp")
                seen_stamps.add(card.timestamp)
        # Never encode private deck order in simultaneous source enumeration.
        ordered = tuple(sorted(self.cards, key=lambda card: card.ref.uid))
        object.__setattr__(self, "cards", ordered)

    @classmethod
    def from_opening(
        cls, plan: VariantSetup, *,
        printed: Mapping[str, tuple[PlanarAbility, ...]] | None = None,
        state=None,
        assign_opening_timestamp: bool = False,
    ) -> PlanarState:
        """Consume the result of PlanarSetup.finish_opening exactly once at setup."""
        from ..variant_setup import Kind, Profile

        if plan.profile is not Profile.PLANECHASE:
            raise ValueError("Expected Planechase setup")
        # Setup can also be used for source-only projections. Once a catalog
        # is supplied, every physical card requires an explicit entry, even
        # if its only ability is the dedicated chaos trigger.
        if printed is not None and not isinstance(printed, Mapping):
            raise ValueError("Expected a planar catalog")
        catalog = dict(printed) if printed is not None else None
        seq = 0
        cards = []
        for zone in plan.command:
            if len(zone.placed) != int(zone.owner == plan.first):
                raise ValueError("Expected a single starting plane")
            for group, position in ((zone.placed, Position.FACE_UP), (zone.deck, Position.DECK)):
                for card in group:
                    if card.kind not in (Kind.PLANE, Kind.PHENOMENON):
                        raise ValueError("Invalid planar supplement")
                    if position is Position.FACE_UP and card.kind is not Kind.PLANE:
                        raise ValueError("Starting card must be a plane")
                    stamp = None
                    if position is Position.FACE_UP:
                        if state is not None:
                            stamp = next_planar_timestamp(state)
                            seq = max(seq, stamp)
                        elif assign_opening_timestamp:
                            seq += 1
                            stamp = seq
                    cards.append(CommandCard(
                        PlanarRef(card.uid), zone.owner, card.kind is Kind.PHENOMENON, position,
                        None if catalog is None else catalog.get(card.uid),
                        timestamp=stamp,
                    ))
        if catalog is not None and (
            set(catalog) != {card.ref.uid for card in cards}
            or any(card.printed is None for card in cards)
        ):
            raise ValueError("Incomplete or foreign planar catalog")
        return cls(PlanarController(plan.turn_order, plan.first), tuple(cards), timestamp_sequence=seq)

    def begin_turn(self, seat: str) -> PlanarState:
        if seat not in self.control.order:
            raise ValueError("Inactive seat")
        return replace(self, control=replace(self.control, seat=seat))

    def before_departure(self, seats: tuple[str, ...]) -> PlanarState:
        # 311.5 and 312.4 use a single designation. The host must separately
        # handle replacement planes and stacked phenomenon abilities (901.10).
        control = self.control.before_departure(seats)
        return PlanarState(
            control,
            tuple(c for c in self.cards if c.owner in control.order),
            timestamp_sequence=self.timestamp_sequence,
        )

    def _current(self, ref: PlanarRef) -> CommandCard:
        if isinstance(ref, PlanarRef):
            for card in self.cards:
                if card.ref == ref:
                    return card
        raise ValueError("Unavailable planar object")

    def transition(
        self,
        ref: PlanarRef,
        position: Position,
        *,
        timestamp: int | None = None,
        allocate_timestamp: Callable[[], int] | None = None,
        state=None,
    ) -> PlanarState:
        """Apply a committed command-zone fact, never a client request."""
        sources = sum(x is not None for x in (timestamp, allocate_timestamp, state))
        if sources > 1:
            raise ValueError("Specify at most one planar timestamp source")
        old = self._current(ref)
        if position is not Position.FACE_UP and sources:
            raise ValueError("Only face-up planar cards may carry a timestamp")
        if position is Position.FACE_UP:
            if state is not None:
                stamp = next_planar_timestamp(state)
            elif allocate_timestamp is not None:
                stamp = allocate_timestamp()
                _validate_timestamp(stamp)
            else:
                stamp = _validate_timestamp(timestamp)
        else:
            stamp = None
        new = old.transition(position, timestamp=stamp)
        next_seq = max(self.timestamp_sequence, stamp) if stamp is not None else self.timestamp_sequence
        return PlanarState(
            self.control,
            tuple(new if c is old else c for c in self.cards),
            timestamp_sequence=next_seq,
        )

    def turn_face_up(self, ref: PlanarRef, *, state=None) -> PlanarState:
        """CR 613.7h. Turn a plane or phenomenon face up with a fresh timestamp."""
        if state is not None:
            return self.transition(ref, Position.FACE_UP, state=state)
        stamp = self.timestamp_sequence + 1
        return self.transition(ref, Position.FACE_UP, timestamp=stamp)

    def timestamp_of(self, ref: PlanarRef) -> int | None:
        """Return the CR 613.7h timestamp of a face-up planar card, or None if not face up."""
        card = self._current(ref)
        return card.timestamp if card.position is Position.FACE_UP else None

    def face_up_in_timestamp_order(
        self, ability: Ability | None = None,
    ) -> tuple[PlanarAbilitySource, ...]:
        """Return face-up planar sources ordered ascending by CR 613.7h timestamp."""
        if ability is not None and not isinstance(ability, Ability):
            raise ValueError("Unknown ability path")
        controller = self.control.seat
        if controller is None:
            return ()
        face_up = [card for card in self.cards if card.position is Position.FACE_UP]
        seen: set[int] = set()
        for card in face_up:
            if type(card.timestamp) is not int or card.timestamp < 1:
                raise ValueError("Missing planar timestamp")
            if card.timestamp in seen:
                raise ValueError("Duplicate face-up planar timestamp")
            seen.add(card.timestamp)
        face_up.sort(key=lambda card: (card.timestamp, card.ref.uid))
        return tuple(
            PlanarAbilitySource(card.ref, controller, card.timestamp)
            for card in face_up
        )

    def to_dict(self) -> dict:
        """Serialize planar state including CR 613.7h timestamps for replay round-trip."""
        return {
            "order": list(self.control.order),
            "seat": self.control.seat,
            "timestamp_sequence": self.timestamp_sequence,
            "cards": [
                {
                    "uid": card.ref.uid,
                    "generation": card.ref.generation,
                    "owner": card.owner,
                    "phenomenon": card.phenomenon,
                    "position": card.position.name,
                    "printed": None if card.printed is None else [
                        {"key": slot.key, "path": slot.path.name}
                        for slot in card.printed
                    ],
                    "timestamp": card.timestamp,
                }
                for card in self.cards
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping) -> PlanarState:
        """Restore a planar state from to_dict() with strict validation."""
        if not isinstance(data, Mapping):
            raise ValueError("Invalid planar state payload")
        order = data.get("order")
        if type(order) is not list:
            raise ValueError("Invalid planar turn order")
        control = PlanarController(tuple(order), data.get("seat"))
        raw_cards = data.get("cards")
        if type(raw_cards) is not list:
            raise ValueError("Invalid planar cards payload")
        cards = []
        for row in raw_cards:
            if not isinstance(row, Mapping):
                raise ValueError("Invalid planar card payload")
            pos_name = row.get("position")
            if type(pos_name) is not str or pos_name not in Position.__members__:
                raise ValueError("Invalid command position")
            raw_printed = row.get("printed")
            printed = None
            if raw_printed is not None:
                if type(raw_printed) is not list:
                    raise ValueError("Invalid printed planar abilities")
                slots = []
                for slot in raw_printed:
                    if not isinstance(slot, Mapping):
                        raise ValueError("Invalid printed planar ability")
                    path_name = slot.get("path")
                    if type(path_name) is not str or path_name not in Ability.__members__:
                        raise ValueError("Unknown planar ability")
                    slots.append(PlanarAbility(slot.get("key"), Ability[path_name]))
                printed = tuple(slots)
            cards.append(CommandCard(
                PlanarRef(row.get("uid"), row.get("generation", 0)),
                row.get("owner"),
                row.get("phenomenon"),
                Position[pos_name],
                printed,
                row.get("timestamp"),
            ))
        return cls(control, tuple(cards), timestamp_sequence=data.get("timestamp_sequence", 0))

    def _visible_sources(
        self, *, chaos_only: bool = False, addressed: CommandCard | None = None
    ) -> tuple[PlanarAbilitySource, ...]:
        controller = self.control.seat
        if controller is None:
            return ()
        return tuple(
            PlanarAbilitySource(card.ref, controller, card.timestamp)
            for card in self.cards
            if (addressed is None or addressed is card)
            and (not chaos_only or not card.phenomenon)
            and (
                card.position is Position.FACE_UP
                or (chaos_only and addressed is card and card.position is Position.REVEALED_IN_DECK)
            )
        )

    def sources(self, ability: Ability) -> tuple[PlanarAbilitySource, ...]:
        """311.4 and 901.7 apply equally to all three ordinary paths."""
        if not isinstance(ability, Ability):
            raise ValueError("Unknown ability path")
        return self._visible_sources()

    def grants(self, path: Ability) -> tuple[PlanarGrant, ...]:
        """Enumerate ordinary slots in source and then printed order.

        These are candidates for continuous evaluation, event matching or
        activation checks. Chaos events go exclusively through chaos_triggers.
        """
        visible = self.sources(path)
        slots = {card.ref: card.printed for card in self.cards}
        grants = []
        for source in visible:
            printed = slots[source.ref]
            if printed is None:
                raise ValueError("Missing printed planar abilities")
            grants.extend(PlanarGrant(source, slot) for slot in printed if slot.path is path)
        return tuple(grants)

    def activation(self, source: PlanarAbilitySource, key: str) -> PlanarGrant:
        """Revalidate an offer before ordinary actor, cost and timing checks."""
        if type(source) is PlanarAbilitySource and type(key) is str:
            self._current(source.ref)
            for grant in self.grants(Ability.ACTIVATED):
                if grant.source == source and grant.ability.key == key:
                    return grant
        raise ValueError("Unavailable planar activation")

    def chaos_triggers(
        self, event: Chaos, target: PlanarRef | None = None
    ) -> tuple[PlanarGrant, ...]:
        """Capture controller and incarnation when chaos ensues (311.7)."""
        if not isinstance(event, Chaos) or (event is Chaos.FOR_OBJECT) != (target is not None):
            raise ValueError("Invalid chaos event")
        addressed = self._current(target) if target is not None else None
        return tuple(
            PlanarGrant(source, _CHAOS_TRIGGER)
            for source in self._visible_sources(chaos_only=True, addressed=addressed)
        )

    def chaos(self, event: Chaos, target: PlanarRef | None = None) -> tuple[PlanarAbilitySource, ...]:
        """Source projection for planar die events and source-only callers."""
        return tuple(grant.source for grant in self.chaos_triggers(event, target))
