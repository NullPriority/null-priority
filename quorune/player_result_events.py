from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

from .characteristic_read_frames import characteristic_read_frame
from .errors import StateInvariantError
from .life_change import (
    FIRST_LIFE_GAIN_EVENT, LIFE_LOSS_CAPABILITY, LIFE_LOSS_EVENT, LifeChangeRecord,
    first_life_gain_runtime_dependencies,
)
from .model import CardInstance, StackItem
from .replacement.immutable import FrozenMap
from .rules.event_subscriptions import DRAW_EXCEPT_FIRST_OWN_STEP_EVENT
from .rules.first_own_turn_life_loss import EVENT as FIRST_OWN_TURN_LIFE_LOSS_EVENT, first_own_turn_life_loss_runtime_dependencies
from .trigger_processing import enqueue_trigger_batch
from .turn_history import record_first_life_gain
from .turn_priority_model import ELIMINATION_EVENT_VERSION_FIELD

if TYPE_CHECKING:
    from .zone_transition_model import ZoneDepartureSnapshot
    from .zone_trigger_processing import DepartureTriggerSnapshot


PLAYER_LOST_GAME_EVENT = "player.lost_game"


class PlayerDepartureReason(str, Enum):
    DRAW = "draw"
    CONCESSION = "conceded"


@dataclass(frozen=True, slots=True)
class PlayerDepartureSnapshot:
    seats: tuple[str, ...]
    survivors: frozenset[str]
    observers: DepartureTriggerSnapshot
    permanents: tuple[tuple[CardInstance, ZoneDepartureSnapshot], ...]
    phased_holds: tuple[tuple[CardInstance, ZoneDepartureSnapshot], ...] = ()


def _publishes_losses(state):
    from .turn_priority_model import read_elimination_event_version

    version = getattr(state, ELIMINATION_EVENT_VERSION_FIELD, None)
    if version is None:
        return False
    return read_elimination_event_version({ELIMINATION_EVENT_VERSION_FIELD: version}) is not None


def prepare_player_elimination_departures(
    host, seats: Sequence[str],
) -> PlayerDepartureSnapshot | None:
    """Share one pre-loss roster with all simultaneous zone departures (CR 603.10f)."""
    from .zone_transition_model import capture_simultaneous_departure
    from .zone_trigger_processing import capture_departure_trigger_sources
    from .conditional_exile_model import CONDITIONAL_EXILE_BINDINGS

    from .rules.staged_cast_lifecycles import reveal_foretold_cards

    if not seats or len(set(seats)) != len(seats) or not set(host.active_seats).issuperset(seats):
        raise StateInvariantError("Player departure requires distinct active seats")
    # A departure changes both turn order participation and possible
    # loop controllers, even when the observer event version is absent.
    from .trigger_targeting import _reset_linked_loop

    _reset_linked_loop(host.state)
    publish = _publishes_losses(host.state)
    from .face_down_characteristics_model import reveal_face_down_results

    reveal_face_down_results(host, departing=seats)
    reveal_foretold_cards(host, departing=seats)
    if not publish:
        return None
    active = frozenset(host.active_seats)
    survivors = active.difference(seats)
    if len(survivors) <= 1:
        return None
    departing = sorted(
        (card for card in host.state.cards.values()
         if card.owner in seats and card.zone == "battlefield"
         and (not card.phased_out or CONDITIONAL_EXILE_BINDINGS in card.annotations)),
        key=lambda card: (card.ref, card.object_id),
    )
    with characteristic_read_frame(host):
        before = capture_departure_trigger_sources(host, semantic_events=True, origin="battlefield")
        permanents = []
        phased_holds = []
        for card in departing:
            # CR 702.26k: these also leave the game, but aren't trigger observers.
            batch = phased_holds if card.phased_out else permanents
            batch.append(capture_simultaneous_departure(host, card, source_snapshot=before))
        # Even a player with no permanents may have controlled a borrowed observer.
        return PlayerDepartureSnapshot(tuple(seats), survivors, before, tuple(permanents), tuple(phased_holds))


def settle_still_controlled_permanents(host, seat: str | Sequence[str], *, publish_departures: bool) -> None:
    """Exile the remaining controlled permanents after the control grants have ended."""
    from .control_history import CONTROL_HISTORY_VERSION
    from .zone_transitions import ZoneTransitionOwner

    # Freeze the whole losing cohort before the first exile (CR 800.4a).
    departed = frozenset((seat,) if isinstance(seat, str) else seat)
    exile_departures = []
    journaled_control = host.state.control_history_version == CONTROL_HISTORY_VERSION
    for card in sorted(host.state.cards.values(), key=lambda card: (card.ref, card.object_id)):
        if (card.zone != "battlefield" or card.controller not in departed
                or card.owner in departed or card.phasing_record is not None):
            continue
        if not journaled_control and host.state.players[card.owner].in_game:
            host.change_control(card.object_id, card.owner, reason="controller left game")
        elif publish_departures:
            exile_departures.append((card.object_id, "exile"))
        else:
            host.move_card(card.object_id, "exile", reason="controller left game", log=False)
    if exile_departures:
        ZoneTransitionOwner(host).move_cards_simultaneously(exile_departures, reason="controller left game")


def publish_player_elimination_events(
    host, seats: Sequence[str], departures: PlayerDepartureSnapshot | None, *, reason: str,
) -> None:
    """Publish the committed departures and losses into ordinary trigger discovery."""
    from .zone_transitions import ZoneTransitionOwner

    if departures is None or len(host.active_seats) <= 1:
        return
    # A matching subset of a larger simultaneous loss is still stale. Validate
    # the entire transition before publishing even the first zone departure.
    if (not _publishes_losses(host.state)
            or not departures.seats or len(set(departures.seats)) != len(departures.seats)
            or not departures.survivors.isdisjoint(departures.seats)
            or tuple(seats) != departures.seats
            or frozenset(host.active_seats) != departures.survivors
            or any(host.state.players[seat].in_game for seat in seats)):
        raise StateInvariantError("Player loss publication requires the committed eliminated seats")
    owned = (*departures.permanents, *departures.phased_holds)
    if any(card.zone != "outside" for card, _ in owned):
        raise StateInvariantError("An owned permanent failed to leave with its owner")
    zones = ZoneTransitionOwner(host)
    pending: list[StackItem] = []
    for card, before in departures.permanents:
        zones.dispatch_zone_change_events(
            card, departure=before, destination="outside", reason="owner left game", trigger_batch=pending,
        )
    # CR 603.9 excludes draw departures only. A draw from an empty library
    # that causes a state-based loss is still a loss.
    if not host.state.draw and reason != PlayerDepartureReason.DRAW:
        before_loss = departures.observers
        for seat in departures.seats:
            # Discovery checks the captured controller against current active seats.
            # Preserve the full roster for participation and prevention effects.
            host._dispatch_semantic_event(
                PLAYER_LOST_GAME_EVENT,
                FrozenMap({"player": seat, "reason": reason}),
                sources=before_loss.sources,
                source_zones=before_loss.source_zones,
                source_characteristics=before_loss.source_characteristics,
                trigger_batch=pending,
            )
    enqueue_trigger_batch(host, pending)
    # CR 800.4a, 610.3d. Deferred removal skips the ordinary post-move
    # return. Complete all such effects together after every owner has left.
    held = tuple((card, before) for card, before in owned if before.conditional_returns)
    if held:
        from .conditional_exile_return import return_from_departure_snapshots

        return_from_departure_snapshots(host, held)


class PlayerResultEventError(ValueError):
    """A normalized public player-result occurrence is malformed."""


class PlayerResultEventHost(Protocol):
    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> Any: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_players: Sequence[str] = (),
    ) -> None: ...


class LifeLossResult(Protocol):
    player: str | None
    direction: str | None
    amount: int


class LifelinkGainResult(Protocol):
    player: str
    source: str
    amount: int


class PreventionLifeGainResult(Protocol):
    kind: str
    applied_amount: int
    effect_id: str
    source_id: str
    subject: str


@dataclass(frozen=True, slots=True)
class CardDrawEvent:
    """Public facts for one committed draw without the hidden card identity."""

    player: str
    draw_ordinal: int
    in_own_draw_step: bool
    draw_step_ordinal: int | None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.player) is not str or not self.player:
            raise PlayerResultEventError("Card-draw events require a player")
        if type(self.draw_ordinal) is not int or self.draw_ordinal <= 0:
            raise PlayerResultEventError(
                "Card-draw ordinals must be positive integers"
            )
        if type(self.in_own_draw_step) is not bool:
            raise PlayerResultEventError(
                "Card-draw step membership must be a boolean"
            )
        if self.draw_step_ordinal is not None and (
            type(self.draw_step_ordinal) is not int
            or self.draw_step_ordinal <= 0
        ):
            raise PlayerResultEventError(
                "Card-draw step ordinals must be positive integers"
            )
        if self.in_own_draw_step != (self.draw_step_ordinal is not None):
            raise PlayerResultEventError(
                "Card-draw step facts must agree on draw-step membership"
            )
        if self.schema_version != 1:
            raise PlayerResultEventError(
                "Unsupported normalized card-draw event schema"
            )

    @property
    def is_second_draw(self) -> bool:
        return self.draw_ordinal == 2

    @property
    def is_first_own_draw_step_draw(self) -> bool:
        return self.in_own_draw_step and self.draw_step_ordinal == 1

    def semantic_context(self) -> FrozenMap:
        return FrozenMap(
            {
                "player": self.player,
                "draw_ordinal": self.draw_ordinal,
                "in_own_draw_step": self.in_own_draw_step,
                "draw_step_ordinal": self.draw_step_ordinal,
            }
        )


@dataclass(frozen=True, slots=True)
class LifeGainEvent:
    """Public facts for one positive replacement-resolved life event."""

    event_id: str
    player: str
    amount: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.event_id) is not str or not self.event_id:
            raise PlayerResultEventError("Life-gain events require an event ID")
        if type(self.player) is not str or not self.player:
            raise PlayerResultEventError("Life-gain events require a player")
        if type(self.amount) is not int or self.amount <= 0:
            raise PlayerResultEventError(
                "Life-gain event amounts must be positive integers"
            )
        if self.schema_version != 1:
            raise PlayerResultEventError(
                "Unsupported normalized life-gain event schema"
            )

    def semantic_context(self) -> FrozenMap:
        return FrozenMap({"player": self.player, "amount": self.amount})


@dataclass(frozen=True, slots=True)
class LifeLossEvent:
    """Public fields of one positive committed loss before netting gains."""

    player: str
    amount: int
    first_own_turn_loss: bool = False

    def __post_init__(self) -> None:
        if type(self.player) is not str or not self.player or self.player != self.player.strip():
            raise PlayerResultEventError("Life-loss events require their original player")
        if type(self.amount) is not int or self.amount <= 0:
            raise PlayerResultEventError("Life-loss events require a positive committed loss")

    def semantic_context(self) -> FrozenMap:
        return FrozenMap({"player": self.player, "amount": self.amount})


def dispatch_life_loss_events(
    host: PlayerResultEventHost,
    events: Sequence[LifeLossEvent],
    *,
    trigger_batch: list[StackItem] | None = None,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
) -> None:
    if not events:
        return
    indexed_programs = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    ordinary = callable(indexed_programs) and any(
        LIFE_LOSS_CAPABILITY in program.capability_dependencies
        for program in indexed_programs(LIFE_LOSS_EVENT)
    )
    if not ordinary and not any(event.first_own_turn_loss for event in events):
        return
    owns_batch = trigger_batch is None
    pending = [] if owns_batch else trigger_batch
    for event in events:
        if ordinary:
            host._dispatch_semantic_event(LIFE_LOSS_EVENT, event.semantic_context(),
                sources=sources, source_zones=source_zones, trigger_batch=pending)
        if event.first_own_turn_loss:
            host._dispatch_semantic_event(FIRST_OWN_TURN_LIFE_LOSS_EVENT, event.semantic_context(),
                sources=sources, source_zones=source_zones, trigger_batch=pending)
    if owns_batch:
        enqueue_trigger_batch(host, pending)


def dispatch_life_loss_records(
    host: PlayerResultEventHost,
    records: Sequence[LifeLossResult],
    *,
    trigger_batch: list[StackItem] | None = None,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    first_loss_player: str | None = None,
) -> None:
    events = []
    for record in records:
        if record.direction != "loss" or record.amount <= 0 or record.player is None:
            continue
        first = record.player == first_loss_player or getattr(record, "first_own_turn_loss", False)
        if record.player == first_loss_player:
            first_loss_player = None
        events.append(LifeLossEvent(record.player, record.amount, first_own_turn_loss=first))
    dispatch_life_loss_events(host, events, trigger_batch=trigger_batch,
        sources=sources, source_zones=source_zones)


def player_result_runtime_dependencies(program, subscriptions) -> tuple[str, ...]:
    """Bind the committed draw and life results used by a typed program."""
    from .rules.opponent_off_turn_draw import opponent_off_turn_draw_dependencies

    required = (
        *first_life_gain_runtime_dependencies(program, subscriptions),
        *first_own_turn_life_loss_runtime_dependencies(program, subscriptions),
        *opponent_off_turn_draw_dependencies(program),
    )
    if subscriptions is not None and subscriptions.subscription_for(DRAW_EXCEPT_FIRST_OWN_STEP_EVENT) is not None:
        return (*required, "trigger.event.normalized_card_draw")
    if program.event == "card.second_draw" and program.provenance.get("template_id") in {
        "fixed-counter-public-second-draw-trigger-v1",
        "fixed-typed-effect-public-second-draw-trigger-v1",
        "fixed-counter-graveyard-self-return-v1",
        "fixed-typed-effect-graveyard-self-return-v1",
    }:
        return (*required, "trigger.event.normalized_card_draw")
    return required


def dispatch_card_draw_event(
    host: PlayerResultEventHost,
    event: CardDrawEvent,
) -> tuple[str, ...]:
    """Dispatch every public trigger occurrence derived from one draw."""

    if not isinstance(event, CardDrawEvent):
        raise PlayerResultEventError(
            "Card-draw dispatch requires a normalized event"
        )
    pending: list[StackItem] = []
    context = event.semantic_context()
    dispatched = ["card.drawn"]
    if event.is_second_draw:
        dispatched.append("card.second_draw")
    if not event.is_first_own_draw_step_draw:
        dispatched.append(DRAW_EXCEPT_FIRST_OWN_STEP_EVENT)
    # A single committed draw may emit three notifications. Never carry a
    # frame over to the next card or through a mutating observer.
    from .zone_trigger_processing import committed_trigger_source_reads
    from .characteristic_read_frames import invalidate_characteristic_reads
    with committed_trigger_source_reads(host):
        for kind in dispatched:
            before = len(pending)
            host._dispatch_semantic_event(kind, context, trigger_batch=pending)
            if len(pending) != before:
                invalidate_characteristic_reads(host)
    enqueue_trigger_batch(host, pending)
    return tuple(dispatched)


def dispatch_life_gain_event(
    host: PlayerResultEventHost,
    event: LifeGainEvent,
    *,
    trigger_batch: list[StackItem] | None = None,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
) -> None:
    """Dispatch one normalized life gain into an existing or owned batch."""

    if not isinstance(event, LifeGainEvent):
        raise PlayerResultEventError(
            "Life-gain dispatch requires a normalized event"
        )
    owns_batch = trigger_batch is None
    pending = trigger_batch if trigger_batch is not None else []
    first = record_first_life_gain(host, event.player)
    host._dispatch_semantic_event(
        "life.gained",
        event.semantic_context(),
        sources=sources,
        source_zones=source_zones,
        trigger_batch=pending,
    )
    if first:
        # The first-gain source must be present after the gain, before later state actions.
        host._dispatch_semantic_event(FIRST_LIFE_GAIN_EVENT,
            FrozenMap({'player': event.player, 'active_player': host.state.active_player}),
            trigger_batch=pending)
    from .rules.same_turn_life_gain_loss import collect_life_gain_loss

    collect_life_gain_loss(host, event, pending)
    if owns_batch:
        enqueue_trigger_batch(host, pending)


def dispatch_life_gain_records(
    host: PlayerResultEventHost,
    records: Sequence[LifeChangeRecord],
) -> tuple[LifeGainEvent, ...]:
    """Dispatch all positive resolved records from one typed life batch."""

    events = tuple(
        LifeGainEvent(
            event_id=record.event_id,
            player=record.player,
            amount=record.amount,
        )
        for record in records
        if record.direction == "gain" and record.amount > 0
    )
    pending: list[StackItem] = []
    for event in events:
        dispatch_life_gain_event(host, event, trigger_batch=pending)
    enqueue_trigger_batch(host, pending)
    return events


def dispatch_lifelink_gain_events(
    host: PlayerResultEventHost,
    gains: Sequence[LifelinkGainResult],
    *,
    trigger_batch: list[StackItem],
    sources: Sequence[Any],
    source_zones: Mapping[str, str],
) -> None:
    """Log and dispatch each positive committed Lifelink result."""

    for index, gain in enumerate(gains):
        host._log(
            gain.player,
            "damage.lifelink",
            f"{gain.player} gained {gain.amount} life from {gain.source}.",
            {
                "player": gain.player,
                "source": gain.source,
                "amount": gain.amount,
            },
            importance=1,
            changed_players=[gain.player],
        )
        dispatch_life_gain_event(
            host,
            LifeGainEvent(
                event_id=f"damage.lifelink:{gain.source}:{index}",
                player=gain.player,
                amount=gain.amount,
            ),
            sources=sources,
            source_zones=source_zones,
            trigger_batch=trigger_batch,
        )


def dispatch_prevention_life_gain_event(
    host: PlayerResultEventHost,
    result: PreventionLifeGainResult,
    *,
    trigger_batch: list[StackItem],
    sources: Sequence[Any],
    source_zones: Mapping[str, str],
) -> None:
    """Dispatch one positive committed prevention-aftermath life result."""

    if result.kind != "gain_life" or result.applied_amount <= 0:
        return
    dispatch_life_gain_event(
        host,
        LifeGainEvent(
            event_id=(
                "damage.prevention.life:"
                f"{result.effect_id}:{result.source_id}"
            ),
            player=result.subject,
            amount=result.applied_amount,
        ),
        sources=sources,
        source_zones=source_zones,
        trigger_batch=trigger_batch,
    )


__all__ = [
    "CardDrawEvent",
    "LifeGainEvent",
    "PlayerResultEventError",
    "PlayerResultEventHost",
    "dispatch_card_draw_event",
    "dispatch_life_gain_event",
    "dispatch_life_gain_records",
    "dispatch_lifelink_gain_events",
    "dispatch_prevention_life_gain_event",
]
