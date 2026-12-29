from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import replace
import logging
import time
import traceback
from typing import Any, Callable, Mapping

from .characteristic_read_frames import characteristic_read_frame
from .decision_bookmark_boundary import (
    DecisionBookmarkBoundary,
    DecisionBookmarkRequest,
    capture_decision_bookmark,
)
from .game_performance import GameStackSampler, GameWorkTrace
from .game_response_time import (
    GameResponseTime,
    GameResponseWindowClock,
    ReceivedResponse,
    ResponseTimeOrigin,
)
from .loop_native_forecast import NativeLoopForecast
from .loop_shortcut import LoopShortcut
from .match_artwork_subject import (
    MatchArtworkSubject,
    projected_print_faces,
    projected_token_art_keys,
    public_token_art_keys,
    visible_match_artwork_subject,
)
from .match_hand_display import HandDisplayCard, match_hand_display
from .permissions import current_turn_controller
from .priority_hold_sync import (
    PriorityPolicyBoundary,
    PriorityPolicyEdit,
    PriorityPolicySnapshot,
    SeatPriorityPolicy,
)
from .runtime_loop_coordination import _GameActorLoopMixin
from .runtime_manager import GameManager
from .runtime_types import (
    BROWSER_RESUMABLE_PAUSE_KINDS,
    GameActorClosed,
    GameActorUnavailable,
    GameLifecycleConflict,
    GamePauseKind,
    GamePersistence,
    GameTurnBoundary,
    PilotPriorityWindow,
    PreparedLoopSource,
    _ActorMessage,
    _CODEX_PILOT_PAUSE_KIND,
    _LoopDiscovery,
    _LoopPreparation,
)
from .service import CommandEnvelope, CommandReceipt, GameService
from .turn_priority_model import PriorityWindowHolds, manual_main_priority
from .turn_priority_owner import passed_activation_digests

LOG = logging.getLogger(__name__)


class GameActor(_GameActorLoopMixin):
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
            if record_response_time is not None and persistence is not None
            else None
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
        self._pass_review: tuple[object, Any, dict] | None = None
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
            effective[seat] = PriorityWindowHolds(
                preference.steps if preference else (), True
            )
        return effective

    def set_priority_window_holds(
        self, seat: str, holds: PriorityWindowHolds
    ) -> None:
        self._pilot_priority_epoch = object()
        if (
            holds.steps
            or holds.seat_steps
            or holds.preserve_empty
            or holds.resume_turn_after is not None
        ):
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
            self._refresh_response_windows(
                "recovered" if self._response_time_recovered else "decision"
            )

    async def _request(self, message: _ActorMessage) -> Any:
        async with self._admission_lock:
            await self.start()
            await self._mailbox.put(message)
        return await message.future

    def _configure_priority_holds(
        self,
        seat: str,
        holds: PriorityWindowHolds,
        save: Callable[[PriorityWindowHolds], None] | None = None,
    ) -> None:
        state = self.service.session.state
        previous = self._priority_window_holds.get(seat)
        was_scheduled = previous is not None and previous.concede_on_return
        if (holds.concede_on_return or was_scheduled) and (
            state.game_over or not state.players[seat].in_game
        ):
            raise GameLifecycleConflict("This seat has already left the game")
        if holds.resume_turn_after is not None and holds.resume_turn_after > state.turn_sequence:
            raise ValueError("Pass turn cannot start in a future turn")
        if (
            holds.concede_on_return
            and holds.resume_turn_after != state.turn_sequence
            and (not was_scheduled or holds.resume_turn_after != previous.resume_turn_after)
        ):
            raise GameLifecycleConflict("The turn changed. Schedule the concession again.")
        if (
            previous is not None
            and previous.resume_turn_after == holds.resume_turn_after
            and previous.concede_on_return == holds.concede_on_return
            and previous.activation_waiver_turn == state.turn_sequence
        ):
            holds = replace(
                holds,
                activation_waiver_turn=previous.activation_waiver_turn,
                activation_waivers=previous.activation_waivers,
            )
        if save is not None:
            save(holds)
        self.set_priority_window_holds(seat, holds)

    def _handle_priority_holds(
        self, message: _ActorMessage
    ) -> PriorityPolicySnapshot | None:
        seat, owner, edit = (
            message.display_seat,
            message.priority_owner,
            message.priority_edit,
        )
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
        if (
            player is None
            or not player.in_game
            or state.game_over
            or session.record_status in {"complete", "aborted"}
            or current_turn_controller(state, seat) is not None
        ):
            raise GameLifecycleConflict(
                "This seat cannot apply its priority settings right now"
            )
        policy = self._seat_priority_policies.get(seat)
        if policy is None or policy.owner != owner:
            restored = (
                message.restore_priority_holds()
                if message.restore_priority_holds is not None
                else None
            )
            policy = self._seat_priority_policies[seat] = SeatPriorityPolicy(
                owner, seat, restored
            )
        cap = session.engine.permissions.capability_for(f"pilot:{seat}", actor=seat)
        boundary = PriorityPolicyBoundary(
            state.revision,
            state.turn_sequence,
            cap.decision_id if cap is not None and cap.actor == seat else None,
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
        self,
        seat: str,
        holds: PriorityWindowHolds | None,
        *,
        admit: Callable[[], object] | None = None,
        owner: str | None = None,
        edit: PriorityPolicyEdit | None = None,
        save: Callable[[PriorityWindowHolds], None] | None = None,
        restore: Callable[[], PriorityWindowHolds | None] | None = None,
    ) -> PriorityPolicySnapshot | None:
        return await self._request(
            _ActorMessage(
                kind="priority_holds",
                future=asyncio.get_running_loop().create_future(),
                display_seat=seat,
                holds=holds,
                priority_owner=owner,
                priority_edit=edit,
                save_priority_holds=save,
                restore_priority_holds=restore,
                admit=admit,
            )
        )

    async def consult(
        self,
        principal: str,
        teammate: str,
        message: str,
        *,
        admit: Callable[[], object],
    ) -> None:
        """Serialize ephemeral pilot messages with game changes and recheck access at delivery."""
        if not callable(admit):
            raise ValueError("Missing consultation authorization")
        await self._request(
            _ActorMessage(
                kind="consult",
                future=asyncio.get_running_loop().create_future(),
                principal=principal,
                display_seat=teammate,
                consultation=message,
                admit=admit,
            )
        )

    async def take_consultations(
        self, principal: str, *, admit: Callable[[], object]
    ) -> tuple[tuple[str, str], ...]:
        if not callable(admit):
            raise ValueError("Missing consultation authorization")
        return await self._request(
            _ActorMessage(
                kind="take_consultations",
                future=asyncio.get_running_loop().create_future(),
                principal=principal,
                admit=admit,
            )
        )

    async def observe(
        self,
        principal: str,
        *,
        full: bool = False,
        cursor_key: str | None = None,
        include_lifecycle: bool = False,
        include_token_art: bool = False,
        include_print_faces: bool = False,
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
                include_print_faces=include_print_faces,
                include_pilot_priority=include_pilot_priority,
            )
        )

    async def pilot_decision_is_current(
        self,
        principal: str,
        *,
        revision: int,
        decision_id: str,
        kind: str,
        capability: str,
    ) -> bool:
        """Check an already projected pilot decision without projecting its state again."""
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="pilot_decision_is_current",
                future=loop.create_future(),
                principal=principal,
                pilot_decision_boundary=(revision, decision_id, kind, capability),
            )
        )

    def _pilot_decision_is_current(self, message: _ActorMessage) -> bool:
        boundary, principal = message.pilot_decision_boundary, message.principal
        if boundary is None or principal is None or not principal.startswith("pilot:"):
            return False
        revision, decision_id, kind, token = boundary
        state = self.service.session.state
        decision = state.pending_decision
        if (
            self._game_status() != "active"
            or state.revision != revision
            or decision is None
            or decision.decision_id != decision_id
            or decision.kind != kind
        ):
            return False
        capability = self.service.session.engine.permissions.capability_for(
            principal, actor=principal.removeprefix("pilot:")
        )
        return (
            capability is not None
            and capability.token == token
            and capability.actor == principal.removeprefix("pilot:")
        )

    def _pilot_priority_window(self, seat: str) -> PilotPriorityWindow | None:
        state = self.service.session.state
        decision = state.pending_decision
        holds = self.priority_window_holds.get(seat)
        proposal = self._loop_shortcut.proposal
        if (
            self._game_status() != "active"
            or decision is None
            or decision.kind != "priority"
            or state.priority_player != seat
            or seat not in decision.actors
            or not state.config.auto_pass_empty_priority
            or any(
                current_turn_controller(state, player) is not None
                for player in state.players
            )
            or proposal is not None
            and proposal.stage != "finished"
            or holds is not None
            and (holds.matches(state, seat) or holds.resume_turn_after is not None)
        ):
            return None
        return PilotPriorityWindow(
            seat,
            state.revision,
            len(state.events),
            self._pilot_priority_epoch,
            self.loop_version,
        )

    def pilot_pass_is_current(
        self, window: PilotPriorityWindow, previous: PilotPriorityWindow
    ) -> bool:
        """Only for a command's admission callback, while the actor owns this boundary."""
        if (
            asyncio.current_task() is not self._worker
            or self._pilot_priority_window(window.seat) != window
            or previous.seat != window.seat
            or previous.policy_epoch is not window.policy_epoch
            or previous.loop_version != window.loop_version
        ):
            return False
        if previous == window:
            return True
        if self.service.session.state.stack or manual_main_priority(
            self.service.session.state, window.seat
        ):
            return False
        # A fresh empty stack and identical offers cannot rule out intervening activity.
        # Consult journal codes privately. Only a bounded run of quiet passes can continue.
        if not (
            previous.revision < window.revision
            and 0 < window.events - previous.events <= 128
        ):
            return False
        events = self.service.session.state.events[previous.events : window.events]
        return all(
            event.code in {"priority.pass", "step.begin", "combat.end"}
            or event.code == "decision.response"
            and event.details.get("action") == "pass"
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
        return await self._request(
            _ActorMessage(
                kind="spectator_delay_capture",
                future=loop.create_future(),
                principal="spectator",
                cursor_key="network:delayed-spectator-capture",
                full=True,
                include_lifecycle=True,
                include_token_art=True,
            )
        )

    async def artwork_subject(
        self, reference: str, face: int, viewer_seat: str | None = None
    ) -> MatchArtworkSubject | None:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="artwork_subject",
                future=loop.create_future(),
                artwork_ref=reference,
                artwork_face=face,
                display_seat=viewer_seat or "",
            )
        )

    async def hand_display(self, seat: str) -> tuple[HandDisplayCard, ...] | None:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="hand_display",
                future=loop.create_future(),
                display_seat=seat,
            )
        )

    async def decision_bookmark(
        self, request: DecisionBookmarkRequest
    ) -> DecisionBookmarkBoundary:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="decision_bookmark",
                future=loop.create_future(),
                bookmark_request=request,
            )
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

    def mark_stream_send(
        self,
        principal: str,
        decision_id: str,
        tab_id: str,
        *,
        started_at_ns: int,
        actor_observation_ns: int,
    ) -> None:
        if self._response_windows is not None:
            self._response_windows.mark_stream_send(
                principal,
                decision_id,
                tab_id,
                started_at_ns=started_at_ns,
                actor_observation_ns=actor_observation_ns,
            )

    async def command(
        self,
        principal: str,
        envelope: CommandEnvelope,
        *,
        response_guest_id: str | None = None,
        response_tab_id: str | None = None,
        request_intake_ms: int | None = None,
        admit: Callable[[], object] | None = None,
        browser_timing: tuple[bool, int, int | None] | None = None,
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
                    if response_guest_id is not None and self._response_windows is not None
                    else None
                ),
                response_guest_id=response_guest_id,
                response_tab_id=response_tab_id,
                browser_timing=browser_timing,
                request_intake_ms=request_intake_ms,
                admit=admit,
            )
        )

    async def poll(self) -> list[str]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="poll", future=loop.create_future())
        )

    def _game_status(self) -> str:
        session = self.service.session
        if session.state.game_over:
            return "complete"
        return (
            "active"
            if session.record_status in {"created", "in_progress"}
            else session.record_status
        )

    def _notify_turn_boundary(self, *, committed: bool) -> None:
        if self._publish_turn_boundary is None:
            return
        state = self.service.session.state
        try:
            self._publish_turn_boundary(
                GameTurnBoundary(
                    state.game_id,
                    state.revision,
                    state.turn_sequence,
                    state.active_player,
                    self._game_status(),
                    committed,
                )
            )
        except Exception:
            LOG.warning(
                "The informational turn clock could not read a game boundary",
                exc_info=True,
            )

    def _lifecycle_summary(self) -> dict[str, Any]:
        session = self.service.session
        state = session.state
        pause_reason = session.pause_reason or {}
        pause_kind = pause_reason.get("kind") or "paused"
        if (
            pause_kind == "administrative_stop"
            and pause_reason.get("source") == _CODEX_PILOT_PAUSE_KIND
        ):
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
            "pending_principals": (
                [] if session.record_status == "aborted" else session.pending_principals()
            ),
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
                self._loop_shortcut.proposal is not None
                and self._loop_shortcut.proposal.stage != "finished"
            ),
            "loop_holds": sorted(self._loop_hold_seats),
            "loop_result": self._last_loop_result,
        }

    def progress_snapshot(self, principal: str | None = None) -> dict[str, Any]:
        pending_seconds = (
            round(time.perf_counter() - self._persistence_started_at, 3)
            if self._persistence_pending and self._persistence_started_at is not None
            else None
        )
        timing = (
            self._last_command_by_principal.get(principal)
            if principal is not None
            else None
        )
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
            LOG.warning(
                "Terminal match review could not be written: %s", type(exc).__name__
            )

    def _run_profiled(self, phase: str, work: Callable, /, *args, **kwargs):
        trace = self._performance_trace
        if trace is None:
            return work(*args, **kwargs)
        return trace.run(phase, work, *args, **kwargs)

    def _begin_work_trace(self, message: _ActorMessage) -> None:
        sampler = self._performance_sampler
        if (
            sampler is not None
            and self._record_performance is not None
            and self._game_status() == "active"
            and message.kind
            in {"command", "observe", "poll", "loop_shortcut", "execute_loop_shortcut"}
        ):
            self._performance_trace = GameWorkTrace(
                sampler, message.kind, message.enqueued_at
            )

    def _record_finished_work(self) -> None:
        trace, self._performance_trace = self._performance_trace, None
        if trace is None or self._record_performance is None:
            return
        try:
            payload = trace.payload()
            if (
                trace.kind in {"observe", "poll"}
                and payload["wall_ms"] < 0.5
                and payload["queue_ms"] < 2
            ):
                return
            state = self.service.session.state
            self._record_performance(
                self.game_id, state.turn_sequence, state.revision, payload
            )
        except Exception:
            LOG.warning("A diagnostic game work sample could not be recorded")

    async def _persist(self, *, defer_terminal_review: bool = False) -> bool:
        if self.persistence is None:
            return False
        shortcut_writer = getattr(self.persistence, "save_shortcut_terminal", None)
        review_writer = getattr(self.persistence, "finish_shortcut_review", None)
        deferred = (
            defer_terminal_review
            and callable(shortcut_writer)
            and callable(review_writer)
            and self.service.session.record_status == "complete"
            and self.service.session.state.game_over
        )
        writer = shortcut_writer if deferred else self.persistence.save
        self._persistence_pending = True
        self._persistence_started_at = time.perf_counter()
        try:
            timing = await asyncio.to_thread(
                self._run_profiled,
                "Persistence",
                writer,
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
                    round(float(derived), 6) if derived is not None else None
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
        self,
        reason: str,
        *,
        kind: GamePauseKind = "administrative_stop",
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
        self,
        reason: str,
        *,
        principal: str,
        revision: int,
        decision_id: str | None,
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

    async def abort(
        self, reason: str, *, admit: Callable[[], object] | None = None
    ) -> dict[str, Any]:
        return await self._request(
            _ActorMessage(
                kind="abort",
                future=asyncio.get_running_loop().create_future(),
                reason=reason,
                admit=admit,
            )
        )

    async def resume(self, *, admit: Callable[[], object] | None = None) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="resume", future=loop.create_future(), admit=admit)
        )

    def _refresh_response_windows(self, origin: ResponseTimeOrigin = "decision") -> None:
        if self._response_windows is not None:
            try:
                self._response_windows.refresh(
                    self.service.session,
                    active=self._game_status() == "active",
                    origin=origin,
                )
            except Exception:
                self._response_windows.clear()
                LOG.warning(
                    "A private game response window could not be observed",
                    exc_info=True,
                )

    def _finish_response_window(
        self,
        received: ReceivedResponse | None,
        state_revision: int,
        guest_id: str | None,
    ) -> None:
        if (
            received is not None
            and guest_id is not None
            and self._response_windows is not None
            and self._record_response_time is not None
        ):
            try:
                sample = self._response_windows.accepted(
                    self.service.session, received, state_revision
                )
                if sample is not None:
                    self._record_response_time(guest_id, sample)
            except Exception:
                LOG.warning(
                    "A private game response time could not be captured",
                    exc_info=True,
                )
        self._refresh_response_windows()

    def _remember_passed_activations(
        self,
        seat: str,
        holds: PriorityWindowHolds | None,
        turn: int,
        envelope: CommandEnvelope,
        decision: Any,
    ) -> None:
        ignored = envelope.choices.get("ignored_activation_ids")
        if (
            holds is None
            or holds.resume_turn_after is None
            or holds is not self._priority_window_holds.get(seat)
            or envelope.action_id != "pass"
            or not isinstance(ignored, list)
            or not ignored
            or envelope.choices.get("pass_turn_sequence") != turn
        ):
            return
        offers = (
            decision.payload_by_actor.get(seat, {}).get("legal", {}).get("actions", ())
        )
        digests = passed_activation_digests(offers, ignored)
        if digests:
            self._priority_window_holds[seat] = replace(
                holds, activation_waiver_turn=turn, activation_waivers=digests
            )

    async def _handle_command(self, message: _ActorMessage) -> CommandReceipt:
        if message.envelope is None:
            raise RuntimeError("Command message is missing envelope")
        principal = str(message.principal)
        received = None
        if self._response_windows is not None and message.response_received_ns is not None:
            received = self._response_windows.receive(
                principal,
                message.envelope.decision_id,
                message.response_received_ns,
                len(self.service.session.commands),
                tab_id=message.response_tab_id,
            )
        state = self.service.session.state
        current_decision = getattr(state, "pending_decision", None)
        acted_priority = (
            current_decision is not None and current_decision.kind == "priority"
        )
        turn_before = getattr(state, "turn_sequence", None)
        can_record_waivers = (
            acted_priority and turn_before is not None and not state.stack
        )
        holds = self.priority_window_holds
        started = time.perf_counter()
        result = await asyncio.to_thread(
            self._run_profiled,
            "Rules execution",
            self.service.command,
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
        if not result.replayed and result.code not in {
            "invalid_envelope",
            "idempotency_conflict",
        }:
            self._run_profiled(
                "Index command receipt",
                self.service.remember,
                message.envelope,
                principal,
                result,
            )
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
            if (
                self._performance_trace is not None
                and received is not None
                and message.browser_timing is not None
            ):
                automated, browser_ms, render_ms = message.browser_timing
                ready_ms = (
                    received.received_at_ns - received.window.ready_at_ns
                ) // 1_000_000
                self._performance_trace.response = {
                    "automated": automated,
                    "browser_ms": browser_ms,
                    "ready_to_receive_ms": ready_ms,
                    **(
                        {"browser_render_ms": render_ms}
                        if render_ms is not None
                        else {}
                    ),
                    **(
                        {"request_intake_ms": message.request_intake_ms}
                        if message.request_intake_ms is not None
                        else {}
                    ),
                    **received.stream_timing_ms(),
                }
            if can_record_waivers:
                seat = principal.removeprefix("pilot:")
                self._remember_passed_activations(
                    seat, holds.get(seat), turn_before, message.envelope, current_decision
                )
            if self._loop_hold_seats:
                if acted_priority:
                    self._loop_hold_seats.discard(principal.removeprefix("pilot:"))
                self._loop_hold_seats.intersection_update(
                    self.service.session.state.active_seats()
                )
            self._finish_response_window(
                received, result.state_revision, message.response_guest_id
            )
            if self._publish_command_change:
                self._publish_command_change(self.game_id)
        if deferred_review:
            self._terminal_review_task = asyncio.create_task(
                self._publish_terminal_review()
            )
        return result

    async def _abort_match(self, reason: str | None) -> dict[str, Any]:
        session = self.service.session
        if session.state.game_over or session.record_status not in {
            "created",
            "in_progress",
            "paused",
        }:
            raise GameLifecycleConflict(
                "Only an active or paused match can be abandoned"
            )
        session.abort(reason or "Match abandoned by a moderator")
        self._refresh_response_windows()
        if self.persistence is not None:
            await self._persist()
        return {**self._lifecycle_summary(), "changed": True}

    async def _pause_match(
        self,
        reason: str | None,
        kind: GamePauseKind,
        *,
        codex_boundary: tuple[str, int, str | None] | None,
    ) -> dict[str, Any]:
        session = self.service.session
        if codex_boundary is not None:
            principal, revision, decision_id = codex_boundary
            decision = session.state.pending_decision
            if (
                session.state.revision != revision
                or principal not in session.pending_principals()
                or decision_id is not None
                and (decision is None or decision.decision_id != decision_id)
            ):
                return {**self._lifecycle_summary(), "changed": False}
        if session.state.game_over or session.record_status not in {
            "created",
            "in_progress",
            "paused",
        }:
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
                **(
                    {"source": _CODEX_PILOT_PAUSE_KIND}
                    if codex_boundary is not None
                    else {}
                ),
            }
        )
        self._refresh_response_windows()
        if self.persistence is not None:
            await self._persist()
        return {**self._lifecycle_summary(), "changed": True}

    async def _resume_match(self) -> dict[str, Any]:
        session = self.service.session
        if session.state.game_over or session.record_status in {
            "complete",
            "aborted",
        }:
            raise GameLifecycleConflict("A finished game cannot be resumed")
        if session.record_status in {"created", "in_progress"}:
            return {**self._lifecycle_summary(), "changed": False}
        if (session.pause_reason or {}).get("kind") not in BROWSER_RESUMABLE_PAUSE_KINDS:
            raise GameLifecycleConflict(
                "This pause cannot be resumed from the browser"
            )
        session.resume()
        if self.persistence is not None:
            await self._persist()
        self._refresh_response_windows("resumed")
        return {**self._lifecycle_summary(), "changed": True}

    def _handle_consultation(self, message: _ActorMessage) -> Any:
        if self._game_status() not in {"active", "paused"}:
            from .errors import GameRuleError as ConsultationError

            raise ConsultationError("Consultation requires a live game")
        if message.kind == "consult":
            return self.service.session.consult(
                message.principal, message.display_seat, message.consultation
            )
        return self.service.session.take_consultations(message.principal)

    def _observe_message(self, message: _ActorMessage) -> dict[str, Any]:
        principal = str(message.principal)
        if message.include_lifecycle and principal.startswith("pilot:"):
            player = self.service.session.state.players.get(
                principal.removeprefix("pilot:")
            )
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
                capture["pilot_priority"] = self._pilot_priority_window(
                    principal.removeprefix("pilot:")
                )
            if message.include_token_art:
                if self._token_art_epoch is not self._observation_epoch:
                    self._token_art = public_token_art_keys(self.service.session)
                    self._token_art_epoch = self._observation_epoch
                cursor = self.service.session.cursors.get(
                    message.cursor_key or principal
                )
                if cursor is not None and cursor.snapshot is not None:
                    capture["token_art"] = projected_token_art_keys(
                        cursor.snapshot, self._token_art
                    )
                    if message.include_print_faces and principal.startswith("pilot:"):
                        capture["print_faces"] = projected_print_faces(
                            self.service.session, cursor.snapshot, capture["token_art"], principal
                        )
            return capture
        return packet

    def _capture_delayed_spectator(self, message: _ActorMessage) -> dict[str, Any]:
        if message.cursor_key is None:
            raise RuntimeError(
                "Delayed spectator capture requires a fresh projection cursor"
            )
        self.service.drop_projection_cursor(message.cursor_key)
        try:
            capture = self._observe_message(message)
            capture["history"] = self.service.event_page(
                "spectator", newest=True, limit=200
            )["events"]
            return capture
        finally:
            self.service.drop_projection_cursor(message.cursor_key)

    async def _dispatch_mailbox_message(self, message: _ActorMessage) -> Any:
        kind = message.kind
        if kind == "observe":
            return self._run_profiled("View projection", self._observe_message, message)
        if kind in {"consult", "take_consultations"}:
            return self._handle_consultation(message)
        if kind == "pilot_decision_is_current":
            return self._pilot_decision_is_current(message)
        if kind == "public_events":
            return self.service.event_page(
                "spectator",
                after=message.after_event,
                limit=message.limit,
                **({"newest": True, "before": message.before} if message.newest else {}),
            )
        if kind == "spectator_delay_capture":
            return self._capture_delayed_spectator(message)
        if kind == "artwork_subject":
            return visible_match_artwork_subject(
                self.service.session,
                message.artwork_ref,
                message.artwork_face,
                message.display_seat or None,
            )
        if kind == "hand_display":
            return match_hand_display(self.service.session.state, message.display_seat)
        if kind == "decision_bookmark":
            if message.bookmark_request is None:
                raise RuntimeError("Decision bookmark message is missing its boundary")
            return capture_decision_bookmark(
                self.service.session, message.bookmark_request
            )
        if kind == "priority_holds":
            return self._handle_priority_holds(message)
        if kind == "drop_cursor":
            if message.cursor_key is None:
                raise RuntimeError("Projection cursor key is missing")
            self.service.drop_projection_cursor(message.cursor_key)
            return None
        if kind == "cache_loop_forecast":
            if message.loop_forecast is None:
                raise ValueError("No native forecast was prepared.")
            return self._cache_loop_forecast(message.loop_forecast)
        if kind in {"loop_shortcut", "execute_loop_shortcut"}:
            return await self._handle_loop_shortcut(message)
        if kind == "command":
            return await self._handle_command(message)
        if kind == "poll":
            result = self._run_profiled("Scheduled work", self.service.poll)
            self._refresh_response_windows()
            return result
        if kind == "inspect":
            return self._lifecycle_summary()
        if kind == "pause":
            return await self._pause_match(
                message.reason,
                message.pause_kind,
                codex_boundary=message.codex_pause_boundary,
            )
        if kind == "abort":
            return await self._abort_match(message.reason)
        if kind == "resume":
            return await self._resume_match()
        raise RuntimeError(f"Unknown actor message {kind}")  # pragma: no cover

    def _handle_mailbox_error(
        self, message: _ActorMessage, exc: BaseException, *, admitted: bool
    ) -> None:
        response_exception = exc
        durable_failure = (
            admitted
            and (
                message.kind in {"command", "execute_loop_shortcut"}
                or (
                    message.kind in {"pause", "resume", "abort"}
                    and not isinstance(exc, GameLifecycleConflict)
                )
            )
            and not isinstance(exc, GameActorUnavailable)
        )
        if durable_failure:
            # A command exception can occur after in-memory mutation
            # but before durable save/idempotency completion. Stop all
            # further traffic until a fresh actor reloads durable state.
            self._failure = exc
            frames = traceback.extract_tb(exc.__traceback__)
            origin = frames[-1] if frames else None
            LOG.error(
                "Game actor %s failed during %s: %s at %s:%s (%s)",
                self.game_id,
                message.kind,
                type(exc).__name__,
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
                if reading and message.kind not in {
                    "observe",
                    "pilot_decision_is_current",
                }:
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
                if message.kind in {
                    "command",
                    "execute_loop_shortcut",
                    "pause",
                    "resume",
                    "abort",
                }:
                    self._pass_review = None
                if message.kind in {"command", "poll", "pause", "resume", "abort"}:
                    self._observation_epoch = object()
                if message.kind == "observe":
                    engine = getattr(self.service.session, "engine", None)
                    if not reading and engine is not None:
                        observation_reads.enter_context(characteristic_read_frame(engine))
                        reading = True
                result = await self._dispatch_mailbox_message(message)
                self.processed_messages += 1
                if not message.future.done():
                    message.future.set_result(result)
            except BaseException as exc:
                if reading:
                    observation_reads.close()
                    reading = False
                self._handle_mailbox_error(message, exc, admitted=admitted)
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
                    await asyncio.gather(
                        self._loop_discovery.task, return_exceptions=True
                    )
                    self._loop_discovery = None
                if self._loop_preparation is not None:
                    await asyncio.gather(
                        self._loop_preparation.task, return_exceptions=True
                    )
                    self._loop_preparation = None
                if self._terminal_review_task is not None:
                    await self._terminal_review_task
                    self._terminal_review_task = None
            finally:
                if self._release_writer is not None:
                    self._release_writer()
                    self._release_writer = None
