"""Prove each personal seat from its immutable source and current room participant."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import sqlite3
from typing import Any

from .lobby_lifecycle import is_room_banned, lobby_is_active, lobby_time
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound


PERSONAL_MODEL = "personal:mcp"
PERSONAL_PROFILE = "personal-v1"


@dataclass(frozen=True, slots=True, repr=False)
class PersonalSeat:
    room: str
    seat: str
    participant: str
    submitted: str
    owner: str
    name: str
    game_id: str | None
    status: str
    replaced: bool
    previous_deck: str | None
    previous_ready: bool


def _assignment(room: str, seat: str, participant: str, source: str, owner: str) -> str:
    # A consistency check only. Access always comes from the server-owned foreign keys.
    return sha256(json.dumps([room, seat, participant, source, owner]).encode()).hexdigest()


def submission_metadata(
    db: sqlite3.Connection, room: str, seat: str, participant: str, source: str, owner: str, replace: bool,
) -> dict[str, Any]:
    previous = db.execute(
        "SELECT deck_id, ready FROM room_seats WHERE room_id = ? AND seat = ?", (room, seat),
    ).fetchone()
    return {
        "assignment": _assignment(room, seat, participant, source, owner),
        "replaced": replace,
        "previous_deck": previous["deck_id"] if replace else None,
        "previous_ready": bool(replace and previous["ready"]),
    }


def personal_seats(
    db: sqlite3.Connection, *, room: str | None = None, owner: str | None = None, include_closed: bool = False,
) -> list[PersonalSeat]:
    # The source revision belongs to the player. The frozen submission belongs
    # to the unique system participant occupying this seat. Never infer the
    # player from the current host, a display name, a prompt or a request.
    predicates = ["c.model = ?"]
    params = [PERSONAL_MODEL]
    if room is not None:
        predicates.append("c.room_id = ?")
        params.append(room)
    if owner is not None:
        predicates.append("source.owner_guest_id = ?")
        params.append(owner)
    if not include_closed:
        predicates.append("(r.status = 'open' OR g.status IN ('active', 'paused'))")
    rows = db.execute("""
        SELECT s.room_id, s.seat, s.guest_id, s.deck_id, c.source_deck_id, c.reasoning_effort,
               source.owner_guest_id AS controller, frozen.name, frozen.preflight_json,
               r.owner_guest_id AS host, r.status AS room_status, m.spectator,
               g.game_id, g.status AS game_status
        FROM room_codex_seats c
        JOIN room_seats s USING(room_id, seat)
        JOIN rooms r ON r.room_id = s.room_id
        JOIN guest_sessions bot ON bot.guest_id = s.guest_id AND bot.is_system_account = 1
        JOIN decks frozen ON frozen.deck_id = s.deck_id AND frozen.owner_guest_id = s.guest_id
        JOIN decks source ON source.deck_id = c.source_deck_id
                         AND source.deck_list_fingerprint = frozen.deck_list_fingerprint
        JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = source.owner_guest_id
        JOIN guest_sessions player ON player.guest_id = m.guest_id
                                  AND player.revoked_at IS NULL AND player.is_system_account = 0
        LEFT JOIN games g ON g.room_id = s.room_id
        WHERE """ + " AND ".join(predicates) + " ORDER BY r.updated_at DESC, s.seat", params)
    result = []
    for row in rows:
        identity, controller = row["room_id"], row["controller"]
        if is_room_banned(db, identity, controller):
            continue
        try:
            preflight = json.loads(row["preflight_json"])
        except (TypeError, ValueError, RecursionError):
            continue
        if not isinstance(preflight, dict):
            continue
        previous = None
        ready = False
        if row["reasoning_effort"] == PERSONAL_PROFILE:
            stamp = preflight.get("personal_seat")
            if not isinstance(stamp, dict) or stamp.get("assignment") != _assignment(
                identity, row["seat"], row["guest_id"], row["source_deck_id"], controller,
            ):
                continue
            replaced = stamp.get("replaced")
            if type(replaced) is not bool or replaced and not row["spectator"]:
                continue
            previous = stamp.get("previous_deck")
            if previous is not None and not isinstance(previous, str):
                continue
            ready = stamp.get("previous_ready") is True
        else:
            # Legacy personal pilots were host-only. Missing proof never transfers ownership.
            if row["reasoning_effort"] != "personal" or controller != row["host"] or "personal_seat" in preflight:
                continue
            replaced = row["seat"] == "A" and bool(row["spectator"])
        result.append(PersonalSeat(
            identity, row["seat"], row["guest_id"], row["deck_id"], controller, row["name"],
            row["game_id"], row["game_status"] or row["room_status"], replaced, previous, ready,
        ))
    return result


def delegated_seat(db: sqlite3.Connection, room: str, guest: str) -> PersonalSeat | None:
    return next((p for p in personal_seats(db, room=room, owner=guest, include_closed=True) if p.replaced), None)


def reclaim(db: sqlite3.Connection, seat: PersonalSeat, now: str) -> None:
    if seat.status != "open" or seat.game_id or not lobby_is_active(db, seat.room, lobby_time()):
        raise StoreConflict("Only an open lobby seat can be reclaimed.")
    if not seat.replaced:
        raise StoreForbidden("Only the original player can reclaim this seat.")
    if db.execute("SELECT 1 FROM room_seats WHERE room_id=? AND guest_id=?", (seat.room, seat.owner)).fetchone():
        raise StoreConflict("You already occupy a seat.")
    original = db.execute(
        "SELECT deck_id FROM decks WHERE deck_id = ? AND owner_guest_id = ?",
        (seat.previous_deck, seat.owner),
    ).fetchone()
    if not db.execute("""
        UPDATE room_seats SET guest_id=?, deck_id=?, ready=?
        WHERE room_id=? AND seat=? AND guest_id=? AND deck_id=?
    """, (seat.owner, original[0] if original else None, int(bool(original and seat.previous_ready)),
          seat.room, seat.seat, seat.participant, seat.submitted)).rowcount:
        raise StoreNotFound("The pilot changed. Refresh the room.")
    db.execute("DELETE FROM room_codex_seats WHERE room_id=? AND seat=? AND model=?",
               (seat.room, seat.seat, PERSONAL_MODEL))
    db.execute("DELETE FROM decks WHERE deck_id=? AND owner_guest_id=?", (seat.submitted, seat.participant))
    db.execute("DELETE FROM guest_sessions WHERE guest_id=? AND is_system_account=1", (seat.participant,))
    db.execute("UPDATE room_members SET spectator=0 WHERE room_id=? AND guest_id=?", (seat.room, seat.owner))
    db.execute("UPDATE rooms SET updated_at=? WHERE room_id=?", (now, seat.room))
