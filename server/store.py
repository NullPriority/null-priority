from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from pathlib import Path
import secrets
import sqlite3
from typing import Any, Callable, Iterator
import uuid

from quorune import DeckDefinition, deck_list_fingerprint
from quorune.persistence import initialize_sqlite
from . import release_runtime
from .personal_models import PERSONAL_MODEL, PersonalModels

from .account_identities import (
    AccountIdentityStore, cancel_tab_attempts, create_linked_guest, initialize_account_identities, issue_linked_session,
)
from .codex_seat_config import LOCAL_AI_MODEL, CodexCallReservation, CodexSeatConfig
from .community_games import pending_profile_outcomes, profile_game_history, public_game_rows, read_profile_outcome, recent_game_rows, save_profile_outcomes
from .decision_bookmarks import initialize_decision_bookmarks
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStore
from .deck_artwork_publication import initialize_deck_artwork_publications
from .deck_discovery import (
    DeckPublicationEdit, library_draft_metadata, list_library_decks, update_library_publication,
)
from .deck_follows import SharedDeckSource, revision_counts
from .deck_library_store import DeckLibraryStore, initialize_saved_deck_reviews, share_revision_definition
from .deck_primers import (
    DeckPrimer, carry_legacy_primer, initialize_deck_primers, opponent_primer, own_submitted_primer, read_primer,
    active_revision_id, snapshot_primer, submitted_primer_rows, write_primer,
)
from .deck_readiness import programs_ready
from .discord_auth import DiscordIdentity
from .lobby_lifecycle import (
    BANNED_MESSAGE, LEASE_RENEWAL, can_request_seat, close_expired_lobbies, close_lobby,
    initialize_lobby_lifecycle, is_room_banned, open_lobby_lease,
    pending_join_requests, record_admitted, record_removed, record_voluntary_departure, refresh_lobby_lease,
    removal_token,
)
from .replay_clips import ReplayClipRequest, active_replay_draft, create_replay_draft, preview_replay_draft
from .room_table_maps import write_table_map
from .room_projection import project_room, room_deck_editor_source, room_projection_row, room_seat_rows
from .spectator_admission import (
    approved_spectator_games, initialize_spectator_admission,
    public_watch_target,
)
from .room_codex_backfill import (
    claim_lobby_seat, has_backfills, initialize_codex_backfills, place_prepared_codex,
    restore_codex_backfill, seat_for_join,
)
from .spectator_delay import initialize_spectator_delay
from .spectator_share import initialize_spectator_share
from . import site_controls
from . import store_codex as _store_codex
from . import store_decks as _store_decks
from . import store_games as _store_games
from . import store_rooms as _store_rooms
from .store_errors import RoomJoinNeedsApproval, StoreConflict, StoreForbidden, StoreNotFound
from .table_settings import TableSettingsPatch, read_table_settings, write_table_settings


SEATS = ("A", "B", "C", "D")
GAME_STATUSES = {"active", "paused", "complete", "aborted"}
GUEST_BROWSER_TTL = timedelta(days=365)
SESSION_TTL = timedelta(days=7)
_DISCORD_TAB_PROOF_PREFIX = "tab-proof-v1:"


@dataclass(frozen=True, slots=True)
class RoomStartSpec:
    seed: int
    profile: str
    decks: dict[str, DeckDefinition]
    roster: tuple[tuple[str, str, str, int], ...]
    codex_seats: dict[str, CodexSeatConfig] = field(default_factory=dict)
    campaign_id: str | None = None


@dataclass(frozen=True, slots=True)
class DiscordAttempt:
    state_hash: str = field(repr=False)
    tab_id: str
    expires_at: datetime
    verifier: str = field(repr=False)
    link_guest_id: str | None
    link_credential_hash: str | None = field(repr=False)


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
        "SELECT * FROM room_codex_seats WHERE room_id = ? AND model NOT IN (?, ?) ORDER BY seat",
        (room_id, PERSONAL_MODEL, LOCAL_AI_MODEL),
    )
    return {row["seat"]: CodexSeatConfig.from_row(row) for row in rows}


def discord_browser_proof(state: str, verifier: str) -> str:
    return hmac.new(
        verifier.encode("ascii"), ("quorune:discord-tab-proof:" + state).encode("ascii"), hashlib.sha256,
    ).hexdigest()


def _active_session(connection: sqlite3.Connection, credential_hash: str) -> sqlite3.Row:
    # The primary credential belongs to guest creation. Once linked, only
    # separately issued sessions authenticate this durable profile.
    row = connection.execute(
        """
        SELECT g.guest_id, g.display_name, g.expires_at, g.revoked_at
        FROM guest_sessions g WHERE g.token_hash = ? AND NOT EXISTS (
            SELECT 1 FROM guest_discord_identities linked WHERE linked.guest_id = g.guest_id
        ) AND NOT EXISTS (
            SELECT 1 FROM guest_account_identities linked WHERE linked.guest_id = g.guest_id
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
    connection.execute("DELETE FROM guest_account_attempts WHERE link_credential_hash = ?", (credential_hash,))
    if connection.execute("DELETE FROM guest_extra_sessions WHERE token_hash = ?", (credential_hash,)).rowcount:
        return
    # The primary credential shares a row with the durable player identity.
    connection.execute(
        "UPDATE guest_sessions SET token_hash = ?, expires_at = MIN(expires_at, ?) WHERE token_hash = ?",
        (token_hash(secrets.token_urlsafe(32)), utc_now(), credential_hash),
    )


class ServerStore(DeckLibraryStore, AccountIdentityStore):
    """Small SQLite control-plane store; game state stays in Game Record v3."""

    def __init__(self, path: str | Path, *, admin_guest_id: str | None = None) -> None:
        from .bug_reports import initialize_bug_reports
        from .discord_presence import Presence
        from .permissions import initialize_permissions
        from .practice import initialize_practice
        from .campaign_store import initialize_campaign

        self.path = Path(path).resolve()
        self.admin_guest_id = admin_guest_id
        self.personal_models = PersonalModels(self)
        # One process-local cache owned by this application. It starts empty.
        self.discord_presence = Presence()
        if release_runtime.managed(self.path) is not None:
            return
        initialize_sqlite(self.path)
        with self._connection(write=True) as connection:
            site_controls.initialize(connection)
            from .account_appearance import initialize as initialize_appearance
            initialize_account_identities(connection)
            initialize_appearance(connection)
            initialize_lobby_lifecycle(connection)
            initialize_codex_backfills(connection)
            initialize_spectator_admission(connection)
            initialize_spectator_share(connection)
            initialize_decision_bookmarks(connection)
            initialize_spectator_delay(connection)
            initialize_deck_artwork_publications(connection)
            initialize_deck_primers(connection)
            initialize_saved_deck_reviews(connection)
            initialize_practice(connection)
            initialize_campaign(connection)
            initialize_permissions(connection)
            initialize_bug_reports(connection)

    @contextmanager
    def _connection(self, *, write: bool = False, attach_artwork: bool = False) -> Iterator[sqlite3.Connection]:
        owner = release_runtime.managed(self.path)
        if owner is not None and not owner.gameplay:
            if write or attach_artwork:
                raise RuntimeError("Retired artwork workers can only read authorizations")
            connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=10)
        else:
            if owner is not None and attach_artwork and write and owner.artwork is None:
                raise ArtworkConflict("Artwork is finishing. Retry shortly.")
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
        self, display_name: str, *, ttl: timedelta = SESSION_TTL, discord_tab_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        guest_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        created_at = datetime.now(timezone.utc)
        expires_at = created_at + ttl
        with self._connection(write=True) as connection:
            site_controls.reserve(connection, "account")
            if discord_tab_id is not None:
                cancel_tab_attempts(connection, discord_tab_id)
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

    def renew_browser_guest(self, token: str) -> str:
        """Recheck expiry, revocation and linking after acquiring the write lock."""
        credential = token_hash(token)
        with self._connection(write=True) as connection:
            guest = _active_session(connection, credential)
            # Keep the primary credential stable across tabs and pending provider proofs.
            # Linked credentials live separately and can never extend the primary.
            row = connection.execute(
                """UPDATE guest_sessions SET expires_at = MAX(expires_at, ?)
                   WHERE guest_id = ? AND token_hash = ? AND is_system_account = 0
                   RETURNING expires_at""",
                ((datetime.now(timezone.utc) + GUEST_BROWSER_TTL).isoformat(), guest["guest_id"], credential),
            ).fetchone()
            if row is None:
                raise StoreForbidden("Invalid guest session")
            return row["expires_at"]

    def revoke_session(self, token: str, *, discord_tab_id: str | None = None) -> None:
        if not token and discord_tab_id is None:
            return
        with self._connection(write=True) as connection:
            if token:
                _revoke_session(connection, token_hash(token))
            if discord_tab_id is not None:
                cancel_tab_attempts(connection, discord_tab_id)
        if token:
            self.personal_models.revoke_session(token_hash(token))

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
            cancel_tab_attempts(connection, tab_id)
            connection.execute("DELETE FROM discord_oauth_attempts WHERE expires_at <= ?", (now.isoformat(),))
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
            linked = connection.execute(
                "SELECT guest_id FROM guest_discord_identities WHERE provider_id = ?",
                (identity.provider_id,),
            ).fetchone()
            if linked is not None and link_guest_id is not None and linked["guest_id"] != link_guest_id:
                raise StoreConflict("This Discord account is already linked to another Null Priority player")
            guest_id = linked["guest_id"] if linked is not None else link_guest_id
            if guest_id is None:
                guest_id = create_linked_guest(connection, now, identity.display_name)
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
            return issue_linked_session(connection, now, guest_id, credential_hash if link_guest_id else None)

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
        return _store_rooms.insert_room(
            connection, owner_guest_id, seed=seed, player_count=player_count,
            room_id=room_id, visibility=visibility,
        )

    def create_room(
        self, owner_guest_id: str, *, seed: int, player_count: int = 4, visibility: str = "public"
    ) -> tuple[dict[str, Any], str]:
        return _store_rooms.create_room(
            self, owner_guest_id, seed=seed, player_count=player_count, visibility=visibility,
        )

    def replace_room(
        self,
        room_id: str,
        owner_guest_id: str,
        *,
        seed: int,
        player_count: int,
    ) -> tuple[dict[str, Any], str]:
        return _store_rooms.replace_room(
            self, room_id, owner_guest_id, seed=seed, player_count=player_count,
        )

    def join_room(
        self, guest_id: str, *, invite_code: str, seat: str
    ) -> dict[str, Any]:
        return _store_rooms.join_room(self, guest_id, invite_code=invite_code, seat=seat)

    def join_spectator(
        self, guest_id: str, *, invite_code: str
    ) -> dict[str, Any]:
        """Watch a public room from an invite link without claiming a seat."""
        return _store_rooms.join_spectator(self, guest_id, invite_code=invite_code)

    def rotate_invite(self, room_id: str, guest_id: str) -> str:
        return _store_rooms.rotate_invite(self, room_id, guest_id)

    def remove_seat(self, room_id: str, owner_guest_id: str, seat: str, *, expected_token: str | None = None) -> dict[str, Any]:
        return _store_rooms.remove_seat(self, room_id, owner_guest_id, seat, expected_token=expected_token)

    def leave_room(self, room_id: str, guest_id: str) -> None:
        return _store_rooms.leave_room(self, room_id, guest_id)

    def expire_lobbies(self) -> None:
        return _store_rooms.expire_lobbies(self)

    def set_table_map(self, room_id: str, guest_id: str, environment: str | None) -> None:
        return _store_rooms.set_table_map(self, room_id, guest_id, environment)

    def room(self, room_id: str, guest_id: str) -> dict[str, Any]:
        return _store_rooms.room(self, room_id, guest_id)

    def guest_seat(self, room_id: str, guest_id: str) -> str:
        return _store_rooms.guest_seat(self, room_id, guest_id)

    def saved_decks(self, guest_id: str) -> list[dict[str, Any]]:
        return _store_decks.saved_decks(self, guest_id)

    def save_library_deck(
        self, guest_id: str, deck: DeckDefinition, *, fingerprint: str, previous_id: str | None,
        artwork_carry: ArtworkCarry | None = None, public: bool | None = None,
        publication: DeckPublicationEdit | None = None,
        bracket: int | None = None, update_bracket: bool = False, primer: DeckPrimer | None = None,
    ) -> dict[str, Any]:
        """Save a library draft, or update publication in place for an unchanged deck."""
        return _store_decks.save_library_deck(
            self, guest_id, deck, fingerprint=fingerprint, previous_id=previous_id,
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
        return _store_decks.save_library_deck_tx(
            connection, guest_id, deck, fingerprint=fingerprint, previous_id=previous_id,
            public=public, artwork_carry=artwork_carry, publication=publication,
            bracket=bracket, update_bracket=update_bracket, primer=primer,
        )

    def saved_deck_primer(self, guest_id: str, deck_id: str, update: DeckPrimer | None = None) -> DeckPrimer:
        return _store_decks.saved_deck_primer(self, guest_id, deck_id, update=update)

    def save_first_generated_primer(self, guest_id: str, deck_id: str, markdown: str) -> DeckPrimer | None:
        return _store_decks.save_first_generated_primer(self, guest_id, deck_id, markdown)

    def submitted_deck_primer(self, game_id: str, guest_id: str, deck_id: str) -> str:
        return _store_decks.submitted_deck_primer(self, game_id, guest_id, deck_id)

    def opposing_deck_primers(self, game_id: str, guest_id: str) -> list[dict[str, str]]:
        return _store_decks.opposing_deck_primers(self, game_id, guest_id)

    def saved_deck_revision_pair(
        self, guest_id: str, deck_id: str, *, include_archived: bool = False,
    ) -> tuple[int, DeckDefinition, DeckDefinition, bool | None] | None:
        """Read both definitions for an owned revision in an active lineage."""
        return _store_decks.saved_deck_revision_pair(self, guest_id, deck_id, include_archived=include_archived)

    def deck_share_active(self, guest_id: str, deck_id: str) -> bool:
        return _store_decks.deck_share_active(self, guest_id, deck_id)

    def update_deck_share(self, guest_id: str, deck_id: str, *, active: bool) -> str | None:
        """Revoke or rotate the link for this exact owner-visible definition."""
        return _store_decks.update_deck_share(self, guest_id, deck_id, active=active)

    def shared_deck(self, token: str) -> DeckDefinition:
        return _store_decks.shared_deck(self, token)

    def delete_saved_deck(self, guest_id: str, deck_id: str) -> None:
        """Hide the current library entry and its duplicates in one transaction."""
        return _store_decks.delete_saved_deck(self, guest_id, deck_id)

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
        return _store_games.rematch_room_id(game_id)

    def leave_game_room(self, game_id: str, guest_id: str) -> None:
        """Leave the table without discarding a seat's game and history access."""
        return _store_games.leave_game_room(self, game_id, guest_id)

    def rematch_room(self, game_id: str, guest_id: str) -> dict[str, Any] | None:
        """Find an open next lobby for a participant who stayed at the table."""
        return _store_games.rematch_room(self, game_id, guest_id)

    def rematch(self, game_id: str, guest_id: str, *, seed: int) -> tuple[dict[str, Any], str]:
        """Prepare a fresh room without changing access to the completed record."""
        return _store_games.rematch(self, game_id, guest_id, seed=seed)

    @staticmethod
    def _carry_rematch_seats(
        connection: sqlite3.Connection, previous: str, next_room: str, *, completed_game: str, owner: str,
    ) -> None:
        return _store_games.carry_rematch_seats(
            connection, previous, next_room, completed_game=completed_game, owner=owner,
        )

    def save_deck(
        self,
        guest_id: str,
        room_id: str,
        deck: DeckDefinition,
        *,
        fingerprint: str,
        preflight: dict[str, Any],
        followed_source: SharedDeckSource | None = None,
        saved_source_id: str | None = None,
        precon_source_id: str | None = None,
        import_visibility: str | None = None,
    ) -> dict[str, Any]:
        return _store_decks.save_deck(
            self, guest_id, room_id, deck, fingerprint=fingerprint, preflight=preflight,
            followed_source=followed_source, saved_source_id=saved_source_id,
            precon_source_id=precon_source_id, import_visibility=import_visibility,
        )

    def room_deck_editor(self, guest_id: str, room_id: str) -> tuple[str | None, DeckDefinition] | None:
        return _store_decks.room_deck_editor(self, guest_id, room_id)

    def clear_deck(
        self, guest_id: str, room_id: str,
    ) -> tuple[dict[str, Any], tuple[str | None, DeckDefinition] | None]:
        return _store_decks.clear_deck(self, guest_id, room_id)

    def start_spec(
        self, room_id: str, owner_guest_id: str, *, use_reviewed_card_data: bool = False, campaign: bool = False,
    ) -> RoomStartSpec:
        return _store_games.start_spec(
            self, room_id, owner_guest_id, use_reviewed_card_data=use_reviewed_card_data, campaign=campaign,
        )

    def assign_codex_seat(
        self, room_id: str, owner_guest_id: str, seat: str, config: CodexSeatConfig,
        deck: DeckDefinition, *, fingerprint: str, preflight: dict[str, Any],
        replace_own_seat: bool = False, source_deck_id: str | None = None,
        token: str | None = None, backfill: bool = False,
        shared_source: SharedDeckSource | None = None,
    ) -> str:
        return _store_codex.assign_codex_seat(
            self, room_id, owner_guest_id, seat, config, deck,
            fingerprint=fingerprint, preflight=preflight, replace_own_seat=replace_own_seat,
            source_deck_id=source_deck_id, token=token, backfill=backfill,
            shared_source=shared_source,
        )

    def game_codex_seats(self, game_id: str) -> dict[str, CodexSeatConfig]:
        return _store_codex.game_codex_seats(self, game_id)

    def _restore_lobby_backfill(
        self, connection: sqlite3.Connection, room_id: str, seat: str, owner: str,
    ) -> None:
        return _store_codex.restore_lobby_backfill(self, connection, room_id, seat, owner)

    def _require_codex_permission(self, connection: sqlite3.Connection, owner: str) -> None:
        return _store_codex.require_codex_permission(self, connection, owner)

    def require_codex_host_permission(self, game_id: str) -> None:
        return _store_codex.require_codex_host_permission(self, game_id)

    def reserve_authorized_codex_call(self, game_id: str, seat: str) -> CodexCallReservation | None:
        return self.reserve_codex_call(game_id, seat, require_host_permission=True)

    def reserve_codex_call(
        self, game_id: str, seat: str, *, require_host_permission: bool = False,
    ) -> CodexCallReservation | None:
        return _store_codex.reserve_codex_call(self, game_id, seat, require_host_permission=require_host_permission)

    def rotate_paused_codex_threads(self, game_id: str) -> None:
        return _store_codex.rotate_paused_codex_threads(self, game_id)

    def set_codex_speed(
        self, room_id: str, guest_id: str, seat: str, ultrafast: bool, *, game_id: str | None = None,
        token: str | None = None,
    ) -> CodexSeatConfig:
        return _store_codex.set_codex_speed(
            self, room_id, guest_id, seat, ultrafast, game_id=game_id, token=token,
        )

    def release_codex_call(self, game_id: str, seat: str, used_count: int, generation: int) -> None:
        return _store_codex.release_codex_call(self, game_id, seat, used_count, generation)

    def forget_codex_thread(
        self, game_id: str, seat: str, thread_id: str, used_count: int, generation: int,
    ) -> None:
        return _store_codex.forget_codex_thread(self, game_id, seat, thread_id, used_count, generation)

    def remember_codex_thread(
        self, game_id: str, seat: str, thread_id: str, used_count: int, generation: int, *, bind_if_missing: bool = True,
    ) -> None:
        return _store_codex.remember_codex_thread(
            self, game_id, seat, thread_id, used_count, generation, bind_if_missing=bind_if_missing,
        )

    def commit_started_game(
        self, room_id: str, game_id: str, record_path: str, revision: int, *,
        expected_roster: tuple[tuple[str, str, str, int], ...], save_record: Callable[[], object],
        token: str | None = None,
    ) -> None:
        return _store_games.commit_started_game(
            self, room_id, game_id, record_path, revision,
            expected_roster=expected_roster, save_record=save_record, token=token,
        )

    def matches_frozen(self) -> bool:
        with self._connection() as connection:
            return site_controls.controls(connection)["frozen"]

    def game_access(self, game_id: str, guest_id: str) -> tuple[str, str]:
        return _store_games.game_access(self, game_id, guest_id)

    def game_membership(self, game_id: str, guest_id: str) -> dict[str, Any]:
        """Return a game member's projection role without granting seat authority."""
        return _store_games.game_membership(self, game_id, guest_id)

    def game_submitted_deck(
        self, game_id: str, guest_id: str, *, prefer_saved_source: bool = False,
    ) -> tuple[str, str, DeckDefinition]:
        """Read the frozen deck and optionally use its original practice source ID."""
        return _store_games.game_submitted_deck(self, game_id, guest_id, prefer_saved_source=prefer_saved_source)

    def game_summary(self, game_id: str, guest_id: str) -> dict[str, Any]:
        """Return control-plane metadata safe for a player or spectator."""
        return _store_games.game_summary(self, game_id, guest_id)

    def require_game_owner(self, game_id: str, guest_id: str) -> None:
        return _store_games.require_game_owner(self, game_id, guest_id)

    def game_absent(self, game_id: str) -> bool:
        return _store_games.game_absent(self, game_id)

    def game_row(self, game_id: str) -> dict[str, Any]:
        return _store_games.game_row(self, game_id)

    def update_game_state(
        self, game_id: str, revision: int, status: str, *, completed_state=None
    ) -> None:
        return _store_games.update_game_state(self, game_id, revision, status, completed_state=completed_state)

    def update_game_revision(self, game_id: str, revision: int) -> None:
        """Compatibility wrapper for callers that do not change lifecycle."""
        return _store_games.update_game_revision(self, game_id, revision)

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
