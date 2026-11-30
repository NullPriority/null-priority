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
from typing import Any, TypedDict

from .match_profile_metrics import PROFILE_METRICS_VERSION, PROFILE_METRIC_KEYS, reduce_game_metrics
from .practice import initialize_practice
from .store import StoreNotFound


_LOG = logging.getLogger(__name__)
_BATCH_SIZE = 6
_RETRY_SECONDS = 2
_CONTENT_CHECK_SECONDS = 30
_CONTENT_CHECK_BATCH = 24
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
    record_stamp TEXT,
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
    record_stamp: str | None = None


class DeckPerformance(TypedDict):
    totals: dict[str, int]
    analyzed_games: int
    pending_games: int
    unavailable_games: int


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
        self._audit_after = ""
        with closing(self._connection()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            initialize_practice(connection)
            connection.execute(_SCHEMA)
            if not any(row["name"] == "record_stamp"
                       for row in connection.execute("PRAGMA table_info(profile_game_metrics)")):
                connection.execute("ALTER TABLE profile_game_metrics ADD COLUMN record_stamp TEXT")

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
        loop = asyncio.get_running_loop()
        audit_due = loop.time()
        while not self._stopping.is_set():
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=max(0, audit_due - loop.time()))
            self._wake.clear()
            try:
                while not self._stopping.is_set() and await asyncio.to_thread(self._process_batch):
                    await asyncio.sleep(0)
                if not self._stopping.is_set() and loop.time() >= audit_due:
                    await asyncio.to_thread(self._audit_batch)
                    audit_due = loop.time() + _CONTENT_CHECK_SECONDS
            except (OSError, sqlite3.Error):
                _LOG.warning("Background profile metrics are temporarily unavailable")
                await asyncio.sleep(_RETRY_SECONDS)
                self._wake.set()

    def _jobs(self) -> list[_Job]:
        with closing(self._connection()) as connection:
            rows = connection.execute(
                """
                SELECT g.game_id, g.room_id, g.state_revision, g.record_path
                FROM games g
                WHERE g.status = 'complete'
                  AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
                  AND EXISTS (
                      SELECT 1 FROM room_seats s WHERE s.room_id = g.room_id AND s.guest_id IS NOT NULL
                        AND NOT EXISTS (
                            SELECT 1 FROM profile_game_metrics p
                            WHERE p.game_id = g.game_id AND p.state_revision = g.state_revision
                              AND p.metrics_version = ? AND p.seat = s.seat
                        )
                  )
                ORDER BY g.updated_at, g.game_id LIMIT ?
                """,
                (PROFILE_METRICS_VERSION, _BATCH_SIZE),
            )
            return [_Job(**dict(row)) for row in rows]

    def _record_directory(self, job: _Job) -> Path | None:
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
        return record

    def _record_stamp(self, job: _Job) -> str:
        # The writer publishes a new manifest after the other record files.
        # File identities are a cheap trigger for a fresh validated reduction.
        record = self._record_directory(job)
        if record is None:
            return "unavailable"
        try:
            stats = [(record / name).stat() for name in _RECORD_FILES]
        except OSError:
            return "unavailable"
        return json.dumps([
            [file.st_size, file.st_mtime_ns, file.st_ctime_ns, file.st_ino] for file in stats
        ], separators=(",", ":"))

    def _read_record(self, job: _Job) -> dict[str, dict[str, int]] | None:
        record = self._record_directory(job)
        if record is None:
            return None
        return reduce_game_metrics(record, expected_game_id=job.game_id, expected_state_revision=job.state_revision)

    def _audit_batch(self) -> None:
        with closing(self._connection()) as db:
            rows = db.execute(
                """
                SELECT g.game_id, g.room_id, g.state_revision, g.record_path,
                    (SELECT MIN(p.record_stamp) FROM profile_game_metrics p
                     WHERE p.game_id = g.game_id AND p.state_revision = g.state_revision
                       AND p.metrics_version = ?) AS record_stamp
                FROM games g
                WHERE g.status = 'complete' AND g.game_id > ?
                  AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
                  AND EXISTS (
                    SELECT 1 FROM room_seats s WHERE s.room_id = g.room_id AND s.guest_id IS NOT NULL
                  )
                ORDER BY g.game_id LIMIT ?
                """,
                (PROFILE_METRICS_VERSION, self._audit_after, _CONTENT_CHECK_BATCH),
            ).fetchall()
        for row in rows:
            if self._stopping.is_set():
                return
            job = _Job(**dict(row))
            stamp = self._record_stamp(job)
            if stamp != job.record_stamp:
                self._inspect(job, stamp)
        self._audit_after = rows[-1]["game_id"] if len(rows) == _CONTENT_CHECK_BATCH else ""

    def _inspect(self, job: _Job, stamp: str) -> bool:
        result = self._read_record(job)
        if self._record_stamp(job) != stamp:
            return False
        self._commit(job, result, stamp=stamp)
        return True

    def _process_batch(self) -> int:
        jobs = self._jobs()
        for job in jobs:
            if self._stopping.is_set():
                break
            # Neither the record read nor its reduction holds a DB connection.
            if not self._inspect(job, self._record_stamp(job)):
                # A changing record is retried on the next bounded background check.
                return 0
        return len(jobs)

    def _commit(
        self, job: _Job, result: dict[str, dict[str, int]] | None, *, stamp: str | None = None,
    ) -> None:
        if stamp is None:
            stamp = self._record_stamp(job)
        with closing(self._connection()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            seats = connection.execute(
                """
                SELECT s.seat FROM games g JOIN room_seats s ON s.room_id = g.room_id
                WHERE g.game_id = ? AND g.room_id = ? AND g.state_revision = ?
                  AND g.record_path = ? AND g.status = 'complete' AND s.guest_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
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
                             encoded, _game_xp(metrics) if metrics is not None else 0, stamp))
            connection.executemany(
                """
                INSERT INTO profile_game_metrics(
                    game_id, state_revision, metrics_version, seat, metrics_json, xp, record_stamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, state_revision, metrics_version, seat) DO UPDATE SET
                    metrics_json = excluded.metrics_json, xp = excluded.xp, record_stamp = excluded.record_stamp
                WHERE profile_game_metrics.record_stamp IS NOT excluded.record_stamp
                   OR (profile_game_metrics.metrics_json IS NULL AND excluded.metrics_json IS NOT NULL)
                """,
                rows,
            )

    def deck_performance(self, guest_id: str, deck_id: str) -> DeckPerformance:
        """Read only this owner's completed seats with the same recorded Commander list."""
        with closing(self._connection()) as connection:
            # Authorize the exact saved revision and read its results in one SQLite snapshot.
            connection.execute("BEGIN")
            deck = connection.execute(
                """SELECT deck_list_fingerprint FROM decks
                   WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
                (deck_id, guest_id),
            ).fetchone()
            if deck is None:
                raise StoreNotFound("Saved deck not found")
            activity, _xp = self._activity(connection, guest_id, deck["deck_list_fingerprint"])
        return activity

    def activity(self, guest_id: str) -> dict[str, Any]:
        """Read only the authenticated owner's current-revision completed seats."""
        with closing(self._connection()) as connection:
            activity, xp = self._activity(connection, guest_id)
        return {**activity, "progression": _progression(xp)}

    @staticmethod
    def _activity(
        connection: sqlite3.Connection, guest_id: str, deck_fingerprint: str | None = None,
    ) -> tuple[DeckPerformance, int]:
        totals: dict[str, int] | None = None
        analyzed = pending = unavailable = xp = 0
        rows = connection.execute(
            """
            SELECT p.game_id AS analyzed_game, p.metrics_json, p.xp
            FROM room_seats s JOIN games g ON g.room_id = s.room_id
            LEFT JOIN profile_game_metrics p
                ON p.game_id = g.game_id AND p.state_revision = g.state_revision
                AND p.metrics_version = ? AND p.seat = s.seat
            WHERE s.guest_id = ? AND g.status = 'complete'
              AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
              AND (? IS NULL OR EXISTS (
                SELECT 1 FROM decks played
                WHERE played.deck_id = s.deck_id AND played.owner_guest_id = s.guest_id
                  AND played.deck_list_fingerprint = ?
              ))
            """,
            (PROFILE_METRICS_VERSION, guest_id, deck_fingerprint, deck_fingerprint),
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
        }, xp
