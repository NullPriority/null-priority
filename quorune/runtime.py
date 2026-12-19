from __future__ import annotations

import asyncio
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, field, replace
import logging
import time
import traceback
from typing import TYPE_CHECKING, Any, Callable, Literal, Mapping, Protocol

from .characteristic_read_frames import characteristic_read_frame
from .decision_bookmark_boundary import DecisionBookmarkBoundary, DecisionBookmarkRequest, capture_decision_bookmark
from .game_performance import GameStackSampler, GameWorkTrace
from .game_response_time import GameResponseTime, GameResponseWindowClock, ReceivedResponse, ResponseTimeOrigin
from .loop_compact_preparation import CompactLoopPreparation, planned_interval
from .loop_consent import OfferPasses, PassRequest, PollPasses, ReplacePass, ReviewPasses, ShortcutPlan, VotePasses
from .loop_priority_witness import loop_certification_holds
from .loop_native_forecast import NativeForecastBoundary, NativeLoopForecast
from .loop_shortcut import (
    LoopIntervention, LoopShortcut, _BlinkCycle, _BounceCycle, _CombatCycle, _CounterTokenCycle, _DrawCycle, _ExtraTurnCopyCycle, _KnownTopTurnCycle, _LifeCycle, _LinkedSpellCycle, _ManaCycle, _MillCycle, _RechargeCycle,
    _DeferredDamageCycle, _Pattern, _Proposal, _TokenCycle, _TokenSpellCopyCycle, _detached_session, _repeated_action_suffix,
)
from .match_artwork_subject import (
    MatchArtworkSubject, projected_token_art_keys, public_token_art_keys, visible_match_artwork_subject,
)
from .match_hand_display import HandDisplayCard, match_hand_display
from .permissions import current_turn_controller
from .priority_hold_sync import PriorityPolicyBoundary, PriorityPolicyEdit, PriorityPolicySnapshot, SeatPriorityPolicy
from .record_checkpoint import approved_shortcut_checkpoint
from .service import CommandEnvelope, CommandReceipt, GameService
from .turn_priority_model import PriorityWindowHolds, manual_main_priority
from .turn_priority_owner import passed_activation_digests


if TYPE_CHECKING:
    from .session import CommanderSession

LOG = logging.getLogger(__name__)


class PreparedLoopSource(Protocol):
    def preferred_targets(self, session: CommanderSession, view: Mapping[str, Any]) -> tuple[str, ...]: ...

    def forecast_for(
        self, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
    ) -> NativeLoopForecast | None: ...


class GameActorClosed(RuntimeError):
    pass


class GameActorUnavailable(RuntimeError):
    """Raised after an actor can no longer promise durable acknowledgements."""


class GameLifecycleConflict(ValueError):
    """Raised when an administrative lifecycle transition is not allowed."""

GamePauseKind = Literal["administrative_stop", "codex_call_budget"]
_CODEX_PILOT_PAUSE_KIND = "codex_pilot"
BROWSER_RESUMABLE_PAUSE_KINDS = frozenset({
    "administrative_stop", "codex_call_budget", _CODEX_PILOT_PAUSE_KIND,
})


class GamePersistence(Protocol):
    def save(self, service: GameService) -> Mapping[str, float] | None: ...


@dataclass(frozen=True, slots=True)
class GameTurnBoundary:
    game_id: str
    state_revision: int
    turn_sequence: int
    active_player: str | None
    status: str
    committed: bool


@dataclass(frozen=True, slots=True)
class _LoopDiscovery:
    boundary: tuple[int, int, str | None]
    shortcut: LoopShortcut
    holds: Mapping[str, PriorityWindowHolds]
    task: asyncio.Task[None]


@dataclass(frozen=True, slots=True)
class _LoopPreparation:
    proposal: _Proposal
    task: asyncio.Task[CompactLoopPreparation | None]


@dataclass(frozen=True, slots=True)
class PilotPriorityWindow:
    """Ephemeral admission guard. Never serialized into a projection or command."""

    seat: str
    revision: int
    events: int
    policy_epoch: object
    loop_version: int


@dataclass(slots=True)
class _ActorMessage:
    kind: Literal[
        "observe",
        "consult",
        "take_consultations",
        "pilot_decision_is_current",
        "spectator_delay_capture",
        "public_events",
        "artwork_subject",
        "hand_display",
        "loop_shortcut",
        "cache_loop_forecast",
        "execute_loop_shortcut",
        "decision_bookmark",
        "priority_holds",
        "drop_cursor",
        "command",
        "poll",
        "inspect",
        "pause",
        "resume",
        "abort",
        "stop",
    ]
    future: asyncio.Future[Any]
    principal: str | None = None
    full: bool = False
    cursor_key: str | None = None
    include_lifecycle: bool = False
    include_token_art: bool = False
    include_pilot_priority: bool = False
    envelope: CommandEnvelope | None = None
    reason: str | None = None
    pause_kind: GamePauseKind = "administrative_stop"
    codex_pause_boundary: tuple[str, int, str | None] | None = None
    pilot_decision_boundary: tuple[int, str, str, str] | None = None
    after_event: int = 0
    limit: int = 100
    newest: bool = False
    before: int | None = None
    artwork_ref: str = ""
    artwork_face: int = 0
    consultation: str = field(default="", repr=False)
    display_seat: str = ""
    pass_request: PassRequest | None = None
    loop_response: Mapping[str, Any] | None = None
    loop_intervention: LoopIntervention | None = None
    loop_forecast: NativeLoopForecast | None = None
    loop_discovery: _LoopDiscovery | None = None
    bookmark_request: DecisionBookmarkRequest | None = None
    holds: PriorityWindowHolds | None = None
    priority_owner: str | None = None
    priority_edit: PriorityPolicyEdit | None = None
    save_priority_holds: Callable[[PriorityWindowHolds], None] | None = None
    restore_priority_holds: Callable[[], PriorityWindowHolds | None] | None = None
    enqueued_at: float = field(default_factory=time.perf_counter)
    response_received_ns: int | None = None
    response_guest_id: str | None = None
    response_tab_id: str | None = None
    browser_timing: tuple[bool, int, int | None] | None = None
    request_intake_ms: int | None = None
    admit: Callable[[], object] | None = None


class GameActor:
    """One serialized mailbox and writer for one active game."""

    def __init__(
        self,
        service: GameService,
        *,
        persistence: GamePersistence | None = None,
        queue_limit: int = 256,
        publish_command_change: Callable[[str], None] | None = None,
        publish_turn_boundary: Callable[[GameTurnBoundary], None] | None = None,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
        record_response_time: Callable[[str, GameResponseTime], None] | None = None,
        response_time_recovered: bool = False,
        response_time_clock: Callable[[], int] = time.perf_counter_ns,
        performance_sampler: GameStackSampler | None = None,
        record_performance: Callable[[str, int, int, dict], None] | None = None,
        prepared_loop_source: PreparedLoopSource | None = None,
        release_writer: Callable[[], None] | None = None,
    ) -> None:
        if queue_limit < 1:
            raise ValueError("queue_limit must be positive")
        self.service = service
        self.game_id = service.session.state.game_id
        self.persistence = persistence
        self._publish_command_change = publish_command_change
        self._publish_turn_boundary = publish_turn_boundary
        self._record_response_time = record_response_time
        self._performance_sampler = performance_sampler
        self._record_performance = record_performance
        self._performance_trace: GameWorkTrace | None = None
        self._response_time_recovered = response_time_recovered
        self._response_windows = (
            GameResponseWindowClock(response_time_clock)
            if record_response_time is not None and persistence is not None else None
        )
        self._priority_window_holds = dict(priority_window_holds or {})
        self._pilot_priority_epoch = object()
        self._seat_priority_policies: dict[str, SeatPriorityPolicy] = {}
        self._mailbox: asyncio.Queue[_ActorMessage] = asyncio.Queue(
            maxsize=queue_limit
        )
        self._admission_lock = asyncio.Lock()
        self._worker: asyncio.Task[None] | None = None
        self._close_task: asyncio.Task[None] | None = None
        self._release_writer = release_writer
        self._closed = False
        self._failure: BaseException | None = None
        self.processed_messages = 0
        self._processing_kind: str | None = None
        self._persistence_pending = False
        self._persistence_started_at: float | None = None
        self._last_persistence_seconds: float | None = None
        self._last_authoritative_persistence_seconds: float | None = None
        self._last_derived_review_seconds: float | None = None
        self._last_command_by_principal: dict[str, dict[str, str | float | int | bool]] = {}
        self._observation_epoch = object()
        self._loop_shortcut = LoopShortcut()
        self._pass_review: tuple[object, ShortcutPlan, dict] | None = None
        self._loop_certification_holds: dict[str, PriorityWindowHolds] = {}
        self._loop_discovery: _LoopDiscovery | None = None
        self._loop_preparation: _LoopPreparation | None = None
        self._loop_forecast: NativeLoopForecast | None = None
        self._prepared_loop_source = prepared_loop_source
        self._terminal_review_task: asyncio.Task[None] | None = None
        self._loop_hold_seats: set[str] = set()
        self._last_loop_result: dict[str, Any] | None = None
        self._token_art_epoch: object | None = None
        self._token_art: dict[str, str] = {}

    @property
    def queue_depth(self) -> int:
        return self._mailbox.qsize()

    @property
    def requires_recovery(self) -> bool:
        return self._failure is not None

    @property
    def priority_window_holds(self) -> dict[str, PriorityWindowHolds]:
        effective = self._priority_window_holds.copy()
        for seat in self._loop_hold_seats:
            preference = effective.get(seat)
            effective[seat] = PriorityWindowHolds(preference.steps if preference else (), True)
        return effective

    def set_priority_window_holds(self, seat: str, holds: PriorityWindowHolds) -> None:
        self._pilot_priority_epoch = object()
        if holds.steps or holds.seat_steps or holds.preserve_empty or holds.resume_turn_after is not None:
            self._priority_window_holds[seat] = holds
        else:
            self._priority_window_holds.pop(seat, None)

    async def start(self) -> None:
        if self._closed:
            raise GameActorClosed(f"Game actor {self.game_id} is closed")
        if self._failure is not None:
            raise GameActorUnavailable(
                f"Game actor {self.game_id} requires recovery"
            )
        if self._worker is None:
            self._worker = asyncio.create_task(
                self._run(), name=f"game-actor:{self.game_id}"
            )
            self._notify_turn_boundary(committed=False)
            self._refresh_response_windows("recovered" if self._response_time_recovered else "decision")

    async def _request(self, message: _ActorMessage) -> Any:
        async with self._admission_lock:
            await self.start()
            await self._mailbox.put(message)
        return await message.future

    def _configure_priority_holds(
        self, seat: str, holds: PriorityWindowHolds, save: Callable[[PriorityWindowHolds], None] | None = None,
    ) -> None:
        state = self.service.session.state
        previous = self._priority_window_holds.get(seat)
        was_scheduled = previous is not None and previous.concede_on_return
        if (holds.concede_on_return or was_scheduled) and (state.game_over or not state.players[seat].in_game):
            raise GameLifecycleConflict("This seat has already left the game")
        if holds.resume_turn_after is not None and holds.resume_turn_after > state.turn_sequence:
            raise ValueError("Pass turn cannot start in a future turn")
        if (holds.concede_on_return and holds.resume_turn_after != state.turn_sequence
                and (not was_scheduled or holds.resume_turn_after != previous.resume_turn_after)):
            raise GameLifecycleConflict("The turn changed. Schedule the concession again.")
        if (previous is not None and previous.resume_turn_after == holds.resume_turn_after
                and previous.concede_on_return == holds.concede_on_return
                and previous.activation_waiver_turn == state.turn_sequence):
            holds = replace(holds, activation_waiver_turn=previous.activation_waiver_turn,
                            activation_waivers=previous.activation_waivers)
        if save is not None:
            save(holds)
        self.set_priority_window_holds(seat, holds)

    def _handle_priority_holds(self, message: _ActorMessage) -> PriorityPolicySnapshot | None:
        seat, owner, edit = message.display_seat, message.priority_owner, message.priority_edit
        if edit is not None or message.holds is not None:
            # Even a conflicting edit or an edit back to prior settings ends a temporary pass.
            self._pilot_priority_epoch = object()
        holds = message.holds
        if edit is None and holds is not None:
            self._configure_priority_holds(seat, holds, message.save_priority_holds)
            self._seat_priority_policies.pop(seat, None)
            return None
        if owner is None:
            raise ValueError("Priority policy requires an authenticated seat owner")

        session = self.service.session
        state = session.state
        player = state.players.get(seat)
        if (player is None or not player.in_game or state.game_over or session.record_status in {"complete", "aborted"}
                or current_turn_controller(state, seat) is not None):
            raise GameLifecycleConflict("This seat cannot apply its priority settings right now")
        policy = self._seat_priority_policies.get(seat)
        if policy is None or policy.owner != owner:
            restored = message.restore_priority_holds() if message.restore_priority_holds is not None else None
            policy = self._seat_priority_policies[seat] = SeatPriorityPolicy(owner, seat, restored)
        cap = session.engine.permissions.capability_for(f"pilot:{seat}", actor=seat)
        boundary = PriorityPolicyBoundary(
            state.revision, state.turn_sequence, cap.decision_id if cap is not None and cap.actor == seat else None,
        )
        if edit is None:
            return policy.snapshot(boundary)
        if holds is None:
            raise ValueError("Priority settings are missing")
        previous = policy.compare(edit, holds)
        if previous is not None:
            return previous
        self._configure_priority_holds(seat, holds, message.save_priority_holds)
        return policy.applied(edit, holds, boundary)

    async def configure_priority_window_holds(
        self, seat: str, holds: PriorityWindowHolds | None, *, admit: Callable[[], object] | None = None,
        owner: str | None = None, edit: PriorityPolicyEdit | None = None,
        save: Callable[[PriorityWindowHolds], None] | None = None,
        restore: Callable[[], PriorityWindowHolds | None] | None = None,
    ) -> PriorityPolicySnapshot | None:
        return await self._request(_ActorMessage(
            kind="priority_holds", future=asyncio.get_running_loop().create_future(),
            display_seat=seat, holds=holds, priority_owner=owner, priority_edit=edit,
            save_priority_holds=save, restore_priority_holds=restore, admit=admit,
        ))

    async def consult(self, principal: str, teammate: str, message: str, *,
                      admit: Callable[[], object]) -> None:
        """Serialize ephemeral pilot messages with game changes and recheck access at delivery."""
        if not callable(admit):
            raise ValueError("Missing consultation authorization")
        await self._request(_ActorMessage(
            kind="consult", future=asyncio.get_running_loop().create_future(),
            principal=principal, display_seat=teammate, consultation=message, admit=admit,
        ))

    async def take_consultations(self, principal: str, *,
                                 admit: Callable[[], object]) -> tuple[tuple[str, str], ...]:
        if not callable(admit):
            raise ValueError("Missing consultation authorization")
        return await self._request(_ActorMessage(
            kind="take_consultations", future=asyncio.get_running_loop().create_future(),
            principal=principal, admit=admit,
        ))

    async def observe(
        self,
        principal: str,
        *,
        full: bool = False,
        cursor_key: str | None = None,
        include_lifecycle: bool = False,
        include_token_art: bool = False,
        include_pilot_priority: bool = False,
    ) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="observe",
                future=loop.create_future(),
                principal=principal,
                full=full,
                cursor_key=cursor_key,
                include_lifecycle=include_lifecycle,
                include_token_art=include_token_art,
                include_pilot_priority=include_pilot_priority,
            )
        )

    async def pilot_decision_is_current(
        self, principal: str, *, revision: int, decision_id: str, kind: str, capability: str,
    ) -> bool:
        """Check an already projected pilot decision without projecting its state again."""
        loop = asyncio.get_running_loop()
        return await self._request(_ActorMessage(
            kind="pilot_decision_is_current", future=loop.create_future(), principal=principal,
            pilot_decision_boundary=(revision, decision_id, kind, capability),
        ))

    def _pilot_decision_is_current(self, message: _ActorMessage) -> bool:
        boundary, principal = message.pilot_decision_boundary, message.principal
        if boundary is None or principal is None or not principal.startswith("pilot:"):
            return False
        revision, decision_id, kind, token = boundary
        state = self.service.session.state
        decision = state.pending_decision
        if (self._game_status() != "active" or state.revision != revision or decision is None
                or decision.decision_id != decision_id or decision.kind != kind):
            return False
        capability = self.service.session.engine.permissions.capability_for(principal, actor=principal.removeprefix("pilot:"))
        return (capability is not None and capability.token == token
                and capability.actor == principal.removeprefix("pilot:"))

    def _pilot_priority_window(self, seat: str) -> PilotPriorityWindow | None:
        state = self.service.session.state
        decision = state.pending_decision
        holds = self.priority_window_holds.get(seat)
        proposal = self._loop_shortcut.proposal
        if (self._game_status() != "active" or decision is None or decision.kind != "priority"
                or state.priority_player != seat or seat not in decision.actors
                or not state.config.auto_pass_empty_priority
                or any(current_turn_controller(state, player) is not None for player in state.players)
                or proposal is not None and proposal.stage != "finished"
                or holds is not None and (holds.matches(state, seat) or holds.resume_turn_after is not None)):
            return None
        return PilotPriorityWindow(seat, state.revision, len(state.events), self._pilot_priority_epoch, self.loop_version)

    def pilot_pass_is_current(self, window: PilotPriorityWindow, previous: PilotPriorityWindow) -> bool:
        """Only for a command's admission callback, while the actor owns this boundary."""
        if (asyncio.current_task() is not self._worker or self._pilot_priority_window(window.seat) != window
                or previous.seat != window.seat or previous.policy_epoch is not window.policy_epoch
                or previous.loop_version != window.loop_version):
            return False
        if previous == window:
            return True
        if self.service.session.state.stack or manual_main_priority(self.service.session.state, window.seat):
            return False
        # A fresh empty stack and identical offers cannot rule out intervening activity.
        # Consult journal codes privately. Only a bounded run of quiet passes can continue.
        if not (previous.revision < window.revision and 0 < window.events - previous.events <= 128):
            return False
        events = self.service.session.state.events[previous.events:window.events]
        return all(
            event.code in {"priority.pass", "step.begin", "combat.end"}
            or event.code == "decision.response" and event.details.get("action") == "pass"
            for event in events
        )

    async def drop_projection_cursor(self, cursor_key: str) -> None:
        loop = asyncio.get_running_loop()
        await self._request(
            _ActorMessage(
                kind="drop_cursor",
                future=loop.create_future(),
                cursor_key=cursor_key,
            )
        )

    async def capture_delayed_spectator(self) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(_ActorMessage(
            kind="spectator_delay_capture", future=loop.create_future(), principal="spectator",
            cursor_key="network:delayed-spectator-capture", full=True, include_lifecycle=True, include_token_art=True,
        ))

    async def artwork_subject(self, reference: str, face: int, viewer_seat: str | None = None) -> MatchArtworkSubject | None:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="artwork_subject", future=loop.create_future(),
                          artwork_ref=reference, artwork_face=face, display_seat=viewer_seat or "")
        )

    async def hand_display(self, seat: str) -> tuple[HandDisplayCard, ...] | None:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="hand_display", future=loop.create_future(), display_seat=seat)
        )

    async def decision_bookmark(self, request: DecisionBookmarkRequest) -> DecisionBookmarkBoundary:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="decision_bookmark", future=loop.create_future(), bookmark_request=request)
        )

    async def public_events(
        self,
        *,
        after: int = 0,
        limit: int = 100,
        newest: bool = False,
        before: int | None = None,
    ) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="public_events",
                future=loop.create_future(),
                principal="spectator",
                after_event=after,
                limit=limit,
                newest=newest,
                before=before,
            )
        )

    def mark_stream_send(self, principal: str, decision_id: str, tab_id: str, *,
                         started_at_ns: int, actor_observation_ns: int) -> None:
        if self._response_windows is not None:
            self._response_windows.mark_stream_send(
                principal, decision_id, tab_id, started_at_ns=started_at_ns, actor_observation_ns=actor_observation_ns,
            )

    async def command(
        self, principal: str, envelope: CommandEnvelope, *, response_guest_id: str | None = None,
        response_tab_id: str | None = None,
        request_intake_ms: int | None = None,
        admit: Callable[[], object] | None = None, browser_timing: tuple[bool, int, int | None] | None = None,
    ) -> CommandReceipt:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="command",
                future=loop.create_future(),
                principal=principal,
                envelope=envelope,
                response_received_ns=(
                    self._response_windows.now()
                    if response_guest_id is not None and self._response_windows is not None else None
                ),
                response_guest_id=response_guest_id,
                response_tab_id=response_tab_id,
                browser_timing=browser_timing,
                request_intake_ms=request_intake_ms,
                admit=admit,
            )
        )

    @property
    def loop_version(self) -> int:
        return self._loop_shortcut.version

    async def local_pass_review(
        self, principal: str, request: PassRequest, *, admit: Callable[[], object] | None = None,
    ) -> object:
        """Trusted local pilots only. Tickets are actor-local identities, never wire values."""
        if type(request) not in (PollPasses, OfferPasses, ReviewPasses, VotePasses, ReplacePass):
            raise ValueError("Invalid local pass request.")
        if type(request) is ReplacePass:
            request = replace(request, response=deepcopy(request.response))
        return await self._request(_ActorMessage(
            kind="loop_shortcut", future=asyncio.get_running_loop().create_future(),
            principal=principal, pass_request=request, admit=admit,
        ))

    async def _review_passes(self, message: _ActorMessage):
        session = self.service.session
        principal = message.principal
        request = message.pass_request
        proposal = self._loop_shortcut.proposal
        if proposal is not None and proposal.stage != "finished":
            raise ValueError("Another loop is under review.")
        if type(request) is OfferPasses:
            if type(request.revision) is not int or request.revision != session.state.revision:
                raise ValueError("Stale pass offer.")
            if self._pass_review is not None:
                _, incumbent, holds = self._pass_review
                if holds == self.priority_window_holds and incumbent.current(session):
                    raise ValueError("A pass review is already pending.")
                self._pass_review = None
            plan = ShortcutPlan(session, principal, request.parts)
            if message.loop_response is None:
                ticket = object()
            else:
                from secrets import token_urlsafe
                from .loop_consent import WireReview
                ticket = WireReview(token_urlsafe())
            self._pass_review = ticket, plan, self.priority_window_holds
            return ticket
        if type(request) is PollPasses:
            if self._pass_review is None:
                return None
            ticket, plan, holds = self._pass_review
            if holds != self.priority_window_holds or not plan.current(session):
                self._pass_review = None
                return None
            return plan.prompt(session, principal, ticket)
        if (type(request) not in (ReviewPasses, VotePasses, ReplacePass)
                or self._pass_review is None or self._pass_review[0] is not request.ticket):
            raise ValueError("Unknown pass review.")
        _, plan, holds = self._pass_review
        if holds != self.priority_window_holds:
            self._pass_review = None
            raise ValueError("Priority holds changed.")
        if type(request) is ReviewPasses:
            return plan.ballot(session, principal)
        if type(request) is VotePasses:
            plan.vote(session, principal, request.understood, stop=request.stop)
            if request.understood is None:
                self._pass_review = None
                return "declined"
            if not plan.complete:
                return "pending"
            if plan.shortened:
                return "replacement"
            plan.commit(session)
        else:
            plan.commit(session, principal=principal, response=request.response, holds=holds)
        # Once installed, use the same durable failure and recovery policy as repeats.
        message.kind = "execute_loop_shortcut"
        self._pass_review = None
        self._observation_epoch = object()
        self._loop_shortcut.version += 1
        self._loop_forecast = None
        self._last_loop_result = None
        deferred = await self._save_loop_progress(session)
        self._notify_loop_shortcut()
        if deferred:
            self._terminal_review_task = asyncio.create_task(self._publish_terminal_review())
        return "committed"

    async def loop_shortcut(
        self, principal: str, response: Mapping[str, Any] | None = None,
        *, intervention: LoopIntervention | None = None, admit: Callable[[], object] | None = None,
    ) -> dict[str, Any] | None:
        loop = asyncio.get_running_loop()
        value = await self._request(_ActorMessage(
            kind="loop_shortcut", future=loop.create_future(), principal=principal, loop_response=deepcopy(dict(response)) if response is not None else None,
            loop_intervention=intervention, admit=admit,
        ))
        if not isinstance(value, _LoopDiscovery):
            return value
        await asyncio.shield(value.task)
        return await self._request(_ActorMessage(
            kind="loop_shortcut", future=loop.create_future(), principal=principal, loop_discovery=value,
            admit=admit,
        ))

    async def cache_loop_forecast(self, forecast: NativeLoopForecast) -> bool:
        """Retain a trusted prepared execution. No transport can call this method."""
        loop = asyncio.get_running_loop()
        return await self._request(_ActorMessage(
            kind="cache_loop_forecast", future=loop.create_future(), loop_forecast=forecast,
        ))

    def _cache_loop_forecast(self, forecast: NativeLoopForecast) -> bool:
        session = self.service.session
        with loop_certification_holds(self._bind_loop_certification_holds()):
            self._loop_shortcut.refresh(session)
        proposal = self._loop_shortcut.proposal
        if (proposal is None or proposal.stage != "consent"
                or NativeForecastBoundary.capture(session, proposal) != forecast.boundary):
            return False
        self._loop_forecast = forecast
        return True

    async def fail_loop_ballot(
        self, principal: str, proposal_id: str, *, admit: Callable[[], object] | None = None,
    ) -> None:
        loop = asyncio.get_running_loop()
        await self._request(_ActorMessage(
            kind="loop_shortcut", future=loop.create_future(), principal=principal, reason=proposal_id, admit=admit,
        ))

    def _notify_loop_shortcut(self) -> None:
        if self._publish_command_change is not None:
            self._publish_command_change(self.game_id)

    async def _execute_loop_shortcut(self, proposal_id: str) -> None:
        loop = asyncio.get_running_loop()
        try:
            await self._request(_ActorMessage(
                kind="execute_loop_shortcut", future=loop.create_future(), reason=proposal_id,
            ))
        except (GameActorClosed, GameActorUnavailable):
            return

    def _remember_loop_result(
        self, proposal: _Proposal, starting_life: Mapping[str, int] | None = None, token_refs: tuple[str, ...] = (),
        *, starting_mill_zones: tuple[int, int] | None = None, event_start: int = 0,
    ) -> None:
        self._last_loop_result = {
            "id": proposal.id, "selected": proposal.repeat_count,
            "completed": proposal.completed_repeats, "reason": proposal.reason,
        }
        if starting_life is not None and proposal.completed_repeats and proposal.segments:
            remaining = proposal.completed_repeats
            segments = []
            for part in proposal.segments:
                if not remaining:
                    break
                repeats = min(part.repeats, remaining)
                segments.append({"seat": part.target, "starting_life": starting_life[part.target], "repeats": repeats})
                remaining -= repeats
            self._last_loop_result["playback"] = segments
            # Link only a verified, public damage sequence to its physical
            # sources. No private choice, deck or general event inference.
            if isinstance(proposal.pattern, _Pattern):
                cards = self.service.session.state.cards
                source = cards.get(proposal.pattern.ballista)
                feeder = cards.get(proposal.pattern.feeder)
                if all(card is not None and card.zone == "battlefield"
                       and not card.face_down and not card.phased_out for card in (source, feeder)):
                    self._last_loop_result["damage_motion"] = {"source": source.ref, "feeder": feeder.ref}
        if isinstance(proposal.pattern, _TokenCycle) and proposal.pattern.outcome is not None:
            per_repeat = len(proposal.pattern.outcome.names)
            expected = per_repeat * proposal.completed_repeats
            if expected and len(token_refs) >= expected:
                self._last_loop_result["token_playback"] = {"per_repeat": per_repeat, "refs": token_refs}
        if isinstance(proposal.pattern, _TokenSpellCopyCycle) and proposal.completed_repeats:
            if len(token_refs) >= proposal.completed_repeats:
                self._last_loop_result["token_playback"] = {"per_repeat": 1, "refs": token_refs}
        if isinstance(proposal.pattern, _CounterTokenCycle) and proposal.pattern.outcome is not None:
            count = proposal.completed_repeats
            card = self.service.session.state.cards.get(proposal.pattern.object_id)
            if count and len(token_refs) >= count and card is not None:
                self._last_loop_result["token_playback"] = {"per_repeat": 1, "refs": token_refs}
                self._last_loop_result["counter_playback"] = {
                    "target": card.printed_name, "counter": proposal.pattern.outcome.counter,
                }
        if (isinstance(proposal.pattern, (_LifeCycle, _CombatCycle, _MillCycle, _RechargeCycle)) and proposal.pattern.outcome is not None
                and starting_life is not None and proposal.completed_repeats):
            pattern = proposal.pattern
            target = pattern.target if isinstance(pattern, _LifeCycle) else pattern.outcome.target
            loss = pattern.outcome.damage if isinstance(pattern, (_CombatCycle, _RechargeCycle)) else pattern.outcome.loss
            self._last_loop_result["life_playback"] = [
                {"seat": target, "starting_life": starting_life[target], "delta": -loss},
                {"seat": pattern.proposer, "starting_life": starting_life[pattern.proposer], "delta": pattern.outcome.gain},
            ]
        if isinstance(proposal.pattern, _DeferredDamageCycle) and starting_life is not None and proposal.completed_repeats:
            pattern = proposal.pattern
            assert pattern.outcome is not None
            if pattern.outcome.amount:
                self._last_loop_result["life_playback"] = [
                    {"seat": pattern.target, "starting_life": starting_life[pattern.target], "delta": -pattern.outcome.amount},
                ]
        if isinstance(proposal.pattern, _DrawCycle) and starting_life is not None and proposal.completed_repeats:
            outcome = proposal.pattern.outcome
            self._last_loop_result["life_playback"] = [
                {"seat": outcome.target, "starting_life": starting_life[outcome.target], "delta": -outcome.damage},
            ]
        if isinstance(proposal.pattern, (_BlinkCycle, _TokenCycle)) and starting_life and proposal.completed_repeats:
            pattern = proposal.pattern
            deltas = {seat: -pattern.ping.amount for seat in pattern.ping.opponents} if pattern.ping else {}
            if isinstance(pattern, _BlinkCycle) and pattern.opposing_gain:
                gain = pattern.opposing_gain
                deltas[gain.seat] = deltas.get(gain.seat, 0) + gain.amount
            if deltas:
                self._last_loop_result["life_playback"] = [
                    {"seat": seat, "starting_life": starting_life[seat], "delta": delta}
                    for seat, delta in deltas.items() if delta
                ]
        if isinstance(proposal.pattern, _KnownTopTurnCycle) and proposal.completed_repeats:
            self._last_loop_result["turn_playback"] = {"seat": proposal.pattern.proposer, "per_repeat": 1, "advances": True}
        if isinstance(proposal.pattern, _ExtraTurnCopyCycle) and proposal.completed_repeats:
            self._last_loop_result["turn_playback"] = {"seat": proposal.pattern.outcome.target, "per_repeat": 1}
        if isinstance(proposal.pattern, (_ManaCycle, _BlinkCycle, _LinkedSpellCycle, _BounceCycle)) and proposal.completed_repeats:
            self._last_loop_result["mana_playback"] = {
                "seat": proposal.pattern.proposer,
                "gain": dict(proposal.pattern.gain),
            }
        if isinstance(proposal.pattern, _MillCycle) and starting_mill_zones is not None and proposal.completed_repeats:
            outcome = proposal.pattern.outcome
            starting_library, starting_graveyard = starting_mill_zones
            refs = [ref for event in self.service.session.state.events[event_start:]
                    if event.code == "card.mill" and event.actor == proposal.pattern.proposer
                    and event.details.get("player") == outcome.target and "spectator" in event.visibility
                    for ref in event.details.get("objects", [])]
            if len(refs) >= proposal.completed_repeats * outcome.count and len(set(refs)) == len(refs):
                self._last_loop_result["mill_playback"] = {
                    "seat": outcome.target, "per_repeat": outcome.count, "starting_library": starting_library,
                    "starting_graveyard": starting_graveyard, "refs": refs,
                }

    @staticmethod
    def _has_stacked_witness(session: CommanderSession) -> bool:
        state = session.state
        seat = state.priority_player
        return bool(seat and len(state.stack) > 1 and state.pending_decision is not None
                    and state.pending_decision.kind == "priority"
                    and _repeated_action_suffix(session.decisions, state, seat, max_actions=12))

    def _capture_loop_witness(self, session: CommanderSession) -> CommanderSession:
        detached = _detached_session(session)
        detached.engine.semantics = deepcopy(session.engine.semantics)
        detached.engine.semantics.path = None
        detached.commands = list(session.commands)
        detached.decisions = list(session.decisions)
        return detached

    async def _profile_detached_loop(self, kind, phase, session: CommanderSession, work, *args):
        sampler, record = self._performance_sampler, self._record_performance
        trace = GameWorkTrace(sampler, kind, time.perf_counter()) if sampler and record else None
        turn, revision = session.state.turn_sequence, session.state.revision
        try:
            if trace is None:
                return await asyncio.to_thread(work, session, *args)
            return await asyncio.to_thread(trace.run, phase, work, session, *args)
        finally:
            if trace is not None:
                try:
                    record(self.game_id, turn, revision, trace.payload())
                except Exception:
                    LOG.warning("A diagnostic game work sample could not be recorded")

    def _prepare_loop_interval(self, session: CommanderSession, proposal: _Proposal) -> None:
        active = self._loop_preparation
        if active is not None and (active.proposal.id == proposal.id or not active.task.done()):
            return
        planned = planned_interval(proposal)
        if planned is None:
            return
        detached = self._capture_loop_witness(session)
        detached.plans = deepcopy(session.plans)
        detached.cursors = dict(session.cursors)
        task = asyncio.create_task(self._profile_detached_loop(
            "loop_preparation", "Compact prefix proof", detached, CompactLoopPreparation.prepare, planned,
        ))
        task.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
        self._loop_preparation = _LoopPreparation(planned, task)

    async def _prepared_loop_interval(self, proposal: _Proposal) -> CompactLoopPreparation | None:
        active = self._loop_preparation
        if (active is None or active.proposal.id != proposal.id or active.proposal.responses != proposal.responses
                or proposal.interval_voters != set(proposal.opponents)):
            return None
        try:
            pending = asyncio.shield(active.task)
            if self._performance_trace is not None and not active.task.done():
                return await self._performance_trace.wait_for("Wait for compact prefix", pending)
            return await pending
        except Exception as exc:
            LOG.warning("Compact loop preparation failed: %s", type(exc).__name__)
            return None
        finally:
            self._loop_preparation = None

    def _bind_loop_certification_holds(self) -> Mapping[str, PriorityWindowHolds]:
        holds = self.priority_window_holds
        if holds != self._loop_certification_holds:
            self._loop_certification_holds = holds
            self._loop_forecast = None
            shortcut = self._loop_shortcut
            shortcut._checked_revision = None
            if shortcut.proposal is not None and shortcut.proposal.stage != "finished":
                shortcut.proposal = None
                shortcut.version += 1
                self._notify_loop_shortcut()
        return self._loop_certification_holds

    async def _save_loop_progress(self, session: CommanderSession) -> bool:
        with approved_shortcut_checkpoint():
            deferred = await self._persist(defer_terminal_review=session.state.game_over)
        self._refresh_response_windows()
        return deferred

    async def _handle_loop_shortcut(self, message: _ActorMessage) -> object:
        with loop_certification_holds(self._bind_loop_certification_holds()):
            if message.pass_request is not None:
                return await self._review_passes(message)
            data = message.loop_response
            if data is not None and "pass_review" in data:
                from .loop_consent import WireReview, read_pass_review

                ticket = self._pass_review[0] if self._pass_review else None
                request = read_pass_review(data, ticket)
                if isinstance(request, PollPasses) and type(ticket) is not WireReview:
                    return None
                message.pass_request = request
                result = await self._review_passes(message)
                if isinstance(request, PollPasses):
                    if result is None:
                        return None
                    return {"review": result.ticket.key, "prefix": [
                        item if type(item) is str else item.wire() for item in result.prefix
                    ],
                            "replacement": result.replacement}
                return {"status": "pending" if isinstance(request, OfferPasses) else result}
            if self._pass_review is not None:
                _, plan, holds = self._pass_review
                if holds == self.priority_window_holds and plan.current(self.service.session):
                    if data is not None:
                        raise ValueError("A pass review is already pending.")
                    return None
                self._pass_review = None
            return await self._run_loop_shortcut(message)

    async def _run_loop_shortcut(self, message: _ActorMessage) -> dict[str, Any] | _LoopDiscovery | None:
        session = self.service.session
        shortcut = self._loop_shortcut
        if message.kind == "execute_loop_shortcut":
            shortcut.refresh(session)
            proposal = shortcut.proposal
            if proposal is None or proposal.id != message.reason or proposal.stage != "executing":
                return None
            self._observation_epoch = object()
            starting_revision = session.state.revision
            event_start = len(session.state.events)
            starting_life = {part.target: session.state.players[part.target].life for part in proposal.segments}
            starting_mill_zones = None
            if isinstance(proposal.pattern, (_LifeCycle, _DeferredDamageCycle)):
                starting_life = {seat: session.state.players[seat].life
                                 for seat in (proposal.pattern.proposer, proposal.pattern.target)}
            elif isinstance(proposal.pattern, (_CombatCycle, _MillCycle, _RechargeCycle, _DrawCycle)) and proposal.pattern.outcome is not None:
                starting_life = {seat: session.state.players[seat].life
                                 for seat in (proposal.pattern.proposer, proposal.pattern.outcome.target)}
            if isinstance(proposal.pattern, (_BlinkCycle, _TokenCycle)) and proposal.pattern.ping is not None:
                starting_life = {seat: session.state.players[seat].life for seat in proposal.pattern.ping.opponents}
            if isinstance(proposal.pattern, _BlinkCycle) and proposal.pattern.opposing_gain:
                seat = proposal.pattern.opposing_gain.seat
                starting_life[seat] = session.state.players[seat].life
            if isinstance(proposal.pattern, _MillCycle):
                zones = session.state.players[proposal.pattern.outcome.target].zones
                starting_mill_zones = len(zones["library"]), len(zones["graveyard"])
            forecast, self._loop_forecast = self._loop_forecast, None
            holds = self.priority_window_holds
            if forecast is None and self._prepared_loop_source is not None:
                try:
                    forecast = await asyncio.to_thread(
                        self._run_profiled, "Loop forecast", self._prepared_loop_source.forecast_for, session, proposal, holds,
                    )
                except (OSError, ValueError, KeyError):
                    LOG.warning("The local prepared loop failed its exact-match validation.")
                    proposal.reason = "The prepared ending could not be verified. No shortcut repeats ran."
                    shortcut._finish(session, proposal, 0)
                    self._remember_loop_result(proposal)
                    self._notify_loop_shortcut()
                    return None
            compact_prepared = await self._prepared_loop_interval(proposal)
            await asyncio.to_thread(self._run_profiled, "Loop execution", shortcut.execute_approved,
                                    session, proposal, holds, prepared=forecast, compact_prepared=compact_prepared)
            self._loop_hold_seats.update(proposal.held)
            deferred_review = False
            if session.state.revision != starting_revision:
                deferred_review = await self._save_loop_progress(session)
            token_refs = ()
            if isinstance(proposal.pattern, (_TokenCycle, _CounterTokenCycle, _TokenSpellCopyCycle)):
                token_refs = tuple(ref for event in session.state.events[event_start:]
                                   if event.code == "token.create" and event.actor == proposal.pattern.proposer
                                   for ref in event.details.get("objects", []))
            self._remember_loop_result(proposal, starting_life, token_refs,
                                       starting_mill_zones=starting_mill_zones, event_start=event_start)
            self._notify_loop_shortcut()
            if deferred_review:
                self._terminal_review_task = asyncio.create_task(self._publish_terminal_review())
            return None
        version = shortcut.version
        if message.reason is not None:
            proposal = shortcut.ballot_unavailable(session, str(message.principal), message.reason)
            if proposal is not None:
                self._loop_forecast = None
                self._loop_hold_seats.update(proposal.held)
                self._remember_loop_result(proposal)
            value = None
        elif (message.loop_response is not None and set(message.loop_response) == {"release_hold"}
                and message.loop_response["release_hold"] is True):
            principal = str(message.principal)
            seat = principal.removeprefix("pilot:")
            if principal.startswith("pilot:") and seat in self._loop_hold_seats:
                self._loop_hold_seats.remove(seat)
                shortcut.version += 1
            with loop_certification_holds(self._bind_loop_certification_holds()):
                value = await asyncio.to_thread(self._run_profiled, "Loop projection", shortcut.view, session, message.principal)
        elif message.loop_response is not None:
            proposal = await asyncio.to_thread(
                self._run_profiled, "Loop analysis", shortcut.respond, session, str(message.principal), message.loop_response,
                intervention=message.loop_intervention, holds=self._loop_certification_holds, exact_ballot=True,
            )
            self._bind_loop_certification_holds()
            if proposal is not shortcut.proposal:
                proposal = None
            if proposal is None:
                self._loop_forecast = None
            elif proposal.stage == "executing":
                asyncio.create_task(self._execute_loop_shortcut(proposal.id))
            elif proposal.stage == "consent":
                self._prepare_loop_interval(session, proposal)
            value = proposal.public() if proposal is not None else None
        else:
            principal = str(message.principal)
            if not principal.startswith("pilot:") or principal[6:] not in session.state.active_seats():
                return None
            if message.loop_discovery is not None:
                discovery = message.loop_discovery
                if discovery.holds == self._loop_certification_holds:
                    shortcut.accept_discovery(session, discovery.boundary, discovery.shortcut)
                if self._loop_discovery is discovery:
                    self._loop_discovery = None
            elif (boundary := shortcut.discovery_boundary(session)) is not None:
                if self._has_stacked_witness(session):
                    discovery = self._loop_discovery
                    if discovery is None or (discovery.task.done() and (
                        discovery.boundary != boundary or discovery.holds != self._loop_certification_holds
                        or discovery.task.exception() is not None
                    )):
                        probe = shortcut.fork_discovery()
                        detached = self._run_profiled("Capture loop witness", self._capture_loop_witness, session)
                        task = asyncio.create_task(self._profile_detached_loop(
                            "loop_discovery", "Loop certification", detached, probe.refresh,
                        ))
                        discovery = self._loop_discovery = _LoopDiscovery(
                            boundary, probe, self._loop_certification_holds, task,
                        )
                        task.add_done_callback(lambda done: done.exception() if not done.cancelled() else None)
                    if discovery.boundary == boundary and discovery.holds == self._loop_certification_holds:
                        if shortcut.version != version:
                            self._notify_loop_shortcut()
                        return discovery
                else:
                    await asyncio.to_thread(self._run_profiled, "Loop projection", shortcut.refresh, session)
                    self._bind_loop_certification_holds()
            value = shortcut.proposal.public() if shortcut.proposal is not None else None
            if value is not None and self._prepared_loop_source is not None:
                preferred = self._prepared_loop_source.preferred_targets(session, value)
                if preferred:
                    value = {**value, "prepared_targets": list(preferred)}
        if shortcut.version != version:
            self._notify_loop_shortcut()
        return value

    async def poll(self) -> list[str]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="poll", future=loop.create_future())
        )

    def _game_status(self) -> str:
        session = self.service.session
        if session.state.game_over:
            return "complete"
        return "active" if session.record_status in {"created", "in_progress"} else session.record_status

    def _notify_turn_boundary(self, *, committed: bool) -> None:
        if self._publish_turn_boundary is None:
            return
        state = self.service.session.state
        try:
            self._publish_turn_boundary(GameTurnBoundary(
                state.game_id, state.revision, state.turn_sequence, state.active_player, self._game_status(), committed,
            ))
        except Exception:
            LOG.warning("The informational turn clock could not read a game boundary", exc_info=True)

    def _lifecycle_summary(self) -> dict[str, Any]:
        session = self.service.session
        state = session.state
        pause_reason = session.pause_reason or {}
        pause_kind = pause_reason.get("kind") or "paused"
        if pause_kind == "administrative_stop" and pause_reason.get("source") == _CODEX_PILOT_PAUSE_KIND:
            pause_kind = _CODEX_PILOT_PAUSE_KIND
        return {
            "game_id": state.game_id,
            "status": self._game_status(),
            "state_revision": state.revision,
            "turn_sequence": state.turn_sequence,
            "active_player": state.active_player,
            "active_seats": state.active_seats(),
            "phase": state.phase,
            "step": state.step,
            "pending_principals": [] if session.record_status == "aborted" else session.pending_principals(),
            "game_over": state.game_over,
            "winner": state.winner,
            "draw": state.draw,
            "pause_reason": (
                {
                    "kind": str(pause_kind),
                    "label": str(pause_reason.get("label") or "Game paused"),
                }
                if session.pause_reason is not None
                else None
            ),
            "commands": len(session.commands),
            "decisions": len(session.decisions),
            "events": len(state.events),
            "persistence": self.progress_snapshot()["persistence"],
            "loop_version": self.loop_version,
            "loop_pending": (
                self._loop_shortcut.proposal is not None and self._loop_shortcut.proposal.stage != "finished"
            ),
            "loop_holds": sorted(self._loop_hold_seats),
            "loop_result": self._last_loop_result,
        }

    def progress_snapshot(self, principal: str | None = None) -> dict[str, Any]:
        pending_seconds = (
            round(time.perf_counter() - self._persistence_started_at, 3)
            if self._persistence_pending
            and self._persistence_started_at is not None
            else None
        )
        timing = self._last_command_by_principal.get(principal) if principal is not None else None
        return {
            "processing_kind": self._processing_kind,
            "queue_depth": self.queue_depth,
            "last_command": dict(timing) if timing else None,
            "persistence": {
                "pending": self._persistence_pending,
                "pending_seconds": pending_seconds,
                "last_total_seconds": self._last_persistence_seconds,
                "last_authoritative_seconds": (
                    self._last_authoritative_persistence_seconds
                ),
                "last_derived_review_seconds": self._last_derived_review_seconds,
            },
        }

    async def _publish_terminal_review(self) -> None:
        try:
            await asyncio.to_thread(self.persistence.finish_shortcut_review, self.service)
        except Exception as exc:
            LOG.warning("Terminal match review could not be written: %s", type(exc).__name__)

    def _run_profiled(self, phase: str, work: Callable, /, *args, **kwargs):
        trace = self._performance_trace
        if trace is None:
            return work(*args, **kwargs)
        return trace.run(phase, work, *args, **kwargs)

    def _begin_work_trace(self, message: _ActorMessage) -> None:
        sampler = self._performance_sampler
        if (sampler is not None and self._record_performance is not None and self._game_status() == "active"
                and message.kind in {"command", "observe", "poll", "loop_shortcut", "execute_loop_shortcut"}):
            self._performance_trace = GameWorkTrace(sampler, message.kind, message.enqueued_at)

    def _record_finished_work(self) -> None:
        trace, self._performance_trace = self._performance_trace, None
        if trace is None or self._record_performance is None:
            return
        try:
            payload = trace.payload()
            if trace.kind in {"observe", "poll"} and payload["wall_ms"] < 0.5 and payload["queue_ms"] < 2:
                return
            state = self.service.session.state
            self._record_performance(self.game_id, state.turn_sequence, state.revision, payload)
        except Exception:
            LOG.warning("A diagnostic game work sample could not be recorded")

    async def _persist(self, *, defer_terminal_review: bool = False) -> bool:
        if self.persistence is None:
            return False
        shortcut_writer = getattr(self.persistence, "save_shortcut_terminal", None)
        review_writer = getattr(self.persistence, "finish_shortcut_review", None)
        deferred = (
            defer_terminal_review and callable(shortcut_writer) and callable(review_writer)
            and self.service.session.record_status == "complete" and self.service.session.state.game_over
        )
        writer = shortcut_writer if deferred else self.persistence.save
        self._persistence_pending = True
        self._persistence_started_at = time.perf_counter()
        try:
            timing = await asyncio.to_thread(
                self._run_profiled, "Persistence", writer,
                self.service,
            )
            elapsed = time.perf_counter() - self._persistence_started_at
            self._last_persistence_seconds = round(elapsed, 6)
            if isinstance(timing, Mapping):
                authoritative = timing.get("authoritative_seconds")
                derived = timing.get("derived_review_seconds")
                self._last_authoritative_persistence_seconds = (
                    round(float(authoritative), 6)
                    if authoritative is not None
                    else None
                )
                self._last_derived_review_seconds = (
                    round(float(derived), 6)
                    if derived is not None
                    else None
                )
            self._notify_turn_boundary(committed=True)
            return deferred
        finally:
            if self._persistence_started_at is not None:
                self._last_persistence_seconds = round(
                    time.perf_counter() - self._persistence_started_at,
                    6,
                )
            self._persistence_pending = False
            self._persistence_started_at = None

    async def inspect(self) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="inspect", future=loop.create_future())
        )

    async def pause(
        self, reason: str, *, kind: GamePauseKind = "administrative_stop",
        admit: Callable[[], object] | None = None,
    ) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="pause",
                future=loop.create_future(),
                reason=reason,
                pause_kind=kind,
                admit=admit,
            )
        )

    async def pause_codex(
        self, reason: str, *, principal: str, revision: int, decision_id: str | None,
    ) -> dict[str, Any]:
        if not principal.startswith("pilot:"):
            raise ValueError("Codex recovery requires a pilot principal")
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="pause",
                future=loop.create_future(),
                reason=reason,
                codex_pause_boundary=(principal, revision, decision_id),
            )
        )

    async def abort(self, reason: str, *, admit: Callable[[], object] | None = None) -> dict[str, Any]:
        return await self._request(_ActorMessage(
            kind="abort", future=asyncio.get_running_loop().create_future(), reason=reason, admit=admit,
        ))

    async def resume(self, *, admit: Callable[[], object] | None = None) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="resume", future=loop.create_future(), admit=admit)
        )

    def _refresh_response_windows(self, origin: ResponseTimeOrigin = "decision") -> None:
        if self._response_windows is not None:
            try:
                self._response_windows.refresh(
                    self.service.session, active=self._game_status() == "active", origin=origin,
                )
            except Exception:
                self._response_windows.clear()
                LOG.warning("A private game response window could not be observed", exc_info=True)

    def _finish_response_window(
        self, received: ReceivedResponse | None, state_revision: int, guest_id: str | None,
    ) -> None:
        if (received is not None and guest_id is not None
                and self._response_windows is not None and self._record_response_time is not None):
            try:
                sample = self._response_windows.accepted(self.service.session, received, state_revision)
                if sample is not None:
                    self._record_response_time(guest_id, sample)
            except Exception:
                LOG.warning("A private game response time could not be captured", exc_info=True)
        self._refresh_response_windows()

    def _remember_passed_activations(self, seat: str, holds: PriorityWindowHolds | None, turn: int,
                                     envelope: CommandEnvelope, decision: Any) -> None:
        ignored = envelope.choices.get("ignored_activation_ids")
        if (holds is None or holds.resume_turn_after is None or holds is not self._priority_window_holds.get(seat)
                or envelope.action_id != "pass" or not isinstance(ignored, list) or not ignored
                or envelope.choices.get("pass_turn_sequence") != turn):
            return
        offers = decision.payload_by_actor.get(seat, {}).get("legal", {}).get("actions", ())
        digests = passed_activation_digests(offers, ignored)
        if digests:
            self._priority_window_holds[seat] = replace(
                holds, activation_waiver_turn=turn, activation_waivers=digests,
            )

    async def _handle_command(self, message: _ActorMessage) -> CommandReceipt:
        if message.envelope is None:
            raise RuntimeError("Command message is missing envelope")
        principal = str(message.principal)
        received = None
        if self._response_windows is not None and message.response_received_ns is not None:
            received = self._response_windows.receive(
                principal, message.envelope.decision_id, message.response_received_ns, len(self.service.session.commands),
                tab_id=message.response_tab_id,
            )
        state = self.service.session.state
        current_decision = getattr(state, "pending_decision", None)
        acted_priority = current_decision is not None and current_decision.kind == "priority"
        turn_before = getattr(state, "turn_sequence", None)
        can_record_waivers = acted_priority and turn_before is not None and not state.stack
        holds = self.priority_window_holds
        started = time.perf_counter()
        result = await asyncio.to_thread(
            self._run_profiled, "Rules execution", self.service.command,
            message.envelope,
            principal=principal,
            commit_idempotency=False,
            **({"priority_window_holds": holds} if holds else {}),
        )
        executed = time.perf_counter()
        persistence_ms = 0.0
        accepted_update = result.ok and result.state_changed and not result.replayed
        if accepted_update:
            self._loop_forecast = None
        deferred_review = False
        if accepted_update and self.persistence is not None:
            deferred_review = await self._persist(defer_terminal_review=True)
            persistence_ms = (time.perf_counter() - executed) * 1000
        if not result.replayed and result.code not in {"invalid_envelope", "idempotency_conflict"}:
            self._run_profiled("Index command receipt", self.service.remember, message.envelope, principal, result)
        self._last_command_by_principal[principal] = {
            "interaction_id": message.envelope.command_id,
            "revision": result.state_revision,
            "replayed": result.replayed,
            "queue_ms": round((started - message.enqueued_at) * 1000, 2),
            "execution_ms": round((executed - started) * 1000, 2),
            "persistence_ms": round(persistence_ms, 2),
            "actor_ms": round((time.perf_counter() - started) * 1000, 2),
        }
        if accepted_update:
            if self._performance_trace is not None and received is not None and message.browser_timing is not None:
                automated, browser_ms, render_ms = message.browser_timing
                ready_ms = (received.received_at_ns - received.window.ready_at_ns) // 1_000_000
                self._performance_trace.response = {
                    "automated": automated, "browser_ms": browser_ms, "ready_to_receive_ms": ready_ms,
                    **({"browser_render_ms": render_ms} if render_ms is not None else {}),
                    **({"request_intake_ms": message.request_intake_ms} if message.request_intake_ms is not None else {}),
                    **received.stream_timing_ms(),
                }
            if can_record_waivers:
                seat = principal.removeprefix("pilot:")
                self._remember_passed_activations(seat, holds.get(seat), turn_before, message.envelope, current_decision)
            if self._loop_hold_seats:
                if acted_priority:
                    self._loop_hold_seats.discard(principal.removeprefix("pilot:"))
                self._loop_hold_seats.intersection_update(self.service.session.state.active_seats())
            self._finish_response_window(received, result.state_revision, message.response_guest_id)
            if self._publish_command_change:
                self._publish_command_change(self.game_id)
        if deferred_review:
            self._terminal_review_task = asyncio.create_task(self._publish_terminal_review())
        return result

    async def _abort_match(self, reason: str | None) -> dict[str, Any]:
        session = self.service.session
        if session.state.game_over or session.record_status not in {"created", "in_progress", "paused"}:
            raise GameLifecycleConflict("Only an active or paused match can be abandoned")
        session.abort(reason or "Match abandoned by a moderator")
        self._refresh_response_windows()
        if self.persistence is not None:
            await self._persist()
        return {**self._lifecycle_summary(), "changed": True}

    async def _pause_match(
        self, reason: str | None, kind: GamePauseKind, *,
        codex_boundary: tuple[str, int, str | None] | None,
    ) -> dict[str, Any]:
        session = self.service.session
        if codex_boundary is not None:
            principal, revision, decision_id = codex_boundary
            decision = session.state.pending_decision
            if (
                session.state.revision != revision
                or principal not in session.pending_principals()
                or decision_id is not None and (decision is None or decision.decision_id != decision_id)
            ):
                return {**self._lifecycle_summary(), "changed": False}
        if session.state.game_over or session.record_status not in {"created", "in_progress", "paused"}:
            raise GameLifecycleConflict(
                "A finished, aborted, or corrupt game cannot be stopped"
            )
        if session.record_status == "paused":
            if (session.pause_reason or {}).get("kind") != "administrative_stop":
                raise GameLifecycleConflict(
                    "A fidelity or rules pause cannot be replaced by an administrative stop"
                )
            return {**self._lifecycle_summary(), "changed": False}
        self._pilot_priority_epoch = object()
        session.pause(
            {
                "kind": kind,
                "label": str(reason or "Match stopped")[:500],
                # Older readers can resume the existing administrative pause.
                **({"source": _CODEX_PILOT_PAUSE_KIND} if codex_boundary is not None else {}),
            }
        )
        self._refresh_response_windows()
        if self.persistence is not None:
            await self._persist()
        return {**self._lifecycle_summary(), "changed": True}

    def _observe_message(self, message: _ActorMessage) -> dict[str, Any]:
        principal = str(message.principal)
        if message.include_lifecycle and principal.startswith("pilot:"):
            player = self.service.session.state.players.get(principal.removeprefix("pilot:"))
            if player is not None and not player.in_game:
                # Browser routes keep the authenticated seat for reconnects
                # and receipt retries, while the live view becomes public.
                principal = "spectator"
        packet = self.service.observe(
            principal,
            full=message.full,
            cursor_key=message.cursor_key,
            observation_epoch=self._observation_epoch,
        )
        if self.service.session.record_status == "aborted":
            packet["decision"] = None
        if message.include_lifecycle:
            capture = {"packet": packet, "lifecycle": self._lifecycle_summary()}
            if message.include_pilot_priority and principal.startswith("pilot:"):
                capture["pilot_priority"] = self._pilot_priority_window(principal.removeprefix("pilot:"))
            if message.include_token_art:
                if self._token_art_epoch is not self._observation_epoch:
                    self._token_art = public_token_art_keys(self.service.session)
                    self._token_art_epoch = self._observation_epoch
                cursor = self.service.session.cursors.get(message.cursor_key or principal)
                if cursor is not None and cursor.snapshot is not None:
                    capture["token_art"] = projected_token_art_keys(cursor.snapshot, self._token_art)
            return capture
        return packet

    def _capture_delayed_spectator(self, message: _ActorMessage) -> dict[str, Any]:
        if message.cursor_key is None:
            raise RuntimeError("Delayed spectator capture requires a fresh projection cursor")
        self.service.drop_projection_cursor(message.cursor_key)
        try:
            capture = self._observe_message(message)
            capture["history"] = self.service.event_page("spectator", newest=True, limit=200)["events"]
            return capture
        finally:
            self.service.drop_projection_cursor(message.cursor_key)

    async def _run(self) -> None:
        with ExitStack() as observation_reads:
            await self._serve_mailbox(observation_reads)

    async def _serve_mailbox(self, observation_reads: ExitStack) -> None:
        reading = False
        while True:
            if reading and not self._mailbox.empty():
                message = self._mailbox.get_nowait()
            else:
                if reading:
                    observation_reads.close()
                    reading = False
                message = await self._mailbox.get()
            self._processing_kind = message.kind
            admitted = False
            try:
                if reading and message.kind not in {"observe", "pilot_decision_is_current"}:
                    observation_reads.close()
                    reading = False
                if message.kind == "stop":
                    if not message.future.done():
                        message.future.set_result(None)
                    return
                if self._failure is not None:
                    raise GameActorUnavailable(
                        f"Game actor {self.game_id} requires recovery"
                    )
                # Transport revocation can occur while this operation waits for the writer.
                self._begin_work_trace(message)
                if message.admit is not None:
                    self._run_profiled("Request authorization", message.admit)
                admitted = True
                if message.kind in {"command", "execute_loop_shortcut", "pause", "resume", "abort"}:
                    self._pass_review = None
                if message.kind in {"command", "poll", "pause", "resume", "abort"}:
                    self._observation_epoch = object()
                if message.kind == "observe":
                    engine = getattr(self.service.session, "engine", None)
                    if not reading and engine is not None:
                        observation_reads.enter_context(characteristic_read_frame(engine))
                        reading = True
                    result = self._run_profiled("View projection", self._observe_message, message)
                elif message.kind in {"consult", "take_consultations"}:
                    if self._game_status() not in {"active", "paused"}:
                        from .errors import GameRuleError as ConsultationError
                        raise ConsultationError("Consultation requires a live game")
                    if message.kind == "consult":
                        result = self.service.session.consult(
                            message.principal, message.display_seat, message.consultation,
                        )
                    else:
                        result = self.service.session.take_consultations(message.principal)
                elif message.kind == "pilot_decision_is_current":
                    result = self._pilot_decision_is_current(message)
                elif message.kind == "public_events":
                    result = self.service.event_page(
                        "spectator",
                        after=message.after_event,
                        limit=message.limit,
                        **({"newest": True, "before": message.before} if message.newest else {}),
                    )
                elif message.kind == "spectator_delay_capture":
                    result = self._capture_delayed_spectator(message)
                elif message.kind == "artwork_subject":
                    result = visible_match_artwork_subject(
                        self.service.session, message.artwork_ref, message.artwork_face, message.display_seat or None,
                    )
                elif message.kind == "hand_display":
                    result = match_hand_display(self.service.session.state, message.display_seat)
                elif message.kind == "decision_bookmark":
                    if message.bookmark_request is None:
                        raise RuntimeError("Decision bookmark message is missing its boundary")
                    result = capture_decision_bookmark(self.service.session, message.bookmark_request)
                elif message.kind == "priority_holds":
                    result = self._handle_priority_holds(message)
                elif message.kind == "drop_cursor":
                    if message.cursor_key is None:
                        raise RuntimeError("Projection cursor key is missing")
                    self.service.drop_projection_cursor(message.cursor_key)
                    result = None
                elif message.kind == "cache_loop_forecast":
                    if message.loop_forecast is None:
                        raise ValueError("No native forecast was prepared.")
                    result = self._cache_loop_forecast(message.loop_forecast)
                elif message.kind in {"loop_shortcut", "execute_loop_shortcut"}:
                    result = await self._handle_loop_shortcut(message)
                elif message.kind == "command":
                    result = await self._handle_command(message)
                elif message.kind == "poll":
                    result = self._run_profiled("Scheduled work", self.service.poll)
                    self._refresh_response_windows()
                elif message.kind == "inspect":
                    result = self._lifecycle_summary()
                elif message.kind == "pause":
                    result = await self._pause_match(
                        message.reason, message.pause_kind, codex_boundary=message.codex_pause_boundary,
                    )
                elif message.kind == "abort":
                    result = await self._abort_match(message.reason)
                elif message.kind == "resume":
                    session = self.service.session
                    if session.state.game_over or session.record_status in {
                        "complete",
                        "aborted",
                    }:
                        raise GameLifecycleConflict(
                            "A finished game cannot be resumed"
                        )
                    if session.record_status in {"created", "in_progress"}:
                        result = {
                            **self._lifecycle_summary(),
                            "changed": False,
                        }
                    else:
                        if (session.pause_reason or {}).get("kind") not in BROWSER_RESUMABLE_PAUSE_KINDS:
                            raise GameLifecycleConflict(
                                "This pause cannot be resumed from the browser"
                            )
                        session.resume()
                        if self.persistence is not None:
                            await self._persist()
                        self._refresh_response_windows("resumed")
                        result = {
                            **self._lifecycle_summary(),
                            "changed": True,
                        }
                else:  # pragma: no cover - Literal and constructor guard this.
                    raise RuntimeError(f"Unknown actor message {message.kind}")
                self.processed_messages += 1
                if not message.future.done():
                    message.future.set_result(result)
            except BaseException as exc:
                if reading:
                    observation_reads.close()
                    reading = False
                response_exception = exc
                durable_failure = admitted and (
                    message.kind in {"command", "execute_loop_shortcut"}
                    or (
                        message.kind in {"pause", "resume", "abort"}
                        and not isinstance(exc, GameLifecycleConflict)
                    )
                ) and not isinstance(exc, GameActorUnavailable)
                if durable_failure:
                    # A command exception can occur after in-memory mutation
                    # but before durable save/idempotency completion. Stop all
                    # further traffic until a fresh actor reloads durable state.
                    self._failure = exc
                    frames = traceback.extract_tb(exc.__traceback__)
                    origin = frames[-1] if frames else None
                    LOG.error(
                        "Game actor %s failed during %s: %s at %s:%s (%s)",
                        self.game_id, message.kind, type(exc).__name__,
                        origin.filename if origin else "unknown",
                        origin.lineno if origin else 0,
                        origin.name if origin else "unknown",
                    )
                    if message.kind in {"command", "execute_loop_shortcut"}:
                        if self._publish_command_change:
                            self._publish_command_change(self.game_id)
                        response_exception = GameActorUnavailable(
                            f"Game actor {self.game_id} failed durable command "
                            "commit and requires recovery"
                        )
                    else:
                        response_exception = GameActorUnavailable(
                            f"Game actor {self.game_id} failed durable "
                            "lifecycle commit and requires recovery"
                        )
                if not message.future.done():
                    # A caller can clear traceback frames while handling its
                    # exception. Keep the live worker frame out of that trace.
                    message.future.set_exception(response_exception.with_traceback(None))
            finally:
                if not admitted:
                    self._performance_trace = None
                self._finish_message()

    def _finish_message(self) -> None:
        self._record_finished_work()
        self._processing_kind = None
        self._mailbox.task_done()

    async def close(self) -> None:
        if self._close_task is None:
            self._closed = True
            self._close_task = asyncio.create_task(self._close())
        await asyncio.shield(self._close_task)

    async def _close(self) -> None:
        try:
            if self._worker is not None:
                future = asyncio.get_running_loop().create_future()
                # Requests already admitted go ahead of the stop message.
                async with self._admission_lock:
                    await self._mailbox.put(_ActorMessage(kind="stop", future=future))
                await self._worker
                self._worker = None
        finally:
            try:
                if self._loop_discovery is not None:
                    await asyncio.gather(self._loop_discovery.task, return_exceptions=True)
                    self._loop_discovery = None
                if self._loop_preparation is not None:
                    await asyncio.gather(self._loop_preparation.task, return_exceptions=True)
                    self._loop_preparation = None
                if self._terminal_review_task is not None:
                    await self._terminal_review_task
                    self._terminal_review_task = None
            finally:
                if self._release_writer is not None:
                    self._release_writer()
                    self._release_writer = None


class GameManager:
    """Own the unique actor route for every active in-process game."""

    def __init__(self) -> None:
        self._actors: dict[str, GameActor] = {}
        self._lock = asyncio.Lock()

    async def add(
        self,
        service: GameService,
        *,
        persistence: GamePersistence | None = None,
        publish_command_change: Callable[[str], None] | None = None,
        publish_turn_boundary: Callable[[GameTurnBoundary], None] | None = None,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
        record_response_time: Callable[[str, GameResponseTime], None] | None = None,
        response_time_recovered: bool = False,
        response_time_clock: Callable[[], int] = time.perf_counter_ns,
        performance_sampler: GameStackSampler | None = None,
        record_performance: Callable[[str, int, int, dict], None] | None = None,
        prepared_loop_source: PreparedLoopSource | None = None,
        release_writer: Callable[[], None] | None = None,
    ) -> GameActor:
        game_id = service.session.state.game_id
        async with self._lock:
            if game_id in self._actors:
                raise ValueError(f"Game {game_id} already has an actor")
            actor = GameActor(
                service, persistence=persistence, publish_command_change=publish_command_change,
                publish_turn_boundary=publish_turn_boundary,
                priority_window_holds=priority_window_holds, record_response_time=record_response_time,
                response_time_recovered=response_time_recovered, response_time_clock=response_time_clock,
                performance_sampler=performance_sampler, record_performance=record_performance,
                prepared_loop_source=prepared_loop_source,
                release_writer=release_writer,
            )
            await actor.start()
            self._actors[game_id] = actor
        return actor

    def get(self, game_id: str) -> GameActor:
        try:
            return self._actors[game_id]
        except KeyError as exc:
            raise KeyError(f"Unknown active game {game_id}") from exc

    async def remove(self, game_id: str) -> None:
        async with self._lock:
            actor = self._actors.pop(game_id, None)
        if actor is not None:
            await actor.close()

    async def close(self) -> None:
        async with self._lock:
            actors = list(self._actors.values())
            self._actors.clear()
        await asyncio.gather(*(actor.close() for actor in actors))

    @property
    def game_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._actors))
