"""Private reporting of completed matches by their recorded club participants."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from .clubs import _allowed_club
from .match_profile_metrics import CompletedGameOutcome, read_completed_game_outcome
from .store import ServerStore, StoreConflict, StoreNotFound, utc_now


_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS private_club_match_reports (
        report_id TEXT PRIMARY KEY NOT NULL,
        club_id TEXT NOT NULL REFERENCES private_clubs(club_id) ON DELETE CASCADE,
        game_id TEXT NOT NULL REFERENCES games(game_id),
        state_revision INTEGER NOT NULL,
        state_hash TEXT NOT NULL,
        roster_hash TEXT NOT NULL,
        ended_at TEXT NOT NULL,
        winner_seat TEXT,
        draw INTEGER NOT NULL CHECK (draw IN (0, 1)),
        reporter_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
        confirmed_by TEXT REFERENCES guest_sessions(guest_id),
        confirmed_at TEXT,
        UNIQUE (club_id, game_id),
        CHECK ((draw=1 AND winner_seat IS NULL) OR (draw=0 AND winner_seat IS NOT NULL)),
        CHECK ((confirmed_by IS NULL) = (confirmed_at IS NULL)),
        CHECK (confirmed_by IS NULL OR confirmed_by<>reporter_guest_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS private_club_match_reports_recent
    ON private_club_match_reports(club_id, ended_at DESC, report_id)
    """,
    """
    CREATE TABLE IF NOT EXISTS private_club_match_players (
        report_id TEXT NOT NULL REFERENCES private_club_match_reports(report_id) ON DELETE CASCADE,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
        seat TEXT NOT NULL,
        PRIMARY KEY (report_id, guest_id),
        UNIQUE (report_id, seat)
    )
    """,
)

_ACTIVE_MEMBERS = """
    WITH club_players(guest_id, member_id) AS (
        SELECT owner_guest_id, 'owner' FROM private_clubs WHERE club_id=:club
        UNION ALL
        SELECT guest_id, member_id FROM private_club_members WHERE club_id=:club
    ), active_members AS (
        SELECT p.guest_id, p.member_id, g.display_name FROM club_players p
        JOIN guest_sessions g ON g.guest_id=p.guest_id AND g.revoked_at IS NULL AND g.is_system_account=0
    )
"""


@dataclass(frozen=True, slots=True)
class _Match:
    game_id: str
    record_path: str
    state_revision: int
    seats: tuple[tuple[str, str], ...]

    @property
    def roster_hash(self) -> str:
        return sha256(json.dumps(self.seats, separators=(",", ":")).encode()).hexdigest()


def initialize_club_standings(connection: sqlite3.Connection) -> None:
    for statement in _SCHEMA:
        connection.execute(statement)


def _match_seats(connection: sqlite3.Connection, room_id: str) -> tuple[tuple[str, str], ...]:
    rows = connection.execute(
        "SELECT seat, guest_id FROM room_seats WHERE room_id=? AND guest_id IS NOT NULL ORDER BY seat",
        (room_id,),
    )
    return tuple((row["seat"], row["guest_id"]) for row in rows)


def _seated_match(connection: sqlite3.Connection, game_id: str, guest_id: str) -> _Match:
    game = connection.execute("""
        SELECT g.room_id, g.status, g.record_path, g.state_revision FROM games g
        JOIN room_seats s ON s.room_id=g.room_id AND s.guest_id=?
        WHERE g.game_id=?
    """, (guest_id, game_id)).fetchone()
    if game is None:
        raise StoreNotFound("Match not found.")
    if game["status"] != "complete":
        raise StoreConflict("Only completed matches can be reported.")
    return _Match(game_id, game["record_path"], game["state_revision"], _match_seats(connection, game["room_id"]))


def _active_members(connection: sqlite3.Connection, club_id: str) -> dict[str, sqlite3.Row]:
    rows = connection.execute(_ACTIVE_MEMBERS + "SELECT * FROM active_members", {"club": club_id})
    return {row["guest_id"]: row for row in rows}


def _club_seats(
    seats: tuple[tuple[str, str], ...], members: dict[str, sqlite3.Row],
) -> dict[str, str]:
    return {seat: guest for seat, guest in seats if guest in members}


def _verified_outcome(record_root: Path, match: _Match) -> CompletedGameOutcome:
    outcome = read_completed_game_outcome(
        record_root, match.record_path, game_id=match.game_id, state_revision=match.state_revision,
    )
    if outcome is None or set(outcome.seats) != {seat for seat, _ in match.seats}:
        raise StoreConflict("This match does not have a verified result.")
    return outcome


def _check_report(row: sqlite3.Row, match: _Match, outcome: CompletedGameOutcome) -> None:
    if (row["state_revision"], row["state_hash"], row["roster_hash"], row["ended_at"],
        row["winner_seat"], bool(row["draw"])) != (
        match.state_revision, outcome.final_state_hash, match.roster_hash, outcome.ended_at,
        outcome.winner, outcome.draw,
    ):
        raise StoreConflict("The saved match no longer agrees with its club report.")


def _eligible_seats(
    connection: sqlite3.Connection, club_id: str, match: _Match,
) -> dict[str, str]:
    seats = _club_seats(match.seats, _active_members(connection, club_id))
    if len(seats) < 2:
        raise StoreConflict("Two current club members from this match are needed to report it.")
    return seats


def report_match(
    store: ServerStore, record_root: Path, club_id: str, guest_id: str, game_id: str,
) -> str:
    with store._connection() as connection:
        connection.execute("BEGIN")
        _allowed_club(connection, club_id, guest_id)
        match = _seated_match(connection, game_id, guest_id)
        _eligible_seats(connection, club_id, match)
    outcome = _verified_outcome(record_root, match)

    with store._connection(write=True) as connection:
        _allowed_club(connection, club_id, guest_id)
        if _seated_match(connection, game_id, guest_id) != match:
            raise StoreConflict("This match changed. Reload the club standings and try again.")
        seats = _eligible_seats(connection, club_id, match)
        row = connection.execute("""
            SELECT * FROM private_club_match_reports WHERE club_id=? AND game_id=?
        """, (club_id, game_id)).fetchone()
        if row is not None:
            _check_report(row, match, outcome)
            if row["confirmed_at"] is None and row["reporter_guest_id"] not in seats.values():
                connection.execute("""
                    UPDATE private_club_match_reports SET reporter_guest_id=? WHERE report_id=?
                """, (guest_id, row["report_id"]))
            return row["report_id"]
        report_id = uuid4().hex
        connection.execute("""
            INSERT INTO private_club_match_reports (
                report_id, club_id, game_id, state_revision, state_hash, roster_hash, ended_at,
                winner_seat, draw, reporter_guest_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (report_id, club_id, game_id, match.state_revision, outcome.final_state_hash, match.roster_hash,
              outcome.ended_at, outcome.winner, int(outcome.draw), guest_id))
    return report_id


def _confirmation_inputs(
    connection: sqlite3.Connection, club_id: str, guest_id: str, report_id: str,
) -> tuple[sqlite3.Row, _Match, dict[str, str]]:
    _allowed_club(connection, club_id, guest_id)
    row = connection.execute("""
        SELECT * FROM private_club_match_reports WHERE club_id=? AND report_id=?
    """, (club_id, report_id)).fetchone()
    if row is None:
        raise StoreNotFound("Match report not found.")
    match = _seated_match(connection, row["game_id"], guest_id)
    if row["reporter_guest_id"] == guest_id:
        raise StoreConflict("Another club member from this match must confirm the result.")
    seats = _club_seats(match.seats, _active_members(connection, club_id))
    if row["confirmed_at"] is None and row["reporter_guest_id"] not in seats.values():
        raise StoreConflict("A current club member from this match must report it again.")
    return row, match, seats


def confirm_match(
    store: ServerStore, record_root: Path, club_id: str, guest_id: str, report_id: str,
) -> None:
    with store._connection() as connection:
        connection.execute("BEGIN")
        _, match, _ = _confirmation_inputs(connection, club_id, guest_id, report_id)
    outcome = _verified_outcome(record_root, match)

    with store._connection(write=True) as connection:
        row, current, seats = _confirmation_inputs(connection, club_id, guest_id, report_id)
        if current != match:
            raise StoreConflict("This match changed. Reload the club standings and try again.")
        _check_report(row, current, outcome)
        if row["confirmed_at"] is not None:
            return
        connection.execute("""
            UPDATE private_club_match_reports SET confirmed_by=?, confirmed_at=? WHERE report_id=?
        """, (guest_id, utc_now(), report_id))
        connection.executemany("""
            INSERT INTO private_club_match_players(report_id, guest_id, seat) VALUES (?, ?, ?)
        """, ((report_id, guest, seat) for seat, guest in seats.items()))


def _result_view(
    row: sqlite3.Row, seats: dict[str, str], members: dict[str, sqlite3.Row],
) -> dict[str, Any]:
    names = {seat: members[guest]["display_name"] for seat, guest in seats.items() if guest in members}
    return {
        "id": row["report_id"], "ended_at": row["ended_at"], "draw": bool(row["draw"]),
        "winner_name": names.get(row["winner_seat"]), "players": list(names.values()),
    }


def _standings(connection: sqlite3.Connection, club_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(_ACTIVE_MEMBERS + """
        SELECT m.member_id AS id, m.display_name, COUNT(*) AS matches,
            SUM(CASE WHEN p.seat=r.winner_seat THEN 1 ELSE 0 END) AS wins, SUM(r.draw) AS draws
        FROM private_club_match_reports r
        JOIN private_club_match_players p ON p.report_id=r.report_id
        JOIN active_members m ON m.guest_id=p.guest_id
        WHERE r.club_id=:club AND r.confirmed_at IS NOT NULL
        GROUP BY m.guest_id
        ORDER BY wins DESC, draws DESC, m.display_name COLLATE NOCASE, m.member_id
    """, {"club": club_id}).fetchall()
    return [{**dict(row), "losses": row["matches"] - row["wins"] - row["draws"]} for row in rows]


def _reportable_matches(
    connection: sqlite3.Connection, club_id: str, guest_id: str, members: dict[str, sqlite3.Row],
) -> list[dict[str, Any]]:
    rows = connection.execute(_ACTIVE_MEMBERS + """
        SELECT g.game_id AS id, g.updated_at AS ended_at, g.room_id FROM games g
        JOIN room_seats s ON s.room_id=g.room_id AND s.guest_id=:guest
        LEFT JOIN private_club_match_reports r ON r.game_id=g.game_id AND r.club_id=:club
        WHERE g.status='complete' AND (r.report_id IS NULL OR (
            r.confirmed_at IS NULL AND NOT EXISTS (
                SELECT 1 FROM active_members m WHERE m.guest_id=r.reporter_guest_id
            )
        )) AND EXISTS (
            SELECT 1 FROM room_seats teammate JOIN active_members m ON m.guest_id=teammate.guest_id
            WHERE teammate.room_id=g.room_id AND teammate.guest_id<>:guest
        )
        ORDER BY g.updated_at DESC, g.game_id LIMIT 24
    """, {"club": club_id, "guest": guest_id})
    return [{
        "id": row["id"], "ended_at": row["ended_at"],
        "other_players": [
            members[player]["display_name"] for _, player in _match_seats(connection, row["room_id"])
            if player != guest_id and player in members
        ],
    } for row in rows]


def _recent_results(
    connection: sqlite3.Connection, club_id: str, guest_id: str, members: dict[str, sqlite3.Row],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    confirmed = connection.execute("""
        SELECT * FROM private_club_match_reports WHERE club_id=? AND confirmed_at IS NOT NULL
        ORDER BY ended_at DESC, report_id LIMIT 24
    """, (club_id,)).fetchall()
    pending = connection.execute("""
        SELECT r.*, g.room_id FROM private_club_match_reports r
        JOIN games g ON g.game_id=r.game_id AND g.status='complete' AND g.state_revision=r.state_revision
        JOIN room_seats s ON s.room_id=g.room_id AND s.guest_id=?
        WHERE r.club_id=? AND r.confirmed_at IS NULL
        ORDER BY r.ended_at DESC, r.report_id LIMIT 24
    """, (guest_id, club_id)).fetchall()
    results = []
    for row in confirmed:
        players = connection.execute(
            "SELECT seat, guest_id FROM private_club_match_players WHERE report_id=? ORDER BY seat",
            (row["report_id"],),
        )
        results.append(_result_view(row, {player["seat"]: player["guest_id"] for player in players}, members))
    awaiting = [
        {**_result_view(row, _club_seats(_match_seats(connection, row["room_id"]), members), members),
         "can_confirm": row["reporter_guest_id"] != guest_id}
        for row in pending if row["reporter_guest_id"] in members
    ]
    return results, awaiting


def club_standings(store: ServerStore, club_id: str, guest_id: str) -> dict[str, Any]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        _allowed_club(connection, club_id, guest_id)
        members = _active_members(connection, club_id)
        results, pending = _recent_results(connection, club_id, guest_id, members)
        return {
            "standings": _standings(connection, club_id),
            "results": results,
            "pending": pending,
            "reportable": _reportable_matches(connection, club_id, guest_id, members),
        }
