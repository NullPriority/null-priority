"""Durable, account-private response timing captured by browser game actors."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import Any

from quorune.game_response_time import GameResponseTime

from .store import ServerStore, StoreNotFound


LOG = logging.getLogger(__name__)
_TURNS_PER_PAGE = 16

_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS game_response_times (
        game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        command_sequence INTEGER NOT NULL CHECK (command_sequence > 0),
        state_revision INTEGER NOT NULL CHECK (state_revision >= 0),
        turn_sequence INTEGER NOT NULL CHECK (turn_sequence >= 0),
        action TEXT NOT NULL,
        elapsed_ms INTEGER NOT NULL CHECK (elapsed_ms >= 0),
        origin TEXT NOT NULL CHECK (origin IN ('decision', 'resumed', 'recovered')),
        PRIMARY KEY (game_id, command_sequence)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS game_response_times_principal
    ON game_response_times(guest_id, game_id, turn_sequence)
    """,
)

_HUMAN_MATCHES = """
    SELECT g.game_id, g.status, g.updated_at, g.state_revision FROM games g
    JOIN room_seats s ON s.room_id=g.room_id
    JOIN guest_sessions a ON a.guest_id=s.guest_id AND a.revoked_at IS NULL AND a.is_system_account=0
    WHERE s.guest_id=:guest AND NOT EXISTS (
        SELECT 1 FROM room_codex_seats bot WHERE bot.room_id=s.room_id AND bot.seat=s.seat
    )
"""


def initialize_game_response_times(connection: sqlite3.Connection) -> None:
    for statement in _SCHEMA:
        connection.execute(statement)


class GameResponseTimes:
    """Persist small committed actor samples without delaying gameplay acknowledgements."""

    def __init__(self, store: ServerStore) -> None:
        self.store = store
        self._samples: asyncio.Queue[tuple[str, GameResponseTime]] = asyncio.Queue(maxsize=4096)
        self._worker: asyncio.Task[None] | None = None
        self._closed = False

    def observe(self, guest_id: str, sample: GameResponseTime) -> None:
        if self._closed:
            return
        if self._worker is None:
            self._worker = asyncio.create_task(self._persist(), name="game-response-times")
        try:
            self._samples.put_nowait((guest_id, sample))
        except asyncio.QueueFull:
            LOG.warning("The private game response timing queue is full")

    def _save(self, samples: list[tuple[str, GameResponseTime]]) -> None:
        # Preserve the authenticated submitter even if the room roster changed
        # while the measurement was waiting for the writer.
        with self.store._connection(write=True) as connection:
            connection.executemany("""
                INSERT INTO game_response_times(
                    game_id, guest_id, command_sequence, state_revision, turn_sequence, action, elapsed_ms, origin
                )
                SELECT g.game_id, s.guest_id, ?, ?, ?, ?, ?, ? FROM games g
                JOIN room_seats s ON s.room_id=g.room_id AND s.seat=?
                JOIN guest_sessions a ON a.guest_id=s.guest_id AND a.revoked_at IS NULL AND a.is_system_account=0
                WHERE g.game_id=? AND g.state_revision>=? AND s.guest_id=? AND NOT EXISTS (
                    SELECT 1 FROM room_codex_seats bot WHERE bot.room_id=s.room_id AND bot.seat=s.seat
                )
                ON CONFLICT(game_id, command_sequence) DO NOTHING
            """, (
                (row.command_sequence, row.state_revision, row.turn_sequence, row.action, row.elapsed_ms,
                 row.origin, row.seat, row.game_id, row.state_revision, guest_id) for guest_id, row in samples
            ))

    async def _persist(self) -> None:
        while True:
            batch = [await self._samples.get()]
            while not self._samples.empty() and len(batch) < 64:
                batch.append(self._samples.get_nowait())
            try:
                await asyncio.to_thread(self._save, batch)
            except Exception:
                LOG.warning("Private game response times could not be saved", exc_info=True)
            finally:
                for _ in batch:
                    self._samples.task_done()

    async def close(self) -> None:
        self._closed = True
        if self._worker is not None:
            await self._samples.join()
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
            self._worker = None


def response_time_games(store: ServerStore, guest_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        rows = connection.execute("WITH own_matches AS (" + _HUMAN_MATCHES + """)
            SELECT g.game_id AS id, g.status, g.updated_at, COUNT(t.command_sequence) AS sampled_actions
            FROM own_matches g LEFT JOIN game_response_times t
                ON t.game_id=g.game_id AND t.guest_id=:guest AND t.state_revision<=g.state_revision
            GROUP BY g.game_id
            ORDER BY g.updated_at DESC, g.game_id LIMIT 24
        """, {"guest": guest_id})
        return [dict(row) for row in rows]


def _turn_breakdown(
    connection: sqlite3.Connection, game_id: str, guest_id: str, revision: int, before_turn: int | None,
) -> tuple[list[dict[str, Any]], int | None]:
    rows = connection.execute("""
        WITH eligible AS (
            SELECT turn_sequence, action, elapsed_ms, origin FROM game_response_times
            WHERE game_id=? AND guest_id=? AND state_revision<=? AND (? IS NULL OR turn_sequence<?)
        ), recent AS (
            SELECT DISTINCT turn_sequence FROM eligible ORDER BY turn_sequence DESC LIMIT ?
        )
        SELECT t.turn_sequence, t.action, COUNT(*) AS count, SUM(t.elapsed_ms) AS total_ms,
               MAX(t.elapsed_ms) AS longest_ms,
               SUM(t.origin='resumed') AS resumed, SUM(t.origin='recovered') AS recovered
        FROM eligible t JOIN recent r ON r.turn_sequence=t.turn_sequence
        GROUP BY t.turn_sequence, t.action ORDER BY t.turn_sequence DESC, total_ms DESC, t.action
    """, (game_id, guest_id, revision, before_turn, before_turn, _TURNS_PER_PAGE + 1))
    turns: dict[int, dict[str, Any]] = {}
    for row in rows:
        turn = row["turn_sequence"]
        if turn not in turns and len(turns) == _TURNS_PER_PAGE:
            return list(turns.values()), next(reversed(turns))
        summary = turns.setdefault(turn, {"turn": turn, "total_ms": 0, "actions": []})
        summary["total_ms"] += row["total_ms"]
        summary["actions"].append({
            key: row[key] for key in ("action", "count", "total_ms", "longest_ms", "resumed", "recovered")
        })
    return list(turns.values()), None


def response_time_breakdown(
    store: ServerStore, guest_id: str, game_id: str, *, before_turn: int | None = None,
) -> dict[str, Any]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        match = connection.execute(_HUMAN_MATCHES + " AND g.game_id=:game",
                                   {"guest": guest_id, "game": game_id}).fetchone()
        if match is None:
            raise StoreNotFound("Match not found.")
        turns, next_turn = _turn_breakdown(connection, game_id, guest_id, match["state_revision"], before_turn)
        return {"turns": turns, "next_before_turn": next_turn}
