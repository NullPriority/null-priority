"""Background analysis and durable per-seat profile totals for complete games."""

from __future__ import annotations

import asyncio
from contextlib import closing, suppress
from dataclasses import dataclass
import json
import logging
from math import isqrt
from pathlib import Path
import sqlite3
from threading import Event
from typing import Any

from .match_profile_metrics import PROFILE_METRICS_VERSION, PROFILE_METRIC_KEYS, reduce_game_metrics


_LOG = logging.getLogger(__name__)
_BATCH_SIZE = 6
_RETRY_SECONDS = 2
_RECORD_FILES = ("manifest.json", "checkpoint.json", "events.jsonl", "commands.jsonl")
_KEYS = frozenset(PROFILE_METRIC_KEYS)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS profile_game_metrics (
    game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
    state_revision INTEGER NOT NULL CHECK (state_revision >= 0),
    metrics_version INTEGER NOT NULL CHECK (metrics_version > 0),
    seat TEXT NOT NULL,
    metrics_json TEXT CHECK (
        metrics_json IS NULL OR (json_valid(metrics_json) AND json_type(metrics_json) = 'object')
    ),
    xp INTEGER NOT NULL CHECK (xp BETWEEN 0 AND 100),
    CHECK (metrics_json IS NOT NULL OR xp = 0),
    PRIMARY KEY (game_id, state_revision, metrics_version, seat)
)
"""


@dataclass(frozen=True, slots=True)
class _Job:
    game_id: str
    room_id: str
    state_revision: int
    record_path: str


def _metrics(value: Any) -> dict[str, int] | None:
    if (
        not isinstance(value, dict) or not value or not value.keys() <= _KEYS
        or any(type(amount) is not int or amount < 0 for amount in value.values())
    ):
        return None
    return value


def _parse_totals(value: str | None) -> dict[str, int] | None:
    if value is None:
        return None
    try:
        return _metrics(json.loads(value))
    except (TypeError, ValueError, RecursionError):
        return None


def _game_xp(metrics: dict[str, int]) -> int:
    turns = metrics.get("turns_played", 0)
    if turns == 0:
        return 0
    return min(100, (
        30
        + min(30, turns * 3)
        + min(20, metrics.get("spells_cast", 0) * 2)
        + min(10, metrics.get("damage_dealt", 0) // 3)
        + min(10, metrics.get("tokens_created", 0))
    ))


def _progression(xp: int) -> dict[str, int]:
    level = (1 + isqrt(1 + 8 * (xp // 100))) // 2
    return {
        "level": level,
        "xp": xp,
        "level_start_xp": 50 * level * (level - 1),
        "next_level_xp": 50 * level * (level + 1),
    }


class ProfileMetrics:
    """One off-loop worker and a SQLite-only profile read side."""

    def __init__(self, database: Path, record_root: Path) -> None:
        self.database = Path(database).resolve()
        self.record_root = Path(record_root).resolve()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._stopping = Event()
        with closing(self._connection()) as connection:
            connection.execute(_SCHEMA)

    def _connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.row_factory = sqlite3.Row
            return connection
        except BaseException:
            connection.close()
            raise

    def start(self) -> None:
        if self._stopping.is_set() or self._task is not None:
            return
        self._loop = asyncio.get_running_loop()
        self._wake.set()
        self._task = self._loop.create_task(self._run(), name="profile-metrics")

    def notify_completed(self) -> None:
        """Wake the worker after commit without opening SQLite or reading a record."""
        loop = self._loop
        if loop is not None and not self._stopping.is_set():
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(self._wake.set)

    async def close(self) -> None:
        self._stopping.set()
        self._wake.set()
        if self._task is not None:
            await self._task

    async def _run(self) -> None:
        while not self._stopping.is_set():
            await self._wake.wait()
            self._wake.clear()
            while not self._stopping.is_set():
                try:
                    count = await asyncio.to_thread(self._process_batch)
                except (OSError, sqlite3.Error):
                    _LOG.warning("Background profile metrics are temporarily unavailable")
                    await asyncio.sleep(_RETRY_SECONDS)
                    self._wake.set()
                    break
                if count == 0:
                    break
                await asyncio.sleep(0)

    def _jobs(self) -> list[_Job]:
        with closing(self._connection()) as connection:
            rows = connection.execute(
                """
                SELECT g.game_id, g.room_id, g.state_revision, g.record_path
                FROM games g
                WHERE g.status = 'complete'
                  AND EXISTS (
                      SELECT 1 FROM room_seats s WHERE s.room_id = g.room_id AND s.guest_id IS NOT NULL
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM profile_game_metrics p
                      WHERE p.game_id = g.game_id AND p.state_revision = g.state_revision
                        AND p.metrics_version = ?
                  )
                ORDER BY g.updated_at, g.game_id LIMIT ?
                """,
                (PROFILE_METRICS_VERSION, _BATCH_SIZE),
            )
            return [_Job(**dict(row)) for row in rows]

    def _read_record(self, job: _Job) -> dict[str, dict[str, int]] | None:
        try:
            candidate = Path(job.record_path)
            record = candidate.resolve(strict=True)
            if (
                not candidate.is_absolute() or record.parent != self.record_root or record.name != job.game_id
                or not record.is_dir() or any(
                    (record / name).resolve(strict=True) != record / name for name in _RECORD_FILES
                )
            ):
                return None
        except (OSError, RuntimeError, ValueError):
            return None
        return reduce_game_metrics(record, expected_game_id=job.game_id, expected_state_revision=job.state_revision)

    def _process_batch(self) -> int:
        jobs = self._jobs()
        for job in jobs:
            if self._stopping.is_set():
                break
            # Neither the record read nor its reduction holds a DB connection.
            result = self._read_record(job)
            self._commit(job, result)
        return len(jobs)

    def _commit(self, job: _Job, result: dict[str, dict[str, int]] | None) -> None:
        with closing(self._connection()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            seats = connection.execute(
                """
                SELECT s.seat FROM games g JOIN room_seats s ON s.room_id = g.room_id
                WHERE g.game_id = ? AND g.room_id = ? AND g.state_revision = ?
                  AND g.record_path = ? AND g.status = 'complete' AND s.guest_id IS NOT NULL
                ORDER BY s.seat
                """,
                (job.game_id, job.room_id, job.state_revision, job.record_path),
            ).fetchall()
            if not seats:
                return
            roster = [row["seat"] for row in seats]
            complete = (
                isinstance(result, dict) and set(result) == set(roster)
                and all(_metrics(metrics) is not None for metrics in result.values())
            )
            rows = []
            for seat in roster:
                metrics = result[seat] if complete else None
                encoded = json.dumps(metrics, separators=(",", ":"), sort_keys=True) if metrics is not None else None
                rows.append((job.game_id, job.state_revision, PROFILE_METRICS_VERSION, seat,
                             encoded, _game_xp(metrics) if metrics is not None else 0))
            connection.executemany(
                """
                INSERT INTO profile_game_metrics(game_id, state_revision, metrics_version, seat, metrics_json, xp)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, state_revision, metrics_version, seat) DO UPDATE SET
                    metrics_json = excluded.metrics_json, xp = excluded.xp
                WHERE profile_game_metrics.metrics_json IS NULL AND excluded.metrics_json IS NOT NULL
                """,
                rows,
            )

    def activity(self, guest_id: str) -> dict[str, Any]:
        """Read only the authenticated owner's current-revision completed seats."""
        totals: dict[str, int] | None = None
        analyzed = pending = unavailable = xp = 0
        with closing(self._connection()) as connection:
            rows = connection.execute(
                """
                SELECT p.game_id AS analyzed_game, p.metrics_json, p.xp
                FROM room_seats s JOIN games g ON g.room_id = s.room_id
                LEFT JOIN profile_game_metrics p
                    ON p.game_id = g.game_id AND p.state_revision = g.state_revision
                    AND p.metrics_version = ? AND p.seat = s.seat
                WHERE s.guest_id = ? AND g.status = 'complete'
                """,
                (PROFILE_METRICS_VERSION, guest_id),
            )
            for row in rows:
                if row["analyzed_game"] is None:
                    pending += 1
                    continue
                metrics = _parse_totals(row["metrics_json"])
                if metrics is None:
                    unavailable += 1
                    continue
                analyzed += 1
                xp += row["xp"]
                totals = metrics if totals is None else {
                    key: amount + metrics[key] for key, amount in totals.items() if key in metrics
                }
        return {
            "totals": totals or {},
            "analyzed_games": analyzed,
            "pending_games": pending,
            "unavailable_games": unavailable,
            "progression": _progression(xp),
        }
