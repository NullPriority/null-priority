from __future__ import annotations

"""Game start, rematch, membership, and lifecycle persistence helpers extracted from ServerStore."""

import json
import sqlite3
from typing import TYPE_CHECKING, Any, Callable
import uuid

from quorune import DeckDefinition, GameConfig

from . import site_controls
from .deck_readiness import has_integrity_blocker
from .lobby_lifecycle import lobby_is_active, lobby_time
from .personal_seats import delegated_seat
from .spectator_admission import require_spectator_access
from .spectator_share import clear_game_spectator_shares
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .store import RoomStartSpec, ServerStore


def rematch_room_id(game_id: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"quorune:rematch:{game_id}").hex


def leave_game_room(store: ServerStore, game_id: str, guest_id: str) -> None:
    """Leave the table without discarding a seat's game and history access."""
    with store._connection(write=True) as connection:
        member = connection.execute(
            """SELECT g.room_id, m.spectator, r.owner_guest_id FROM games g
               JOIN room_members m ON m.room_id = g.room_id
               JOIN rooms r ON r.room_id = g.room_id
               WHERE g.game_id = ? AND m.guest_id = ?""",
            (game_id, guest_id),
        ).fetchone()
        if member is None:
            raise StoreForbidden("Guest cannot access this game")
        clear_game_spectator_shares(connection, game_id, guest_id)
        if (member["spectator"] and member["owner_guest_id"] != guest_id
                and not delegated_seat(connection, member["room_id"], guest_id)):
            connection.execute(
                "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                (member["room_id"], guest_id),
            )
        else:
            connection.execute(
                "INSERT OR IGNORE INTO game_room_departures(game_id, guest_id) VALUES (?, ?)",
                (game_id, guest_id),
            )


def rematch_room(store: ServerStore, game_id: str, guest_id: str) -> dict[str, Any] | None:
    """Find an open next lobby for a participant who stayed at the table."""
    next_room = store._rematch_room_id(game_id)
    with store._connection() as connection:
        eligible = connection.execute(
            """SELECT 1 FROM games g
               JOIN room_seats s ON s.room_id = g.room_id AND s.guest_id = ?
               JOIN room_members m ON m.room_id = ? AND m.guest_id = s.guest_id
               JOIN rooms r ON r.room_id = m.room_id AND r.status = 'open'
               WHERE g.game_id = ? AND g.status = 'complete'
               AND NOT EXISTS (
                 SELECT 1 FROM game_room_departures d
                 WHERE d.game_id = g.game_id AND d.guest_id = s.guest_id
               )""",
            (guest_id, next_room, game_id),
        ).fetchone()
    return store.room(next_room, guest_id) if eligible else None


def carry_rematch_seats(
    connection: sqlite3.Connection,
    previous: str,
    next_room: str,
    *,
    completed_game: str,
    owner: str,
) -> None:
    from . import store as _store

    now = _store.utc_now()
    rows = connection.execute(
        """
        SELECT s.seat, s.guest_id, d.deck_id
        FROM room_seats s JOIN guest_sessions g ON g.guest_id = s.guest_id
        LEFT JOIN decks d ON d.deck_id = s.deck_id AND d.owner_guest_id = s.guest_id
        WHERE s.room_id = ? AND g.revoked_at IS NULL AND (
            g.expires_at > ? OR EXISTS (
                SELECT 1 FROM guest_extra_sessions linked
                WHERE linked.guest_id = g.guest_id AND linked.expires_at > ?
            )
        ) AND NOT EXISTS (
            SELECT 1 FROM game_room_departures left_room
            WHERE left_room.game_id = ? AND left_room.guest_id = s.guest_id
        )
        """,
        (previous, now, now, completed_game),
    ).fetchall()
    owner_seat = next((row["seat"] for row in rows if row["guest_id"] == owner), "A")
    connection.executemany(
        "INSERT OR IGNORE INTO room_members(room_id, guest_id, joined_at) VALUES (?, ?, ?)",
        [(next_room, row["guest_id"], now) for row in rows],
    )
    connection.executemany(
        "UPDATE room_seats SET guest_id = ?, deck_id = ?, ready = 0 WHERE room_id = ? AND seat = ?",
        [(row["guest_id"], row["deck_id"], next_room,
          "A" if row["guest_id"] == owner else owner_seat if row["seat"] == "A" else row["seat"])
         for row in rows],
    )


def rematch(store: ServerStore, game_id: str, guest_id: str, *, seed: int) -> tuple[dict[str, Any], str]:
    """Prepare a fresh room without changing access to the completed record."""
    next_room = store._rematch_room_id(game_id)
    invite_code = ""
    with store._connection(write=True) as connection:
        original = connection.execute(
            """
            SELECT g.room_id, g.status, r.owner_guest_id, r.seat_count, r.visibility, practice.setup_id
            FROM games g JOIN rooms r ON r.room_id = g.room_id
            JOIN room_seats s ON s.room_id = g.room_id AND s.guest_id = ?
            LEFT JOIN practice_rooms practice ON practice.room_id = g.room_id
            WHERE g.game_id = ?
            """,
            (guest_id, game_id),
        ).fetchone()
        if original is None:
            raise StoreNotFound("Game not found for this player")
        if original["setup_id"] is not None:
            raise StoreConflict("Start another run from the Solo practice setup.")
        if original["status"] != "complete":
            raise StoreConflict("A rematch can be set up after the game ends")
        existing = connection.execute(
            "SELECT status FROM rooms WHERE room_id = ?", (next_room,),
        ).fetchone()
        if existing is None:
            owner = original["owner_guest_id"]
            owner_left = connection.execute(
                "SELECT 1 FROM game_room_departures WHERE game_id = ? AND guest_id = ?",
                (game_id, owner),
            ).fetchone()
            if owner != guest_id and not owner_left:
                raise StoreConflict("The host hasn't set up the next table yet")
            connection.execute(
                "DELETE FROM game_room_departures WHERE game_id = ? AND guest_id = ?",
                (game_id, guest_id),
            )
            _, invite_code = store._insert_room(
                connection, guest_id, seed=seed, player_count=original["seat_count"], room_id=next_room,
                visibility=original["visibility"],
            )
            store._carry_rematch_seats(
                connection, original["room_id"], next_room, completed_game=game_id, owner=guest_id,
            )
        elif existing["status"] == "closed":
            raise StoreConflict("The next table was closed. Create a fresh table from the lobby.")
    return store.room(next_room, guest_id), invite_code


def start_spec(
    store: ServerStore, room_id: str, owner_guest_id: str, *, use_reviewed_card_data: bool = False,
    campaign: bool = False,
) -> RoomStartSpec:
    from . import store as _store

    with store._connection() as connection:
        room = connection.execute(
            "SELECT * FROM rooms WHERE room_id = ?", (room_id,)
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["owner_guest_id"] != owner_guest_id:
            raise StoreForbidden("Only the room owner can start the game")
        if room["status"] != "open":
            raise StoreConflict("Room has already started")
        if not lobby_is_active(connection, room_id, lobby_time()):
            raise StoreConflict("Room is no longer open")
        locked = connection.execute("""
            SELECT e.campaign_id FROM campaign_encounters e JOIN campaign_saves s USING(campaign_id)
            WHERE e.room_id=? AND s.owner=? AND s.current=1 AND s.current_room=e.room_id
        """, (room_id, owner_guest_id)).fetchone()
        if bool(locked) != campaign:
            raise StoreConflict("Start this encounter from its campaign.")
        site_controls.require_match_capacity(connection)
        rows = connection.execute(
            """
            SELECT s.seat, s.guest_id, s.ready, d.deck_id, d.definition_json,
                   d.preflight_json
            FROM room_seats s
            LEFT JOIN decks d ON d.deck_id = s.deck_id
            WHERE s.room_id = ? ORDER BY s.seat
            """,
            (room_id,),
        ).fetchall()
        codex_seats = _store._read_codex_seats(connection, room_id)
    seat_count = int(room["seat_count"])
    minimum_players = 2 if seat_count == 2 else 3
    occupied = [row for row in rows if row["guest_id"] is not None]
    if len(occupied) < minimum_players:
        raise StoreConflict(f"At least {minimum_players} players must join before the game can start")
    if room["format_profile"] != GameConfig().effective_profile(len(occupied)):
        raise StoreConflict("Room format profile does not match the occupied seats")
    if any(row["definition_json"] is None for row in occupied):
        raise StoreConflict("Every seated player must submit a deck")
    waiting = [row for row in occupied if not row["ready"]]
    if use_reviewed_card_data:
        if not waiting or not all(
            has_integrity_blocker(json.loads(row["preflight_json"] or "{}"))
            for row in waiting
        ):
            raise StoreConflict("Earlier card data is available only for decks waiting for a card data review")
    elif waiting:
        raise StoreConflict("Every seated player's deck must be ready")
    return _store.RoomStartSpec(
        seed=int(room["seed"]),
        profile=str(room["format_profile"]),
        decks={
            str(row["seat"]): DeckDefinition.from_dict(json.loads(row["definition_json"]))
            for row in occupied
        },
        roster=tuple(
            (row["seat"], row["guest_id"], row["deck_id"], row["ready"])
            for row in occupied
        ),
        codex_seats=codex_seats,
        campaign_id=locked["campaign_id"] if locked else None,
    )


def commit_started_game(
    store: ServerStore,
    room_id: str,
    game_id: str,
    record_path: str,
    revision: int,
    *,
    expected_roster: tuple[tuple[str, str, str, int], ...],
    save_record: Callable[[], object],
    token: str | None = None,
) -> None:
    from . import store as _store

    now = _store.utc_now()
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT status, owner_guest_id FROM rooms WHERE room_id = ?", (room_id,)
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if token is not None:
            _store.require_session(connection, room["owner_guest_id"], token)
            store.personal_models.require_roster(
                connection, room["owner_guest_id"], room_id, _store.token_hash(token),
            )
            if _store._read_codex_seats(connection, room_id):
                store._require_codex_permission(connection, room["owner_guest_id"])
        if room["status"] != "open":
            raise StoreConflict("Room has already started")
        if not lobby_is_active(connection, room_id, lobby_time()):
            raise StoreConflict("Room is no longer open")
        roster = connection.execute(
            """
            SELECT seat, guest_id, deck_id, ready FROM room_seats
            WHERE room_id = ? AND guest_id IS NOT NULL ORDER BY seat
            """,
            (room_id,),
        ).fetchall()
        if tuple(map(tuple, roster)) != expected_roster:
            raise StoreConflict("The roster or a deck changed while the game was starting. Review the table and try again.")
        # BEGIN IMMEDIATE serializes the final check with the game insert.
        site_controls.require_match_capacity(connection)
        connection.execute(
            """
            INSERT INTO games(
                game_id, room_id, status, record_path, state_revision,
                created_at, updated_at
            ) VALUES (?, ?, 'active', ?, ?, ?, ?)
            """,
            (game_id, room_id, record_path, revision, now, now),
        )
        connection.execute(
            """
            UPDATE rooms SET status = 'active', game_id = ?, updated_at = ?
            WHERE room_id = ?
            """,
            (game_id, now, room_id),
        )
        connection.execute("DELETE FROM room_lobby_leases WHERE room_id = ?", (room_id,))
        # Fail SQL constraints before publishing any new record.
        save_record()


def game_access(store: ServerStore, game_id: str, guest_id: str) -> tuple[str, str]:
    with store._connection() as connection:
        row = connection.execute(
            """
            SELECT g.room_id, s.seat
            FROM games g
            JOIN room_seats s ON s.room_id = g.room_id
            WHERE g.game_id = ? AND s.guest_id = ?
            """,
            (game_id, guest_id),
        ).fetchone()
    if row is None:
        raise StoreForbidden("Guest cannot access this game")
    return str(row["room_id"]), str(row["seat"])


def game_membership(store: ServerStore, game_id: str, guest_id: str) -> dict[str, Any]:
    """Return a game member's projection role without granting seat authority."""

    with store._connection() as connection:
        row = connection.execute(
            """
            SELECT g.room_id, r.owner_guest_id, r.visibility, m.spectator, s.seat
            FROM games g JOIN rooms r ON r.room_id = g.room_id
            JOIN room_members m ON m.room_id = g.room_id
            LEFT JOIN room_seats s
              ON s.room_id = g.room_id AND s.guest_id = m.guest_id
            WHERE g.game_id = ? AND m.guest_id = ?
            """,
            (game_id, guest_id),
        ).fetchone()
        if row is None:
            raise StoreForbidden("Guest cannot access this game")
        spectator = bool(row["spectator"])
        require_spectator_access(connection, row, guest_id, spectator)
    seat = None if spectator or row["seat"] is None else str(row["seat"])
    if not spectator and seat is None:
        raise StoreForbidden("Guest cannot access this game")
    return {
        "room_id": str(row["room_id"]),
        "seat": seat,
        "spectator": spectator,
        "role": "spectator" if spectator else "player",
    }


def game_submitted_deck(
    store: ServerStore, game_id: str, guest_id: str, *, prefer_saved_source: bool = False,
) -> tuple[str, str, DeckDefinition]:
    """Read the frozen deck and optionally use its original practice source ID."""
    with store._connection() as connection:
        row = connection.execute(
            """SELECT s.seat, d.deck_id, d.definition_json, setup.source_deck_id
               FROM games g JOIN room_members m ON m.room_id=g.room_id
               JOIN room_seats s ON s.room_id=g.room_id AND s.guest_id=m.guest_id
               JOIN decks d ON d.deck_id=s.deck_id AND d.owner_guest_id=s.guest_id
               LEFT JOIN practice_rooms practice ON practice.room_id=g.room_id AND practice.owner_guest_id=s.guest_id
               LEFT JOIN practice_setups setup ON setup.setup_id=practice.setup_id AND setup.owner_guest_id=s.guest_id
               WHERE g.game_id=? AND s.guest_id=? AND m.spectator=0""",
            (game_id, guest_id),
        ).fetchone()
    if row is None:
        raise StoreForbidden("Only the submitted deck owner can select match artwork.")
    deck_id = (row["source_deck_id"] if prefer_saved_source else None) or row["deck_id"]
    return str(row["seat"]), str(deck_id), DeckDefinition.from_dict(json.loads(row["definition_json"]))


def game_summary(store: ServerStore, game_id: str, guest_id: str) -> dict[str, Any]:
    """Return control-plane metadata safe for a player or spectator."""

    with store._connection() as connection:
        row = connection.execute(
            """
            SELECT g.game_id, g.room_id, g.status, g.state_revision,
                   g.created_at, g.updated_at, r.owner_guest_id,
                   r.format_profile, r.visibility, m.spectator, s.seat,
                   (SELECT environment FROM room_table_maps WHERE room_id = g.room_id) AS table_map
            FROM games g
            JOIN rooms r ON r.room_id = g.room_id
            JOIN room_members m ON m.room_id = g.room_id
            LEFT JOIN room_seats s
              ON s.room_id = g.room_id AND s.guest_id = m.guest_id
            WHERE g.game_id = ? AND m.guest_id = ?
            """,
            (game_id, guest_id),
        ).fetchone()
        if row is None:
            raise StoreForbidden("Guest cannot access this game")
        spectator = bool(row["spectator"])
        require_spectator_access(connection, row, guest_id, spectator)
    seat = None if spectator or row["seat"] is None else str(row["seat"])
    if not spectator and seat is None:
        raise StoreForbidden("Guest cannot access this game")
    return {
        "game_id": str(row["game_id"]),
        "room_id": str(row["room_id"]),
        # A shared random table derives its world from room_id on every device.
        "table_map": row["table_map"] or "random",
        "status": str(row["status"]),
        "state_revision": int(row["state_revision"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "format_profile": str(row["format_profile"]),
        "visibility": str(row["visibility"]),
        "seat": seat,
        "spectator": spectator,
        "role": "spectator" if spectator else "player",
        "owner": row["owner_guest_id"] == guest_id,
    }


def require_game_owner(store: ServerStore, game_id: str, guest_id: str) -> None:
    with store._connection() as connection:
        row = connection.execute(
            """
            SELECT r.owner_guest_id
            FROM games g JOIN rooms r ON r.room_id = g.room_id
            WHERE g.game_id = ?
            """,
            (game_id,),
        ).fetchone()
    if row is None:
        raise StoreNotFound("Game not found")
    if row["owner_guest_id"] != guest_id:
        raise StoreForbidden(
            "Only the room owner can control the game lifecycle"
        )


def game_absent(store: ServerStore, game_id: str) -> bool:
    # A failed lookup must never be mistaken for a confirmed rollback.
    try:
        store.game_row(game_id)
    except StoreNotFound:
        return True
    return False


def game_row(store: ServerStore, game_id: str) -> dict[str, Any]:
    with store._connection() as connection:
        row = connection.execute(
            "SELECT * FROM games WHERE game_id = ?", (game_id,)
        ).fetchone()
    if row is None:
        raise StoreNotFound("Game not found")
    return dict(row)


def update_game_state(
    store: ServerStore, game_id: str, revision: int, status: str, *, completed_state=None
) -> None:
    from . import store as _store

    if status not in _store.GAME_STATUSES:
        raise ValueError(f"Unknown server game status {status!r}")
    with store._connection(write=True) as connection:
        # Reopening a saved game reconciles the index. Reads must not buy
        # another idle interval when neither lifecycle nor position changed.
        updated = connection.execute(
            """
            UPDATE games SET state_revision=:revision, status=:status,
                updated_at=CASE WHEN state_revision=:revision AND status=:status THEN updated_at ELSE :now END
            WHERE game_id=:game RETURNING updated_at
            """,
            {"revision": revision, "status": status, "now": _store.utc_now(), "game": game_id},
        ).fetchone()
        if updated is None:
            raise StoreNotFound("Game not found")
        if status == "complete" and completed_state is not None:
            from .campaign_store import terminal_result
            terminal_result(connection, game_id, revision, completed_state)
        connection.execute(
            """
            UPDATE rooms SET status = ?, updated_at = ?
            WHERE room_id = (
                SELECT room_id FROM games WHERE game_id = ?
            )
            """,
            (status, updated[0], game_id),
        )


def update_game_revision(store: ServerStore, game_id: str, revision: int) -> None:
    """Compatibility wrapper for callers that do not change lifecycle."""

    with store._connection() as connection:
        row = connection.execute(
            "SELECT status FROM games WHERE game_id = ?", (game_id,)
        ).fetchone()
    if row is None:
        raise StoreNotFound("Game not found")
    store.update_game_state(game_id, revision, str(row["status"]))
