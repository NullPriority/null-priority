"""Run seat-private Local AI decisions through the serialized game owner."""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
import logging
from threading import Event
from typing import TYPE_CHECKING, Any, Callable, Mapping
from uuid import uuid4

from quorune.pilot import PilotMemory, PilotProvider, PilotResponse
from quorune.protocol import PROTOCOL_VERSION
from quorune.runtime import GameActor, GameActorClosed, GameActorUnavailable, GameLifecycleConflict
from quorune.service import CommandEnvelope
from quorune.util import stable_json_sha256

from .codex_seat_config import LOCAL_AI_MODEL, NAVIGATOR_DIFFICULTY, local_ai_difficulty
from .codex_seat_shortcuts import _answer_shortcut, _available_shortcut, _shortcut_decision
from .store import ServerStore

if TYPE_CHECKING:
    from .app import ProjectionHub, ServerRuntime


_LOG = logging.getLogger(__name__)
_TRIES = 2
_WORKER_TIMEOUT = 5.0  # Shared between controller attempts. Never time out a durable write.
_PREPARE_TIMEOUT = 30.0  # Separately bound worker scheduling and card metadata lookup.


class _Expired(Exception):
    """The room changed while a worker or its mailbox command was pending."""


@dataclass(slots=True)
class _Seat:
    pilot: PilotProvider
    cancel: Event
    difficulty: int
    memory: PilotMemory = field(default_factory=PilotMemory)
    cursor: str = field(default_factory=lambda: f"local-ai-{uuid4().hex}")
    activations: deque[str] = field(default_factory=lambda: deque(maxlen=12))


def _pilot_for_level(*, difficulty: int, cancelled: Callable[[], bool]) -> PilotProvider:
    if difficulty == NAVIGATOR_DIFFICULTY:
        from quorune.local_ai_next import NextPilot

        return NextPilot(cancelled=cancelled)
    from quorune.local_ai import LocalPilot

    return LocalPilot(difficulty=difficulty, cancelled=cancelled)


def _new_seat(factory: Callable[..., PilotProvider], difficulty: int) -> _Seat:
    cancel = Event()
    return _Seat(factory(cancelled=cancel.is_set, difficulty=difficulty), cancel, difficulty)


def _local_assignments(
    store: ServerStore, game_id: str | None = None, *, room_id: str | None = None,
) -> dict[str, tuple[int, str]]:
    # The owning room lookup determines the approved Local AI occupant.
    with store._connection() as db:
        rows = db.execute("""
            SELECT DISTINCT c.seat, c.reasoning_effort, s.guest_id FROM room_codex_seats c
            JOIN room_seats s ON s.room_id=c.room_id AND s.seat=c.seat
            JOIN guest_sessions u ON u.guest_id=s.guest_id
            WHERE c.room_id=COALESCE(?, (SELECT room_id FROM games WHERE game_id=?))
            AND c.model=? AND u.is_system_account=1
            ORDER BY c.seat
        """, (room_id, game_id, LOCAL_AI_MODEL))
        return {row["seat"]: (local_ai_difficulty(row["reasoning_effort"]), row["guest_id"]) for row in rows}


def _local_seats(store: ServerStore, game_id: str | None = None, *, room_id: str | None = None) -> dict[str, int]:
    return {seat: level for seat, (level, _) in _local_assignments(store, game_id, room_id=room_id).items()}


async def attach_local_ai_runner(runtime: ServerRuntime, actor: GameActor) -> None:
    seats = await asyncio.to_thread(_local_seats, runtime.store, actor.game_id)
    if seats:
        from quorune.local_ai_profile import profiled_enricher

        card_db = actor.service.session.card_db
        semantics = actor.service.session.engine.semantics

        def own_starting_list(seat):
            if seats.get(seat) == NAVIGATOR_DIFFICULTY:
                return runtime.codex_lobby._starting_list(actor.game_id, seat)
            return None

        runtime.spawn(
            run_local_ai(
                actor, runtime.hub, seats, _pilot_for_level,
                enrich=profiled_enricher(card_db, semantics, own_starting_list),
                bound=lambda: runtime._game_actor(actor.game_id) is actor,
            ),
            name=f"local-ai-{actor.game_id}",
        )


def _choose(
    seat: _Seat, packet: Mapping[str, Any], enrich: Callable[[dict], None], error: str | None,
) -> tuple[PilotResponse, PilotMemory, str | None]:
    # The policy gets the detached view, never the session, capability or
    # another seat's memory. Only an accepted command commits PilotMemory.
    observation = {k: v for k, v in packet.items() if k != "decision"}
    decision = {k: v for k, v in packet["decision"].items() if k != "cap"}
    if error:
        observation["retry"] = {"attempt": 2, "error": error}
    enrich(observation)
    memory = PilotMemory.from_dict(seat.memory.to_dict())
    raw = seat.pilot.decide(observation, decision, memory)
    result = raw if isinstance(raw, PilotResponse) else PilotResponse.from_mapping(raw)
    result.validate()
    offer = next((row for row in decision["legal_actions"] if row["id"] == result.action_id), None)
    action = offer.get("action", offer["id"]) if offer is not None else None
    if action in {None, "concede", "concede_self"} or action not in decision["allow"]:
        raise ValueError("Local AI did not select a playable offer")
    activation = None
    if decision["kind"] == "priority" and action == "activate":
        # Only repeated optional activations at the same visible board qualify.
        # Turn, stack, mana, player totals and counters all distinguish progress.
        state = observation["state"]
        activation = stable_json_sha256([
            result.action_id, result.choices, {k: state.get(k) for k in ("turn", "players", "stack", "combat")},
        ])
    memory.invocations += 1
    if result.memory_update:
        memory.text = result.memory_update
    return result, memory, activation


async def _cancel_on_change(hub: ProjectionHub, game_id: str, version: int, cancel: Event) -> None:
    while hub.version(game_id) == version:
        try:
            await hub.wait(game_id, version, timeout=_WORKER_TIMEOUT + _PREPARE_TIMEOUT)
        except TimeoutError:
            continue
    cancel.set()


@dataclass(slots=True)
class _WorkerClock:
    """One decision, even when the engine issues a fresh packet for a retry."""
    remaining: float

    async def choose(self, owner, packet, enrich, error):
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        stamp = None

        def prepare(view):
            nonlocal stamp
            enrich(view)
            if owner.cancel.is_set():
                raise InterruptedError("Seat changed during preparation")
            stamp = loop.time()
            loop.call_soon_threadsafe(started.set)

        task = asyncio.create_task(asyncio.to_thread(_choose, owner, packet, prepare, error))
        ready = asyncio.create_task(started.wait())
        try:
            # A failure in preparation completes the task without a start signal.
            done, _ = await asyncio.wait((task, ready), timeout=_PREPARE_TIMEOUT,
                                         return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise TimeoutError("Card preparation timed out")
            async with asyncio.timeout(self.remaining):
                return await task
        finally:
            if stamp is not None:
                self.remaining = max(0., self.remaining - (loop.time() - stamp))
            if not task.done():
                owner.cancel.set()
                task.cancel()
            ready.cancel()
            await asyncio.gather(task, ready, return_exceptions=True)


async def _ballot(
    actor: GameActor, seats: tuple[str, ...], admit: Callable[[], None],
) -> bool:
    """Handle explicit shortcut ballots separately from ordinary decision capabilities."""
    shortcut = await _available_shortcut(actor, seats)
    if shortcut:
        for seat in seats:
            ballot = _shortcut_decision(shortcut, seat)
            if ballot is not None:
                # Keep playing our own actions one by one. At another player's
                # certified shortcut, claim no intervention we cannot demonstrate.
                action = "cancel" if shortcut["stage"] == "offer" else "pass"
                await _answer_shortcut(actor, f"pilot:{seat}", ballot, action, {}, {"admit": admit})
                return True
    return False


async def _still_current(actor: GameActor, seat: _Seat, packet: Mapping[str, Any]) -> bool:
    principal, revision, decision = packet["principal"], packet["view_revision"], packet["decision"]
    if principal == f"pilot:{decision['actor']}":
        return await actor.pilot_decision_is_current(
            principal, revision=revision, decision_id=decision["id"],
            kind=decision["kind"], capability=decision["cap"],
        )
    # A delegated turn uses the controller's principal and another actor.
    # The own-seat shortcut above intentionally rejects that kind of grant.
    capture = await actor.observe(principal, full=True, cursor_key=seat.cursor, include_lifecycle=True)
    fresh = capture["packet"]
    return (
        capture["lifecycle"]["status"] == "active" and fresh.get("principal") == principal
        and fresh.get("view_revision") == revision and (fresh.get("decision") or {}).get("cap") == decision["cap"]
    )


def _readable(packet: Mapping[str, Any], principal: str, revision: int) -> bool:
    decision = packet.get("decision")
    return (
        packet.get("principal") == principal and packet.get("view_revision") == revision
        and isinstance(decision, Mapping)
        and all(isinstance(decision.get(key), str) and decision[key] for key in ("id", "cap", "actor", "kind"))
        and isinstance(decision.get("allow"), list) and bool(decision.get("legal_actions"))
    )


@dataclass(slots=True)
class _Table:
    actor: GameActor
    hub: ProjectionHub
    pilots: dict[str, _Seat]
    factory: Callable[..., PilotProvider]
    enrich: Callable[[dict], None]
    bound: Callable[[], bool]

    def admission(self, version: int) -> Callable[[], None]:
        runner = asyncio.current_task()

        def admit() -> None:
            # This callback runs again inside the serialized mailbox. A rapid
            # stop/resume can leave both revision and capability unchanged.
            if (runner is None or runner.cancelling() or not self.bound()
                    or self.hub.version(self.actor.game_id) != version):
                raise _Expired

        return admit

    async def pause(self, seat: str, revision: int, error: str, admit: Callable[[], None]) -> None:
        # No exception text, card names, selected fields or raw capabilities in public diagnostics.
        result = await self.actor.pause(
            f"Local AI {seat} paused at revision {revision} ({error}). Resume to retry.",
            admit=admit,
        )
        if result["changed"]:
            self.hub.notify(self.actor.game_id)

    async def play(
        self, seat: str, version: int, revision: int, admit: Callable[[], None],
    ) -> bool:
        owner, principal = self.pilots[seat], f"pilot:{seat}"
        clock = _WorkerClock(_WORKER_TIMEOUT)
        error = identity = None
        for _ in range(_TRIES):
            capture = await self.actor.observe(principal, full=True, cursor_key=owner.cursor, include_lifecycle=True)
            admit()
            life, packet = capture["lifecycle"], capture["packet"]
            if (life["status"] != "active" or life["state_revision"] != revision
                    or principal not in life["pending_principals"]):
                raise _Expired
            if not _readable(packet, principal, revision):
                error = "decision unavailable"
                break
            decision = packet["decision"]
            current = decision["id"], decision["cap"], decision["actor"]
            if identity is not None and current != identity:
                raise _Expired
            identity = current
            if decision["allow"] == ["concede"]:
                # A controlled player retains a right to concede, never an obligation.
                return False
            owner.cancel.clear()
            watcher = asyncio.create_task(_cancel_on_change(self.hub, self.actor.game_id, version, owner.cancel))
            try:
                reply, memory, activation = await clock.choose(owner, packet, self.enrich, error)
            except TimeoutError:
                owner.cancel.set()
                # A noncooperative thread must never share state with a resumed pilot.
                self.pilots[seat] = _new_seat(self.factory, owner.difficulty)
                await self.actor.drop_projection_cursor(owner.cursor)
                error = "decision timeout"
                break
            except Exception as exc:
                admit()
                _LOG.warning("Local AI %s revision %s failed (%s)", seat, revision, type(exc).__name__)
                error = "no playable offer"
                continue
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
            admit()
            if not await _still_current(self.actor, owner, packet):
                admit()
                error = "grant unavailable"
                continue
            if activation and owner.activations.count(activation) >= 3:
                error = "repeated activation"
                continue
            receipt = await self.actor.command(principal, CommandEnvelope(
                protocol_version=PROTOCOL_VERSION, game_id=self.actor.game_id, command_id=f"local-ai-{uuid4().hex}",
                decision_id=decision["id"], action_id=reply.action_id, capability=decision["cap"],
                expected_view_revision=revision, choices=reply.choices,
            ), admit=admit)
            if receipt.ok and receipt.state_changed and not receipt.replayed:
                owner.memory = memory
                if activation:
                    owner.activations.append(activation)
                return True
            admit()
            error = receipt.code if receipt.code in {"invalid_choices", "action_rejected"} else "command declined"
        await self.pause(seat, revision, error or "missing decision", admit)
        return True

    async def step(self, version: int) -> bool:
        life = await self.actor.inspect()
        if life["status"] in {"complete", "aborted"}:
            return False
        if life["status"] == "active":
            admit = self.admission(version)
            if life.get("loop_pending"):
                if await _ballot(self.actor, tuple(self.pilots), admit):
                    return True
            else:
                for seat in self.pilots:
                    if f"pilot:{seat}" not in life["pending_principals"]:
                        continue
                    try:
                        if await self.play(seat, version, life["state_revision"], admit):
                            return True
                    except _Expired:
                        # Full packets still send definitions and events incrementally.
                        # A cancelled worker may never have seen that delivery.
                        if self.bound():
                            await self.actor.drop_projection_cursor(self.pilots[seat].cursor)
                        raise
        with suppress(TimeoutError):
            await self.hub.wait(self.actor.game_id, version, timeout=2)
        return True


async def run_local_ai(
    actor: GameActor, hub: ProjectionHub, seats: Mapping[str, int], factory: Callable[..., PilotProvider],
    *, enrich: Callable[[dict], None], bound: Callable[[], bool],
) -> None:
    """One coroutine per game. Human turns and pauses wait on the normal projection hub."""
    pilots = {seat: _new_seat(factory, level) for seat, level in seats.items()}
    table = _Table(actor, hub, pilots, factory, enrich, bound)
    try:
        while bound():
            try:
                if not await table.step(hub.version(actor.game_id)):
                    return
            except (_Expired, GameLifecycleConflict):
                continue
    except (GameActorClosed, GameActorUnavailable):
        return
    finally:
        for owner in pilots.values():
            owner.cancel.set()
            with suppress(GameActorClosed, GameActorUnavailable):
                await actor.drop_projection_cursor(owner.cursor)
