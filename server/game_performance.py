from __future__ import annotations

"""Bounded operator diagnostics on a database independent of match persistence."""

import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
import sqlite3
import zlib

from quorune.game_performance import GameStackSampler

from .store import ServerStore, StoreNotFound


_LOG = logging.getLogger(__name__)
_GAME_LIMIT = 4096
_TOTAL_LIMIT = 60_000
_PAGE_SIZE = 80


class GamePerformance:
    def __init__(self, store: ServerStore) -> None:
        self.store = store
        self.database = Path(store.path).with_name("game-performance.sqlite3")
        self.sampler: GameStackSampler | None = GameStackSampler()
        self._pending: asyncio.Queue[tuple[str, int, int, dict]] = asyncio.Queue(maxsize=1024)
        self._worker: asyncio.Task[None] | None = None
        self._closed = False
        self._dropped = 0
        try:
            self._initialize()
        except (OSError, sqlite3.Error) as exc:
            self.sampler = None
            _LOG.warning("Game performance storage is unavailable: %s", type(exc).__name__)

    def _initialize(self) -> None:
        with closing(self._connection()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS game_work (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    turn INTEGER NOT NULL,
                    revision INTEGER NOT NULL,
                    payload BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS game_work_game ON game_work(game_id,id DESC);
            """)

    def _connection(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database, timeout=1)
        db.row_factory = sqlite3.Row
        return db

    def observe(self, game: str, turn: int, revision: int, payload: dict) -> None:
        if self._closed or self.sampler is None:
            return
        if self._worker is None:
            self._worker = asyncio.create_task(self._write_batches(), name="game-performance")
        try:
            self._pending.put_nowait((game, turn, revision, payload))
        except asyncio.QueueFull:
            self._dropped += 1
            if self._dropped == 1 or self._dropped % 100 == 0:
                _LOG.warning("Game performance queue dropped %d diagnostic samples", self._dropped)

    async def _write_batches(self) -> None:
        while True:
            first = await self._pending.get()
            await asyncio.sleep(0.25)
            batch = [first]
            while not self._pending.empty() and len(batch) < 128:
                batch.append(self._pending.get_nowait())
            try:
                await asyncio.to_thread(self._write, batch)
            except (OSError, sqlite3.Error) as exc:
                _LOG.warning("Game performance batch could not be saved: %s", type(exc).__name__)
            finally:
                for _ in batch:
                    self._pending.task_done()

    def _write(self, rows: list[tuple[str, int, int, dict]]) -> None:
        with closing(self._connection()) as db, db:
            db.executemany("INSERT INTO game_work(game_id,turn,revision,payload) VALUES (?,?,?,?)", (
                (game, turn, revision, zlib.compress(json.dumps(payload, separators=(",", ":")).encode(), 1))
                for game, turn, revision, payload in rows
            ))
            for game in {row[0] for row in rows}:
                db.execute("""DELETE FROM game_work WHERE game_id=? AND id <= (
                    SELECT id FROM game_work WHERE game_id=? ORDER BY id DESC LIMIT 1 OFFSET ?
                )""", (game, game, _GAME_LIMIT))
            db.execute("DELETE FROM game_work WHERE id <= (SELECT max(id) - ? FROM game_work)", (_TOTAL_LIMIT,))

    def games(self) -> list[dict]:
        with self.store._connection() as db:
            games = [dict(row) for row in db.execute("""
                SELECT game_id AS id, status, created_at, updated_at FROM games
                ORDER BY updated_at DESC, game_id LIMIT 60
            """)]
        if not games:
            return games
        placeholders = ",".join("?" for _ in games)
        with closing(self._connection()) as db:
            counts = dict(db.execute(f"""
                SELECT game_id, count(*) FROM game_work WHERE game_id IN ({placeholders}) GROUP BY game_id
            """, [row["id"] for row in games]))
        for game in games:
            game["recorded"] = counts.get(game["id"], 0)
        return games

    def details(self, game: str, before: int | None) -> dict:
        with self.store._connection() as db:
            if db.execute("SELECT 1 FROM games WHERE game_id=?", (game,)).fetchone() is None:
                raise StoreNotFound("Match not found.")
        with closing(self._connection()) as db:
            rows = db.execute("""
                SELECT id, turn, revision, payload FROM game_work
                WHERE game_id=? AND id<? ORDER BY id DESC LIMIT ?
            """, (game, before if before is not None else 2**63 - 1, _PAGE_SIZE + 1)).fetchall()
        events = [{"id": row["id"], "turn": row["turn"], "revision": row["revision"],
                   **json.loads(zlib.decompress(row["payload"]))} for row in rows[:_PAGE_SIZE]]
        return {"events": events, "next_before": events[-1]["id"] if len(rows) > _PAGE_SIZE else None}

    async def close(self) -> None:
        self._closed = True
        if self.sampler is not None:
            self.sampler.close()
        if self._worker is not None:
            await self._pending.join()
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
