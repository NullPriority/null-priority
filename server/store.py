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

from quorune import DeckDefinition, deck_list_fingerprint
from quorune.persistence import initialize_sqlite

from .codex_seat_config import CodexCallReservation, CodexSeatConfig
from .community_games import pending_profile_outcomes, profile_game_history, public_game_rows, read_profile_outcome, recent_game_rows, save_profile_outcomes
from .decision_bookmarks import initialize_decision_bookmarks
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStore
from .deck_artwork_publication import initialize_deck_artwork_publications
from .deck_discovery import (
    DeckPublicationEdit, export_public_deck, library_deck_summary, library_draft_metadata, list_library_decks,
    list_public_decks, public_deck_definition, public_deck_details, public_deck_row, update_library_publication,
)
from .deck_follows import (
    FollowedDeckSource, draft_lineage_id, followed_deck_rows, followed_deck_summary,
    followed_revision_row, public_deck_view, published_revision_rows,
)
from .deck_primers import (
    DeckPrimer, carry_legacy_primer, initialize_deck_primers, opponent_primer, own_submitted_primer, read_primer,
    active_revision_id, snapshot_primer, submitted_primer_rows, visible_primer, write_primer,
)
from .deck_readiness import has_integrity_blocker
from .discord_auth import DiscordIdentity
from .lobby_lifecycle import (
    BANNED_MESSAGE, LEASE_RENEWAL, can_request_seat, close_expired_lobbies, close_lobby,
    initialize_lobby_lifecycle, is_room_banned, lobby_is_active, lobby_time, open_lobby_lease,
    pending_join_requests, record_admitted, record_removed, record_voluntary_departure, refresh_lobby_lease,
    removal_token,
)
from .replay_clips import ReplayClipRequest, active_replay_draft, create_replay_draft, preview_replay_draft
from .room_projection import project_room, room_projection_row, room_seat_rows
from .spectator_admission import (
    approved_spectator_games, has_approved_spectator_admission, initialize_spectator_admission,
    public_watch_target,
)
from .spectator_delay import initialize_spectator_delay
from .spectator_share import clear_game_spectator_shares, initialize_spectator_share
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


class RoomJoinNeedsApproval(StoreConflict):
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


def require_session(connection: sqlite3.Connection, guest_id: str, token: str) -> None:
    if not token or _active_session(connection, token_hash(token))["guest_id"] != guest_id:
        raise StoreForbidden("The guest session is no longer available")


def _revoke_session(connection: sqlite3.Connection, credential_hash: str) -> None:
    if connection.execute("DELETE FROM guest_extra_sessions WHERE token_hash = ?", (credential_hash,)).rowcount:
        return
    # The primary credential shares a row with the durable player identity.
    connection.execute(
        "UPDATE guest_sessions SET token_hash = ?, expires_at = MIN(expires_at, ?) WHERE token_hash = ?",
        (token_hash(secrets.token_urlsafe(32)), utc_now(), credential_hash),
    )


def _share_revision_definition(connection: sqlite3.Connection, guest_id: str, deck_id: str) -> str:
    row = connection.execute(
        """SELECT definition_json FROM decks
           WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
        (deck_id, guest_id),
    ).fetchone()
    if row is None:
        raise StoreNotFound("Saved deck not found")
    return row["definition_json"]



def _require_spectator_access(
    connection: sqlite3.Connection, room: sqlite3.Row, guest_id: str, spectator: bool,
) -> None:
    if spectator and room["visibility"] != "public" and room["owner_guest_id"] != guest_id:
        if not has_approved_spectator_admission(connection, room["room_id"], guest_id):
            raise StoreForbidden("Guest cannot access this game")


class ServerStore:
    """Small SQLite control-plane store; game state stays in Game Record v3."""

    def __init__(self, path: str | Path, *, admin_guest_id: str | None = None) -> None:
        from .permissions import initialize_permissions
        from .practice import initialize_practice

        self.path = Path(path).resolve()
        self.admin_guest_id = admin_guest_id
        initialize_sqlite(self.path)
        with self._connection(write=True) as connection:
            initialize_lobby_lifecycle(connection)
            initialize_spectator_admission(connection)
            initialize_spectator_share(connection)
            initialize_decision_bookmarks(connection)
            initialize_spectator_delay(connection)
            initialize_deck_artwork_publications(connection)
            initialize_deck_primers(connection)
            initialize_practice(connection)
            initialize_permissions(connection)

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
        visibility: str = "public",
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
        open_lobby_lease(connection, room_id, lobby_time())
        return room_id, invite_code

    def create_room(
        self, owner_guest_id: str, *, seed: int, player_count: int = 4, visibility: str = "public"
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
            if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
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
            room_id = str(room["room_id"])
            if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
                raise StoreConflict("Room is no longer open")
            if is_room_banned(connection, room_id, guest_id):
                raise StoreForbidden(BANNED_MESSAGE)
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
            admitted = existing is not None or can_request_seat(connection, room_id, guest_id)
            if admitted:
                connection.execute("""
                    INSERT INTO room_members(room_id, guest_id, joined_at) VALUES (?, ?, ?)
                    ON CONFLICT(room_id, guest_id) DO UPDATE SET spectator = 0
                """, (room_id, guest_id, now))
                connection.execute("UPDATE room_seats SET guest_id = ? WHERE room_id = ? AND seat = ?",
                                   (guest_id, room_id, seat))
                connection.execute("UPDATE rooms SET updated_at = ? WHERE room_id = ?", (now, room_id))
                if existing is None:
                    record_admitted(connection, room_id, guest_id)
        if not admitted:
            raise RoomJoinNeedsApproval("Room re-entry requires host approval")
        return self.room(room_id, guest_id)

    def join_spectator(
        self, guest_id: str, *, invite_code: str
    ) -> dict[str, Any]:
        """Watch a public room from an invite link without claiming a seat."""

        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT room_id, status, owner_guest_id, visibility FROM rooms WHERE invite_code_hash = ?",
                (token_hash(invite_code),),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Invite code not found")
            if room["visibility"] != "public" and room["owner_guest_id"] != guest_id:
                raise StoreForbidden("Spectating is available for public games.")
            room_id = str(room["room_id"])
            if room["status"] == "closed" or (room["status"] == "open" and not lobby_is_active(connection, room_id, lobby_time())):
                raise StoreConflict("Room is closed")
            if is_room_banned(connection, room_id, guest_id):
                raise StoreForbidden(BANNED_MESSAGE)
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

    def remove_seat(self, room_id: str, owner_guest_id: str, seat: str, *, expected_token: str | None = None) -> dict[str, Any]:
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
            if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
                raise StoreConflict("Players cannot be removed after game start")
            target = connection.execute(
                """SELECT s.guest_id, s.deck_id, m.joined_at, a.seat_token, b.seat AS codex_seat FROM room_seats s
                   LEFT JOIN room_members m ON m.room_id = s.room_id AND m.guest_id = s.guest_id
                   LEFT JOIN room_guest_admission a ON a.room_id = s.room_id AND a.guest_id = s.guest_id
                   LEFT JOIN room_codex_seats b ON b.room_id = s.room_id AND b.seat = s.seat
                   WHERE s.room_id = ? AND s.seat = ?""",
                (room_id, seat),
            ).fetchone()
            if target is None:
                raise StoreNotFound("Seat not found")
            if target["guest_id"] == owner_guest_id or (seat == "A" and target["codex_seat"] is None):
                raise StoreForbidden("The room owner cannot remove their own seat")
            if target["guest_id"] is None:
                raise StoreConflict(f"Seat {seat} is already open")
            if expected_token is not None and not hmac.compare_digest(expected_token, removal_token(
                    room_id, target["guest_id"], target["joined_at"], target["seat_token"])):
                raise StoreConflict("That seat has changed. Review the current players and try again.")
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
            else:
                record_removed(connection, room_id, target["guest_id"])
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
            if bool(member["spectator"]) and room["owner_guest_id"] != guest_id:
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
                if room["status"] == "open" and connection.execute("""
                    SELECT 1 FROM room_seats s WHERE s.room_id = ? AND s.guest_id != ? AND NOT EXISTS (
                        SELECT 1 FROM room_codex_seats b WHERE b.room_id = s.room_id AND b.seat = s.seat
                    ) LIMIT 1
                """, (room_id, guest_id)).fetchone() is None:
                    close_lobby(connection, room_id, lobby_time())
                    return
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
            record_voluntary_departure(connection, room_id, guest_id)
            connection.execute(
                "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
                (utc_now(), room_id),
            )

    def expire_lobbies(self) -> None:
        with self._connection(write=True) as connection:
            close_expired_lobbies(connection, lobby_time())

    def room(self, room_id: str, guest_id: str) -> dict[str, Any]:
        now = lobby_time()
        with self._connection() as connection:
            member = connection.execute(
                "SELECT spectator FROM room_members WHERE room_id = ? AND guest_id = ?",
                (room_id, guest_id),
            ).fetchone()
            if member is None:
                raise StoreForbidden("Guest is not a room member")
            room = room_projection_row(connection, room_id)
            if room is None:
                raise StoreNotFound("Room not found")
            _require_spectator_access(connection, room, guest_id, bool(member["spectator"]))
            seats = room_seat_rows(connection, room_id)
            open_lobby = room["status"] == "open" and room["game_id"] is None
            expires = room["lobby_expires"]
            expired = open_lobby and (not expires or expires <= now.isoformat())
            is_owner = room["owner_guest_id"] == guest_id
            requests = pending_join_requests(connection, room_id) if is_owner and open_lobby and not expired else None
        spectator = bool(member["spectator"])
        if open_lobby and not expired and (not spectator or is_owner) and expires <= (now + LEASE_RENEWAL).isoformat():
            with self._connection(write=True) as connection:
                refresh_lobby_lease(connection, room_id, guest_id, now)
        return project_room(
            room_id, room, seats, guest_id, spectator=spectator, is_owner=is_owner,
            expired=expired, requests=requests,
        )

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
            return list_library_decks(connection, guest_id)

    def save_library_deck(
        self, guest_id: str, deck: DeckDefinition, *, fingerprint: str, previous_id: str | None,
        artwork_carry: ArtworkCarry | None = None, public: bool | None = None,
        publication: DeckPublicationEdit | None = None,
        bracket: int | None = None, update_bracket: bool = False, primer: DeckPrimer | None = None,
    ) -> dict[str, Any]:
        """Save a library draft, or update publication in place for an unchanged deck."""
        if artwork_carry is not None and previous_id is None:
            raise ArtworkConflict("Carry artwork from an existing saved revision.")
        with self._connection(write=True, attach_artwork=artwork_carry is not None) as connection:
            return self._save_library_deck(
                connection, guest_id, deck, fingerprint=fingerprint, previous_id=previous_id,
                artwork_carry=artwork_carry, public=public, publication=publication,
                bracket=bracket, update_bracket=update_bracket, primer=primer,
            )

    @staticmethod
    def _save_library_deck(
        connection: sqlite3.Connection, guest_id: str, deck: DeckDefinition, *,
        fingerprint: str, previous_id: str | None, public: bool | None,
        artwork_carry: ArtworkCarry | None = None, publication: DeckPublicationEdit | None = None,
        bracket: int | None = None, update_bracket: bool = False, primer: DeckPrimer | None = None,
    ) -> dict[str, Any]:
        definition = json.dumps(deck.to_dict(), sort_keys=True)
        previous = None
        if previous_id:
            previous = connection.execute(
                """SELECT deck_id, name, definition_json, preflight_json, library_public FROM decks
                   WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
                (previous_id, guest_id),
            ).fetchone()
            if previous is None:
                raise StoreNotFound("Saved revision is no longer available. Reopen the library to get the latest revision.")
        prior_revision, listing = library_draft_metadata(previous, publication)
        if not update_bracket and previous is not None:
            bracket = json.loads(previous["preflight_json"]).get("library_bracket")
        visible = public if public is not None else bool(previous and previous["library_public"])
        if previous is not None and previous["definition_json"] == definition:
            if artwork_carry is not None:
                raise ArtworkConflict("Make a deck change before carrying artwork to a new revision.")
            # A frozen submission needs its own draft before it can carry publication settings.
            if prior_revision is not None or (not visible and listing is None):
                if primer is not None:
                    write_primer(connection, previous_id, primer)
                return update_library_publication(connection, previous, visible, listing, bracket)

        draft = {"revision": prior_revision["revision"] + 1 if prior_revision else 1,
                 "previous_id": previous_id}
        deck_id = uuid.uuid4().hex
        now = utc_now()
        saved_preflight = {"library_draft": draft, **({"library_publication": listing} if listing is not None else {})}
        if bracket is not None:
            saved_preflight["library_bracket"] = bracket
        connection.execute(
            """INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                                 definition_json, preflight_json, created_at, library_public)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (deck_id, guest_id, deck.name, fingerprint, definition, json.dumps(saved_preflight), now, visible),
        )
        if previous_id and prior_revision is None:
            carry_legacy_primer(connection, deck_id, previous_id)
        outcome = None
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
        if primer is not None:
            write_primer(connection, deck_id, primer)
        else:
            snapshot_primer(connection, deck_id, read_primer(connection, deck_id))
        return {"id": deck_id, "name": deck.name, "commanders": list(deck.commanders),
                "draft": draft, "public": visible,
                **({"bracket": bracket} if bracket is not None else {}),
                **({"publication": listing} if listing is not None else {}),
                **({"artwork_carry": outcome} if outcome is not None else {})}

    def public_decks(
        self, query: str, page: int, *, bracket: int | None = None, creator: str = "", facets: bool = False,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            return list_public_decks(connection, query, page, bracket=bracket, creator=creator, facets=facets)

    def public_deck(
        self, deck_id: str, *, viewer_id: str | None = None, include_revisions: bool = False,
    ) -> dict[str, Any]:
        with self._connection(write=viewer_id is not None) as connection:
            if viewer_id is None:
                connection.execute("BEGIN")
            detail = public_deck_view(connection, deck_id, viewer_id)
            if detail and detail["deck"] is not None:
                deck = detail["deck"]
                if row := public_deck_row(connection, deck["id"]):
                    if primer := visible_primer(connection, row, viewer_id):
                        deck["primer"] = primer
                    if include_revisions and detail["following"]:
                        detail["followed_id"] = draft_lineage_id(connection, deck["id"])
                        detail["revisions"] = [
                            {"id": revision["deck_id"], "revision": revision["revision"],
                             "name": revision["name"], "saved_at": revision["created_at"]}
                            for revision in published_revision_rows(connection, deck["id"])
                        ]
        if detail is None:
            raise StoreNotFound("Public deck not found")
        return detail

    def public_deck_export(self, deck_id: str) -> bytes | None:
        with self._connection() as connection:
            return export_public_deck(connection, deck_id)

    def set_public_deck_follow(self, guest_id: str, deck_id: str, *, following: bool) -> bool:
        with self._connection(write=True) as connection:
            lineage_id = draft_lineage_id(connection, deck_id)
            if not following:
                connection.execute(
                    "DELETE FROM public_deck_follows WHERE guest_id = ? AND lineage_id = ?",
                    (guest_id, lineage_id),
                )
                return False
            row = public_deck_row(connection, deck_id)
            if row is None or lineage_id is None:
                raise StoreNotFound("Public deck not found")
            if row["owner_guest_id"] == guest_id:
                raise StoreForbidden("You already own this deck")
            connection.execute(
                """
                INSERT INTO public_deck_follows(guest_id, lineage_id, followed_at) VALUES (?, ?, ?)
                ON CONFLICT(guest_id, lineage_id) DO NOTHING
                """,
                (guest_id, lineage_id, utc_now()),
            )
            return True

    def followed_decks(self, guest_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            return [followed_deck_summary(row) for row in followed_deck_rows(connection, guest_id)]

    def followed_deck_for_play(self, guest_id: str, lineage_id: str) -> FollowedDeckSource:
        with self._connection() as connection:
            rows = followed_deck_rows(connection, guest_id, lineage_id)
        if not rows or rows[0]["deck_id"] is None:
            raise StoreNotFound("Followed deck is no longer public or in your library")
        row = rows[0]
        return FollowedDeckSource(lineage_id, row["deck_id"], public_deck_definition(row))

    def followed_deck_revision(
        self, guest_id: str, lineage_id: str, revision_id: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = followed_revision_row(connection, guest_id, lineage_id, revision_id)
            if row is None:
                raise StoreNotFound("This followed revision is unavailable")
            return public_deck_details(row)

    def copy_followed_deck_revision(self, guest_id: str, lineage_id: str, revision_id: str) -> dict[str, Any]:
        with self._connection(write=True) as connection:
            row = followed_revision_row(connection, guest_id, lineage_id, revision_id)
            return self._copy_public_deck_row(connection, guest_id, row)

    def copy_public_deck(self, guest_id: str, deck_id: str) -> dict[str, Any]:
        """Check current publication and save the private copy under one write lock."""
        with self._connection(write=True) as connection:
            return self._copy_public_deck_row(connection, guest_id, public_deck_row(connection, deck_id))

    def _copy_public_deck_row(
        self, connection: sqlite3.Connection, guest_id: str, row: sqlite3.Row | None,
    ) -> dict[str, Any]:
        if row is None:
            raise StoreNotFound("Public deck not found")
        if row["owner_guest_id"] == guest_id:
            raise StoreForbidden("You already own this deck")
        deck = public_deck_definition(row)
        deck.source = "browser-editor"
        # Keep intentional copies independent of other matching decks.
        deck.metadata["library_copy_id"] = uuid.uuid4().hex
        return self._save_library_deck(
            connection, guest_id, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=False,
            bracket=json.loads(row["preflight_json"]).get("library_bracket"),
        )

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

    def saved_deck_workspace(self, guest_id: str, deck_id: str) -> tuple[dict[str, Any], DeckDefinition, DeckPrimer | None]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute(
                """SELECT deck_id, name, definition_json, preflight_json, library_public, library_removed_at
                   FROM decks WHERE deck_id = ? AND owner_guest_id = ?""",
                (deck_id, guest_id),
            ).fetchone()
            if row is None:
                raise StoreNotFound("Saved deck not found")
            summary = library_deck_summary(row)
            if row["library_removed_at"] is None:
                primer = read_primer(connection, deck_id)
            else:
                if not active_revision_id(connection, deck_id):
                    raise StoreNotFound("Saved deck not found")
                summary["archived"] = True
                summary["public"] = False
                saved = connection.execute(
                    "SELECT markdown, visibility FROM deck_primer_revisions WHERE deck_id = ?", (deck_id,),
                ).fetchone()
                primer = dict(saved) if saved else None
        return summary, DeckDefinition.from_dict(json.loads(row["definition_json"])), primer

    def saved_deck_primer(self, guest_id: str, deck_id: str, update: DeckPrimer | None = None) -> DeckPrimer:
        with self._connection(write=update is not None) as connection:
            if update is None:
                connection.execute("BEGIN")
            _share_revision_definition(connection, guest_id, deck_id)
            return read_primer(connection, deck_id) if update is None else write_primer(connection, deck_id, update)

    def submitted_deck_primer(self, game_id: str, guest_id: str, deck_id: str) -> str:
        with self._connection() as connection:
            connection.execute("BEGIN")
            for row in submitted_primer_rows(connection, game_id, guest_id):
                if row["guest_id"] == guest_id and row["deck_id"] == deck_id:
                    return own_submitted_primer(connection, row, guest_id)
        return ""

    def opposing_deck_primers(self, game_id: str, guest_id: str) -> list[dict[str, str]]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            rows = submitted_primer_rows(connection, game_id, guest_id)
            if not rows:
                raise StoreForbidden("Only seated players can read match primers.")
            return [primer for row in rows if row["guest_id"] != guest_id
                    if (primer := opponent_primer(connection, row, guest_id)) is not None]

    def saved_deck_revision_pair(
        self, guest_id: str, deck_id: str, *, include_archived: bool = False,
    ) -> tuple[int, DeckDefinition, DeckDefinition, bool | None] | None:
        """Read both definitions for an owned revision in an active lineage."""
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute(
                """
                SELECT head.library_removed_at AS current_removed,
                       head.definition_json AS current_definition, prior.definition_json AS prior_definition,
                       json_extract(prior.preflight_json, '$.library_draft.revision') AS prior_revision,
                       CASE WHEN old.deck_id IS NOT NULL AND new.deck_id IS NOT NULL
                            THEN old.markdown != new.markdown OR old.visibility != new.visibility END AS primer_changed
                FROM decks AS head
                LEFT JOIN decks AS prior
                    ON prior.deck_id = json_extract(head.preflight_json, '$.library_draft.previous_id')
                    AND prior.owner_guest_id = head.owner_guest_id AND prior.library_removed_at IS NOT NULL
                    AND json_type(prior.preflight_json, '$.library_draft.revision') = 'integer'
                    AND json_extract(prior.preflight_json, '$.library_draft.revision') >= 1
                    AND json_extract(prior.preflight_json, '$.library_draft.revision') + 1
                        = json_extract(head.preflight_json, '$.library_draft.revision')
                LEFT JOIN deck_primer_revisions old ON old.deck_id = prior.deck_id
                LEFT JOIN deck_primer_revisions new ON new.deck_id = head.deck_id
                WHERE head.deck_id = ? AND head.owner_guest_id = ?
                    AND json_type(head.preflight_json, '$.library_draft.revision') = 'integer'
                    AND json_extract(head.preflight_json, '$.library_draft.revision') >= 1
                """,
                (deck_id, guest_id),
            ).fetchone()
            if row is None or (row["current_removed"] is not None
                               and (not include_archived or not active_revision_id(connection, deck_id))):
                raise StoreNotFound("Saved deck not found")
        if row["prior_definition"] is None:
            return None
        return (
            row["prior_revision"],
            DeckDefinition.from_dict(json.loads(row["prior_definition"])),
            DeckDefinition.from_dict(json.loads(row["current_definition"])),
            None if row["primer_changed"] is None else bool(row["primer_changed"]),
        )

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

    def public_games(self, game_id: str | None = None, *, viewer_id: str | None = None) -> list[dict[str, Any]]:
        with self._connection() as connection:
            return public_game_rows(connection, game_id, viewer_id)

    def watch_public_game(self, game_id: str, guest_id: str) -> str:
        with self._connection(write=True) as connection:
            room_id = str(public_watch_target(connection, game_id, guest_id)["room_id"])
            connection.execute(
                """
                INSERT OR IGNORE INTO room_members(room_id, guest_id, spectator, joined_at)
                VALUES (?, ?, 1, ?)
                """,
                (room_id, guest_id, utc_now()),
            )
        return room_id

    def player_profile(
        self, guest_id: str, record_root: Path, *, refresh_outcomes: bool = True,
    ) -> dict[str, Any]:
        """Read private history, with an optional bounded refresh of finished outcomes."""
        if refresh_outcomes:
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
            return recent_game_rows(connection, guest_id, approved_spectator_games(connection, guest_id))

    @staticmethod
    def _rematch_room_id(game_id: str) -> str:
        return uuid.uuid5(uuid.NAMESPACE_URL, f"quorune:rematch:{game_id}").hex

    def leave_game_room(self, game_id: str, guest_id: str) -> None:
        """Leave the table without discarding a seat's game and history access."""
        with self._connection(write=True) as connection:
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
            if member["spectator"] and member["owner_guest_id"] != guest_id:
                connection.execute(
                    "DELETE FROM room_members WHERE room_id = ? AND guest_id = ?",
                    (member["room_id"], guest_id),
                )
            else:
                connection.execute(
                    "INSERT OR IGNORE INTO game_room_departures(game_id, guest_id) VALUES (?, ?)",
                    (game_id, guest_id),
                )

    def rematch_room(self, game_id: str, guest_id: str) -> dict[str, Any] | None:
        """Find an open next lobby for a participant who stayed at the table."""
        next_room = self._rematch_room_id(game_id)
        with self._connection() as connection:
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
        return self.room(next_room, guest_id) if eligible else None

    def rematch(self, game_id: str, guest_id: str, *, seed: int) -> tuple[dict[str, Any], str]:
        """Prepare a fresh room without changing access to the completed record."""
        next_room = self._rematch_room_id(game_id)
        invite_code = ""
        with self._connection(write=True) as connection:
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
                _, invite_code = self._insert_room(
                    connection, guest_id, seed=seed, player_count=original["seat_count"], room_id=next_room,
                    visibility=original["visibility"],
                )
                self._carry_rematch_seats(
                    connection, original["room_id"], next_room, completed_game=game_id, owner=guest_id,
                )
            elif existing["status"] == "closed":
                raise StoreConflict("The next table was closed. Create a fresh table from the lobby.")
        return self.room(next_room, guest_id), invite_code

    @staticmethod
    def _carry_rematch_seats(
        connection: sqlite3.Connection, previous: str, next_room: str, *, completed_game: str, owner: str,
    ) -> None:
        now = utc_now()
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

    def save_deck(
        self,
        guest_id: str,
        room_id: str,
        deck: DeckDefinition,
        *,
        fingerprint: str,
        preflight: dict[str, Any],
        followed_source: FollowedDeckSource | None = None,
        saved_source_id: str | None = None,
    ) -> dict[str, Any]:
        deck_id = uuid.uuid4().hex
        now = utc_now()
        if followed_source is not None:
            preflight = {**preflight, "followed_deck": True, "primer_followed_deck_id": followed_source.revision_id}
        if saved_source_id is not None:
            preflight = {**preflight, "primer_source_deck_id": saved_source_id}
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
            if followed_source is not None:
                followed = followed_deck_rows(connection, guest_id, followed_source.lineage_id)
                if not followed or followed[0]["deck_id"] is None:
                    raise StoreNotFound("Followed deck is no longer public or in your library")
                if followed[0]["deck_id"] != followed_source.revision_id:
                    raise StoreConflict("The followed deck changed. Try selecting it again.")
            connection.execute(
                """
                INSERT INTO decks(
                    deck_id, owner_guest_id, name, deck_list_fingerprint,
                    definition_json, preflight_json, created_at, library_removed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deck_id,
                    guest_id,
                    deck.name,
                    fingerprint,
                    json.dumps(deck.to_dict(), sort_keys=True),
                    json.dumps(preflight, sort_keys=True),
                    now,
                    now if followed_source is not None or saved_source_id is not None else None,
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
            if not lobby_is_active(connection, room_id, lobby_time()):
                raise StoreConflict("Room is no longer open")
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
        replace_own_seat: bool = False, source_deck_id: str | None = None,
        token: str | None = None,
    ) -> str:
        now = utc_now()
        guest_id, deck_id = uuid.uuid4().hex, uuid.uuid4().hex
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?", (room_id,),
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if room["owner_guest_id"] != owner_guest_id:
                raise StoreForbidden("Only the host can assign a seat to Codex")
            if token is not None:
                require_session(connection, owner_guest_id, token)
                self._require_codex_permission(connection, owner_guest_id)
            if room["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
                raise StoreConflict("Codex seats can only be assigned before the game starts")
            target = connection.execute(
                "SELECT guest_id FROM room_seats WHERE room_id = ? AND seat = ?", (room_id, seat),
            ).fetchone()
            if target is None:
                raise StoreNotFound("Seat not found")
            if replace_own_seat:
                if target["guest_id"] != owner_guest_id or not connection.execute(
                    """UPDATE room_members SET spectator = 1 WHERE room_id = ? AND guest_id = ? AND spectator = 0""",
                    (room_id, owner_guest_id),
                ).rowcount:
                    raise StoreConflict("You can only hand your own occupied seat to Codex.")
            elif target["guest_id"] is not None:
                raise StoreConflict(f"Seat {seat} is already occupied")
            if source_deck_id is not None and not connection.execute(
                """
                SELECT 1 FROM decks WHERE deck_id = ? AND owner_guest_id = ?
                  AND deck_list_fingerprint = ? AND library_removed_at IS NULL
                """,
                (source_deck_id, owner_guest_id, fingerprint),
            ).fetchone():
                raise StoreNotFound("The selected saved deck changed. Choose it again.")
            # The roster reuses the normal participant foreign key. Codex never
            # has a browser membership or a usable login credential.
            connection.execute(
                """
                INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at, revoked_at,
                                           is_system_account)
                VALUES (?, ?, ?, ?, ?, ?, 1)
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
                                             call_limit, instructions, ultrafast_available, source_deck_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (room_id, seat, config.model, config.reasoning_effort, int(config.ultrafast),
                 config.call_limit, config.instructions, int(config.ultrafast_available), source_deck_id),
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

    def _require_codex_permission(self, connection: sqlite3.Connection, owner: str) -> None:
        from .permissions import effective_permissions

        if "match.codex" not in effective_permissions(connection, self, owner):
            raise StoreForbidden("Permission required: match.codex")

    def require_codex_host_permission(self, game_id: str) -> None:
        with self._connection() as connection:
            owner = connection.execute("""
                SELECT r.owner_guest_id FROM games g JOIN rooms r USING (room_id)
                WHERE g.game_id = ?
            """, (game_id,)).fetchone()
            if owner is None:
                raise StoreNotFound("Game not found")
            self._require_codex_permission(connection, owner[0])

    def reserve_authorized_codex_call(self, game_id: str, seat: str) -> CodexCallReservation | None:
        return self.reserve_codex_call(game_id, seat, require_host_permission=True)

    def reserve_codex_call(
        self, game_id: str, seat: str, *, require_host_permission: bool = False,
    ) -> CodexCallReservation | None:
        with self._connection(write=True) as connection:
            if require_host_permission:
                from .permissions import effective_permissions

                owner = connection.execute("""
                    SELECT r.owner_guest_id FROM games g JOIN rooms r USING (room_id)
                    WHERE g.game_id = ? AND g.status = 'active'
                """, (game_id,)).fetchone()
                if owner is None or "match.codex" not in effective_permissions(connection, self, owner[0]):
                    return None
            row = connection.execute(
                """
                UPDATE room_codex_seats SET calls_used = calls_used + 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
                  AND seat = ?
                RETURNING thread_id, calls_used, ultrafast, thread_generation
                """,
                (game_id, seat),
            ).fetchone()
            return (row["thread_id"], row["calls_used"], bool(row["ultrafast"]), row["thread_generation"]) if row else None

    def rotate_paused_codex_threads(self, game_id: str) -> None:
        with self._connection(write=True) as connection:
            updated = connection.execute(
                """
                UPDATE room_codex_seats SET thread_id = NULL, thread_generation = thread_generation + 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'paused')
                """, (game_id,),
            )
            if not updated.rowcount:
                raise StoreConflict("Codex seats can only start fresh chats while their game is paused")

    def set_codex_speed(
        self, room_id: str, guest_id: str, seat: str, ultrafast: bool, *, game_id: str | None = None,
        token: str | None = None,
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
            if token is not None:
                require_session(connection, guest_id, token)
                self._require_codex_permission(connection, guest_id)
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

    def release_codex_call(self, game_id: str, seat: str, used_count: int, generation: int) -> None:
        with self._connection(write=True) as connection:
            connection.execute(
                """
                UPDATE room_codex_seats SET calls_used = calls_used - 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ?)
                  AND seat = ? AND calls_used = ? AND calls_used > 0 AND thread_generation = ?
                """,
                (game_id, seat, used_count, generation),
            )

    def forget_codex_thread(
        self, game_id: str, seat: str, thread_id: str, used_count: int, generation: int,
    ) -> None:
        with self._connection(write=True) as connection:
            connection.execute(
                """
                UPDATE room_codex_seats SET thread_id = NULL, thread_generation = thread_generation + 1
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
                  AND seat = ? AND calls_used = ? AND thread_generation = ? AND thread_id = ?
                """,
                (game_id, seat, used_count, generation, thread_id),
            )

    def remember_codex_thread(
        self, game_id: str, seat: str, thread_id: str, used_count: int, generation: int,
    ) -> None:
        # The usual result verifies an existing binding. An unchanged thread does
        # not need to wait for unrelated writes to the shared control database.
        with self._connection() as connection:
            bound = connection.execute(
                """
                SELECT thread_id FROM room_codex_seats
                WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
                  AND seat = ? AND calls_used = ? AND thread_generation = ?
                """,
                (game_id, seat, used_count, generation),
            ).fetchone()
        if bound is None or bound["thread_id"] not in (None, thread_id):
            raise StoreConflict("Codex changed its assigned seat session")
        if bound["thread_id"] == thread_id:
            return

        # The first result still binds the thread in a conditional transaction,
        # including when a different runner changed the reservation after the read.
        with self._connection(write=True) as connection:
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

    def commit_started_game(
        self, room_id: str, game_id: str, record_path: str, revision: int, *,
        expected_roster: tuple[tuple[str, str, str, int], ...], save_record: Callable[[], object],
        token: str | None = None,
    ) -> None:
        now = utc_now()
        with self._connection(write=True) as connection:
            room = connection.execute(
                "SELECT status, owner_guest_id FROM rooms WHERE room_id = ?", (room_id,)
            ).fetchone()
            if room is None:
                raise StoreNotFound("Room not found")
            if token is not None:
                require_session(connection, room["owner_guest_id"], token)
                if _read_codex_seats(connection, room_id):
                    self._require_codex_permission(connection, room["owner_guest_id"])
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
            connection.execute("DELETE FROM room_lobby_leases WHERE room_id = ?", (room_id,))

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
            _require_spectator_access(connection, row, guest_id, spectator)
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
            _require_spectator_access(connection, row, guest_id, spectator)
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
            "owner": row["owner_guest_id"] == guest_id,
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
