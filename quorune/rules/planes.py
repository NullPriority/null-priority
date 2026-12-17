"""Single-turn-marker, per-player planar command sources (CR 311, 312, 901).

Private immutable snapshots. Only granted sources may be sent to ability
dispatch. A grant says nothing about costs, targets or activation timing.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import TYPE_CHECKING, Mapping

if TYPE_CHECKING:
    from ..variant_setup import VariantSetup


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

    def __post_init__(self) -> None:
        if not isinstance(self.ref, PlanarRef) or type(self.phenomenon) is not bool:
            raise ValueError("Invalid planar card")
        if not isinstance(self.position, Position):
            raise ValueError("Invalid command position")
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

    def transition(self, position: Position) -> CommandCard:
        if self.position is position:
            raise ValueError("No planar transition")
        if self.position is Position.FACE_UP:
            if position is not Position.DECK:
                raise ValueError("Conceal before revealing in deck")
            # 311.6, 901.7a. A reveal ending is not a turn face down.
            renewed = replace(self.ref, generation=self.ref.generation + 1)
            return replace(self, ref=renewed, position=position)
        return replace(self, position=position)


@dataclass(frozen=True, slots=True)
class PlanarAbilitySource:
    ref: PlanarRef
    controller: str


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

    def __post_init__(self) -> None:
        if not isinstance(self.control, PlanarController):
            raise ValueError("Missing planar designation")
        if type(self.cards) is not tuple or any(
            not isinstance(c, CommandCard) or c.owner not in self.control.order
            for c in self.cards
        ):
            raise ValueError("Invalid planar membership")
        if len({card.ref.uid for card in self.cards}) != len(self.cards):
            raise ValueError("Duplicate planar identity")
        # Never encode private deck order in simultaneous source enumeration.
        ordered = tuple(sorted(self.cards, key=lambda card: card.ref.uid))
        object.__setattr__(self, "cards", ordered)

    @classmethod
    def from_opening(
        cls, plan: VariantSetup, *,
        printed: Mapping[str, tuple[PlanarAbility, ...]] | None = None,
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
                    cards.append(CommandCard(
                        PlanarRef(card.uid), zone.owner, card.kind is Kind.PHENOMENON, position,
                        None if catalog is None else catalog.get(card.uid),
                    ))
        if catalog is not None and (
            set(catalog) != {card.ref.uid for card in cards}
            or any(card.printed is None for card in cards)
        ):
            raise ValueError("Incomplete or foreign planar catalog")
        return cls(PlanarController(plan.turn_order, plan.first), tuple(cards))

    def begin_turn(self, seat: str) -> PlanarState:
        if seat not in self.control.order:
            raise ValueError("Inactive seat")
        return replace(self, control=replace(self.control, seat=seat))

    def before_departure(self, seats: tuple[str, ...]) -> PlanarState:
        # 311.5 and 312.4 use a single designation. The host must separately
        # handle replacement planes and stacked phenomenon abilities (901.10).
        control = self.control.before_departure(seats)
        return PlanarState(control, tuple(c for c in self.cards if c.owner in control.order))

    def _current(self, ref: PlanarRef) -> CommandCard:
        if isinstance(ref, PlanarRef):
            for card in self.cards:
                if card.ref == ref:
                    return card
        raise ValueError("Unavailable planar object")

    def transition(self, ref: PlanarRef, position: Position) -> PlanarState:
        """Apply a committed command-zone fact, never a client request."""
        old = self._current(ref)
        new = old.transition(position)
        return replace(self, cards=tuple(new if c is old else c for c in self.cards))

    def _visible_sources(
        self, *, chaos_only: bool = False, addressed: CommandCard | None = None
    ) -> tuple[PlanarAbilitySource, ...]:
        controller = self.control.seat
        if controller is None:
            return ()
        return tuple(
            PlanarAbilitySource(card.ref, controller)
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
