from __future__ import annotations

"""Codex seat assignment, permission, reservation, and thread tracking helpers extracted from ServerStore."""

from contextlib import ExitStack
import json
import secrets
import sqlite3
from typing import TYPE_CHECKING, Any
import uuid

from quorune import DeckDefinition

from .codex_seat_config import LOCAL_AI_MODEL, CodexCallReservation, CodexSeatConfig, local_ai_account
from .deck_follows import SharedDeckSource
from .deck_readiness import has_integrity_blocker
from .lobby_lifecycle import is_room_banned, lobby_is_active, lobby_time, note_lobby_action
from .personal_models import PERSONAL_MODEL, Device, SeatBinding
from .personal_seats import personal_seats, submission_metadata
from .room_codex_backfill import has_backfills, place_prepared_codex, restore_codex_backfill
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .store import ServerStore


def _validate_codex_seat_target(
    store: ServerStore,
    connection: sqlite3.Connection,
    room_id: str,
    owner_guest_id: str,
    seat: str,
    *,
    fingerprint: str,
    replace_own_seat: bool,
    source_deck_id: str | None,
    token: str | None,
    backfill: bool,
    device: Device | None,
    local_ai: bool,
) -> None:
    from . import store as _store

    room = connection.execute(
        "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
        (room_id,),
    ).fetchone()
    if room is None:
        raise StoreNotFound("Room not found")
    if room["owner_guest_id"] != owner_guest_id and (device is None or not replace_own_seat):
        raise StoreForbidden("Only the host can fill an empty seat.")
    if token is not None:
        _store.require_session(connection, owner_guest_id, token)
        if device is None:
            if not local_ai:
                store._require_codex_permission(connection, owner_guest_id)
        elif device.owner != owner_guest_id or device.session != _store.token_hash(token):
            raise StoreForbidden("Pair your own model before assigning this seat.")
        elif is_room_banned(connection, room_id, owner_guest_id) or not connection.execute(
            "SELECT 1 FROM room_members WHERE room_id = ? AND guest_id = ?", (room_id, owner_guest_id),
        ).fetchone():
            raise StoreForbidden("Only a current room member can assign a personal pilot.")
        elif personal_seats(connection, room=room_id, owner=owner_guest_id):
            raise StoreConflict("Reconnect or remove your existing personal pilot first.")
    if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
        raise StoreConflict("AI seats can only be assigned before the game starts")
    target = connection.execute(
        "SELECT guest_id FROM room_seats WHERE room_id = ? AND seat = ?",
        (room_id, seat),
    ).fetchone()
    if target is None:
        raise StoreNotFound("Seat not found")
    if replace_own_seat:
        if target["guest_id"] != owner_guest_id or not connection.execute(
            """UPDATE room_members SET spectator = 1 WHERE room_id = ? AND guest_id = ? AND spectator = 0""",
            (room_id, owner_guest_id),
        ).rowcount:
            raise StoreConflict("You can only hand over your own occupied seat.")
    elif target["guest_id"] is not None and (
        not backfill
        or target["guest_id"] == owner_guest_id
        or connection.execute(
            "SELECT 1 FROM room_codex_seats WHERE room_id = ? AND seat = ?",
            (room_id, seat),
        ).fetchone()
    ):
        raise StoreConflict(f"Seat {seat} is already occupied")
    if backfill and connection.execute(
        "SELECT 1 FROM room_codex_backfills WHERE room_id = ? AND seat = ?",
        (room_id, seat),
    ).fetchone():
        raise StoreConflict(f"Seat {seat} already has a Codex player for vacancies")
    if source_deck_id is not None and not connection.execute(
        """
        SELECT 1 FROM decks WHERE deck_id = ? AND owner_guest_id = ?
          AND deck_list_fingerprint = ? AND library_removed_at IS NULL
        """,
        (source_deck_id, owner_guest_id, fingerprint),
    ).fetchone():
        raise StoreNotFound("The selected saved deck changed. Choose it again.")


def _insert_codex_assignment(
    connection: sqlite3.Connection,
    room_id: str,
    seat: str,
    guest_id: str,
    deck_id: str,
    config: CodexSeatConfig,
    deck: DeckDefinition,
    *,
    fingerprint: str,
    preflight: dict[str, Any],
    source_deck_id: str | None,
    backfill: bool,
    now: str,
) -> None:
    from . import store as _store

    # The roster reuses the normal participant foreign key. Codex never
    # has a browser membership or a usable login credential.
    # Seats of the same difficulty share a label, never a guest ID, deck or session.
    label = local_ai_account(config.reasoning_effort) if config.model == LOCAL_AI_MODEL else (
        f"Personal pilot {seat}" if config.model == PERSONAL_MODEL else f"Codex {seat}"
    )
    connection.execute(
        """
        INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at, revoked_at,
                                   is_system_account)
        VALUES (?, ?, ?, ?, ?, ?, 1)
        """,
        (guest_id, _store.token_hash(secrets.token_urlsafe(32)), label, now, now, now),
    )
    connection.execute(
        """
        INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                          definition_json, preflight_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            deck_id,
            guest_id,
            deck.name,
            fingerprint,
            json.dumps(deck.to_dict(), sort_keys=True),
            json.dumps(preflight, sort_keys=True),
            now,
        ),
    )
    place_prepared_codex(
        connection,
        room_id,
        seat,
        guest_id,
        deck_id,
        config,
        source_deck_id,
        ready=_store.programs_ready(preflight),
        backfill=backfill,
    )
    connection.execute("UPDATE rooms SET updated_at = ? WHERE room_id = ?", (now, room_id))


def assign_codex_seat(
    store: ServerStore,
    room_id: str,
    owner_guest_id: str,
    seat: str,
    config: CodexSeatConfig,
    deck: DeckDefinition,
    *,
    fingerprint: str,
    preflight: dict[str, Any],
    replace_own_seat: bool = False,
    source_deck_id: str | None = None,
    token: str | None = None,
    backfill: bool = False,
    shared_source: SharedDeckSource | None = None,
    device: Device | None = None,
) -> str:
    from . import store as _store

    local_ai = config.model == LOCAL_AI_MODEL
    if local_ai and (not token or backfill):
        raise StoreForbidden("A Local AI seat requires the current host session and a fixed seat.")
    if (device is not None) != (config.model == PERSONAL_MODEL) or (
        device is not None and (not token or backfill or shared_source or not source_deck_id)
    ):
        raise StoreForbidden("A personal pilot requires a paired device and an owned deck.")
    if backfill and (token is None or replace_own_seat or source_deck_id is None or has_integrity_blocker(preflight)):
        raise StoreForbidden("A replaceable Codex seat requires the host's permission and a reviewed saved deck.")
    now = _store.utc_now()
    guest_id, deck_id = uuid.uuid4().hex, uuid.uuid4().hex
    with ExitStack() as binding, store._connection(write=True) as connection:
        _validate_codex_seat_target(
            store,
            connection,
            room_id,
            owner_guest_id,
            seat,
            fingerprint=fingerprint,
            replace_own_seat=replace_own_seat,
            source_deck_id=source_deck_id,
            token=token,
            backfill=backfill,
            device=device,
            local_ai=local_ai,
        )
        if shared_source is not None:
            preflight = shared_source.bind_submission(connection, owner_guest_id, preflight)
        if device is not None:
            preflight = {**preflight, "personal_seat": submission_metadata(
                connection, room_id, seat, guest_id, source_deck_id, owner_guest_id, replace_own_seat,
            )}
        _insert_codex_assignment(
            connection,
            room_id,
            seat,
            guest_id,
            deck_id,
            config,
            deck,
            fingerprint=fingerprint,
            preflight=preflight,
            source_deck_id=source_deck_id,
            backfill=backfill,
            now=now,
        )
        if device is not None:
            # The grant and roster must become visible together. A concurrent
            # status read cannot mistake the uncommitted seat for a removal.
            binding.enter_context(store.personal_models.lock)
            store.personal_models.bind(connection, device, SeatBinding(room_id, seat, guest_id))
    return deck_id


def game_codex_seats(store: ServerStore, game_id: str) -> dict[str, CodexSeatConfig]:
    from . import store as _store

    with store._connection() as connection:
        game = connection.execute("SELECT room_id FROM games WHERE game_id = ?", (game_id,)).fetchone()
        return _store._read_codex_seats(connection, game["room_id"]) if game else {}


def restore_lobby_backfill(
    store: ServerStore, connection: sqlite3.Connection, room_id: str, seat: str, owner: str
) -> None:
    if not has_backfills(connection, room_id):
        return
    try:
        store._require_codex_permission(connection, owner)
    except StoreForbidden:
        return
    restore_codex_backfill(connection, room_id, seat)


def require_codex_permission(store: ServerStore, connection: sqlite3.Connection, owner: str) -> None:
    from .permissions import effective_permissions

    if "match.codex" not in effective_permissions(connection, store, owner):
        raise StoreForbidden("Permission required: match.codex")


def require_codex_host_permission(store: ServerStore, game_id: str) -> None:
    with store._connection() as connection:
        owner = connection.execute(
            """
            SELECT r.owner_guest_id FROM games g JOIN rooms r USING (room_id)
            WHERE g.game_id = ?
            """,
            (game_id,),
        ).fetchone()
        if owner is None:
            raise StoreNotFound("Game not found")
        store._require_codex_permission(connection, owner[0])


def reserve_codex_call(
    store: ServerStore, game_id: str, seat: str, *, require_host_permission: bool = False
) -> CodexCallReservation | None:
    with store._connection(write=True) as connection:
        if require_host_permission:
            from .permissions import effective_permissions

            owner = connection.execute(
                """
                SELECT r.owner_guest_id FROM games g JOIN rooms r USING (room_id)
                WHERE g.game_id = ? AND g.status = 'active'
                """,
                (game_id,),
            ).fetchone()
            if owner is None or "match.codex" not in effective_permissions(connection, store, owner[0]):
                return None
        from .admin_dashboard import reserve_pilot_turn

        return reserve_pilot_turn(connection, game_id, seat)


def rotate_paused_codex_threads(store: ServerStore, game_id: str) -> None:
    with store._connection(write=True) as connection:
        updated = connection.execute(
            """
            UPDATE room_codex_seats SET thread_id = NULL, thread_generation = thread_generation + 1
            WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'paused')
              AND model NOT IN (?, ?)
            """,
            (game_id, PERSONAL_MODEL, LOCAL_AI_MODEL),
        )
        if not updated.rowcount:
            raise StoreConflict("Codex seats can only start fresh chats while their game is paused")


def set_codex_speed(
    store: ServerStore,
    room_id: str,
    guest_id: str,
    seat: str,
    ultrafast: bool,
    *,
    game_id: str | None = None,
    token: str | None = None,
) -> CodexSeatConfig:
    from . import store as _store

    with store._connection(write=True) as connection:
        room = connection.execute(
            """
            SELECT r.owner_guest_id, r.status, g.game_id, g.status AS game_status
            FROM rooms r LEFT JOIN games g ON g.room_id = r.room_id WHERE r.room_id = ?
            """,
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["owner_guest_id"] != guest_id:
            raise StoreForbidden("Only the host can change a Codex seat's speed")
        if token is not None:
            _store.require_session(connection, guest_id, token)
            store._require_codex_permission(connection, guest_id)
        if game_id is None and room["status"] != "open":
            raise StoreConflict("This room has already started")
        if game_id is not None and (room["game_id"] != game_id or room["game_status"] not in {"active", "paused"}):
            raise StoreConflict("Codex speed can only change during an unfinished match")
        seat_row = connection.execute(
            "SELECT ultrafast_available FROM room_codex_seats WHERE room_id = ? AND seat = ? AND model NOT IN (?, ?)",
            (room_id, seat, PERSONAL_MODEL, LOCAL_AI_MODEL),
        ).fetchone()
        if seat_row is None:
            raise StoreNotFound("Codex seat not found")
        if ultrafast and not seat_row["ultrafast_available"]:
            raise StoreConflict("This model does not offer Ultrafast")
        updated = connection.execute(
            "UPDATE room_codex_seats SET ultrafast = ? WHERE room_id = ? AND seat = ? RETURNING *",
            (int(ultrafast), room_id, seat),
        ).fetchone()
        if game_id is None:
            note_lobby_action(connection, room_id, lobby_time())
        return CodexSeatConfig.from_row(updated)


def release_codex_call(store: ServerStore, game_id: str, seat: str, used_count: int, generation: int) -> None:
    with store._connection(write=True) as connection:
        connection.execute(
            """
            UPDATE room_codex_seats SET calls_used = calls_used - 1
            WHERE room_id = (SELECT room_id FROM games WHERE game_id = ?)
              AND seat = ? AND calls_used = ? AND calls_used > 0 AND thread_generation = ?
            """,
            (game_id, seat, used_count, generation),
        )


def forget_codex_thread(
    store: ServerStore, game_id: str, seat: str, thread_id: str, used_count: int, generation: int
) -> None:
    with store._connection(write=True) as connection:
        connection.execute(
            """
            UPDATE room_codex_seats SET thread_id = NULL, thread_generation = thread_generation + 1
            WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
              AND seat = ? AND calls_used = ? AND thread_generation = ? AND thread_id = ?
            """,
            (game_id, seat, used_count, generation, thread_id),
        )


def remember_codex_thread(
    store: ServerStore,
    game_id: str,
    seat: str,
    thread_id: str,
    used_count: int,
    generation: int,
    *,
    bind_if_missing: bool = True,
) -> None:
    # The usual result verifies an existing binding. An unchanged thread does
    # not need to wait for unrelated writes to the shared control database.
    with store._connection() as connection:
        bound = connection.execute(
            """
            SELECT thread_id FROM room_codex_seats
            WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
              AND seat = ? AND calls_used = ? AND thread_generation = ?
            """,
            (game_id, seat, used_count, generation),
        ).fetchone()
    if bound is not None and bound["thread_id"] == thread_id:
        return
    if not bind_if_missing or bound is None or bound["thread_id"] is not None:
        raise StoreConflict("Codex changed its assigned seat session")

    # The first result still binds the thread in a conditional transaction,
    # including when a different runner changed the reservation after the read.
    with store._connection(write=True) as connection:
        try:
            row = connection.execute(
                """
                UPDATE room_codex_seats SET thread_id = ?
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
                  AND seat = ? AND calls_used = ? AND thread_generation = ?
                  AND (thread_id IS NULL OR thread_id = ?)
                """,
                (thread_id, game_id, seat, used_count, generation, thread_id),
            )
        except sqlite3.IntegrityError as exc:
            raise StoreConflict("The Codex session already belongs to a different seat") from exc
        if not row.rowcount:
            raise StoreConflict("Codex changed its assigned seat session")
