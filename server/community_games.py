from __future__ import annotations

"""Only game-level history fields leave the private record directory."""

from collections.abc import Callable
from functools import cache
from hashlib import file_digest
import json
import logging
from pathlib import Path
import sqlite3
from threading import Lock
from typing import TYPE_CHECKING, Any, Iterable

from quorune import record_trust
from quorune.record import ENGINE_VERSION
from quorune.record_checkpoint import RECORD_SCHEMA_VERSION
from quorune.record_trust import RecordRulesMismatch, verify_record_build
from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.evidence import DEFAULT_CAPABILITY_EVIDENCE, _capability_validation_snapshot

if TYPE_CHECKING:
    from .store import ServerStore


class _RuntimeTrustCache:
    """Share verified runtime provenance while its authority files match exactly."""

    def __init__(self, paths: tuple[Path, ...]) -> None:
        self._paths = paths
        self._lock = Lock()
        self._snapshot: tuple[tuple[str, ...], dict[str, Any]] | None = None

    def _authority_digests(self) -> tuple[str, ...]:
        digests = []
        for path in self._paths:
            with path.open("rb") as authority:
                digests.append(file_digest(authority, "sha256").hexdigest())
        return tuple(digests)

    def get(self) -> dict[str, Any]:
        # Warm readers can check the files in parallel against the published snapshot.
        snapshot = self._snapshot
        if snapshot is not None and self._authority_digests() == snapshot[0] and self._snapshot is snapshot:
            return snapshot[1]
        with self._lock:
            key = self._authority_digests()
            if self._snapshot is not None and self._snapshot[0] == key:
                return self._snapshot[1]
            with _capability_validation_snapshot():
                trust = record_trust.runtime_trust_provenance()
            if self._authority_digests() != key:
                raise ValueError("Runtime trust changed during the game availability check.")
            self._snapshot = (key, trust)
            return trust


_GAME_OPEN_TRUST = _RuntimeTrustCache((DEFAULT_CAPABILITY_REGISTRY, DEFAULT_CAPABILITY_EVIDENCE))


def warm_game_list_availability(store: ServerStore) -> None:
    """Prepare list provenance for existing libraries without reading saved games."""
    try:
        with store._connection() as connection:
            has_records = connection.execute("SELECT 1 FROM games LIMIT 1").fetchone() is not None
        if has_records:
            _GAME_OPEN_TRUST.get()
    except (OSError, sqlite3.Error, TypeError, ValueError):
        logging.getLogger(__name__).debug("Could not warm game list availability", exc_info=True)


def current_runtime_capability_fingerprints() -> tuple[str, str | None]:
    """Read the fingerprints from the runtime build's content-verified provenance."""
    trust = _GAME_OPEN_TRUST.get()
    return trust["capability_registry_fingerprint"], trust["capability_evidence_fingerprint"]


def verify_saved_game_build(
    manifest: Any, read_trust: Callable[[], dict[str, Any]] | None = None,
) -> None:
    """Validate a saved manifest with the current, content-bound runtime provenance."""
    current_trust = None
    if (isinstance(manifest, dict) and manifest.get("engine_version") == ENGINE_VERSION
            and isinstance(manifest.get("runtime_trust"), dict)):
        current_trust = (read_trust or _GAME_OPEN_TRUST.get)()
    verify_record_build(manifest, record_schema=RECORD_SCHEMA_VERSION, engine_version=ENGINE_VERSION,
                        current_runtime_trust=current_trust)


def _game_open_block(
    record_root: Path, game_id: str, read_trust: Callable[[], dict[str, Any]],
) -> str | None:
    path = record_root / game_id / "manifest.json"
    try:
        if not path.resolve().is_relative_to(record_root.resolve()):
            return "saved_game_unavailable"
        from .json_io import read_json
        manifest = read_json(path)
        verify_saved_game_build(manifest, read_trust)
        if manifest.get("game_id") != game_id:
            return "saved_game_unavailable"
    except RecordRulesMismatch:
        return "game_rules_build_required"
    except (OSError, TypeError, ValueError):
        return "saved_game_unavailable"
    return None


def describe_game_open_status(games: Iterable[dict[str, Any]], record_root: Path) -> list[dict[str, Any]]:
    """Add read-only build availability without loading or resuming a match."""
    result = []
    read_trust = cache(_GAME_OPEN_TRUST.get)
    for game in games:
        if not game.get("delayed_watch") and (block := _game_open_block(record_root, game["game_id"], read_trust)):
            game = {**game, "open_block": block}
            for action in ("can_rejoin", "can_watch", "can_open"):
                if action in game:
                    game[action] = False
        result.append(game)
    return result


_DELAY_JOINS = """
    LEFT JOIN room_spectator_delay delay ON delay.room_id = r.room_id AND r.visibility = 'public'
    LEFT JOIN spectator_delay_terminal_release release
      ON release.game_id = g.game_id AND release.state_revision = g.state_revision
        AND g.status IN ('complete', 'aborted')
"""


def _discovery_row(row: sqlite3.Row) -> dict[str, Any]:
    game = dict(row)
    seconds = game.pop("spectator_delay_seconds")
    if seconds is not None:
        game["spectator_delay_seconds"] = int(seconds)
    if game["status"] == "waiting":
        game["delayed_watch"] = True
    return game


def public_game_rows(connection: sqlite3.Connection, game_id: str | None, viewer_id: str | None) -> list[dict[str, Any]]:
    rows = connection.execute("""
        WITH scoped AS (
            SELECT g.game_id, g.created_at, g.updated_at, g.status, r.format_profile, r.seat_count, r.visibility,
                   CASE WHEN r.visibility = 'public' AND host.is_system_account = 0 THEN host.display_name ELSE '' END AS host,
                   CASE WHEN r.owner_guest_id = viewer.guest_id
                       OR (viewer.spectator = 0 AND seat.seat IS NOT NULL) THEN 1 ELSE 0 END AS can_rejoin,
                   delay.delay_seconds AS spectator_delay_seconds, release.game_id IS NULL AS unreleased
            FROM games g JOIN rooms r ON r.room_id = g.room_id
            JOIN guest_sessions host ON host.guest_id = r.owner_guest_id
            LEFT JOIN room_members viewer ON viewer.room_id = g.room_id AND viewer.guest_id = ?
            LEFT JOIN room_seats seat ON seat.room_id = g.room_id AND seat.guest_id = viewer.guest_id
    """ + _DELAY_JOINS + """
            WHERE (? IS NULL OR g.game_id = ?)
              AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
        ), held AS (
            SELECT *, spectator_delay_seconds IS NOT NULL AND unreleased AND NOT can_rejoin AS hold
            FROM scoped
        )
        SELECT game_id, created_at, CASE WHEN hold THEN 'waiting' ELSE status END AS status,
               format_profile, seat_count, visibility, host, can_rejoin, spectator_delay_seconds
        FROM held WHERE status IN ('active', 'paused') OR hold
        ORDER BY CASE WHEN hold THEN created_at ELSE updated_at END DESC, game_id LIMIT 30
    """, (viewer_id, game_id, game_id)).fetchall()
    return [{**_discovery_row(row), "can_rejoin": bool(row["can_rejoin"])} for row in rows]


def recent_game_rows(
    connection: sqlite3.Connection, guest_id: str, approved_spectator_ids: set[str],
) -> list[dict[str, Any]]:
    from .practice import TUTORIAL_RECIPES

    rows = connection.execute("""
        WITH scoped AS (
            SELECT g.game_id, g.room_id, g.status, g.created_at, g.updated_at, r.format_profile,
                   delay.delay_seconds AS spectator_delay_seconds,
                   delay.delay_seconds IS NOT NULL AND release.game_id IS NULL AND m.spectator = 1
                       AND r.owner_guest_id != m.guest_id AS hold
            FROM games g JOIN rooms r ON r.room_id = g.room_id
            JOIN room_members m ON m.room_id = g.room_id AND m.guest_id = ?
            LEFT JOIN room_seats s ON s.room_id = g.room_id AND s.guest_id = m.guest_id
    """ + _DELAY_JOINS + """
            WHERE NOT EXISTS (
                SELECT 1 FROM practice_rooms p JOIN practice_setups setup ON setup.setup_id = p.setup_id
                WHERE p.room_id = g.room_id AND setup.opponent_recipe IN (SELECT value FROM json_each(?))
            )
            AND ((m.spectator = 0 AND s.seat IS NOT NULL) OR (m.spectator = 1 AND (
                r.visibility = 'public' OR r.owner_guest_id = m.guest_id OR g.game_id IN (SELECT value FROM json_each(?))
            )))
        )
        SELECT game_id, room_id, CASE WHEN hold THEN 'waiting' ELSE status END AS status,
               created_at, format_profile, spectator_delay_seconds
        FROM scoped ORDER BY CASE WHEN hold THEN created_at ELSE updated_at END DESC, game_id LIMIT 12
    """, (guest_id, json.dumps(TUTORIAL_RECIPES), json.dumps(sorted(approved_spectator_ids)))).fetchall()
    return [_discovery_row(row) for row in rows]


def pending_profile_outcomes(connection: sqlite3.Connection, guest_id: str, retry_before: str) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT g.game_id, g.state_revision, g.record_path
        FROM room_seats s JOIN games g ON g.room_id = s.room_id
        LEFT JOIN profile_game_outcomes o ON o.game_id = g.game_id AND o.state_revision = g.state_revision
        WHERE s.guest_id = ? AND g.status = 'complete'
          AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
          AND (o.game_id IS NULL OR (o.outcome IS NULL AND o.checked_at <= ?))
        ORDER BY (o.game_id IS NULL) DESC, g.updated_at DESC, g.game_id
        LIMIT 16
        """,
        (guest_id, retry_before),
    ).fetchall()


def save_profile_outcomes(
    connection: sqlite3.Connection,
    outcomes: Iterable[tuple[str | None, str, str, int]],
) -> None:
    connection.executemany(
        """
        INSERT INTO profile_game_outcomes (game_id, state_revision, outcome, checked_at)
        SELECT game_id, state_revision, ?, ?
        FROM games WHERE game_id = ? AND state_revision = ? AND status = 'complete'
          AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = games.room_id)
        ON CONFLICT(game_id) DO UPDATE SET
            state_revision = excluded.state_revision,
            outcome = excluded.outcome,
            checked_at = excluded.checked_at
        WHERE profile_game_outcomes.state_revision != excluded.state_revision
           OR profile_game_outcomes.outcome IS NULL
        """,
        outcomes,
    )


def profile_game_history(connection: sqlite3.Connection, guest_id: str) -> dict[str, Any]:
    entries = connection.execute(
        """
        SELECT g.game_id, g.room_id, g.status, g.created_at, r.format_profile, s.seat,
               d.deck_id, d.name AS deck_name,
               CASE WHEN json_valid(d.definition_json) THEN
                        json_extract(d.definition_json, '$.commanders') END AS commanders_json,
               CASE WHEN r.status != 'open' THEN (
                   SELECT COUNT(*) FROM room_seats occupied
                   WHERE occupied.room_id = g.room_id AND occupied.guest_id IS NOT NULL
               ) END AS player_count,
               CASE WHEN g.status = 'complete' THEN o.outcome END AS outcome,
               EXISTS(SELECT 1 FROM room_members m WHERE m.room_id = g.room_id
                      AND m.guest_id = s.guest_id) AS can_open
        FROM room_seats s JOIN games g ON g.room_id = s.room_id
        JOIN rooms r ON r.room_id = g.room_id
        LEFT JOIN decks d ON d.deck_id = s.deck_id AND d.owner_guest_id = s.guest_id
        LEFT JOIN profile_game_outcomes o ON o.game_id = g.game_id AND o.state_revision = g.state_revision
        WHERE s.guest_id = ?
          AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
        ORDER BY g.updated_at DESC, g.game_id LIMIT 12
        """,
        (guest_id,),
    ).fetchall()
    games = []
    stats = {"games": len(entries), "wins": 0, "losses": 0, "draws": 0}
    for row in entries:
        outcome = row["outcome"]
        if outcome in ("A", "B", "C", "D"):
            outcome = "win" if outcome == row["seat"] else "loss"
        if outcome is not None:
            stats[outcome + ("es" if outcome == "loss" else "s")] += 1
        games.append({
            "game_id": row["game_id"],
            "room_id": row["room_id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "format_profile": row["format_profile"],
            "player_count": row["player_count"] if row["player_count"] in (2, 3, 4) else None,
            "deck": _profile_deck(row),
            "seat": row["seat"],
            "can_open": bool(row["can_open"]),
            "outcome": outcome,
        })
    return {"games": games, "stats": stats, "lifetime": _lifetime_outcomes(connection, guest_id)}


def _profile_deck(row: sqlite3.Row) -> dict[str, Any] | None:
    if row["deck_id"] is None:
        return None
    try:
        commanders = json.loads(row["commanders_json"] or "[]")
    except (TypeError, ValueError):
        commanders = []
    return {
        "id": row["deck_id"],
        "name": row["deck_name"],
        "commanders": [name for name in commanders if isinstance(name, str)] if isinstance(commanders, list) else [],
    }


def _lifetime_outcomes(connection: sqlite3.Connection, guest_id: str) -> dict[str, int]:
    row = connection.execute(
        """
        SELECT COUNT(*) FILTER (WHERE g.status = 'complete' AND o.outcome = s.seat) AS wins,
               COUNT(*) FILTER (WHERE g.status = 'complete' AND o.outcome NOT IN (s.seat, 'draw')) AS losses,
               COUNT(*) FILTER (WHERE g.status = 'complete' AND o.outcome = 'draw') AS draws,
               COUNT(*) FILTER (WHERE g.status = 'complete' AND o.game_id IS NULL) AS pending,
               COUNT(*) FILTER (WHERE g.status = 'complete' AND o.game_id IS NOT NULL AND o.outcome IS NULL) AS unavailable,
               COUNT(*) FILTER (WHERE g.status = 'aborted') AS aborted,
               COUNT(*) FILTER (WHERE g.status IN ('active', 'paused')) AS unfinished
        FROM room_seats s JOIN games g ON g.room_id = s.room_id
        LEFT JOIN profile_game_outcomes o ON o.game_id = g.game_id AND o.state_revision = g.state_revision
        WHERE s.guest_id = ?
          AND NOT EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = g.room_id)
        """,
        (guest_id,),
    ).fetchone()
    return {**dict(row), "completed": row["wins"] + row["losses"] + row["draws"]}


def read_profile_outcome(row: sqlite3.Row, record_root: Path) -> str | None:
    try:
        path = (Path(row["record_path"]) / "manifest.json").resolve()
        if not path.is_relative_to(record_root.resolve()):
            return None
        with path.open(encoding="utf-8") as stream:
            raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            return None
        manifest = json.loads(raw)
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or (manifest.get("game_id"), manifest.get("status")) != (row["game_id"], "complete"):
        return None
    winner = manifest.get("winner")
    if manifest.get("draw") is True:
        return "draw" if winner is None else None
    return winner if winner in ("A", "B", "C", "D") else None
