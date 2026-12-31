"""Control-plane policy and buffers for actually observed spectator frames."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
import sqlite3
import time
from typing import TYPE_CHECKING, Any, Protocol

from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from quorune.runtime import GameActor, GameActorClosed, GameActorUnavailable

from .lobby_lifecycle import lobby_is_active, lobby_time, note_lobby_action
from .projection_text import projection_with_display_text

if TYPE_CHECKING:
    from .store import ServerStore


MAX_DELAY_SECONDS = 60
_TERMINAL = {"complete", "aborted"}
_MAX_LOG_ROWS_PER_GAME = 2_000


class _ProjectionNotifications(Protocol):
    def version(self, game_id: str) -> int: ...
    async def wait(self, game_id: str, after: int, timeout: float = 15) -> int: ...


class SpectatorDelayError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class GameSpectatorDelay:
    seconds: int
    room_id: str
    owner_guest_id: str
    format_profile: str
    created_at: str
    updated_at: str
    state_revision: int
    status: str
    terminal_released: bool

    def holds(self, guest_id: str, membership: Mapping[str, Any]) -> bool:
        return guest_id != self.owner_guest_id and membership["spectator"] and membership["seat"] is None


def initialize_spectator_delay(connection: sqlite3.Connection) -> None:
    connection.execute(f"""
        CREATE TABLE IF NOT EXISTS room_spectator_delay (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id) ON DELETE CASCADE,
            delay_seconds INTEGER NOT NULL CHECK (delay_seconds BETWEEN 1 AND {MAX_DELAY_SECONDS})
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS spectator_delay_terminal_release (
            game_id TEXT PRIMARY KEY REFERENCES games(game_id) ON DELETE CASCADE,
            state_revision INTEGER NOT NULL
        )
    """)

    # Retire delays from existing rooms when opening a store.
    connection.execute("DELETE FROM room_spectator_delay")


def room_delay_seconds(connection: sqlite3.Connection, room_id: str) -> int | None:
    row = connection.execute("SELECT delay_seconds FROM room_spectator_delay WHERE room_id = ?", (room_id,)).fetchone()
    return int(row["delay_seconds"]) if row is not None else None


def configure_spectator_delay(store: ServerStore, room_id: str, guest_id: str, delay_seconds: int | None) -> None:
    with store._connection(write=True) as connection:
        room = connection.execute("""
            SELECT owner_guest_id, status, game_id, visibility FROM rooms WHERE room_id = ?
        """, (room_id,)).fetchone()
        if room is None:
            raise SpectatorDelayError(404, "Room not found.")
        if room["owner_guest_id"] != guest_id:
            raise SpectatorDelayError(403, "Only the room host can set the spectator delay.")
        if room["visibility"] != "public":
            raise SpectatorDelayError(409, "Spectator delay applies to public rooms.")
        if room["status"] != "open" or room["game_id"] is not None or not lobby_is_active(connection, room_id, lobby_time()):
            raise SpectatorDelayError(409, "Set the spectator delay before starting the game.")
        note_lobby_action(connection, room_id, lobby_time())
        if delay_seconds is None:
            connection.execute("DELETE FROM room_spectator_delay WHERE room_id = ?", (room_id,))
        else:
            connection.execute("""
                INSERT INTO room_spectator_delay (room_id, delay_seconds) VALUES (?, ?)
                ON CONFLICT(room_id) DO UPDATE SET delay_seconds=excluded.delay_seconds
            """, (room_id, delay_seconds))


def game_spectator_delay(store: ServerStore, game_id: str) -> GameSpectatorDelay | None:
    with store._connection() as connection:
        row = connection.execute("""
            SELECT delay.delay_seconds, room.room_id, room.owner_guest_id, room.format_profile,
                   game.created_at, game.updated_at, game.state_revision, game.status,
                   release.game_id IS NOT NULL AS terminal_released
            FROM games game JOIN rooms room ON room.room_id = game.room_id AND room.visibility = 'public'
            JOIN room_spectator_delay delay ON delay.room_id = room.room_id
            LEFT JOIN spectator_delay_terminal_release release
              ON release.game_id = game.game_id AND release.state_revision = game.state_revision
              AND game.status IN ('complete', 'aborted')
            WHERE game.game_id = ?
        """, (game_id,)).fetchone()
    if row is None:
        return None
    return GameSpectatorDelay(
        row["delay_seconds"], row["room_id"], row["owner_guest_id"], row["format_profile"],
        row["created_at"], row["updated_at"], row["state_revision"], row["status"], bool(row["terminal_released"]),
    )


def may_publish_public_spectator_result(store: ServerStore, game_id: str, revision: int) -> bool:
    policy = game_spectator_delay(store, game_id)
    return policy is None or policy.terminal_released and policy.state_revision == revision


def may_read_released_spectator_result(
    store: ServerStore, game_id: str, guest_id: str, membership: Mapping[str, Any],
) -> bool:
    if not membership["spectator"] or membership["seat"] is not None:
        return True
    policy = game_spectator_delay(store, game_id)
    return policy is None or not policy.holds(guest_id, membership) or policy.terminal_released


def _record_terminal_release(store: ServerStore, game_id: str, revision: int) -> None:
    with store._connection(write=True) as connection:
        connection.execute("""
            INSERT INTO spectator_delay_terminal_release (game_id, state_revision)
            SELECT game_id, state_revision FROM games
            WHERE game_id = ? AND state_revision = ? AND status IN ('complete', 'aborted')
            ON CONFLICT(game_id) DO UPDATE SET state_revision=excluded.state_revision
        """, (game_id, revision))


@dataclass(frozen=True, slots=True)
class CapturedFrame:
    sequence: int
    observed_at: float
    wire: dict[str, Any]
    log_rows: list[dict[str, Any]]


class SpectatorDelayBuffer:
    """Only material observed by the spectator projector is staged here."""

    def __init__(self, seconds: int) -> None:
        self.seconds = seconds
        self._pending: deque[CapturedFrame] = deque(maxlen=MAX_DELAY_SECONDS + 3)
        self._latest: CapturedFrame | None = None
        self._log: dict[int, dict[str, Any]] = {}
        self._next = 0

    def capture(self, *, observed_at: float, wire: dict[str, Any], log_rows: list[dict[str, Any]]) -> None:
        self.release(observed_at)
        self._next += 1
        self._pending.append(CapturedFrame(self._next, observed_at, deepcopy(wire), deepcopy(log_rows)))

    def release(self, now: float) -> CapturedFrame | None:
        while self._pending and now - self._pending[0].observed_at >= self.seconds:
            frame = self._pending.popleft()
            self._latest = frame
            for row in frame.log_rows:
                self._log.setdefault(row["id"], row)
            if len(self._log) > _MAX_LOG_ROWS_PER_GAME:
                self._log = dict(sorted(self._log.items())[-_MAX_LOG_ROWS_PER_GAME:])
        return self._latest

    def event_page(
        self, now: float, *, after: int, limit: int, newest: bool, before: int | None,
    ) -> dict[str, Any]:
        frame = self.release(now)
        if frame is None:
            raise _warming()
        if newest:
            rows = [self._log[id_] for id_ in sorted(self._log, reverse=True) if before is None or id_ < before]
        else:
            rows = [self._log[id_] for id_ in sorted(self._log) if id_ > after]
        events = deepcopy(rows[:limit])
        if newest:
            cursor = {"next_before": events[-1]["id"] if events else None}
        else:
            cursor = {"next_after": events[-1]["id"] if events else frame.wire["packet"]["state"]["event"]}
        return {"events": events, "has_more": len(rows) > len(events), **cursor}


def _warming() -> HTTPException:
    from .request_auth import PRIVATE_NO_STORE

    return HTTPException(425, {"code": "spectator_delay_waiting", "message": "Waiting for the delayed spectator view."},
                         headers={"Cache-Control": PRIVATE_NO_STORE})


class SpectatorDelay:
    def __init__(
        self, store: ServerStore, hub: _ProjectionNotifications, *,
        extras: Callable[[str, Mapping[str, Any]], Mapping[str, Any]] | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self._hub = hub
        self._extras = extras
        self._now = now
        self._buffers: dict[str, SpectatorDelayBuffer] = {}
        self._workers: dict[str, tuple[GameActor, asyncio.Task[None]]] = {}

    def is_delayed_viewer(self, game_id: str, guest_id: str, membership: Mapping[str, Any]) -> bool:
        policy = game_spectator_delay(self.store, game_id) if membership["spectator"] else None
        return policy is not None and policy.holds(guest_id, membership)

    def requires_delayed_delivery(self, game_id: str, guest_id: str, membership: Mapping[str, Any]) -> bool:
        return not may_read_released_spectator_result(self.store, game_id, guest_id, membership)

    def reset(self, game_id: str) -> None:
        self._buffers.pop(game_id, None)
        if previous := self._workers.pop(game_id, None):
            previous[1].cancel()

    def activate(self, actor: GameActor) -> None:
        existing = self._workers.get(actor.game_id)
        if existing is not None and existing[0] is actor and not existing[1].done():
            return
        policy = game_spectator_delay(self.store, actor.game_id)
        if policy is None or policy.terminal_released:
            return
        if existing is not None:
            existing[1].cancel()
        buffer = self._buffers.setdefault(actor.game_id, SpectatorDelayBuffer(policy.seconds))
        task = asyncio.create_task(self._capture(actor, policy, buffer), name=f"spectator-delay:{actor.game_id}")
        self._workers[actor.game_id] = (actor, task)
        task.add_done_callback(lambda done: self._capture_finished(actor.game_id, done))

    def _capture_finished(self, game_id: str, task: asyncio.Task[None]) -> None:
        current = self._workers.get(game_id)
        if current is not None and current[1] is task:
            self._workers.pop(game_id, None)

    async def _capture(self, actor: GameActor, policy: GameSpectatorDelay, buffer: SpectatorDelayBuffer) -> None:
        game_id = actor.game_id
        version = self._hub.version(game_id)
        try:
            while True:
                capture = await actor.capture_delayed_spectator()
                lifecycle = capture["lifecycle"]
                game = {
                    **lifecycle, "room_id": policy.room_id, "visibility": "public",
                    "created_at": policy.created_at, "format_profile": policy.format_profile,
                    "seat": None, "role": "spectator", "spectator": True, "owner": False,
                    "can_stop": False, "can_resume": False, "spectator_delay_seconds": policy.seconds,
                }
                current = game_spectator_delay(self.store, game_id)
                if current is not None and (current.state_revision, current.status) == (lifecycle["state_revision"], lifecycle["status"]):
                    game["updated_at"] = current.updated_at
                if self._extras is not None:
                    extras = self._extras(game_id, lifecycle)
                    if "turn_clock" in extras:
                        game["turn_clock"] = extras["turn_clock"]
                wire = {"packet": capture["packet"], "game": game}
                if capture.get("token_art"):
                    wire["token_art"] = capture["token_art"]
                observed_at = self._now()
                buffer.capture(observed_at=observed_at, wire=wire, log_rows=capture["history"])
                if lifecycle["status"] in _TERMINAL:
                    while self._now() - observed_at < policy.seconds:
                        await asyncio.sleep(max(0.001, observed_at + policy.seconds - self._now()))
                    frame = buffer.release(self._now())
                    if frame is not None and frame.wire["game"]["status"] in _TERMINAL:
                        await asyncio.to_thread(_record_terminal_release, self.store, game_id, lifecycle["state_revision"])
                        final = game_spectator_delay(self.store, game_id)
                        if final is not None and final.terminal_released:
                            await asyncio.sleep(16)
                            if self._buffers.get(game_id) is buffer:
                                self._buffers.pop(game_id, None)
                    return
                await asyncio.sleep(1)
                while True:
                    try:
                        version = await self._hub.wait(game_id, version)
                        break
                    except TimeoutError:
                        continue
        except (GameActorClosed, GameActorUnavailable, sqlite3.DatabaseError):
            # An unavailable capture does not replace a held frame with live data.
            return

    def released_game(self, game_id: str) -> dict[str, Any] | None:
        buffer = self._buffers.get(game_id)
        frame = buffer.release(self._now()) if buffer is not None else None
        return deepcopy(frame.wire["game"]) if frame is not None else None

    def discovery_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for row in rows:
            if row.get("delayed_watch") and (game := self.released_game(row["game_id"])) is not None:
                row = {**row, "status": game["status"]}
            result.append(row)
        return result

    def state(self, game_id: str) -> dict[str, Any]:
        buffer = self._buffers.get(game_id)
        frame = buffer.release(self._now()) if buffer is not None else None
        if frame is None:
            raise _warming()
        return deepcopy(frame.wire)

    def event_page(self, game_id: str, *, after: int = 0, limit: int = 100, newest: bool = False,
                   before: int | None = None) -> dict[str, Any]:
        buffer = self._buffers.get(game_id)
        if buffer is None:
            raise _warming()
        return buffer.event_page(self._now(), after=after, limit=limit, newest=newest, before=before)

    async def serve(
        self, websocket: WebSocket, game_id: str, selected_protocol: str | None,
        authorize: Callable[[], None], *, display_text: bool = False,
    ) -> None:
        from .store import StoreForbidden, StoreNotFound

        await websocket.accept(subprotocol=selected_protocol)
        received = asyncio.create_task(websocket.receive())
        sequence = 0
        waiting = False
        next_auth = 0.0
        try:
            while True:
                buffer = self._buffers.get(game_id)
                now = self._now()
                frame = buffer.release(now) if buffer is not None else None
                if now >= next_auth or frame is not None and frame.sequence != sequence:
                    authorize()
                    next_auth = now + 15
                if frame is not None and frame.sequence != sequence:
                    sequence = frame.sequence
                    await websocket.send_json(projection_with_display_text(
                        {"type": "projection", **frame.wire}, display_text,
                    ))
                elif frame is None and sequence == 0 and not waiting:
                    waiting = True
                    await websocket.send_json({"type": "spectator_delay_waiting"})
                done, _ = await asyncio.wait({received}, timeout=0.25)
                if received in done:
                    if received.result()["type"] == "websocket.disconnect":
                        return
                    received = asyncio.create_task(websocket.receive())
        except WebSocketDisconnect:
            return
        except (StoreForbidden, StoreNotFound):
            with suppress(WebSocketDisconnect):
                await websocket.send_json({
                    "type": "terminal", "code": "game_access_lost",
                    "message": "This browser tab no longer has access to that game. Return to the lobby.",
                })
                await websocket.close(code=4401, reason="Game access lost")
        finally:
            received.cancel()
            await asyncio.gather(received, return_exceptions=True)

    async def close(self) -> None:
        tasks = [task for _, task in self._workers.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._workers.clear()
        self._buffers.clear()
