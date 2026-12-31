"""Owner-scoped practice setups and credentialless scripted seats."""

from __future__ import annotations

from dataclasses import dataclass
import json
import secrets
import sqlite3
from typing import Any, Literal
from uuid import uuid4

from quorune import deck_list_fingerprint
from quorune.deck import DeckDefinition, DeckEntry

from .campaign_store import RULES as CAMPAIGN_RULES
from .guided_practice import COURSES, DUEL, LEGACY_DUEL, SEED, TABLE, student_deck
from .lesson_positions import RECIPES, TOPICS, position
from .store import ServerStore, StoreConflict, StoreNotFound, require_session, token_hash, utc_now


StartingSeat = Literal["A", "B"]
_OPPONENT_RECIPE = "passing-v1"
TUTORIAL_RECIPES = tuple(COURSES) + tuple(RECIPES)


def initialize_practice(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS practice_setups (
            setup_id TEXT PRIMARY KEY,
            owner_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            name TEXT NOT NULL,
            source_deck_id TEXT NOT NULL REFERENCES decks(deck_id),
            definition_json TEXT NOT NULL,
            catalog_hash TEXT NOT NULL,
            seed INTEGER NOT NULL,
            first_player TEXT NOT NULL CHECK(first_player IN ('A', 'B')),
            opponent_recipe TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS practice_rooms (
            room_id TEXT PRIMARY KEY REFERENCES rooms(room_id),
            setup_id TEXT NOT NULL REFERENCES practice_setups(setup_id),
            owner_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            opponent_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
            blocked_revision INTEGER,
            blocked_decision TEXT
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS practice_setups_owner ON practice_setups(owner_guest_id, created_at)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS practice_rooms_owner ON practice_rooms(owner_guest_id)
    """)


@dataclass(frozen=True, slots=True)
class PracticeSetup:
    setup_id: str
    name: str
    source_deck_id: str
    deck: DeckDefinition
    catalog_hash: str
    seed: int
    first_player: StartingSeat
    opponent_recipe: str

    def summary(self) -> dict[str, Any]:
        return {
            "setup_id": self.setup_id, "name": self.name, "deck_name": self.deck.name,
            "first_player": self.first_player,
        }


@dataclass(frozen=True, slots=True)
class PracticeRoom:
    room_id: str
    owner_deck_id: str
    opponent_deck_id: str
    extra_deck_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PracticeScript:
    game_id: str
    room_id: str
    opponent_guest_id: str
    seat: str = "B"
    lesson: bool = False
    topic: str | None = None


def _setup(row: sqlite3.Row) -> PracticeSetup:
    return PracticeSetup(
        setup_id=row["setup_id"], name=row["name"], source_deck_id=row["source_deck_id"],
        deck=DeckDefinition.from_dict(json.loads(row["definition_json"])),
        catalog_hash=row["catalog_hash"], seed=row["seed"], first_player=row["first_player"],
        opponent_recipe=row["opponent_recipe"],
    )


def save_practice_setup(
    store: ServerStore, owner: str, *, name: str, deck_id: str, deck: DeckDefinition,
    catalog_hash: str, first_player: StartingSeat,
) -> PracticeSetup:
    setup_id = uuid4().hex
    seed = secrets.randbits(63)
    with store._connection(write=True) as connection:
        original = connection.execute("""
            SELECT definition_json FROM decks
            WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
        """, (deck_id, owner)).fetchone()
        if original is None:
            raise StoreNotFound("Saved deck not found")
        if DeckDefinition.from_dict(json.loads(original["definition_json"])).to_dict() != deck.to_dict():
            raise StoreConflict("The selected deck changed while the setup was being saved.")
        connection.execute("""
            INSERT INTO practice_setups(setup_id, owner_guest_id, name, source_deck_id, definition_json,
                                        catalog_hash, seed, first_player, opponent_recipe, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (setup_id, owner, name, deck_id, original["definition_json"], catalog_hash, seed, first_player,
              _OPPONENT_RECIPE, utc_now()))
    return PracticeSetup(setup_id, name, deck_id, deck, catalog_hash, seed, first_player, _OPPONENT_RECIPE)


def lesson_setup(store: ServerStore, owner: str, recipe: str, catalog_hash: str) -> PracticeSetup:
    if recipe not in COURSES and recipe not in RECIPES:
        raise StoreConflict("Unknown lesson.")
    with store._connection(write=True) as connection:
        row = connection.execute("""
            SELECT * FROM practice_setups
            WHERE owner_guest_id = ? AND opponent_recipe = ? AND catalog_hash = ?
        """, (owner, recipe, catalog_hash)).fetchone()
        if row is not None:
            return _setup(row)
        if topic := RECIPES.get(recipe):
            seed, first, (deck, _) = position(topic)
            title = "Learn to play · " + TOPICS[topic]
        else:
            seed, first, deck = SEED, "A", student_deck(recipe)
            title = "Learn to play · " + ("Four players" if recipe == TABLE else "Duel")
        deck_id, setup_id, now = uuid4().hex, uuid4().hex, utc_now()
        payload = json.dumps(deck.to_dict(), sort_keys=True)
        # As with normal practice decks, this private snapshot never appears
        # in the student's collection, editor or public browsing.
        connection.execute("""
            INSERT INTO decks(deck_id,owner_guest_id,name,deck_list_fingerprint,definition_json,
                              preflight_json,created_at,library_removed_at)
            VALUES (?,?,?,?,?,'{}',?,?)
        """, (deck_id, owner, deck.name, deck_list_fingerprint(deck), payload, now, now))
        connection.execute("""
            INSERT INTO practice_setups(setup_id,owner_guest_id,name,source_deck_id,definition_json,
                catalog_hash,seed,first_player,opponent_recipe,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (setup_id, owner, title, deck_id, payload, catalog_hash, seed, first, recipe, now))
        return PracticeSetup(setup_id, title, deck_id, deck, catalog_hash, seed, first, recipe)


def lesson_for_room(store: ServerStore, *, room_id: str | None = None, game_id: str | None = None) -> str | None:
    with store._connection() as connection:
        row = connection.execute("""
            SELECT s.opponent_recipe FROM practice_rooms p JOIN practice_setups s USING(setup_id)
            WHERE p.room_id = COALESCE(?, (SELECT room_id FROM games WHERE game_id = ?))
        """, (room_id, game_id)).fetchone()
        if row is None:
            return None
        # Preserve the three-turn checkpoint contract for older saved duels.
        recipe = row["opponent_recipe"]
        return "legacy_duel" if recipe == LEGACY_DUEL else (COURSES | RECIPES).get(recipe)


def practice_setup(store: ServerStore, owner: str, setup_id: str) -> PracticeSetup:
    with store._connection() as connection:
        row = connection.execute("""
            SELECT * FROM practice_setups WHERE setup_id = ? AND owner_guest_id = ? AND opponent_recipe != ?
        """, (setup_id, owner, CAMPAIGN_RULES)).fetchone()
    if row is None:
        raise StoreNotFound("Practice setup not found")
    return _setup(row)


def practice_library(store: ServerStore, owner: str) -> dict[str, Any]:
    with store._connection() as connection:
        setups = connection.execute("""
            SELECT setup_id, name, json_extract(definition_json, '$.name') AS deck_name, first_player
            FROM practice_setups WHERE owner_guest_id = ?
              AND opponent_recipe NOT IN (SELECT value FROM json_each(?))
            ORDER BY created_at DESC, setup_id
        """, (owner, json.dumps((*TUTORIAL_RECIPES, CAMPAIGN_RULES)))).fetchall()
        runs = connection.execute("""
            SELECT game.game_id, game.room_id, game.status, setup.setup_id, setup.name, game.updated_at
            FROM practice_rooms practice JOIN practice_setups setup ON setup.setup_id = practice.setup_id
            JOIN games game ON game.room_id = practice.room_id
            WHERE practice.owner_guest_id = ?
              AND setup.opponent_recipe NOT IN (SELECT value FROM json_each(?))
            ORDER BY game.updated_at DESC, game.game_id LIMIT 30
        """, (owner, json.dumps((*TUTORIAL_RECIPES, CAMPAIGN_RULES)))).fetchall()
    return {"setups": [dict(row) for row in setups], "runs": [dict(row) for row in runs]}


def practice_opponent_deck(recipe: str) -> DeckDefinition:
    if recipe != _OPPONENT_RECIPE:
        raise StoreConflict("This setup needs its original practice opponent.")
    return DeckDefinition(
        "Passing opponent",
        [DeckEntry("Yargle and Multani", 1, "commander"), DeckEntry("Swamp", 99)],
        ["Yargle and Multani"],
    )


def create_practice_room(
    store: ServerStore, owner: str, setup: PracticeSetup,
    opponent: DeckDefinition, preflights: tuple[dict[str, Any], ...], *, extra: tuple[DeckDefinition, ...] = (),
) -> PracticeRoom:
    expected = 4 if setup.opponent_recipe == TABLE else 2
    if len(extra) + 2 != expected or len(preflights) != expected:
        raise StoreConflict("Practice roster does not match the setup.")
    owner_deck_id, opponent_deck_id, opponent_id = (uuid4().hex for _ in range(3))
    extra_decks = tuple(uuid4().hex for _ in extra)
    guests = [opponent_id, *(uuid4().hex for _ in extra)]
    now = utc_now()
    with store._connection(write=True) as connection:
        if connection.execute("""
            SELECT 1 FROM practice_setups WHERE setup_id = ? AND owner_guest_id = ?
        """, (setup.setup_id, owner)).fetchone() is None:
            raise StoreNotFound("Practice setup not found")
        room, _ = store._insert_room(connection, owner, seed=setup.seed, player_count=expected, visibility="invite")
        # A practice opponent has a roster row but no usable credential or
        # browser membership. The saved record still uses normal player seats.
        for seat, bot in zip("BCD", guests):
            name = "Opponent " + seat if setup.opponent_recipe in COURSES else "Passing opponent"
            connection.execute("""
                INSERT INTO guest_sessions(guest_id,token_hash,display_name,created_at,expires_at,revoked_at,
                                           is_system_account)
                VALUES (?,?,?,?,?,?,1)
            """, (bot, token_hash(secrets.token_urlsafe(32)), name, now, now, now))
        connection.execute("""
            INSERT INTO practice_rooms(room_id, setup_id, owner_guest_id, opponent_guest_id)
            VALUES (?, ?, ?, ?)
        """, (room, setup.setup_id, owner, opponent_id))
        for seat, guest, deck_id, deck, preflight in zip(
            "ABCD"[:expected], (owner, *guests), (owner_deck_id, opponent_deck_id, *extra_decks),
            (setup.deck, opponent, *extra), preflights, strict=True,
        ):
            connection.execute("""
                INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint, definition_json,
                                  preflight_json, created_at, library_removed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (deck_id, guest, deck.name, deck_list_fingerprint(deck), json.dumps(deck.to_dict(), sort_keys=True),
                  json.dumps(preflight, sort_keys=True), now, now))
            connection.execute("""
                UPDATE room_seats SET guest_id = ?, deck_id = ?, ready = 1
                WHERE room_id = ? AND seat = ?
            """, (guest, deck_id, room, seat))
    return PracticeRoom(room, owner_deck_id, opponent_deck_id, extra_decks)


def close_unstarted_practice_room(store: ServerStore, room_id: str) -> None:
    with store._connection(write=True) as connection:
        connection.execute("""
            UPDATE rooms SET status = 'closed' WHERE room_id = ? AND status = 'open'
                AND EXISTS (SELECT 1 FROM practice_rooms practice WHERE practice.room_id = rooms.room_id)
                AND NOT EXISTS (SELECT 1 FROM games game WHERE game.room_id = rooms.room_id)
        """, (room_id,))


def owned_tutorial_status(store: ServerStore, game_id: str, guest_id: str, token: str) -> str | None:
    """Identify the student's game from durable room and setup ownership, never client flags."""
    with store._connection() as connection:
        connection.execute("BEGIN")
        require_session(connection, guest_id, token)
        row = connection.execute("""
            SELECT g.status, s.opponent_recipe
            FROM games g JOIN practice_rooms p ON p.room_id = g.room_id
            JOIN practice_setups s ON s.setup_id = p.setup_id AND s.owner_guest_id = p.owner_guest_id
            JOIN rooms r ON r.room_id = g.room_id AND r.owner_guest_id = p.owner_guest_id
            JOIN room_members m ON m.room_id = g.room_id AND m.guest_id = p.owner_guest_id AND m.spectator = 0
            JOIN room_seats a ON a.room_id = g.room_id AND a.seat = 'A' AND a.guest_id = p.owner_guest_id
            WHERE g.game_id = ? AND p.owner_guest_id = ?
        """, (game_id, guest_id)).fetchone()
    return row["status"] if row is not None and row["opponent_recipe"] in TUTORIAL_RECIPES else None


def practice_game_view(
    store: ServerStore, game_id: str, owner: str, revision: int,
) -> dict[str, Any] | None:
    with store._connection() as connection:
        row = connection.execute("""
            SELECT p.setup_id, s.name, s.opponent_recipe, (p.blocked_revision = ? AND p.blocked_decision IS NOT NULL) AS blocked
            FROM games g JOIN practice_rooms p ON p.room_id = g.room_id
            JOIN practice_setups s ON s.setup_id = p.setup_id
            WHERE g.game_id = ? AND p.owner_guest_id = ?
        """, (revision, game_id, owner)).fetchone()
    if row is None:
        return None
    if row["opponent_recipe"] == CAMPAIGN_RULES:
        return {"campaign": True}
    result = dict(row)
    lesson = (COURSES | RECIPES).get(result.pop("opponent_recipe"))
    if lesson:
        result["lesson"] = lesson
    result["blocked"] = bool(row["blocked"])
    return result


def practice_script_for_game(store: ServerStore, game_id: str, seat: str = "B") -> PracticeScript | None:
    if seat not in ("B", "C", "D"):
        return None
    with store._connection() as connection:
        row = connection.execute("""
            SELECT p.room_id, pilot.guest_id AS opponent_guest_id, s.opponent_recipe
            FROM games g JOIN practice_rooms p ON p.room_id = g.room_id
            JOIN practice_setups s ON s.setup_id=p.setup_id AND s.owner_guest_id=p.owner_guest_id
            JOIN room_seats pilot ON pilot.room_id=p.room_id AND pilot.seat=?
            JOIN rooms r ON r.room_id = p.room_id
            JOIN room_seats a ON a.room_id = p.room_id AND a.seat = 'A' AND a.guest_id = p.owner_guest_id
            JOIN room_seats b ON b.room_id = p.room_id AND b.seat = 'B' AND b.guest_id = p.opponent_guest_id
            JOIN guest_sessions bot ON bot.guest_id = pilot.guest_id AND bot.is_system_account = 1
            WHERE g.game_id = ? AND g.status IN ('active', 'paused') AND r.status = 'active'
              AND r.visibility = 'invite'
              AND r.owner_guest_id = p.owner_guest_id AND bot.revoked_at IS NOT NULL
              AND ((s.opponent_recipe=? AND r.seat_count=4)
                OR (s.opponent_recipe IN (SELECT value FROM json_each(?)) AND r.seat_count=2 AND pilot.seat='B'))
              AND NOT EXISTS (SELECT 1 FROM room_members m WHERE m.room_id = p.room_id AND m.guest_id = pilot.guest_id)
              AND NOT EXISTS (SELECT 1 FROM room_codex_seats codex WHERE codex.room_id = p.room_id)
        """, (seat, game_id, TABLE, json.dumps([_OPPONENT_RECIPE, DUEL, LEGACY_DUEL, *RECIPES]))).fetchone()
    if row is None:
        return None
    return PracticeScript(game_id, row["room_id"], row["opponent_guest_id"], seat,
                          row["opponent_recipe"] in COURSES, RECIPES.get(row["opponent_recipe"]))


def hold_practice_decision(store: ServerStore, binding: PracticeScript, revision: int, decision_id: str) -> bool:
    with store._connection(write=True) as connection:
        updated = connection.execute("""
            UPDATE practice_rooms SET blocked_revision = ?, blocked_decision = ?
            WHERE room_id = ? AND EXISTS (SELECT 1 FROM room_seats pilot
                WHERE pilot.room_id = practice_rooms.room_id AND pilot.seat = ? AND pilot.guest_id = ?)
              AND (blocked_revision IS NOT ? OR blocked_decision IS NOT ?)
              AND EXISTS (SELECT 1 FROM games g WHERE g.game_id = ? AND g.room_id = practice_rooms.room_id
                          AND g.state_revision = ? AND g.status = 'active')
        """, (revision, decision_id, binding.room_id, binding.seat, binding.opponent_guest_id, revision, decision_id,
              binding.game_id, revision))
    return bool(updated.rowcount)
