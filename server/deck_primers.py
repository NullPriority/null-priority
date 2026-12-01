"""Deck primers and the visibility of their associated saved deck."""

import json
import sqlite3
from typing import Literal, TypedDict

from .deck_discovery import public_deck_row
from .deck_follows import draft_lineage_id

PrimerVisibility = Literal["public", "private", "followers"]


class DeckPrimer(TypedDict):
    markdown: str
    visibility: PrimerVisibility


def initialize_deck_primers(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS deck_primers (
            deck_id TEXT PRIMARY KEY REFERENCES decks(deck_id) ON DELETE CASCADE,
            markdown TEXT NOT NULL,
            visibility TEXT NOT NULL DEFAULT 'public' CHECK(visibility IN ('public', 'private', 'followers'))
        )
    """)
    # Older databases lack a revision-level record. Do not backfill it from
    # the latest lineage primer because the historical values are unknown.
    connection.execute("""
        CREATE TABLE IF NOT EXISTS deck_primer_revisions (
            deck_id TEXT PRIMARY KEY REFERENCES decks(deck_id) ON DELETE CASCADE,
            markdown TEXT NOT NULL,
            visibility TEXT NOT NULL CHECK(visibility IN ('public', 'private', 'followers'))
        )
    """)


def snapshot_primer(connection: sqlite3.Connection, deck_id: str, primer: DeckPrimer) -> None:
    connection.execute("""
        INSERT INTO deck_primer_revisions(deck_id, markdown, visibility) VALUES (?, ?, ?)
        ON CONFLICT(deck_id) DO UPDATE SET markdown = excluded.markdown, visibility = excluded.visibility
    """, (deck_id, primer["markdown"], primer["visibility"]))


def read_primer(connection: sqlite3.Connection, deck_id: str) -> DeckPrimer:
    root = draft_lineage_id(connection, deck_id) or deck_id
    row = connection.execute("SELECT markdown, visibility FROM deck_primers WHERE deck_id = ?", (root,)).fetchone()
    if row is None:
        return {"markdown": "", "visibility": "public"}
    return {"markdown": row["markdown"], "visibility": row["visibility"]}


def write_primer(connection: sqlite3.Connection, deck_id: str, update: DeckPrimer) -> DeckPrimer:
    root = draft_lineage_id(connection, deck_id) or deck_id
    connection.execute("""
        INSERT INTO deck_primers(deck_id, markdown, visibility) VALUES (?, ?, ?)
        ON CONFLICT(deck_id) DO UPDATE SET markdown = excluded.markdown, visibility = excluded.visibility
    """, (root, update["markdown"], update["visibility"]))
    snapshot_primer(connection, deck_id, update)
    return update


def carry_legacy_primer(connection: sqlite3.Connection, deck_id: str, previous_id: str) -> None:
    connection.execute("""
        INSERT INTO deck_primers(deck_id, markdown, visibility)
        SELECT ?, markdown, visibility FROM deck_primers WHERE deck_id = ?
    """, (deck_id, previous_id))


def visible_primer(connection: sqlite3.Connection, active_public: sqlite3.Row, reader_id: str | None) -> str:
    deck_id = active_public["deck_id"]
    primer = read_primer(connection, deck_id)
    if primer["visibility"] == "public" or reader_id == active_public["owner_guest_id"]:
        return primer["markdown"]
    if reader_id and primer["visibility"] == "followers":
        lineage = draft_lineage_id(connection, deck_id)
        if connection.execute(
            "SELECT 1 FROM public_deck_follows WHERE guest_id = ? AND lineage_id = ?", (reader_id, lineage),
        ).fetchone():
            return primer["markdown"]
    return ""


def active_revision_id(connection: sqlite3.Connection, deck_id: str) -> str | None:
    """Resolve a frozen match source through its current library revision."""
    heads = connection.execute("""
        WITH RECURSIVE revisions(deck_id, owner_guest_id, removed, revision) AS (
            SELECT deck_id, owner_guest_id, library_removed_at,
                   COALESCE(json_extract(preflight_json, '$.library_draft.revision'), 0)
            FROM decks WHERE deck_id = ?
            UNION ALL
            SELECT d.deck_id, d.owner_guest_id, d.library_removed_at, r.revision + 1
            FROM revisions r JOIN decks d ON d.owner_guest_id = r.owner_guest_id
              AND json_extract(d.preflight_json, '$.library_draft.previous_id') = r.deck_id
              AND json_extract(d.preflight_json, '$.library_draft.revision') = r.revision + 1
            WHERE r.removed IS NOT NULL OR r.revision = 0
        )
        SELECT deck_id FROM revisions WHERE removed IS NULL AND revision > 0 LIMIT 2
    """, (deck_id,)).fetchall()
    return heads[0]["deck_id"] if len(heads) == 1 else None


def active_public_revision(connection: sqlite3.Connection, deck_id: str) -> sqlite3.Row | None:
    current_id = active_revision_id(connection, deck_id)
    return public_deck_row(connection, current_id) if current_id else None


def submitted_primer_source(connection: sqlite3.Connection, row: sqlite3.Row) -> str:
    preflight = json.loads(row["preflight_json"])
    owner = row["guest_id"]
    source = preflight.get("primer_source_deck_id") or row["practice_source"]
    if source and connection.execute(
        "SELECT 1 FROM decks WHERE deck_id = ? AND owner_guest_id = ?", (source, owner),
    ).fetchone():
        return source
    if followed := preflight.get("primer_followed_deck_id"):
        return followed
    # Older submissions did not retain their source identity. Only associate an unambiguous owned match.
    matches = connection.execute("""
        SELECT deck_id FROM decks WHERE owner_guest_id = ? AND deck_list_fingerprint = ?
            AND name = ? AND deck_id != ? AND library_removed_at IS NULL
            AND json_type(preflight_json, '$.library_draft.revision') = 'integer' LIMIT 2
    """, (owner, row["deck_list_fingerprint"], row["name"], row["deck_id"])).fetchall()
    return matches[0]["deck_id"] if len(matches) == 1 else row["deck_id"]


def submitted_primer_rows(connection: sqlite3.Connection, game_id: str, reader_id: str) -> list[sqlite3.Row]:
    return connection.execute("""
        SELECT seat.seat, seat.guest_id, d.deck_id, d.preflight_json, d.name,
               d.deck_list_fingerprint, p.source_deck_id AS practice_source
        FROM games g JOIN room_members reader ON reader.room_id = g.room_id
        JOIN room_seats occupied ON occupied.room_id = g.room_id AND occupied.guest_id = reader.guest_id
        JOIN room_seats seat ON seat.room_id = g.room_id
        JOIN decks d ON d.deck_id = seat.deck_id AND d.owner_guest_id = seat.guest_id
        LEFT JOIN practice_rooms pr ON pr.room_id = g.room_id AND pr.owner_guest_id = seat.guest_id
        LEFT JOIN practice_setups p ON p.setup_id = pr.setup_id
        WHERE g.game_id = ? AND reader.guest_id = ? AND reader.spectator = 0
        ORDER BY seat.seat
    """, (game_id, reader_id)).fetchall()


def own_submitted_primer(connection: sqlite3.Connection, row: sqlite3.Row, reader_id: str) -> str:
    source = submitted_primer_source(connection, row)
    if json.loads(row["preflight_json"]).get("primer_followed_deck_id"):
        public = active_public_revision(connection, source)
        return visible_primer(connection, public, reader_id) if public else ""
    return read_primer(connection, active_revision_id(connection, source) or source)["markdown"]


def opponent_primer(
    connection: sqlite3.Connection, row: sqlite3.Row, reader_id: str,
) -> dict[str, str] | None:
    source = submitted_primer_source(connection, row)
    active = active_public_revision(connection, source)
    if active is None:
        return None
    markdown = visible_primer(connection, active, reader_id)
    if not markdown:
        return None
    return {"seat": row["seat"], "deck_name": json.loads(active["definition_json"])["name"], "markdown": markdown}
