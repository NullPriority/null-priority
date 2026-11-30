"""Publication and per-seat deck approval for completed public tables."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from typing import Any

from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound, utc_now


def initialize_game_recaps(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS public_game_recaps (
            game_id TEXT PRIMARY KEY REFERENCES games(game_id) ON DELETE CASCADE,
            revision INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            published_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS public_game_recap_decks (
            game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
            seat TEXT NOT NULL,
            guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            deck_id TEXT NOT NULL REFERENCES decks(deck_id),
            PRIMARY KEY (game_id, seat)
        )
    """)


_HIGHLIGHT_TYPES = {
    "combat.damage": "Combat damage", "state.creatures_died": "Battlefield losses",
    "permanent.destroyed": "Battlefield losses", "stack.counter": "Countered spells",
    "stack.copy": "Copies", "stack.cast": "Spells cast", "card.discard": "Discards",
    "hand.reveal": "Reveals", "card.reveal": "Reveals", "library.reveal": "Reveals",
}
_SEATS = frozenset({"A", "B", "C", "D"})


class RecapHighlights:
    """Keep leading public plays while reading the journal one page at a time."""

    def __init__(self) -> None:
        self._groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}

    def observe(self, events: Iterable[Mapping[str, Any]]) -> None:
        for event in events:
            code, event_id, summary = event.get("code"), event.get("id"), event.get("summary")
            category = _HIGHLIGHT_TYPES.get(code) if isinstance(code, str) else None
            if category is None or type(event_id) is not int or not isinstance(summary, str) or not summary.strip():
                continue
            summary = summary[:500]
            bucket = self._groups.setdefault(category, [])
            if any(play["summary"] == summary for _, play in bucket):
                continue
            importance = event.get("importance")
            bucket.append((importance if type(importance) is int else 0,
                           {"id": event_id, "category": category, "summary": summary}))
            bucket.sort(key=lambda row: (row[0], row[1]["id"]), reverse=True)
            del bucket[2:]

    def plays(self) -> list[dict[str, Any]]:
        selected = sorted((row for bucket in self._groups.values() for row in bucket),
                          key=lambda row: (row[0], row[1]["id"]), reverse=True)[:10]
        return sorted((play for _, play in selected), key=lambda play: play["id"])


def _completed_public_game(connection: sqlite3.Connection, game_id: str) -> sqlite3.Row:
    row = connection.execute("""
        SELECT g.game_id, g.room_id, g.state_revision, r.owner_guest_id, r.format_profile
        FROM games g JOIN rooms r ON r.room_id=g.room_id
        WHERE g.game_id=? AND g.status='complete' AND r.visibility='public'
    """, (game_id,)).fetchone()
    if row is None:
        raise StoreNotFound("A public recap is unavailable for this match.")
    return row


def _management_role(connection: sqlite3.Connection, game: sqlite3.Row, guest_id: str) -> tuple[bool, str | None]:
    row = connection.execute("""
        SELECT s.seat FROM room_members m
        LEFT JOIN room_seats s ON s.room_id=m.room_id AND s.guest_id=m.guest_id AND m.spectator=0
        WHERE m.room_id=? AND m.guest_id=?
    """, (game["room_id"], guest_id)).fetchone()
    owner = game["owner_guest_id"] == guest_id
    if row is None or (row["seat"] is None and not owner):
        raise StoreForbidden("Only the host and seated players can manage this recap.")
    return owner, row["seat"]


_CURRENT_MATCHING_DECKS = """
    FROM room_seats s JOIN decks frozen ON frozen.deck_id=s.deck_id AND frozen.owner_guest_id=s.guest_id
    JOIN decks d ON d.owner_guest_id=s.guest_id AND d.deck_list_fingerprint=frozen.deck_list_fingerprint
    WHERE s.room_id=:room AND d.library_public=1 AND d.library_removed_at IS NULL
      AND json_type(d.preflight_json, '$.library_draft')='object'
"""


def recap_settings(store: ServerStore, game_id: str, guest_id: str) -> dict[str, Any]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        game = _completed_public_game(connection, game_id)
        owner, seat = _management_role(connection, game, guest_id)
        existing = connection.execute("""
            SELECT 1 FROM public_game_recaps WHERE game_id=? AND revision=?
        """, (game_id, game["state_revision"])).fetchone()
        decks = connection.execute("SELECT d.deck_id AS id, d.name " + _CURRENT_MATCHING_DECKS + """
            AND s.seat=:seat AND s.guest_id=:guest ORDER BY d.created_at DESC, d.deck_id
        """, {"room": game["room_id"], "seat": seat, "guest": guest_id}).fetchall()
        choice = connection.execute("""
            SELECT deck_id FROM public_game_recap_decks WHERE game_id=? AND seat=? AND guest_id=?
        """, (game_id, seat, guest_id)).fetchone()
    return {"revision": game["state_revision"], "host": owner, "published": existing is not None,
            "seat": seat, "decks": [dict(deck) for deck in decks], "approved_deck": choice["deck_id"] if choice else None}


def _require_revision(game: sqlite3.Row, revision: int) -> None:
    if game["state_revision"] != revision:
        raise StoreConflict("This match changed. Reload its recap settings.")


def write_recap_publication(store: ServerStore, game_id: str, guest_id: str,
                            revision: int, snapshot: dict[str, Any] | None) -> None:
    with store._connection(write=True) as connection:
        game = _completed_public_game(connection, game_id)
        owner, _ = _management_role(connection, game, guest_id)
        if not owner:
            raise StoreForbidden("Only the host can publish a recap.")
        _require_revision(game, revision)
        if snapshot is None:
            connection.execute("DELETE FROM public_game_recaps WHERE game_id=?", (game_id,))
        else:
            connection.execute("""
                INSERT INTO public_game_recaps (game_id, revision, snapshot_json, published_at)
                VALUES (?, ?, ?, ?) ON CONFLICT(game_id) DO UPDATE SET revision=excluded.revision,
                    snapshot_json=excluded.snapshot_json, published_at=excluded.published_at
                WHERE public_game_recaps.revision<>excluded.revision
            """, (game_id, revision, json.dumps(snapshot), utc_now()))


def write_recap_deck(store: ServerStore, game_id: str, guest_id: str, revision: int, deck_id: str | None) -> None:
    with store._connection(write=True) as connection:
        game = _completed_public_game(connection, game_id)
        _, seat = _management_role(connection, game, guest_id)
        if seat is None:
            raise StoreForbidden("Only a seated player can approve their deck link.")
        _require_revision(game, revision)
        if deck_id is None:
            connection.execute("DELETE FROM public_game_recap_decks WHERE game_id=? AND seat=? AND guest_id=?",
                               (game_id, seat, guest_id))
            return
        eligible = connection.execute("SELECT 1 " + _CURRENT_MATCHING_DECKS + """
            AND s.seat=:seat AND s.guest_id=:guest AND d.deck_id=:deck
        """, {"room": game["room_id"], "seat": seat, "guest": guest_id, "deck": deck_id}).fetchone()
        if eligible is None:
            raise StoreForbidden("Choose one of your public decks that matches the list you played.")
        connection.execute("""
            INSERT INTO public_game_recap_decks (game_id, seat, guest_id, deck_id) VALUES (?, ?, ?, ?)
            ON CONFLICT(game_id, seat) DO UPDATE SET guest_id=excluded.guest_id, deck_id=excluded.deck_id
        """, (game_id, seat, guest_id, deck_id))


def read_public_recap(store: ServerStore, game_id: str) -> tuple[dict[str, Any], int]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        game = _completed_public_game(connection, game_id)
        row = connection.execute("""
            SELECT snapshot_json, published_at FROM public_game_recaps WHERE game_id=? AND revision=?
        """, (game_id, game["state_revision"])).fetchone()
        if row is None:
            raise StoreNotFound("This recap isn’t published.")
        links = connection.execute("SELECT s.seat, d.deck_id AS id, d.name " + _CURRENT_MATCHING_DECKS + """
            AND EXISTS (SELECT 1 FROM public_game_recap_decks a WHERE a.game_id=:game
                        AND a.seat=s.seat AND a.guest_id=s.guest_id AND a.deck_id=d.deck_id)
            ORDER BY s.seat
        """, {"room": game["room_id"], "game": game_id}).fetchall()
    return {**json.loads(row["snapshot_json"]), "format_profile": game["format_profile"],
            "published_at": row["published_at"], "decks": [dict(link) for link in links]}, game["state_revision"]


def recap_snapshot(lifecycle: Mapping[str, Any], highlights: RecapHighlights) -> dict[str, Any]:
    winner, draw = lifecycle.get("winner"), lifecycle.get("draw") is True
    turn_count = lifecycle.get("turn_sequence")
    valid_result = winner is None if draw else isinstance(winner, str) and winner in _SEATS
    if lifecycle.get("status") != "complete" or not valid_result:
        raise StoreConflict("This match does not have a verified result.")
    if type(turn_count) is not int or turn_count < 0:
        raise StoreConflict("This match does not have a recorded turn count.")
    return {"winner": winner, "draw": draw, "turns": turn_count, "highlights": highlights.plays()}
