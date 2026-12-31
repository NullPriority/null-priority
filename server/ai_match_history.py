from __future__ import annotations

"""Read-only match history for recorded AI seats across hosts."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Query

from .community_games import describe_game_open_status, read_profile_outcome, save_profile_outcomes
from .personal_seats import PERSONAL_MODEL, personal_seats
from .request_auth import RequestRuntime, _guest, _runtime
from .store import ServerStore


_PAGE_SIZE = 20
_FORMATS = Literal["commander_duel", "commander_multiplayer"]
_VISIBLE_GAMES = """
WITH visible_games AS (
    SELECT g.game_id, g.room_id, g.status, g.state_revision, g.record_path, g.created_at, g.updated_at,
           r.owner_guest_id, r.format_profile, r.visibility,
           r.owner_guest_id = :viewer OR r.room_id IN (SELECT value FROM json_each(:delegated)) OR (
               m.spectator = 0 AND viewer_seat.seat IS NOT NULL
           ) AS can_rejoin
    FROM games g JOIN rooms r ON r.room_id = g.room_id
    LEFT JOIN room_members m ON m.room_id = r.room_id AND m.guest_id = :viewer
    LEFT JOIN room_seats viewer_seat ON viewer_seat.room_id = r.room_id AND viewer_seat.guest_id = m.guest_id
    LEFT JOIN room_spectator_delay delay ON delay.room_id = r.room_id AND r.visibility = 'public'
    LEFT JOIN spectator_delay_terminal_release release
      ON release.game_id = g.game_id AND release.state_revision = g.state_revision AND g.status IN ('complete', 'aborted')
    WHERE (:format IS NULL OR r.format_profile = :format)
      AND ((r.visibility = 'public' AND (delay.room_id IS NULL OR release.game_id IS NOT NULL)) OR r.owner_guest_id = :viewer OR
           r.room_id IN (SELECT value FROM json_each(:delegated)) OR (m.spectator = 0 AND viewer_seat.seat IS NOT NULL))
      AND EXISTS (SELECT 1 FROM room_codex_seats c JOIN room_seats s
                  ON s.room_id = c.room_id AND s.seat = c.seat AND s.guest_id IS NOT NULL
                  WHERE c.room_id = r.room_id)
)
"""
_SETTLED_GAMES = """
, settled AS (
    SELECT v.*, o.game_id IS NOT NULL AS checked,
           CASE WHEN o.outcome = 'draw' OR EXISTS (
               SELECT 1 FROM room_seats s
               WHERE s.room_id = v.room_id AND s.seat = o.outcome AND s.guest_id IS NOT NULL
           ) THEN o.outcome END AS outcome
    FROM visible_games v LEFT JOIN profile_game_outcomes o
      ON o.game_id = v.game_id AND o.state_revision = v.state_revision AND v.status = 'complete'
)
"""


def _delegated_rooms(connection: sqlite3.Connection, viewer: str) -> str:
    return json.dumps([p.room for p in personal_seats(connection, owner=viewer, include_closed=True)
                       if p.replaced and p.game_id])


def _refresh_completed(store: ServerStore, record_root: Path, parameters: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc)
    with store._connection() as connection:
        candidates = connection.execute(
            _VISIBLE_GAMES + """
            SELECT v.game_id, v.state_revision, v.record_path
            FROM visible_games v LEFT JOIN profile_game_outcomes o
              ON o.game_id = v.game_id AND o.state_revision = v.state_revision
            WHERE v.status = 'complete' AND (o.game_id IS NULL OR (o.outcome IS NULL AND o.checked_at <= :retry))
            ORDER BY (o.game_id IS NULL) DESC, v.updated_at DESC, v.game_id LIMIT 24
            """,
            {**parameters, "retry": (now - timedelta(minutes=5)).isoformat(),
             "delegated": _delegated_rooms(connection, parameters["viewer"])},
        ).fetchall()
    if candidates:
        outcomes = [
            (read_profile_outcome(row, record_root), now.isoformat(), row["game_id"], row["state_revision"])
            for row in candidates
        ]
        with store._connection(write=True) as connection:
            save_profile_outcomes(connection, outcomes)


def _overview(connection: sqlite3.Connection, parameters: dict[str, Any]) -> dict[str, int]:
    row = connection.execute(
        _VISIBLE_GAMES + _SETTLED_GAMES + """
        SELECT count(*) AS matches,
               count(*) FILTER (WHERE s.outcome IS NOT NULL) AS settled_matches,
               count(*) FILTER (WHERE winner.seat IS NOT NULL) AS codex_wins,
               count(*) FILTER (WHERE s.outcome = 'draw') AS draws,
               count(*) FILTER (WHERE s.status IN ('active', 'paused')) AS unfinished,
               count(*) FILTER (WHERE s.status = 'complete' AND s.outcome IS NULL AND NOT s.checked) AS pending,
               count(*) FILTER (WHERE s.status = 'complete' AND s.outcome IS NULL AND s.checked) AS unavailable,
               count(*) FILTER (WHERE s.status = 'aborted') AS aborted
        FROM settled s LEFT JOIN room_codex_seats winner ON winner.room_id = s.room_id AND winner.seat = s.outcome
        """,
        parameters,
    ).fetchone()
    return dict(row)


def _model_results(connection: sqlite3.Connection, parameters: dict[str, Any]) -> list[dict[str, Any]]:
    rows = connection.execute(
        _VISIBLE_GAMES + _SETTLED_GAMES + """
        SELECT c.model, s.format_profile, count(*) AS seats,
               count(*) FILTER (WHERE s.outcome = c.seat) AS wins,
               count(*) FILTER (WHERE s.outcome = 'draw') AS draws
        FROM settled s JOIN room_codex_seats c ON c.room_id = s.room_id
        JOIN room_seats seat ON seat.room_id = c.room_id AND seat.seat = c.seat AND seat.guest_id IS NOT NULL
        WHERE s.outcome IS NOT NULL
        GROUP BY c.model, s.format_profile
        ORDER BY seats DESC, c.model, s.format_profile
        """,
        parameters,
    ).fetchall()
    return [dict(row) for row in rows]


def _deck_display(row: sqlite3.Row, *, public: bool) -> dict[str, Any]:
    try:
        commanders = json.loads(row["commanders"] or "[]")
    except (TypeError, ValueError):
        commanders = []
    return {
        "name": row["name"],
        "commanders": [name for name in commanders if isinstance(name, str)][:4] if isinstance(commanders, list) else [],
        **({"public_id": row["deck_id"]} if public else {}),
    }


def _winning_deck(
    connection: sqlite3.Connection, row: sqlite3.Row, viewer: str,
) -> dict[str, Any] | None:
    if row["winning_model"] is None or row["winning_deck_id"] is None:
        return None
    # Use the frozen seat's submitted list. Public attribution requires a
    # matching current publication by its owner. Older local assignments with no
    # recorded source may match only a single such publication.
    owner = row["owner_guest_id"]
    if row["winning_model"] == PERSONAL_MODEL:
        pilot = next((p for p in personal_seats(connection, room=row["room_id"], include_closed=True)
                      if p.submitted == row["winning_deck_id"]), None)
        if not pilot:
            return None
        owner = pilot.owner
    published = connection.execute(
        """
        SELECT deck_id, name, json_extract(definition_json, '$.commanders') AS commanders
        FROM decks
        WHERE owner_guest_id = ? AND deck_list_fingerprint = ?
          AND (? IS NULL OR deck_id = ?)
          AND library_public = 1 AND library_removed_at IS NULL
          AND json_type(preflight_json, '$.library_draft') = 'object'
        LIMIT 2
        """,
        (owner, row["winning_fingerprint"], row["source_deck_id"], row["source_deck_id"]),
    ).fetchall()
    if len(published) == 1:
        return _deck_display(published[0], public=True)
    if owner != viewer:
        return None
    return _deck_display(row, public=False)


def _matches(
    connection: sqlite3.Connection, parameters: dict[str, Any], page: int,
) -> tuple[list[dict[str, Any]], bool]:
    rows = connection.execute(
        _VISIBLE_GAMES + _SETTLED_GAMES + """
        SELECT s.game_id, s.room_id, s.status, s.created_at, s.format_profile, s.visibility, s.owner_guest_id,
               s.can_rejoin, s.outcome, winner.model AS winning_model, winner.source_deck_id,
               frozen.deck_id AS winning_deck_id, frozen.deck_list_fingerprint AS winning_fingerprint,
               frozen.name, json_extract(frozen.definition_json, '$.commanders') AS commanders,
               (SELECT count(*) FROM room_codex_seats c WHERE c.room_id = s.room_id) AS codex_seats
        FROM settled s LEFT JOIN room_codex_seats winner ON winner.room_id = s.room_id AND winner.seat = s.outcome
        LEFT JOIN room_seats seat ON seat.room_id = winner.room_id AND seat.seat = winner.seat
        LEFT JOIN decks frozen ON frozen.deck_id = seat.deck_id AND frozen.owner_guest_id = seat.guest_id
        ORDER BY s.updated_at DESC, s.game_id LIMIT :size OFFSET :offset
        """,
        {**parameters, "size": _PAGE_SIZE + 1, "offset": (page - 1) * _PAGE_SIZE},
    ).fetchall()
    games = []
    for row in rows[:_PAGE_SIZE]:
        outcome = row["outcome"]
        if outcome is not None and outcome != "draw":
            outcome = "codex_win" if row["winning_model"] is not None else "player_win"
        games.append({
            "game_id": row["game_id"], "status": row["status"], "created_at": row["created_at"],
            "format_profile": row["format_profile"], "codex_seats": row["codex_seats"], "outcome": outcome,
            "winning_model": row["winning_model"], "winning_deck": _winning_deck(connection, row, parameters["viewer"]),
            "can_rejoin": bool(row["can_rejoin"]), "can_watch": row["visibility"] == "public" and row["status"] != "aborted",
        })
    return games, len(rows) > _PAGE_SIZE


def _history(
    store: ServerStore, record_root: Path, viewer: str, profile: _FORMATS | None, page: int,
    *, verify_availability: bool = True,
) -> dict[str, Any]:
    parameters = {"viewer": viewer, "format": profile}
    if verify_availability:
        _refresh_completed(store, record_root, parameters)
    with store._connection() as connection:
        connection.execute("BEGIN")
        parameters["delegated"] = _delegated_rooms(connection, viewer)
        matches, has_more = _matches(connection, parameters, page)
        overview = _overview(connection, parameters)
        models = _model_results(connection, parameters)
    if verify_availability:
        matches = describe_game_open_status(matches, record_root)
    else:
        for match in matches:
            match.update(can_rejoin=False, can_watch=False)
    return {
        "matches": matches, "has_more": has_more,
        "overview": overview, "models": models,
    }


def register_ai_match_history_routes(app: FastAPI, record_root: Path) -> None:
    @app.get("/api/v1/ai-games")
    def ai_games(
        guest: dict = Depends(_guest), runtime: RequestRuntime = Depends(_runtime),
        profile: _FORMATS | None = None, page: Annotated[int, Query(ge=1, le=10_000)] = 1,
        availability: Literal["summary", "verified"] = "verified",
    ) -> dict[str, Any]:
        return _history(runtime.store, record_root, guest["guest_id"], profile, page,
                        verify_availability=availability == "verified")
