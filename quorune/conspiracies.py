"""Private Conspiracy Draft command actions (CR 905.4–5).

The draft owner supplies the completed builds before any library shuffle.
The host retains only the successor at each transition. Clients receive view()
and address their own placements by zero-based command slot, never by card ID.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from .command_sources import Ability, CommandSource
from .hidden_agenda import ConspiracyAgenda, SecretNameCommitment
from .variant_setup import Card, CommandZone, Kind, Profile, Seat, VariantSetup, _placements, _validate_seats

if TYPE_CHECKING:
    from .draft import ColorNote, DraftPreparation, Note
    from .model import GameState


def _zone_for(setup: VariantSetup, owner: str, slot: int) -> CommandZone:
    if type(owner) is str and type(slot) is int:
        for zone in setup.command:
            if zone.owner == owner and 0 <= slot < len(zone.placed):
                return zone
    raise ValueError("Unavailable conspiracy")


@dataclass(frozen=True, slots=True)
class ConspiracyPlacement:
    """Pre-shuffle staging only. No action can append cards to a sealed game."""

    setup: VariantSetup = field(repr=False)

    profile: Profile = field(default=Profile.CONSPIRACY_DRAFT, kw_only=True)

    def __post_init__(self) -> None:
        if (type(self.setup) is not VariantSetup or self.setup.profile is not self.profile
                or self.profile not in (Profile.LIMITED, Profile.CONSPIRACY_DRAFT)):
            raise ValueError("Expected matching limited setup")

        # Direct reconstruction must retain the same ownership and uniqueness
        # guarantees as the original pre-shuffle seat selection.
        zones = self.setup.command
        if type(zones) is not tuple or any(
            type(zone) is not CommandZone or zone.deck != ()
            or type(zone.placed) is not tuple or type(zone.remaining_sideboard) is not tuple
            for zone in zones
        ):
            raise ValueError("Invalid conspiracy zones")
        seats = tuple(
            Seat(zone.owner, sideboard=zone.placed + zone.remaining_sideboard)
            for zone in zones
        )
        _validate_seats(self.setup.profile, seats)
        for seat, zone in zip(seats, zones, strict=True):
            _placements(replace(seat, selected=tuple(c.uid for c in zone.placed)), limited=True)

    @classmethod
    def place(cls, seats: tuple[Seat, ...], seed: int, *,
              profile: Profile = Profile.CONSPIRACY_DRAFT) -> ConspiracyPlacement:
        # VariantSetup owns physical uniqueness and selection from each
        # placer's sideboard. Keep its ordered command slots intact for replay.
        return cls(VariantSetup.resolve(profile, seats, seed), profile=profile)

    def choose(
        self, database, *, actor: str, slot: int, incarnation: str, ability: str,
        submitted: tuple[str, ...],
    ) -> SecretNameCommitment:
        """Host supplies authenticated actor, incarnation and linked ability."""
        zone = _zone_for(self.setup, actor, slot)
        return SecretNameCommitment.choose(
            database, card=zone.placed[slot], owner=zone.owner, actor=actor,
            incarnation=incarnation, ability=ability, submitted=submitted,
        )

    def seal(
        self, choices: tuple[SecretNameCommitment, ...], *, notes: tuple[Note | ColorNote, ...] = (),
    ) -> ConspiracyGame:
        """Commit all placements and their secret names together before shuffle."""
        if type(notes) is not tuple:
            raise ValueError("Expected immutable draft notes")
        if notes:
            from .draft import ColorNote, Note, valid_color

            if self.profile is not Profile.CONSPIRACY_DRAFT or any(
                type(note) not in (Note, ColorNote) or type(note.owner) is not str
                or note.owner not in self.setup.turn_order
                or type(note.name) is not str or not note.name.strip()
                or (type(note) is Note and (type(note.number) is not int or note.number <= 0))
                or (type(note) is ColorNote and not valid_color(note.color))
                for note in notes
            ):
                raise ValueError("Invalid public draft note")
        return ConspiracyGame(ConspiracyAgenda.seal(self.setup, choices), notes=notes)


@dataclass(frozen=True, slots=True)
class ConspiracyGame:
    """Command state only. Priority comes from the host, never the reveal request."""

    agenda: ConspiracyAgenda = field(repr=False)
    notes: tuple[Note | ColorNote, ...] = ()
    started: bool = False

    @property
    def setup(self) -> VariantSetup:
        return self.agenda.setup

    def start(self) -> ConspiracyGame:
        """Host transition after library shuffle and opening procedures."""
        if self.started or self.agenda.ended:
            raise ValueError("Opening procedures already closed")
        return replace(self, started=True)

    def controller(self, owner: str, slot: int) -> str:
        """CR 905.5. Ownership and control derive from the placing zone."""
        zone = _zone_for(self.setup, owner, slot)
        if zone.owner in self.agenda.departed:
            raise ValueError("Unavailable conspiracy")
        controller = zone.controller(zone.placed[slot].uid)
        if controller != owner:
            raise ValueError("Invalid conspiracy controller")
        return controller

    def sources(self, ability: Ability) -> tuple[PlacedConspiracy, ...]:
        """Read the current command roster in placement order, never a viewer mask."""
        if self.agenda.ended:
            return ()
        revealed = self.agenda._face_up()
        departed = self.agenda.departed
        result = []
        for zone in self.setup.command:
            if zone.owner in departed:
                continue
            for slot, card in enumerate(zone.placed):
                source = zone.source(card.uid)
                if source is None or source.role is not Kind.CONSPIRACY:
                    raise ValueError("Invalid conspiracy source")
                if card.uid in revealed:
                    source = replace(source, face_down=False)
                if source.permits(ability):
                    result.append(PlacedConspiracy(
                        self.controller(zone.owner, slot), slot, card, source,
                    ))
        return tuple(result)

    def reveal(self, actor: str, priority: str | None, slot: int) -> ConspiracyGame:
        if not self.started:
            raise ValueError("No priority during setup")
        return replace(self, agenda=self.agenda.reveal_slot(actor, priority, slot))

    def depart(self, actor: str) -> ConspiracyGame:
        return replace(self, agenda=self.agenda.depart(actor))

    def finish(self) -> ConspiracyGame:
        return replace(self, agenda=self.agenda.finish())

    def view(self, viewer: str | None = None) -> dict:
        projected = self.agenda.view(viewer)
        projected["draft_notes"] = self.notes
        projected["started"] = self.started
        projected["ended"] = self.agenda.ended
        for zone in projected["command"]:
            owner = zone["owner"]
            zone["controllers"] = tuple(
                None if owner in self.agenda.departed else self.controller(owner, slot)
                for slot in range(len(zone["placed"]))
            )
        return projected


@dataclass(frozen=True, slots=True, repr=False)
class PlacedConspiracy:
    """Private physical source. Only the agenda projection may leave the host."""

    owner: str
    slot: int
    card: Card
    source: CommandSource

    @property
    def controller(self) -> str:
        return self.owner


class ConspiracyTable:
    """Single serialized draft host. The regular opening owner retains shuffle,
    draw and priority. Supplementary cards stay outside traditional zones.
    """

    def __init__(
        self, preparation: DraftPreparation,
        choices: tuple[SecretNameCommitment, ...] | None = None,
    ):
        from .draft import DraftPreparation

        if type(preparation) is not DraftPreparation:
            raise ValueError("Expected a completed draft")
        if type(preparation.placement) is not ConspiracyPlacement:
            raise ValueError("Invalid draft placement")
        zones = preparation.setup.command
        self._reserved = frozenset(
            card.uid for zone in zones for card in zone.placed + zone.remaining_sideboard
        )
        self._conspiracies = frozenset(
            card.name_key for zone in zones for card in zone.placed + zone.remaining_sideboard
            if card.kind is Kind.CONSPIRACY
        )
        libraries = preparation.libraries
        if (type(libraries) is not tuple or len(libraries) != len(zones)
                or any(type(deck) is not tuple or len(deck) < 40
                       or any(type(name) is not str or not name or name.strip() != name
                              or name.casefold() in self._conspiracies for name in deck)
                       for deck in libraries)):
            raise ValueError("Invalid limited libraries")
        if (
            type(preparation.note_sources) is not tuple
            or len(preparation.note_sources) != len(preparation.notes)
            or any(type(uid) is not str or not uid.strip() for uid in preparation.note_sources)
            or len(set(preparation.note_sources)) != len(preparation.note_sources)
        ):
            raise ValueError("Invalid draft note bindings")
        self._preparation = preparation
        self._sealed = None if choices is None else self._commit(choices)
        self._retry_commitment: ConspiracyGame | None = None
        self._opening = False
        self._live: tuple[ConspiracyGame, GameState] | None = None

    def _commit(self, choices: tuple[SecretNameCommitment, ...]) -> ConspiracyGame:
        return self._preparation.placement.seal(choices, notes=self._preparation.notes)

    @property
    def started(self) -> bool:
        return self._live is not None

    def start(
        self, choices: tuple[SecretNameCommitment, ...] | None = None, *,
        shuffle_and_open: Callable[
            [tuple[tuple[str, ...], ...], tuple[PlacedConspiracy, ...]], GameState
        ],
    ) -> None:
        """Trusted opener builds a detached state, consuming static sources once."""
        from .model import GameState

        if self._opening or self._live is not None:
            raise ValueError("Opening procedures already closed")
        sealed = self._sealed
        if sealed is None:
            if choices is None:
                raise ValueError("Missing draft commitments")
            sealed = self._commit(choices)
            # A failed shuffle may already have exposed opening information.
            # Retain the first valid commitment privately across legacy retries.
            if self._retry_commitment is not None and self._retry_commitment != sealed:
                raise ValueError("Cannot change draft commitments after opening began")
            self._retry_commitment = sealed
        elif choices is not None:
            raise ValueError("Draft commitments already sealed")
        self._opening = True
        try:
            state = shuffle_and_open(
                self._preparation.libraries, sealed.sources(Ability.STATIC),
            )
            order = sealed.setup.turn_order
            if (type(state) is not GameState or state.started is not True
                    or state.config.format_name != sealed.setup.profile.value
                    or state.game_over or tuple(state.turn_order) != order
                    or set(state.players) != set(order)
                    or any(state.players[seat].seat != seat for seat in order)
                    or state.active_seats() != list(order)
                    or self._overlaps(state)):
                raise ValueError("Mismatched draft opening")
            self._live = sealed.start(), state
            self._sealed = None
            self._retry_commitment = None
        finally:
            self._opening = False

    def _overlaps(self, state: GameState) -> bool:
        return bool(self._reserved.intersection(state.cards)) or any(
            card.object_id in self._reserved or card.ref in self._reserved
            or (card.object_kind == "card" and card.printed_name.casefold() in self._conspiracies)
            for card in state.cards.values()
        )

    def _current(self) -> tuple[ConspiracyGame, GameState]:
        if self._live is None:
            raise ValueError("No live draft")
        game, state = self._live
        if self._overlaps(state):
            raise ValueError("Invalid draft membership")
        if game.agenda.ended:
            return self._live
        # Keep mandatory disclosure separate from voluntary reveals.
        for seat in game.setup.turn_order:
            if seat not in game.agenda.departed and not state.players[seat].in_game:
                game = game.depart(seat)
        if state.game_over and not game.agenda.ended:
            game = game.finish()
        self._live = game, state
        return self._live

    def reveal(self, actor: str, slot: int) -> None:
        """Actor comes from authentication. The request supplies only slot."""
        game, state = self._current()
        if state.pending_decision is not None or not state.started:
            raise ValueError("No priority during a decision")
        self._live = game.reveal(actor, state.priority_player, slot), state

    def sources(self, ability: Ability, *, linked_ability: str | None = None,
                chosen_name: str | None = None) -> tuple[PlacedConspiracy, ...]:
        """Private ability dispatch. Never accept a seat-wide choice or a supplied UID."""
        game, _ = self._current()
        sources = game.sources(ability)
        if linked_ability is None and chosen_name is None:
            return sources
        if type(linked_ability) is not str or type(chosen_name) is not str:
            raise ValueError("Expected a linked ability key and canonical card name")
        face_up = game.agenda._face_up()
        return tuple(
            source for source in sources
            if (note := face_up.get(source.card.uid)) is not None
            and chosen_name in game.agenda.linked_names(
                source.card.uid, note.incarnation, linked_ability,
            )
        )

    def view(self, viewer: str | None = None) -> dict:
        if self._sealed is not None:
            return self._sealed.view(viewer)
        return self._current()[0].view(viewer)
