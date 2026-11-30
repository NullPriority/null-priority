from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import dataclass, field
import logging
import time
import traceback
from typing import Any, Callable, Literal, Mapping, Protocol

from .characteristic_read_frames import characteristic_read_frame
from .decision_bookmark_boundary import DecisionBookmarkBoundary, DecisionBookmarkRequest, capture_decision_bookmark
from .game_response_time import GameResponseTime, GameResponseWindowClock, ReceivedResponse, ResponseTimeOrigin
from .match_artwork_subject import (
    MatchArtworkSubject, projected_token_art_keys, public_token_art_keys, visible_match_artwork_subject,
)
from .match_hand_display import HandDisplayCard, match_hand_display
from .service import CommandEnvelope, CommandReceipt, GameService
from .turn_priority_model import PriorityWindowHolds


LOG = logging.getLogger(__name__)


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


@dataclass(slots=True)
class _ActorMessage:
    kind: Literal[
        "observe",
        "spectator_delay_capture",
        "public_events",
        "artwork_subject",
        "hand_display",
        "decision_bookmark",
        "drop_cursor",
        "command",
        "poll",
        "inspect",
        "pause",
        "resume",
        "stop",
    ]
    future: asyncio.Future[Any]
    principal: str | None = None
    full: bool = False
    cursor_key: str | None = None
    include_lifecycle: bool = False
    include_token_art: bool = False
    envelope: CommandEnvelope | None = None
    reason: str | None = None
    pause_kind: GamePauseKind = "administrative_stop"
    codex_pause_boundary: tuple[str, int, str | None] | None = None
    after_event: int = 0
    limit: int = 100
    newest: bool = False
    before: int | None = None
    artwork_ref: str = ""
    artwork_face: int = 0
    display_seat: str = ""
    bookmark_request: DecisionBookmarkRequest | None = None
    enqueued_at: float = field(default_factory=time.perf_counter)
    response_received_ns: int | None = None
    response_guest_id: str | None = None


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
    ) -> None:
        if queue_limit < 1:
            raise ValueError("queue_limit must be positive")
        self.service = service
        self.game_id = service.session.state.game_id
        self.persistence = persistence
        self._publish_command_change = publish_command_change
        self._publish_turn_boundary = publish_turn_boundary
        self._record_response_time = record_response_time
        self._response_time_recovered = response_time_recovered
        self._response_windows = (
            GameResponseWindowClock(response_time_clock)
            if record_response_time is not None and persistence is not None else None
        )
        self._priority_window_holds = dict(priority_window_holds or {})
        self._mailbox: asyncio.Queue[_ActorMessage] = asyncio.Queue(
            maxsize=queue_limit
        )
        self._admission_lock = asyncio.Lock()
        self._worker: asyncio.Task[None] | None = None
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
        return self._priority_window_holds.copy()

    def set_priority_window_holds(self, seat: str, holds: PriorityWindowHolds) -> None:
        if holds.steps or holds.preserve_empty:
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

    async def observe(
        self,
        principal: str,
        *,
        full: bool = False,
        cursor_key: str | None = None,
        include_lifecycle: bool = False,
        include_token_art: bool = False,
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
            )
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

    async def artwork_subject(self, reference: str, face: int) -> MatchArtworkSubject | None:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="artwork_subject", future=loop.create_future(),
                          artwork_ref=reference, artwork_face=face)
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

    async def command(
        self, principal: str, envelope: CommandEnvelope, *, response_guest_id: str | None = None,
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
            "phase": state.phase,
            "step": state.step,
            "pending_principals": session.pending_principals(),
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

    async def _persist(self) -> None:
        if self.persistence is None:
            return
        self._persistence_pending = True
        self._persistence_started_at = time.perf_counter()
        try:
            timing = await asyncio.to_thread(
                self.persistence.save,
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

    async def pause(self, reason: str, *, kind: GamePauseKind = "administrative_stop") -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(
                kind="pause",
                future=loop.create_future(),
                reason=reason,
                pause_kind=kind,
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

    async def resume(self) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await self._request(
            _ActorMessage(kind="resume", future=loop.create_future())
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

    async def _handle_command(self, message: _ActorMessage) -> CommandReceipt:
        if message.envelope is None:
            raise RuntimeError("Command message is missing envelope")
        principal = str(message.principal)
        received = None
        if self._response_windows is not None and message.response_received_ns is not None:
            received = self._response_windows.receive(
                principal, message.envelope.decision_id, message.response_received_ns, len(self.service.session.commands),
            )
        started = time.perf_counter()
        result = await asyncio.to_thread(
            self.service.command,
            message.envelope,
            principal=principal,
            commit_idempotency=False,
            **({"priority_window_holds": self.priority_window_holds} if self._priority_window_holds else {}),
        )
        executed = time.perf_counter()
        persistence_ms = 0.0
        accepted_update = result.ok and result.state_changed and not result.replayed
        if accepted_update and self.persistence is not None:
            await self._persist()
            persistence_ms = (time.perf_counter() - executed) * 1000
        if not result.replayed and result.code not in {"invalid_envelope", "idempotency_conflict"}:
            self.service.remember(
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
            self._finish_response_window(received, result.state_revision, message.response_guest_id)
            if self._publish_command_change:
                self._publish_command_change(self.game_id)
        return result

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
        if message.include_lifecycle:
            capture = {"packet": packet, "lifecycle": self._lifecycle_summary()}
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
            try:
                if reading and message.kind != "observe":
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
                if message.kind in {"command", "poll", "pause", "resume"}:
                    self._observation_epoch = object()
                if message.kind == "observe":
                    engine = getattr(self.service.session, "engine", None)
                    if not reading and engine is not None:
                        observation_reads.enter_context(characteristic_read_frame(engine))
                        reading = True
                    result = self._observe_message(message)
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
                        self.service.session, message.artwork_ref, message.artwork_face,
                    )
                elif message.kind == "hand_display":
                    result = match_hand_display(self.service.session.state, message.display_seat)
                elif message.kind == "decision_bookmark":
                    if message.bookmark_request is None:
                        raise RuntimeError("Decision bookmark message is missing its boundary")
                    result = capture_decision_bookmark(self.service.session, message.bookmark_request)
                elif message.kind == "drop_cursor":
                    if message.cursor_key is None:
                        raise RuntimeError("Projection cursor key is missing")
                    self.service.drop_projection_cursor(message.cursor_key)
                    result = None
                elif message.kind == "command":
                    result = await self._handle_command(message)
                elif message.kind == "poll":
                    result = self.service.poll()
                    self._refresh_response_windows()
                elif message.kind == "inspect":
                    result = self._lifecycle_summary()
                elif message.kind == "pause":
                    result = await self._pause_match(
                        message.reason, message.pause_kind, codex_boundary=message.codex_pause_boundary,
                    )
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
                durable_failure = (
                    message.kind == "command"
                    or (
                        message.kind in {"pause", "resume"}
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
                    if message.kind == "command":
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
                self._processing_kind = None
                self._mailbox.task_done()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        worker = self._worker
        if worker is None:
            return
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        # A backpressured request that already passed start() goes ahead of
        # the stop message. Later requests see _closed when admitted.
        async with self._admission_lock:
            await self._mailbox.put(_ActorMessage(kind="stop", future=future))
        await future
        await worker
        self._worker = None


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
            )
            self._actors[game_id] = actor
        await actor.start()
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
