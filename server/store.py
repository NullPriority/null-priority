from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
from typing import Any, Callable, Iterator
import uuid

from quorune import DeckDefinition
from quorune.persistence import initialize_sqlite

from .codex_seat_config import CodexSeatConfig
from .community_games import pending_profile_outcomes, profile_game_history, read_profile_outcome, save_profile_outcomes
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStore
from .deck_readiness import compact_deck_preflight, has_integrity_blocker
from .discord_auth import DiscordIdentity
from .replay_clips import ReplayClipRequest, active_replay_draft, create_replay_draft, preview_replay_draft
from .table_settings import TableSettingsPatch, read_table_settings, write_table_settings


SEATS = ("A", "B", "C", "D")
GAME_STATUSES = {"active", "paused", "complete", "aborted"}
_DISCORD_TAB_PROOF_PREFIX = "tab-proof-v1:"


@dataclass(frozen=True, slots=True)
class RoomStartSpec:
    seed: int
    profile: str
    decks: dict[str, DeckDefinition]
    roster: tuple[tuple[str, str, str, int], ...]
    codex_seats: dict[str, CodexSeatConfig] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DiscordAttempt:
    state_hash: str = field(repr=False)
    tab_id: str
    expires_at: datetime
    verifier: str = field(repr=False)
    link_guest_id: str | None
    link_credential_hash: str | None = field(repr=False)


class StoreConflict(ValueError):
    pass


class StoreNotFound(KeyError):
    pass


class StoreForbidden(PermissionError):
    pass


class DiscordAttemptExpired(StoreForbidden):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _read_codex_seats(
    connection: sqlite3.Connection, room_id: str,
) -> dict[str, CodexSeatConfig]:
    rows = connection.execute(
        "SELECT * FROM room_codex_seats WHERE room_id = ? ORDER BY seat", (room_id,),
    )
    return {row["seat"]: CodexSeatConfig.from_row(row) for row in rows}


def discord_browser_proof(state: str, verifier: str) -> str:
    return hmac.new(
        verifier.encode("ascii"), ("quorune:discord-tab-proof:" + state).encode("ascii"), hashlib.sha256,
    ).hexdigest()


def _active_session(connection: sqlite3.Connection, credential_hash: str) -> sqlite3.Row:
    # The primary credential belongs to guest creation. Once linked, only
    # separately issued OAuth credentials authenticate this durable profile.
    row = connection.execute(
        """
        SELECT g.guest_id, g.display_name, g.expires_at, g.revoked_at
        FROM guest_sessions g WHERE g.token_hash = ? AND NOT EXISTS (
            SELECT 1 FROM guest_discord_identities linked WHERE linked.guest_id = g.guest_id
        )
        """,
        (credential_hash,),
    ).fetchone()
    if row is None:
        row = connection.execute(
            """
            SELECT g.guest_id, g.display_name, s.expires_at, g.revoked_at
            FROM guest_extra_sessions s JOIN guest_sessions g ON g.guest_id = s.guest_id
            WHERE s.token_hash = ?
            """,
            (credential_hash,),
        ).fetchone()
    if row is None or row["revoked_at"] is not None:
        raise StoreForbidden("Invalid guest session")
    if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        raise StoreForbidden("Guest session expired")
    return row


def _revoke_session(connection: sqlite3.Connection, credential_hash: str) -> None:
    if connection.execute("DELETE FROM guest_extra_sessions WHERE token_hash = ?", (credential_hash,)).rowcount:
        return
    # The primary credential shares a row with the durable player identity.
    connection.execute(
        "UPDATE guest_sessions SET token_hash = ?, expires_at = MIN(expires_at, ?) WHERE token_hash = ?",
        (token_hash(secrets.token_urlsafe(32)), utc_now(), credential_hash),
    )


def _saved_deck_summary(row: sqlite3.Row) -> dict[str, Any]:
    draft = json.loads(row["preflight_json"]).get("library_draft")
    return {
        "id": row["deck_id"], "name": row["name"],
        "commanders": json.loads(row["definition_json"]).get("commanders", []),
        **({"draft": draft} if draft is not None else {}),
    }


def _share_revision_definition(connection: sqlite3.Connection, guest_id: str, deck_id: str) -> str:
    row = connection.execute(
        """SELECT definition_json FROM decks
           WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
        (deck_id, guest_id),
    ).fetchone()
    if row is None:
        raise StoreNotFound("Saved deck not found")
    return row["definition_json"]


class ServerStore:
    """Small SQLite control-plane store; game state stays in Game Record v3."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).resolve()
        initialize_sqlite(self.path)

    @contextmanager
    def _connection(self, *, write: bool = False, attach_artwork: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            if attach_artwork:
                path = self.path.with_name("deck-artwork.sqlite3")
                if not path.is_file():
                    raise ArtworkNotFound("Saved artwork is unavailable.")
                connection.execute("ATTACH DATABASE ? AS deck_artwork", (str(path),))
            if write:
                connection.execute("BEGIN IMMEDIATE")
            if attach_artwork:
                # SQLite guarantees atomic COMMIT across these on-disk rollback journals.
                durable_modes = {"delete", "truncate", "persist"}
                if any(connection.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] not in durable_modes
                       for schema in ("main", "deck_artwork")):
                    raise ArtworkConflict("Artwork carry requires durable library storage. Your deck was not saved.")
            yield connection
            if write:
                connection.commit()
        except BaseException:
            if write:
                connection.rollback()
            raise
        finally:
            connection.close()

    def create_guest(
        self, display_name: str, *, ttl: timedelta = timedelta(days=7), discord_tab_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        guest_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        created_at = datetime.now(timezone.utc)
        expires_at = created_at + ttl
        with self._connection(write=True) as connection:
            if discord_tab_id is not None:
                connection.execute("DELETE FROM discord_oauth_attempts WHERE tab_id = ?", (discord_tab_id,))
            connection.execute(
                """
                INSERT INTO guest_sessions(
                    guest_id, token_hash, display_name, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    guest_id,
                    token_hash(token),
                    display_name,
                    created_at.isoformat(),
                    expires_at.isoformat(),
                ),
            )
        return {
            "guest_id": guest_id,
            "display_name": display_name,
            "expires_at": expires_at.isoformat(),
        }, token

    def authenticate(self, token: str) -> dict[str, Any]:
        if not token:
            raise StoreForbidden("Missing guest session")
        with self._connection() as connection:
            row = _active_session(connection, token_hash(token))
        return {
            "guest_id": str(row["guest_id"]),
            "display_name": str(row["display_name"]),
            "expires_at": str(row["expires_at"]),
        }

    def revoke_session(self, token: str, *, discord_tab_id: str | None = None) -> None:
        if not token and discord_tab_id is None:
            return
        with self._connection(write=True) as connection:
            if token:
                _revoke_session(connection, token_hash(token))
            if discord_tab_id is not None:
                connection.execute("DELETE FROM discord_oauth_attempts WHERE tab_id = ?", (discord_tab_id,))

    def discord_linked(self, guest_id: str) -> bool:
        with self._connection() as connection:
            return connection.execute(
                "SELECT 1 FROM guest_discord_identities WHERE guest_id = ?", (guest_id,),
            ).fetchone() is not None

    def create_discord_attempt(self, *, tab_id: str, link_credential: str | None) -> tuple[str, str]:
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with self._connection(write=True) as connection:
            now = datetime.now(timezone.utc)
            credential_hash, guest_id = None, None
            if link_credential is not None:
                credential_hash = token_hash(link_credential)
                guest_id = _active_session(connection, credential_hash)["guest_id"]
            connection.execute(
                "DELETE FROM discord_oauth_attempts WHERE expires_at <= ? OR tab_id = ?",
                (now.isoformat(), tab_id),
            )
            connection.execute(
                """
                INSERT INTO discord_oauth_attempts(
                    state_hash, verifier, tab_id, link_guest_id, expires_at, link_credential_hash
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (token_hash(state), _DISCORD_TAB_PROOF_PREFIX + verifier, tab_id, guest_id,
                 (now + timedelta(minutes=8)).isoformat(), credential_hash),
            )
        return state, verifier

    def discord_attempt_binding(self, state: str) -> tuple[str, str | None] | None:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT tab_id, verifier FROM discord_oauth_attempts
                WHERE state_hash = ? AND expires_at > ? AND verifier != ''
                """,
                (token_hash(state), utc_now()),
            ).fetchone()
        if row is None:
            return None
        verifier = row["verifier"]
        proof = (
            discord_browser_proof(state, verifier.removeprefix(_DISCORD_TAB_PROOF_PREFIX))
            if verifier.startswith(_DISCORD_TAB_PROOF_PREFIX) else None
        )
        return row["tab_id"], proof

    def consume_discord_attempt(self, state: str) -> DiscordAttempt:
        state_hash = token_hash(state)
        with self._connection(write=True) as connection:
            row = connection.execute(
                """
                SELECT verifier, tab_id, link_guest_id, expires_at, link_credential_hash
                FROM discord_oauth_attempts
                WHERE state_hash = ? AND expires_at > ? AND verifier != ''
                """,
                (state_hash, utc_now()),
            ).fetchone()
            if row is None:
                raise DiscordAttemptExpired("Discord sign-in expired. Try again.")
            # Claim the attempt before the provider call and keep its tab reservation.
            connection.execute("UPDATE discord_oauth_attempts SET verifier = '' WHERE state_hash = ?", (state_hash,))
        return DiscordAttempt(
            state_hash=state_hash, tab_id=row["tab_id"], expires_at=datetime.fromisoformat(row["expires_at"]),
            verifier=row["verifier"].removeprefix(_DISCORD_TAB_PROOF_PREFIX),
            link_guest_id=row["link_guest_id"], link_credential_hash=row["link_credential_hash"],
        )

    def discord_guest(self, identity: DiscordIdentity, *, attempt: DiscordAttempt) -> str:
        token = secrets.token_urlsafe(32)
        with self._connection(write=True) as connection:
            now = datetime.now(timezone.utc)
            current = connection.execute(
                """
                DELETE FROM discord_oauth_attempts
                WHERE state_hash = ? AND tab_id = ? AND verifier = '' AND expires_at > ?
                """,
                (attempt.state_hash, attempt.tab_id, now.isoformat()),
            )
            if current.rowcount != 1 or attempt.expires_at <= now:
                raise DiscordAttemptExpired("Discord sign-in expired. Try again.")
            link_guest_id, credential_hash = attempt.link_guest_id, attempt.link_credential_hash
            if link_guest_id is not None:
                try:
                    authorized_guest = _active_session(connection, credential_hash)["guest_id"] if credential_hash else None
                except StoreForbidden:
                    authorized_guest = None
                if authorized_guest != link_guest_id:
                    raise StoreForbidden("The session that started Discord linking is unavailable. Try again.")
            expiry = (now + timedelta(days=7)).isoformat()
            linked = connection.execute(
                "SELECT guest_id FROM guest_discord_identities WHERE provider_id = ?",
                (identity.provider_id,),
            ).fetchone()
            if linked is not None and link_guest_id is not None and linked["guest_id"] != link_guest_id:
                raise StoreConflict("This Discord account is already linked to another Null Priority player")
            guest_id = linked["guest_id"] if linked is not None else link_guest_id
            if guest_id is None:
                guest_id = uuid.uuid4().hex
                created_at = now.isoformat()
                # Discord-only players have no issued primary credential.
                connection.execute(
                    """
                    INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (guest_id, token_hash(secrets.token_urlsafe(32)), identity.display_name, created_at, created_at),
                )
            guest = connection.execute("SELECT revoked_at FROM guest_sessions WHERE guest_id = ?", (guest_id,)).fetchone()
            if guest is None or guest["revoked_at"] is not None:
                raise StoreForbidden("Null Priority account is unavailable")
            if linked is None:
                existing = connection.execute(
                    "SELECT 1 FROM guest_discord_identities WHERE guest_id = ?", (guest_id,),
                ).fetchone()
                if existing is not None:
                    raise StoreConflict("This Null Priority player already has a linked Discord account")
                connection.execute(
                    "INSERT INTO guest_discord_identities(provider_id, guest_id) VALUES (?, ?)",
                    (identity.provider_id, guest_id),
                )
            connection.execute("DELETE FROM guest_extra_sessions WHERE expires_at <= ?", (now.isoformat(),))
            connection.execute(
                "INSERT INTO guest_extra_sessions(token_hash, guest_id, expires_at) VALUES (?, ?, ?)",
                (token_hash(token), guest_id, expiry),
            )
            if link_guest_id is not None and credential_hash is not None:
                _revoke_session(connection, credential_hash)
        return token

    def new_replay_clip(
        self, game_id: str, guest_id: str, draft: ReplayClipRequest, frames: dict[str, Any],
    ) -> dict[str, Any]:
        with self._connection(write=True) as connection:
            membership = connection.execute(
                """
                SELECT g.status, g.room_id, r.visibility, m.spectator
                FROM games g JOIN rooms r ON r.room_id = g.room_id
                JOIN room_members m ON m.room_id = g.room_id AND m.guest_id = ?
                WHERE g.game_id = ?
                """,
                (guest_id, game_id),
            ).fetchone()
            if membership is None:
                raise StoreForbidden("Guest cannot access this game")
            if membership["status"] != "complete":
                raise StoreConflict("Replay clips require a completed game")
            if draft.audience == "public_preview" and membership["visibility"] != "public":
                raise StoreForbidden("An invite-only table cannot prepare a public preview")
            participants: tuple[str, ...] = ()
            if draft.audience != "self":
                if membership["spectator"]:
                    raise StoreForbidden("Only a seated pilot can prepare a shared replay preview")
                participants = tuple(
                    row["guest_id"] for row in connection.execute(
                        "SELECT guest_id FROM room_seats WHERE room_id = ? AND guest_id IS NOT NULL ORDER BY seat",
                        (membership["room_id"],),
                    )
                )
                if guest_id not in participants:
                    raise StoreForbidden("A seated pilot must own the replay clip")
            clip_id = create_replay_draft(
                connection, game_id=game_id, guest_id=guest_id, draft=draft,
                frames=frames, participants=participants,
            )
            row = active_replay_draft(connection, clip_id, guest_id)
            if row is None:
                raise StoreNotFound("Replay clip not found")
            return preview_replay_draft(connection, row, guest_id)

    def replay_clip(
        self, clip_id: str, guest_id: str, *, consent: bool | None = None, dry: bool = False,
    ) -> dict[str, Any]:
        with self._connection(write=consent is not None) as connection:
            row = active_replay_draft(connection, clip_id, guest_id)
            if row is None:
                raise StoreNotFound("Replay clip not found")
            if consent is not None:
                updated = connection.execute(
                    "UPDATE replay_clip_consents SET allowed = ? WHERE clip_id = ? AND guest_id = ?",
                    (int(consent), clip_id, guest_id),
                )
                if updated.rowcount != 1:
                    raise StoreForbidden("Only the selected pilots can consent to this preview")
            preview = preview_replay_draft(connection, row, guest_id)
            if not dry:
                return preview
            if not preview["author"]:
                raise StoreForbidden("Only the requester can run this replay delivery preview")
            if preview["consents_required"] != preview["consents_given"]:
                raise StoreConflict("The selected pilots must consent before a dry delivery preview")
            return {"mode": "dry_run", "audience": preview["audience"],
                    "expires_at": preview["expires_at"], "frames": preview["share_preview"]}

    def table_settings(self, guest_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            return read_table_settings(connection, guest_id)

    def update_table_settings(self, guest_id: str, patch: TableSettingsPatch) -> dict[str, Any]:
        if patch.guest_id != guest_id:
            raise StoreForbidden("Table settings belong to another authenticated player")
        with self._connection(write=True) as connection:
            return write_table_settings(connection, guest_id, patch)

    @staticmethod
    def _insert_room(
        connection: sqlite3.Connection,
        owner_guest_id: str,
        *,
        seed: int,
        player_count: int,
        room_id: str | None = None,
        visibility: str = "invite",
    ) -> tuple[str, str]:
        if player_count not in {2, 4}:
            raise StoreConflict("A browser room must have capacity for 2 or 4 seats")
        if visibility not in {"invite", "public"}:
            raise StoreConflict("Choose an invite-only or public table")
        room_id = room_id or uuid.uuid4().hex
        invite_code = secrets.token_urlsafe(18)
        now = utc_now()
        profile = "commander_duel" if player_count == 2 else "commander_multiplayer"
        connection.execute(
            """
            INSERT INTO rooms(
                room_id, owner_guest_id, invite_code_hash, visibility,
                status, seat_count, format_profile, seed, created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)
            """,
            (
                room_id,
                owner_guest_id,
                token_hash(invite_code),
                visibility,
                player_count,
                profile,
                seed,
                now,
                now,
            ),
        )
        connection.execute(
            """
            INSERT INTO room_members(room_id, guest_id, joined_at)
            VALUES (?, ?, ?)
            """,
            (room_id, owner_guest_id, now),
        )
        connection.executemany(
            "INSERT INTO room_seats(room_id, seat) VALUES (?, ?)",
            [(room_id, seat) for seat in SEATS[:player_count]],
        )
        connection.execute(
            "UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = 'A'",
            (owner_guest_id, room_id),
        )
        return room_id, invite_code

    def create_room(
        self, owner_guest_id: str, *, seed: int, player_count: int = 4, visibility: str = "invite"
    ) -> tuple[dict[str, Any], str]:
        with self._connection(write=True) as connection:
            room_id, invite_code = self._insert_room(
                connection,
                owner_guest_id,
                seed=seed,
                player_count=player_count,
                visibility=visibility,
            )
        return self.room(room_id, owner_guest_id), invite_code

    def replace_room(
        self,
        room_id: str,
        owner_guest_id: str,
        *,
        seed: int,
        player_count: int,
    ) -> tuple[dict[str, Any], str]:
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status, visibility FROM rooms WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != owner_guest_id:
                raise StoreForbidden("Only the room owner can replace the room")
            if room["status"] != "open":
                raise StoreConflict("Only an unstarted room can be replaced")
            connection.execute(
                "UPDATE room_seats SET deck_id = NULL, ready = 0 WHERE room_id = ?",
                (room_id,),
            )
            connection.execute(
                """
                UPDATE rooms
                SET status = 'closed', invite_code_hash = ?, updated_at = ?
                WHERE room_id = ?
                """,
                (token_hash(secrets.token_urlsafe(32)), utc_now(), room_id),
            )
            next_room_id, invite_code = self._insert_room(
                connection,
                owner_guest_id,
                seed=seed,
                player_count=player_count,
                visibility=str(room["visibility"]),
            )
        return self.room(next_room_id, owner_guest_id), invite_code

    def join_room(
        self, guest_id: str, *, invite_code: str, seat: str
    ) -> dict[str, Any]:
        seat = seat.upper()
        if seat not in SEATS:
            raise StoreConflict("Seat must be A, B, C, or D")
        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT room_id, status FROM rooms WHERE invite_code_hash = ?",
                (token_hash(invite_code),),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Invite code not found")
            if room["status"] != "open":
                raise StoreConflict("Room is no longer open")
            room_id = str(room["room_id"])
            occupied = connection.execute(
                "SELECT guest_id FROM room_seats WHERE room_id = ? AND seat = ?",
                (room_id, seat),
            ).fetchone()
            if occupied is None:
                raise StoreNotFound("Seat not found")
            if occupied["guest_id"] not in (None, guest_id):
                raise StoreConflict(f"Seat {seat} is occupied")
            existing = connection.execute(
                "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if existing is not None and existing["seat"] != seat:
                raise StoreConflict("Guest already occupies another seat")
            connection.execute(
                """
                INSERT OR IGNORE INTO room_members(room_id, guest_id, joined_at)
                VALUES (?, ?, ?)
                """,
                (room_id, guest_id, now),
            )
            connection.execute(
                "UPDATE room_members SET spectator = 0 WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            )
            connection.execute(
                "UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = ?",
                (guest_id, room_id, seat),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (now, room_id),
            )
        return self.room(room_id, guest_id)

    def join_spectator(
        self, guest_id: str, *, invite_code: str
    ) -> dict[str, Any]:
        """Join an invited room without claiming a player seat."""

        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT room_id, status FROM rooms WHERE invite_code_hash = ?",
                (token_hash(invite_code),),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Invite code not found")
            if room["status"] == "closed":
                raise StoreConflict("Room is closed")
            room_id = str(room["room_id"])
            seated = connection.execute(
                "SELECT 1 FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO room_members(room_id, guest_id, spectator, joined_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(room_id, guest_id) DO UPDATE SET
                    spectator = excluded.spectator
                """,
                (room_id, guest_id, 0 if seated is not None else 1, now),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (now, room_id),
            )
        return self.room(room_id, guest_id)

    def rotate_invite(self, room_id: str, guest_id: str) -> str:
        invite_code = secrets.token_urlsafe(18)
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != guest_id:
                raise StoreForbidden("Only the room owner can replace the invite code")
            if room["status"] != "open":
                raise StoreConflict("Invite codes cannot change after game start")
            connection.execute(
                "UPDATE rooms SET invite_code_hash = ?, updated_at = ? WHERE room_id = ?",
                (token_hash(invite_code), utc_now(), room_id),
            )
        return invite_code

    def remove_seat(self, room_id: str, owner_guest_id: str, seat: str) -> dict[str, Any]:
        seat = seat.upper()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != owner_guest_id:
                raise StoreForbidden("Only the room owner can remove a player")
            if room["status"] != "open":
                raise StoreConflict("Players cannot be removed after game start")
            if seat == "A":
                raise StoreForbidden("The room owner cannot remove their own seat")
            target = connection.execute(
                "SELECT guest_id, deck_id FROM room_seats WHERE room_id = ? AND seat = ?",
                (room_id, seat),
            ).fetchone()
            if target is None:
                raise StoreNotFound("Seat not found")
            if target["guest_id"] is None:
                raise StoreConflict(f"Seat {seat} is already open")
            connection.execute(
                "UPDATE room_seats SET guest_id = NULL, deck_id = NULL, ready = 0 WHERE room_id = ? AND seat = ?",
                (room_id, seat),
            )
            connection.execute(
                "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, target["guest_id"]),
            )
            removed_bot = connection.execute(
                "DELETE FROM room_codex_seats WHERE room_id = ? AND seat = ?", (room_id, seat),
            ).rowcount
            if removed_bot:
                connection.execute("DELETE FROM decks WHERE deck_id = ?", (target["deck_id"],))
                connection.execute("DELETE FROM guest_sessions WHERE guest_id = ?", (target["guest_id"],))
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (utc_now(), room_id),
            )
        return self.room(room_id, owner_guest_id)

    def leave_room(self, room_id: str, guest_id: str) -> None:
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            member = connection.execute(
                "SELECT spectator FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if member is None:
                raise StoreForbidden("Guest is not a member of this room")
            if bool(member["spectator"]):
                connection.execute(
                    "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                    (room_id, guest_id),
                )
                connection.execute(
                    "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                    (utc_now(), room_id),
                )
                return
            if room["owner_guest_id"] == guest_id:
                raise StoreForbidden("The owner must replace the room instead")
            if room["status"] != "open":
                raise StoreConflict("A player cannot leave after game start")
            target = connection.execute(
                "SELECT deck_id FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if target is None:
                raise StoreForbidden("Guest does not occupy a seat in this room")
            connection.execute(
                "UPDATE room_seats SET guest_id = NULL, deck_id = NULL, ready = 0 WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            )
            connection.execute(
                "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (utc_now(), room_id),
            )

    def room(self, room_id: str, guest_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            member = connection.execute(
                "SELECT spectator FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if member is None:
                raise StoreForbidden("Guest is not a room member")
            room = connection.execute(
                "SELECT * FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            seats = connection.execute(
                """
                SELECT s.seat, s.ready, s.guest_id, g.display_name,
                       d.deck_id, d.name AS deck_name,
                       d.deck_list_fingerprint, d.preflight_json, a.seat AS codex_seat,
                       a.ultrafast, a.ultrafast_available
                FROM room_seats s
                LEFT JOIN guest_sessions g ON g.guest_id = s.guest_id
                LEFT JOIN decks d ON d.deck_id = s.deck_id
                LEFT JOIN room_codex_seats a ON a.room_id = s.room_id AND a.seat = s.seat
                WHERE s.room_id = ? ORDER BY s.seat
                """,
                (room_id,),
            ).fetchall()
        spectator = bool(member["spectator"])
        public_spectator = spectator and room["visibility"] == "public"
        seat_payloads: list[dict[str, Any]] = []
        for row in seats:
            mine = not spectator and row["guest_id"] == guest_id
            deck_payload = None
            if row["deck_id"] is not None and not public_spectator:
                try:
                    preflight = json.loads(str(row["preflight_json"] or "{}"))
                except json.JSONDecodeError:
                    preflight = {}
                format_legality = preflight.get("format_legality") or {}
                legality_issues = format_legality.get("issues") or []
                deck_payload = {
                    "deck_id": row["deck_id"],
                    "name": row["deck_name"],
                    "deck_list_fingerprint": row["deck_list_fingerprint"],
                    "format_legality": {
                        "status": str(format_legality.get("status") or "unknown"),
                        "issue_count": len(legality_issues),
                        # Card names in an unrevealed deck remain visible only
                        # to its owner; other room members receive the public
                        # override state and count.
                        "issues": legality_issues if mine else [],
                    },
                }
                if mine and "trusted_only_ready" in preflight:
                    deck_payload["preflight"] = compact_deck_preflight(preflight)
            seat_payloads.append(
                {
                    "seat": str(row["seat"]),
                    "guest_id": None if public_spectator or row["codex_seat"] else row["guest_id"],
                    "display_name": row["display_name"],
                    "ready": bool(row["ready"]),
                    "deck": deck_payload,
                    "mine": mine,
                    **({"codex": True} if row["codex_seat"] else {}),
                    **({"codex_speed": {
                        "ultrafast": bool(row["ultrafast"]),
                        "ultrafast_available": bool(row["ultrafast_available"]),
                    }} if row["codex_seat"] and room["owner_guest_id"] == guest_id else {}),
                }
            )
        return {
            "room_id": room_id,
            "owner_guest_id": "" if public_spectator else str(room["owner_guest_id"]),
            "visibility": str(room["visibility"]),
            "status": str(room["status"]),
            "format_profile": str(room["format_profile"]),
            "seat_count": int(room["seat_count"]),
            "game_id": room["game_id"],
            "spectator": spectator,
            "seats": seat_payloads,
        }

    def guest_seat(self, room_id: str, guest_id: str) -> str:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
        if row is None:
            raise StoreForbidden("Guest does not occupy a seat in this room")
        return str(row["seat"])

    def saved_decks(self, guest_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT deck_id, name, definition_json, preflight_json FROM decks
                WHERE owner_guest_id = ? AND library_removed_at IS NULL
                GROUP BY definition_json
                HAVING created_at = MAX(created_at)
                ORDER BY created_at DESC LIMIT 16
                """,
                (guest_id,),
            ).fetchall()
        return [_saved_deck_summary(row) for row in rows]

    def save_library_deck(
        self, guest_id: str, deck: DeckDefinition, *, fingerprint: str, previous_id: str | None,
        artwork_carry: ArtworkCarry | None = None,
    ) -> dict[str, Any]:
        """Save an immutable draft revision without changing any room deck."""
        if artwork_carry is not None and previous_id is None:
            raise ArtworkConflict("Carry artwork from an existing saved revision.")
        definition = json.dumps(deck.to_dict(), sort_keys=True)
        outcome = None
        with self._connection(write=True, attach_artwork=artwork_carry is not None) as connection:
            previous = None
            if previous_id:
                previous = connection.execute(
                    """SELECT deck_id, name, definition_json, preflight_json FROM decks
                       WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
                    (previous_id, guest_id),
                ).fetchone()
                if previous is None:
                    raise StoreNotFound("Saved revision is no longer available. Reopen the library to get the latest revision.")
                if previous["definition_json"] == definition:
                    if artwork_carry is not None:
                        raise ArtworkConflict("Make a deck change before carrying artwork to a new revision.")
                    return _saved_deck_summary(previous)
            prior_revision = (json.loads(previous["preflight_json"]).get("library_draft")
                              if previous is not None else None)
            draft = {"revision": prior_revision["revision"] + 1 if prior_revision else 1,
                     "previous_id": previous_id}
            deck_id = uuid.uuid4().hex
            now = utc_now()
            connection.execute(
                """INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                                     definition_json, preflight_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (deck_id, guest_id, deck.name, fingerprint, definition, json.dumps({"library_draft": draft}), now),
            )
            if artwork_carry is not None:
                prior_deck = DeckDefinition.from_dict(json.loads(previous["definition_json"]))
                outcome = ArtworkStore.carry_selected(
                    connection, ArtworkDeck.from_deck(guest_id, previous_id, prior_deck),
                    ArtworkDeck.from_deck(guest_id, deck_id, deck), artwork_carry,
                )
            if prior_revision:
                connection.execute(
                    "UPDATE decks SET library_removed_at = ? WHERE deck_id = ? AND owner_guest_id = ?",
                    (now, previous_id, guest_id),
                )
        return {"id": deck_id, "name": deck.name, "commanders": list(deck.commanders), "draft": draft,
                **({"artwork_carry": outcome} if outcome is not None else {})}

    def saved_deck(self, guest_id: str, deck_id: str) -> DeckDefinition:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT definition_json FROM decks
                WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
                """,
                (deck_id, guest_id),
            ).fetchone()
        if row is None:
            raise StoreNotFound("Saved deck not found")
        return DeckDefinition.from_dict(json.loads(row["definition_json"]))

    def deck_share_active(self, guest_id: str, deck_id: str) -> bool:
        with self._connection() as connection:
            definition = _share_revision_definition(connection, guest_id, deck_id)
            return connection.execute(
                """SELECT 1 FROM deck_share_links s JOIN decks d ON d.deck_id = s.deck_id
                   WHERE d.owner_guest_id = ? AND d.definition_json = ? AND d.library_removed_at IS NULL
                   LIMIT 1""",
                (guest_id, definition),
            ).fetchone() is not None

    def update_deck_share(self, guest_id: str, deck_id: str, *, active: bool) -> str | None:
        """Revoke or rotate the link for this exact owner-visible definition."""
        token = secrets.token_urlsafe(24) if active else None
        with self._connection(write=True) as connection:
            definition = _share_revision_definition(connection, guest_id, deck_id)
            # Exact copies, including the immutable copy made at table submission,
            # remain one library entry and must expose the same owner controls.
            connection.execute(
                """DELETE FROM deck_share_links WHERE deck_id IN (
                       SELECT deck_id FROM decks WHERE owner_guest_id = ? AND definition_json = ?
                   )""",
                (guest_id, definition),
            )
            if token:
                connection.execute(
                    "INSERT INTO deck_share_links(deck_id, token_hash) VALUES (?, ?)",
                    (deck_id, token_hash(token)),
                )
        return token

    def shared_deck(self, token: str) -> DeckDefinition:
        with self._connection() as connection:
            row = connection.execute(
                """SELECT d.definition_json FROM deck_share_links s JOIN decks d ON d.deck_id = s.deck_id
                   WHERE s.token_hash = ? AND d.library_removed_at IS NULL""",
                (token_hash(token),),
            ).fetchone()
        if row is None:
            raise StoreNotFound("Shared revision not found")
        return DeckDefinition.from_dict(json.loads(row["definition_json"]))

    def delete_saved_deck(self, guest_id: str, deck_id: str) -> None:
        """Hide the current library entry and its duplicates in one transaction."""
        with self._connection(write=True) as connection:
            deck = connection.execute(
                """
                SELECT definition_json FROM decks
                WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
                """,
                (deck_id, guest_id),
            ).fetchone()
            if deck is None:
                raise StoreNotFound("Saved deck not found")
            # All visible exact duplicates represent one library entry.
            connection.execute(
                """
                UPDATE decks SET library_removed_at = ?
                WHERE owner_guest_id = ? AND definition_json = ? AND library_removed_at IS NULL
                """,
                (utc_now(), guest_id, deck["definition_json"]),
            )

    def public_games(self, game_id: str | None = None) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT g.game_id, g.created_at, g.status, r.format_profile,
                       r.seat_count, host.display_name AS host
                FROM games g JOIN rooms r ON r.room_id = g.room_id
                JOIN guest_sessions host ON host.guest_id = r.owner_guest_id
                WHERE r.visibility = 'public' AND g.status IN ('active', 'paused', 'complete')
                      AND (? IS NULL OR g.game_id = ?)
                ORDER BY g.updated_at DESC, g.game_id LIMIT 30
                """,
                (game_id, game_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def watch_public_game(self, game_id: str, guest_id: str) -> str:
        with self._connection(write=True) as connection:
            room = connection.execute(
                """
                SELECT g.room_id FROM games g JOIN rooms r ON r.room_id = g.room_id
                WHERE g.game_id = ? AND r.visibility = 'public'
                      AND g.status IN ('active', 'paused', 'complete')
                """,
                (game_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Public game not found")
            room_id = str(room["room_id"])
            connection.execute(
                """
                INSERT OR IGNORE INTO room_members(room_id, guest_id, spectator, joined_at)
                VALUES (?, ?, 1, ?)
                """,
                (room_id, guest_id, utc_now()),
            )
        return room_id

    def player_profile(self, guest_id: str, record_root: Path) -> dict[str, Any]:
        """Index a bounded set of finished records outside the game actor."""
        now = datetime.now(timezone.utc)
        retry_before = (now - timedelta(minutes=5)).isoformat()
        with self._connection() as connection:
            candidates = pending_profile_outcomes(connection, guest_id, retry_before)
        if candidates:
            checked_at = now.isoformat()
            outcomes = [(read_profile_outcome(row, record_root), checked_at, row["game_id"], row["state_revision"])
                        for row in candidates]
            with self._connection(write=True) as connection:
                save_profile_outcomes(connection, outcomes)
        with self._connection() as connection:
            connection.execute("BEGIN")
            return profile_game_history(connection, guest_id)

    def recent_games(self, guest_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT g.game_id, g.room_id, g.status, g.created_at, r.format_profile
                FROM games g
                JOIN rooms r ON r.room_id = g.room_id
                JOIN room_members m ON m.room_id = g.room_id AND m.guest_id = ?
                LEFT JOIN room_seats s ON s.room_id = g.room_id AND s.guest_id = m.guest_id
                WHERE m.spectator = 1 OR s.seat IS NOT NULL
                ORDER BY g.updated_at DESC, g.game_id LIMIT 12
                """,
                (guest_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def rematch(self, game_id: str, guest_id: str, *, seed: int) -> tuple[dict[str, Any], str]:
        """Prepare a fresh room without changing access to the completed record."""
        next_room = uuid.uuid5(uuid.NAMESPACE_URL, f"quorune:rematch:{game_id}").hex
        invite_code = ""
        with self._connection(write=True) as connection:
            original = connection.execute(
                """
                SELECT g.room_id, g.status, r.owner_guest_id, r.seat_count
                FROM games g JOIN rooms r ON r.room_id = g.room_id
                JOIN room_seats s ON s.room_id = g.room_id AND s.guest_id = ?
                WHERE g.game_id = ?
                """,
                (guest_id, game_id),
            ).fetchone()
            if original is None:
                raise StoreNotFound("Game not found for this player")
            if original["status"] != "complete":
                raise StoreConflict("A rematch can be set up after the game ends")
            existing = connection.execute(
                "SELECT status FROM rooms WHERE room_id = ?", (next_room,),
            ).fetchone()
            if existing is None:
                if original["owner_guest_id"] != guest_id:
                    raise StoreConflict("The host hasn't set up the next table yet")
                _, invite_code = self._insert_room(
                    connection, guest_id, seed=seed, player_count=original["seat_count"], room_id=next_room,
                )
                self._carry_rematch_seats(connection, original["room_id"], next_room)
            elif existing["status"] == "closed":
                raise StoreConflict("The next table was closed. Create a fresh table from the lobby.")
        return self.room(next_room, guest_id), invite_code

    @staticmethod
    def _carry_rematch_seats(connection: sqlite3.Connection, previous: str, next_room: str) -> None:
        now = utc_now()
        rows = connection.execute(
            """
            SELECT s.seat, s.guest_id, s.ready, d.deck_id
            FROM room_seats s JOIN guest_sessions g ON g.guest_id = s.guest_id
            LEFT JOIN decks d ON d.deck_id = s.deck_id AND d.owner_guest_id = s.guest_id
            WHERE s.room_id = ? AND g.revoked_at IS NULL AND (
                g.expires_at > ? OR EXISTS (
                    SELECT 1 FROM guest_extra_sessions linked
                    WHERE linked.guest_id = g.guest_id AND linked.expires_at > ?
                )
            )
            """,
            (previous, now, now),
        ).fetchall()
        connection.executemany(
            "INSERT OR IGNORE INTO room_members(room_id, guest_id, joined_at) VALUES (?, ?, ?)",
            [(next_room, row["guest_id"], now) for row in rows],
        )
        connection.executemany(
            "UPDATE room_seats SET guest_id = ?, deck_id = ?, ready = ? WHERE room_id = ? AND seat = ?",
            [(row["guest_id"], row["deck_id"], int(bool(row["deck_id"] and row["ready"])), next_room, row["seat"])
             for row in rows],
        )

    def save_deck(
        self,
        guest_id: str,
        room_id: str,
        deck: DeckDefinition,
        *,
        fingerprint: str,
        preflight: dict[str, Any],
    ) -> dict[str, Any]:
        deck_id = uuid.uuid4().hex
        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT status FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["status"] != "open":
                raise StoreConflict("Decks cannot change after game start")
            seat = connection.execute(
                "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if seat is None:
                raise StoreForbidden("Guest does not occupy a room seat")
            connection.execute(
                """
                INSERT INTO decks(
                    deck_id, owner_guest_id, name, deck_list_fingerprint,
                    definition_json, preflight_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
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
            connection.execute(
                """
                UPDATE room_seats SET deck_id = ?, ready = ?
                WHERE room_id = ? AND guest_id = ?
                """,
                (deck_id, int(not has_integrity_blocker(preflight)), room_id, guest_id),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (now, room_id),
            )
        return {
            "deck_id": deck_id,
            "name": deck.name,
            "commanders": list(deck.commanders),
            "deck_list_fingerprint": fingerprint,
            "total_cards": deck.total_cards(),
        }

    def clear_deck(self, guest_id: str, room_id: str) -> dict[str, Any]:
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT status FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["status"] != "open":
                raise StoreConflict("Deck readiness cannot change after game start")
            seat = connection.execute(
                "SELECT seat, deck_id FROM room_seats WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if seat is None:
                raise StoreForbidden("Guest does not occupy a room seat")
            connection.execute(
                "UPDATE room_seats SET deck_id = NULL, ready = 0 WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            )
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (utc_now(), room_id),
            )
        return self.room(room_id, guest_id)

    def start_spec(
        self, room_id: str, owner_guest_id: str, *, use_reviewed_card_data: bool = False,
    ) -> RoomStartSpec:
        with self._connection() as connection:
            room = connection.execute(
                "SELECT * FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != owner_guest_id:
                raise StoreForbidden("Only the room owner can start the game")
            if room["status"] != "open":
                raise StoreConflict("Room has already started")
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
            codex_seats = _read_codex_seats(connection, room_id)
        seat_count = int(room["seat_count"])
        minimum_players = 2 if seat_count == 2 else 3
        occupied = [row for row in rows if row["guest_id"] is not None]
        if len(occupied) < minimum_players:
            raise StoreConflict(f"At least {minimum_players} players must join before the game can start")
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
        return RoomStartSpec(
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
        )

    def assign_codex_seat(
        self, room_id: str, owner_guest_id: str, seat: str, config: CodexSeatConfig,
        deck: DeckDefinition, *, fingerprint: str, preflight: dict[str, Any],
    ) -> str:
        now = utc_now()
        guest_id, deck_id = uuid.uuid4().hex, uuid.uuid4().hex
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?", (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != owner_guest_id or seat == "A":
                raise StoreForbidden("Only the host can assign another seat to Codex")
            if room["status"] != "open":
                raise StoreConflict("Codex seats can only be assigned before the game starts")
            target = connection.execute(
                "SELECT guest_id FROM room_seats WHERE room_id = ? AND seat = ?", (room_id, seat),
            ).fetchone()
            if target is None:
                raise StoreNotFound("Seat not found")
            if target["guest_id"] is not None:
                raise StoreConflict(f"Seat {seat} is already occupied")
            # The roster reuses the normal participant foreign key. Codex never
            # has a browser membership or a usable login credential.
            connection.execute(
                """
                INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guest_id, token_hash(secrets.token_urlsafe(32)), f"Codex {seat}", now, now, now),
            )
            connection.execute(
                """
                INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                                  definition_json, preflight_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (deck_id, guest_id, deck.name, fingerprint, json.dumps(deck.to_dict(), sort_keys=True),
                 json.dumps(preflight, sort_keys=True), now),
            )
            connection.execute(
                """
                INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast,
                                             call_limit, instructions, ultrafast_available)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (room_id, seat, config.model, config.reasoning_effort, int(config.ultrafast),
                 config.call_limit, config.instructions, int(config.ultrafast_available)),
            )
            connection.execute(
                "UPDATE room_seats SET guest_id = ?, deck_id = ?, ready = ? WHERE room_id = ? AND seat = ?",
                (guest_id, deck_id, int(not has_integrity_blocker(preflight)), room_id, seat),
            )
            connection.execute("UPDATE rooms SET updated_at = ? WHERE room_id = ?", (now, room_id))
        return deck_id

    def game_codex_seats(self, game_id: str) -> dict[str, CodexSeatConfig]:
        with self._connection() as connection:
            game = connection.execute("SELECT room_id FROM games WHERE game_id = ?", (game_id,)).fetchone()
            return _read_codex_seats(connection, game["room_id"]) if game else {}

    def reserve_codex_call(self, game_id: str, seat: str) -> tuple[str | None, int, bool] | None:
        with self._connection(write=True) as connection:
            row = connection.execute(
                """
                UPDATE room_codex_seats SET calls_used = calls_used + 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
                  AND seat = ? AND calls_used < call_limit
                RETURNING thread_id, calls_used, ultrafast
                """,
                (game_id, seat),
            ).fetchone()
            return (row["thread_id"], row["calls_used"], bool(row["ultrafast"])) if row else None

    def set_codex_speed(
        self, room_id: str, guest_id: str, seat: str, ultrafast: bool, *, game_id: str | None = None,
    ) -> CodexSeatConfig:
        with self._connection(write=True) as connection:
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
            if game_id is None and room["status"] != "open":
                raise StoreConflict("This room has already started")
            if game_id is not None and (room["game_id"] != game_id or room["game_status"] not in {"active", "paused"}):
                raise StoreConflict("Codex speed can only change during an unfinished match")
            seat_row = connection.execute(
                "SELECT ultrafast_available FROM room_codex_seats WHERE room_id = ? AND seat = ?",
                (room_id, seat),
            ).fetchone()
            if seat_row is None:
                raise StoreNotFound("Codex seat not found")
            if ultrafast and not seat_row["ultrafast_available"]:
                raise StoreConflict("This model does not offer Ultrafast")
            updated = connection.execute(
                "UPDATE room_codex_seats SET ultrafast = ? WHERE room_id = ? AND seat = ? RETURNING *",
                (int(ultrafast), room_id, seat),
            ).fetchone()
            return CodexSeatConfig.from_row(updated)

    def release_codex_call(self, game_id: str, seat: str, used_count: int) -> None:
        with self._connection(write=True) as connection:
            connection.execute(
                """
                UPDATE room_codex_seats SET calls_used = calls_used - 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ?)
                  AND seat = ? AND calls_used = ? AND calls_used > 0
                """,
                (game_id, seat, used_count),
            )

    def remember_codex_thread(self, game_id: str, seat: str, thread_id: str) -> None:
        with self._connection(write=True) as connection:
            try:
                row = connection.execute(
                    """
                    UPDATE room_codex_seats SET thread_id = ?
                    WHERE room_id = (SELECT room_id FROM games WHERE game_id = ?) AND seat = ?
                      AND (thread_id IS NULL OR thread_id = ?)
                    """,
                    (thread_id, game_id, seat, thread_id),
                )
            except sqlite3.IntegrityError as exc:
                raise StoreConflict("The Codex session already belongs to a different seat") from exc
            if not row.rowcount:
                raise StoreConflict("Codex changed its assigned seat session")

    def commit_started_game(
        self, room_id: str, game_id: str, record_path: str, revision: int, *,
        expected_roster: tuple[tuple[str, str, str, int], ...], save_record: Callable[[], object],
    ) -> None:
        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT status FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["status"] != "open":
                raise StoreConflict("Room has already started")
            roster = connection.execute(
                """
                SELECT seat, guest_id, deck_id, ready FROM room_seats
                WHERE room_id = ? AND guest_id IS NOT NULL ORDER BY seat
                """,
                (room_id,),
            ).fetchall()
            if tuple(map(tuple, roster)) != expected_roster:
                raise StoreConflict("The roster or a deck changed while the game was starting. Review the table and try again.")
            save_record()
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

    def game_access(self, game_id: str, guest_id: str) -> tuple[str, str]:
        with self._connection() as connection:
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

    def game_membership(self, game_id: str, guest_id: str) -> dict[str, Any]:
        """Return a game member's projection role without granting seat authority."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT g.room_id, m.spectator, s.seat
                FROM games g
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
        seat = None if spectator or row["seat"] is None else str(row["seat"])
        if not spectator and seat is None:
            raise StoreForbidden("Guest cannot access this game")
        return {
            "room_id": str(row["room_id"]),
            "seat": seat,
            "spectator": spectator,
            "role": "spectator" if spectator else "player",
        }

    def game_submitted_deck(self, game_id: str, guest_id: str) -> tuple[str, str, DeckDefinition]:
        """Read the seat's frozen deck even if its saved library entry was removed."""
        with self._connection() as connection:
            row = connection.execute(
                """SELECT s.seat, d.deck_id, d.definition_json
                   FROM games g JOIN room_members m ON m.room_id=g.room_id
                   JOIN room_seats s ON s.room_id=g.room_id AND s.guest_id=m.guest_id
                   JOIN decks d ON d.deck_id=s.deck_id AND d.owner_guest_id=s.guest_id
                   WHERE g.game_id=? AND s.guest_id=? AND m.spectator=0""",
                (game_id, guest_id),
            ).fetchone()
        if row is None:
            raise StoreForbidden("Only the submitted deck owner can select match artwork.")
        return str(row["seat"]), str(row["deck_id"]), DeckDefinition.from_dict(json.loads(row["definition_json"]))

    def game_summary(self, game_id: str, guest_id: str) -> dict[str, Any]:
        """Return control-plane metadata safe for a player or spectator."""

        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT g.game_id, g.room_id, g.status, g.state_revision,
                       g.created_at, g.updated_at, r.owner_guest_id,
                       r.format_profile, r.visibility, m.spectator, s.seat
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
        seat = None if spectator or row["seat"] is None else str(row["seat"])
        if not spectator and seat is None:
            raise StoreForbidden("Guest cannot access this game")
        return {
            "game_id": str(row["game_id"]),
            "room_id": str(row["room_id"]),
            "status": str(row["status"]),
            "state_revision": int(row["state_revision"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
            "format_profile": str(row["format_profile"]),
            "visibility": str(row["visibility"]),
            "seat": seat,
            "spectator": spectator,
            "role": "spectator" if spectator else "player",
            "owner": not spectator and row["owner_guest_id"] == guest_id,
        }

    def require_game_owner(self, game_id: str, guest_id: str) -> None:
        with self._connection() as connection:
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

    def game_row(self, game_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM games WHERE game_id = ?", (game_id,)
            ).fetchone()
        if row is None:
            raise StoreNotFound("Game not found")
        return dict(row)

    def update_game_state(
        self, game_id: str, revision: int, status: str
    ) -> None:
        if status not in GAME_STATUSES:
            raise ValueError(f"Unknown server game status {status!r}")
        with self._connection(write=True) as connection:
            updated = connection.execute(
                """
                UPDATE games SET state_revision = ?, status = ?, updated_at = ?
                WHERE game_id = ?
                """,
                (revision, status, utc_now(), game_id),
            )
            if updated.rowcount != 1:
                raise StoreNotFound("Game not found")
            connection.execute(
                """
                UPDATE rooms SET status = ?, updated_at = ?
                WHERE room_id = (
                    SELECT room_id FROM games WHERE game_id = ?
                )
                """,
                (status, utc_now(), game_id),
            )

    def update_game_revision(self, game_id: str, revision: int) -> None:
        """Compatibility wrapper for callers that do not change lifecycle."""

        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM games WHERE game_id = ?", (game_id,)
            ).fetchone()
        if row is None:
            raise StoreNotFound("Game not found")
        self.update_game_state(game_id, revision, str(row["status"]))

    def count_rows(self, table: str) -> int:
        if table not in {
            "guest_sessions",
            "rooms",
            "room_members",
            "room_seats",
            "decks",
            "games",
            "idempotency_records",
        }:
            raise ValueError("Unknown table")
        with self._connection() as connection:
            row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0])
