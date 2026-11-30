from __future__ import annotations

"""Only game-level history fields leave the private record directory."""

import json
from pathlib import Path
import sqlite3
from typing import Any, Iterable


def pending_profile_outcomes(connection: sqlite3.Connection, guest_id: str, retry_before: str) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT g.game_id, g.state_revision, g.record_path
        FROM room_seats s JOIN games g ON g.room_id = s.room_id
        LEFT JOIN profile_game_outcomes o ON o.game_id = g.game_id AND o.state_revision = g.state_revision
        WHERE s.guest_id = ? AND g.status = 'complete'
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
