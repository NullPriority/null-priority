from __future__ import annotations

"""Replacement seats are held only in the lobby. Dormant pilots are outside the game roster."""

import sqlite3

from .codex_seat_config import CodexSeatConfig

AVAILABLE_SEAT = """(
    s.guest_id IS NULL OR EXISTS (
        SELECT 1 FROM room_codex_backfills b
        WHERE b.room_id = s.room_id AND b.seat = s.seat AND b.bot_id = s.guest_id
    )
)"""


def initialize_codex_backfills(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS room_codex_backfills (
            room_id TEXT NOT NULL,
            seat TEXT NOT NULL CHECK (seat IN ('A', 'B', 'C', 'D')),
            bot_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
            deck_id TEXT NOT NULL REFERENCES decks(deck_id) ON DELETE CASCADE,
            model TEXT NOT NULL,
            reasoning_effort TEXT NOT NULL,
            ultrafast INTEGER NOT NULL,
            call_limit INTEGER NOT NULL,
            instructions TEXT NOT NULL,
            ultrafast_available INTEGER NOT NULL,
            source_deck_id TEXT,
            PRIMARY KEY (room_id, seat),
            FOREIGN KEY (room_id, seat) REFERENCES room_seats(room_id, seat) ON DELETE CASCADE
        )
    """)


def has_backfills(connection: sqlite3.Connection, room_id: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM room_codex_backfills WHERE room_id = ? LIMIT 1", (room_id,),
    ).fetchone() is not None


def seat_for_join(
    connection: sqlite3.Connection, room_id: str, requested: str | None = None, preferred: str | None = None,
) -> sqlite3.Row | None:
    """Resolve the first claimable seat when the host has enabled backfill."""
    if has_backfills(connection, room_id):
        requested = preferred = None
    if requested:
        return connection.execute(f"""
            SELECT s.seat, {AVAILABLE_SEAT} AS available FROM room_seats s
            WHERE s.room_id = ? AND s.seat = ?
        """, (room_id, requested)).fetchone()
    return connection.execute(f"""
        SELECT s.seat, 1 AS available FROM room_seats s
        WHERE s.room_id = ? AND {AVAILABLE_SEAT}
        ORDER BY CASE WHEN s.seat = ? THEN 0 ELSE 1 END, s.seat LIMIT 1
    """, (room_id, preferred)).fetchone()


def claim_lobby_seat(connection: sqlite3.Connection, room_id: str, seat: str, guest_id: str) -> None:
    bot = connection.execute("""
        SELECT 1 FROM room_seats s JOIN room_codex_backfills b
            ON b.room_id = s.room_id AND b.seat = s.seat AND b.bot_id = s.guest_id
        WHERE s.room_id = ? AND s.seat = ?
    """, (room_id, seat)).fetchone()
    if bot:
        # A speed change made while the bot was active belongs to its reservation.
        row = connection.execute("""
            DELETE FROM room_codex_seats WHERE room_id = ? AND seat = ? RETURNING ultrafast
        """, (room_id, seat)).fetchone()
        if row is not None:
            connection.execute("""
                UPDATE room_codex_backfills SET ultrafast = ? WHERE room_id = ? AND seat = ?
            """, (row["ultrafast"], room_id, seat))
    connection.execute("""
        UPDATE room_seats SET guest_id = ?, deck_id = NULL, ready = 0 WHERE room_id = ? AND seat = ?
    """, (guest_id, room_id, seat))


def remember_codex_backfill(
    connection: sqlite3.Connection, room_id: str, seat: str, bot_id: str, deck_id: str,
    config: CodexSeatConfig, source_deck_id: str | None,
) -> None:
    connection.execute("""
        INSERT INTO room_codex_backfills (room_id, seat, bot_id, deck_id, model, reasoning_effort,
                                          ultrafast, call_limit, instructions, ultrafast_available, source_deck_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (room_id, seat, bot_id, deck_id, config.model, config.reasoning_effort,
          int(config.ultrafast), config.call_limit, config.instructions, int(config.ultrafast_available), source_deck_id))


def _set_codex_occupant(
    connection: sqlite3.Connection, room_id: str, seat: str, bot_id: str, deck_id: str,
    config: CodexSeatConfig, source_deck_id: str | None, *, ready: bool,
) -> None:
    connection.execute("""
        INSERT INTO room_codex_seats (room_id, seat, model, reasoning_effort, ultrafast,
                                      call_limit, instructions, ultrafast_available, source_deck_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (room_id, seat, config.model, config.reasoning_effort, int(config.ultrafast),
          config.call_limit, config.instructions, int(config.ultrafast_available), source_deck_id))
    connection.execute("""
        UPDATE room_seats SET guest_id = ?, deck_id = ?, ready = ? WHERE room_id = ? AND seat = ?
    """, (bot_id, deck_id, int(ready), room_id, seat))


def place_prepared_codex(
    connection: sqlite3.Connection, room_id: str, seat: str, bot_id: str, deck_id: str,
    config: CodexSeatConfig, source_deck_id: str | None, *, ready: bool, backfill: bool,
) -> None:
    if backfill:
        remember_codex_backfill(connection, room_id, seat, bot_id, deck_id, config, source_deck_id)
        restore_codex_backfill(connection, room_id, seat)
    else:
        _set_codex_occupant(connection, room_id, seat, bot_id, deck_id, config, source_deck_id, ready=ready)


def restore_codex_backfill(connection: sqlite3.Connection, room_id: str, seat: str) -> None:
    row = connection.execute("""
        SELECT b.* FROM room_codex_backfills b
        JOIN room_seats s ON s.room_id = b.room_id AND s.seat = b.seat
        WHERE b.room_id = ? AND b.seat = ? AND s.guest_id IS NULL
    """, (room_id, seat)).fetchone()
    if row is None:
        return
    _set_codex_occupant(
        connection, room_id, seat, row["bot_id"], row["deck_id"], CodexSeatConfig.from_row(row),
        row["source_deck_id"], ready=True,
    )
