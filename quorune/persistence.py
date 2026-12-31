from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from copy import deepcopy
import errno
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import sqlite3
from tempfile import TemporaryDirectory
from threading import Lock
from time import sleep
from typing import Any, BinaryIO

from .record import _atomic_json, authoritative_state_hash, utc_now, write_record_privacy_audit
from .record_checkpoint import RECORD_JOURNALS, RECORD_SCHEMA_VERSION, recoverable_journal_appends
from .record_trust import VerifiedRecordRulesCache, runtime_trust_provenance
from .review_artifacts import write_review_artifacts
from .rules.evidence import _capability_validation_snapshot

from .carddb import CardDatabase
from .service import (
    CommandReceipt,
    GameService,
    IdempotencyRecord,
    IdempotencyRepository,
)
from .session import CommanderSession


GAME_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$")


class GameWriterBusy(BlockingIOError):
    """The game already has a writable runtime owner."""

_SAVE_RECOVERY_DIRECTORY = ".record-save-pending"
_JOURNAL_RECOVERY_SIZES = "journal-prefix-sizes.json"
_TERMINAL_REVIEW_PENDING = "pending-terminal-review.json"
# Replaced components retain their previous inode. Verified journal appends
# also save the original length so recovery can truncate a shared inode.
_REPLACED_RECORD_FILES = (
    "manifest.json", "checkpoint.json", "initial-checkpoint.json.gz", *RECORD_JOURNALS, "semantics.json",
    "call-benchmark.json", "hidden-information-audit.json", "review.json", "review.md", _TERMINAL_REVIEW_PENDING,
)
_IN_PLACE_RECORD_FILES = ("cursors.json", "pilot-profiles.json", "plans.json")
_SAVED_RECORD_FILES = (*_REPLACED_RECORD_FILES, *_IN_PLACE_RECORD_FILES)


def _retain_replaced_file(source: Path, destination: Path) -> None:
    try:
        os.link(source, destination)
    except OSError:
        copyfile(source, destination)


def _rename_record_directory(source: Path, destination: Path) -> None:
    # Windows may briefly deny a directory rename while a scanner holds a handle.
    for delay in (0.01, 0.03, 0.07, 0.15, None):
        try:
            source.rename(destination)
            return
        except PermissionError as exc:
            if delay is None or getattr(exc, "winerror", None) not in {5, 32, 33}:
                raise
            sleep(delay)


def _restore_interrupted_record(directory: Path) -> None:
    pending = directory / _SAVE_RECOVERY_DIRECTORY
    if not pending.is_dir():
        return
    manifest = pending / "manifest.json"
    if not manifest.is_file() or not (pending / "checkpoint.json").is_file():
        raise ValueError("Interrupted record backup is incomplete")
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict) or metadata.get("game_id") != directory.name:
        raise ValueError("Interrupted record backup belongs to a different game")
    journal_sizes_path = pending / _JOURNAL_RECOVERY_SIZES
    if journal_sizes_path.is_file():
        journal_sizes = json.loads(journal_sizes_path.read_bytes())
        if not isinstance(journal_sizes, dict) or any(
            name not in RECORD_JOURNALS or type(size) is not int or size < 0
            for name, size in journal_sizes.items()
        ):
            raise ValueError("Interrupted journal backup has invalid prefix lengths")
        for name, size in journal_sizes.items():
            with (pending / name).open("r+b") as journal:
                available = os.fstat(journal.fileno()).st_size
                if available < size:
                    raise ValueError("Interrupted journal backup is missing committed bytes")
                if available > size:
                    journal.truncate(size)
                    journal.flush()
                    os.fsync(journal.fileno())
    with TemporaryDirectory(prefix=".record-restore-", dir=directory, ignore_cleanup_errors=True) as scratch:
        staging = Path(scratch)
        for name in _SAVED_RECORD_FILES:
            backup = pending / name
            current = directory / name
            if backup.is_file():
                restored = staging / name
                _retain_replaced_file(backup, restored)
                restored.replace(current)
            else:
                current.unlink(missing_ok=True)
        _rename_record_directory(pending, staging / "restored")


@contextmanager
def _record_save_transaction(directory: Path):
    _restore_interrupted_record(directory)
    if not (directory / "manifest.json").is_file():
        yield
        return

    pending = directory / _SAVE_RECOVERY_DIRECTORY
    with TemporaryDirectory(prefix=".record-save-", dir=directory, ignore_cleanup_errors=True) as scratch:
        before = Path(scratch) / "before"
        before.mkdir()
        for name in _REPLACED_RECORD_FILES:
            current = directory / name
            if current.is_file():
                _retain_replaced_file(current, before / name)
        for name in _IN_PLACE_RECORD_FILES:
            current = directory / name
            if current.is_file():
                copyfile(current, before / name)
        journal_sizes = {name: (before / name).stat().st_size for name in RECORD_JOURNALS if (before / name).is_file()}
        with (before / _JOURNAL_RECOVERY_SIZES).open("w", encoding="utf-8") as journal_prefixes:
            json.dump(journal_sizes, journal_prefixes)
            journal_prefixes.flush()
            os.fsync(journal_prefixes.fileno())
        _rename_record_directory(before, pending)
        try:
            with recoverable_journal_appends(directory):
                yield
        except BaseException as exc:
            try:
                _restore_interrupted_record(directory)
            except OSError as restore_failure:
                exc.add_note(f"Record rollback deferred: {type(restore_failure).__name__}")
            raise
        # Keep the journal recoverable until all record writes have finished.
        # Removing its published name is the save's final commit point.
        _rename_record_directory(pending, before)


SQLITE_SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS server_schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS guest_sessions (
    guest_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS rooms (
    room_id TEXT PRIMARY KEY,
    owner_guest_id TEXT NOT NULL,
    invite_code_hash TEXT NOT NULL UNIQUE,
    visibility TEXT NOT NULL,
    status TEXT NOT NULL,
    seat_count INTEGER NOT NULL,
    format_profile TEXT NOT NULL,
    seed INTEGER NOT NULL,
    game_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(owner_guest_id) REFERENCES guest_sessions(guest_id)
);
CREATE TABLE IF NOT EXISTS room_members (
    room_id TEXT NOT NULL,
    guest_id TEXT NOT NULL,
    spectator INTEGER NOT NULL DEFAULT 0,
    joined_at TEXT NOT NULL,
    PRIMARY KEY(room_id, guest_id),
    FOREIGN KEY(room_id) REFERENCES rooms(room_id) ON DELETE CASCADE,
    FOREIGN KEY(guest_id) REFERENCES guest_sessions(guest_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS decks (
    deck_id TEXT PRIMARY KEY,
    owner_guest_id TEXT NOT NULL,
    name TEXT NOT NULL,
    deck_list_fingerprint TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    preflight_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(owner_guest_id) REFERENCES guest_sessions(guest_id)
);
CREATE TABLE IF NOT EXISTS room_seats (
    room_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    guest_id TEXT,
    deck_id TEXT,
    ready INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(room_id, seat),
    UNIQUE(room_id, guest_id),
    FOREIGN KEY(room_id) REFERENCES rooms(room_id) ON DELETE CASCADE,
    FOREIGN KEY(guest_id) REFERENCES guest_sessions(guest_id),
    FOREIGN KEY(deck_id) REFERENCES decks(deck_id)
);
CREATE TABLE IF NOT EXISTS games (
    game_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    record_path TEXT NOT NULL,
    state_revision INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(room_id) REFERENCES rooms(room_id)
);
CREATE TABLE IF NOT EXISTS game_room_departures (
    game_id TEXT NOT NULL REFERENCES games(game_id),
    guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id),
    PRIMARY KEY(game_id, guest_id)
);
CREATE TABLE IF NOT EXISTS idempotency_records (
    game_id TEXT NOT NULL,
    principal TEXT NOT NULL,
    command_id TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL,
    receipt_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (game_id, principal, command_id)
);
"""


_TABLE_SETTINGS_MIGRATION = """
CREATE TABLE IF NOT EXISTS guest_table_settings (
    guest_id TEXT PRIMARY KEY REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
    preferences_json TEXT,
    colors_json TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


_DISCORD_IDENTITY_MIGRATION = (
    """
    CREATE TABLE IF NOT EXISTS guest_discord_identities (
        provider_id TEXT PRIMARY KEY,
        guest_id TEXT UNIQUE NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS guest_extra_sessions (
        token_hash TEXT PRIMARY KEY,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS discord_oauth_attempts (
        state_hash TEXT PRIMARY KEY,
        verifier TEXT NOT NULL,
        tab_id TEXT NOT NULL,
        link_guest_id TEXT REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        expires_at TEXT NOT NULL
    )
    """,
)


_REPLAY_CLIP_MIGRATION = (
    """
    CREATE TABLE IF NOT EXISTS replay_clip_drafts (
        clip_id TEXT PRIMARY KEY,
        game_id TEXT NOT NULL REFERENCES games(game_id) ON DELETE CASCADE,
        author_guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        audience TEXT NOT NULL,
        requester_json TEXT NOT NULL,
        share_json TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS replay_clip_consents (
        clip_id TEXT NOT NULL REFERENCES replay_clip_drafts(clip_id) ON DELETE CASCADE,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        allowed INTEGER NOT NULL CHECK(allowed IN (0, 1)),
        PRIMARY KEY(clip_id, guest_id)
    )
    """,
)


_DECK_LIBRARY_MIGRATION = "ALTER TABLE decks ADD COLUMN library_removed_at TEXT"
_PUBLIC_DECKS_MIGRATION = (
    "ALTER TABLE decks ADD COLUMN library_public INTEGER NOT NULL DEFAULT 0 CHECK(library_public IN (0, 1))",
    """
    CREATE INDEX public_decks_by_recency ON decks(created_at DESC, deck_id DESC)
    WHERE library_public = 1 AND library_removed_at IS NULL
    """,
)
_DECK_SHARE_MIGRATION = """
CREATE TABLE IF NOT EXISTS deck_share_links (
    deck_id TEXT PRIMARY KEY REFERENCES decks(deck_id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE
)
"""
_DISCORD_LINK_PROOF_MIGRATION = (
    "ALTER TABLE discord_oauth_attempts ADD COLUMN link_credential_hash TEXT",
    # Old link attempts cannot establish which browser credential authorized them.
    "DELETE FROM discord_oauth_attempts WHERE link_guest_id IS NOT NULL",
)
_CODEX_ROOM_SEATS_MIGRATION = """
CREATE TABLE room_codex_seats (
    room_id TEXT NOT NULL,
    seat TEXT NOT NULL CHECK (seat IN ('B', 'C', 'D')),
    model TEXT NOT NULL,
    reasoning_effort TEXT NOT NULL,
    ultrafast INTEGER NOT NULL CHECK (ultrafast IN (0, 1)),
    call_limit INTEGER NOT NULL CHECK (call_limit BETWEEN 1 AND 1000),
    instructions TEXT NOT NULL,
    calls_used INTEGER NOT NULL DEFAULT 0 CHECK (calls_used BETWEEN 0 AND call_limit),
    thread_id TEXT UNIQUE,
    PRIMARY KEY (room_id, seat),
    FOREIGN KEY (room_id, seat) REFERENCES room_seats(room_id, seat) ON DELETE CASCADE
)
"""

_CODEX_SESSION_GENERATIONS_TABLE = """
    CREATE TABLE room_codex_seats (
        room_id TEXT NOT NULL,
        seat TEXT NOT NULL CHECK (seat IN ('B', 'C', 'D')),
        model TEXT NOT NULL,
        reasoning_effort TEXT NOT NULL,
        ultrafast INTEGER NOT NULL CHECK (ultrafast IN (0, 1)),
        call_limit INTEGER NOT NULL CHECK (call_limit BETWEEN 1 AND 1000),
        instructions TEXT NOT NULL,
        calls_used INTEGER NOT NULL DEFAULT 0 CHECK (calls_used >= 0),
        thread_id TEXT UNIQUE,
        ultrafast_available INTEGER NOT NULL DEFAULT 0,
        thread_generation INTEGER NOT NULL DEFAULT 0 CHECK (thread_generation >= 0),
        PRIMARY KEY (room_id, seat),
        FOREIGN KEY (room_id, seat) REFERENCES room_seats(room_id, seat) ON DELETE CASCADE
    )
    """

_CODEX_SESSION_GENERATIONS_MIGRATION = (
    "ALTER TABLE room_codex_seats RENAME TO legacy_room_codex_seats",
    _CODEX_SESSION_GENERATIONS_TABLE,
    """
    INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit,
                                 instructions, calls_used, thread_id, ultrafast_available)
    SELECT room_id, seat, model, reasoning_effort, ultrafast, call_limit,
           instructions, calls_used, thread_id, ultrafast_available
    FROM legacy_room_codex_seats
    """,
    "DROP TABLE legacy_room_codex_seats",
)


_CODEX_ALL_SEATS_MIGRATION = (
    "ALTER TABLE room_codex_seats RENAME TO legacy_room_codex_seats",
    _CODEX_SESSION_GENERATIONS_TABLE.replace("('B', 'C', 'D')", "('A', 'B', 'C', 'D')"),
    """
    INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit,
                                 instructions, calls_used, thread_id, ultrafast_available, thread_generation)
    SELECT room_id, seat, model, reasoning_effort, ultrafast, call_limit,
           instructions, calls_used, thread_id, ultrafast_available, thread_generation
    FROM legacy_room_codex_seats
    """,
    "DROP TABLE legacy_room_codex_seats",
)


_PROFILE_OUTCOMES_MIGRATION = (
    """
    CREATE TABLE IF NOT EXISTS profile_game_outcomes (
        game_id TEXT PRIMARY KEY REFERENCES games(game_id) ON DELETE CASCADE,
        state_revision INTEGER NOT NULL,
        outcome TEXT CHECK(outcome IN ('A', 'B', 'C', 'D', 'draw')),
        checked_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS profile_room_seats_by_guest ON room_seats(guest_id, room_id)",
)


_PUBLIC_DECK_LIKES_MIGRATION = (
    """
    CREATE TABLE public_deck_likes (
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        lineage_id TEXT NOT NULL REFERENCES decks(deck_id) ON DELETE CASCADE,
        liked_at TEXT NOT NULL,
        PRIMARY KEY (guest_id, lineage_id)
    )
    """,
    "CREATE INDEX public_deck_likes_by_lineage ON public_deck_likes(lineage_id)",
    """
    INSERT INTO public_deck_likes(guest_id, lineage_id, liked_at)
    SELECT guest_id, lineage_id, followed_at FROM public_deck_follows
    """,
    # Only a new follow adds a like. Retrying a request must respect an
    # explicit unlike, and unfollowing leaves an independent like intact.
    """
    CREATE TRIGGER like_new_deck_follow AFTER INSERT ON public_deck_follows
    BEGIN
        INSERT INTO public_deck_likes(guest_id, lineage_id, liked_at)
        VALUES (NEW.guest_id, NEW.lineage_id, NEW.followed_at)
        ON CONFLICT(guest_id, lineage_id) DO NOTHING;
    END
    """,
)


_PUBLIC_DECK_FOLLOWS_MIGRATION = (
    """
    CREATE TABLE public_deck_follows (
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        lineage_id TEXT NOT NULL REFERENCES decks(deck_id) ON DELETE CASCADE,
        followed_at TEXT NOT NULL,
        PRIMARY KEY (guest_id, lineage_id)
    )
    """,
    "CREATE INDEX public_deck_follows_by_lineage ON public_deck_follows(lineage_id)",
    """
    CREATE TABLE public_deck_views (
        lineage_id TEXT NOT NULL REFERENCES decks(deck_id) ON DELETE CASCADE,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        PRIMARY KEY (lineage_id, guest_id)
    )
    """,
    """
    CREATE INDEX deck_draft_successor ON decks(
        owner_guest_id,
        json_extract(preflight_json, '$.library_draft.previous_id'),
        json_extract(preflight_json, '$.library_draft.revision')
    )
    """,
)


_SYSTEM_ACCOUNTS_AND_AI_HISTORY_MIGRATION = (
    """ALTER TABLE guest_sessions ADD COLUMN is_system_account INTEGER NOT NULL DEFAULT 0
       CHECK (is_system_account IN (0, 1))""",
    """
    UPDATE guest_sessions SET is_system_account = 1 WHERE guest_id IN (
        SELECT s.guest_id FROM room_seats s JOIN room_codex_seats c USING (room_id, seat)
        WHERE s.guest_id IS NOT NULL
    )
    """,
    "ALTER TABLE room_codex_seats ADD COLUMN source_deck_id TEXT REFERENCES decks(deck_id) ON DELETE SET NULL",
)


def initialize_sqlite(path: str | Path) -> None:
    database = Path(path)
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        connection.executescript(SQLITE_SCHEMA)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "INSERT OR IGNORE INTO server_schema_migrations(version) VALUES (1)"
            )
            for version, statements in (
                (2, (_TABLE_SETTINGS_MIGRATION,)),
                (3, _DISCORD_IDENTITY_MIGRATION),
                (4, _REPLAY_CLIP_MIGRATION),
                (5, (_DECK_LIBRARY_MIGRATION,)),
                (6, (_DECK_SHARE_MIGRATION,)),
                (7, _DISCORD_LINK_PROOF_MIGRATION),
                (8, _PROFILE_OUTCOMES_MIGRATION),
                (9, (_CODEX_ROOM_SEATS_MIGRATION,)),
                (10, (
                    "ALTER TABLE room_codex_seats ADD COLUMN ultrafast_available INTEGER NOT NULL DEFAULT 0",
                    "UPDATE room_codex_seats SET ultrafast_available = ultrafast",
                )),
                (11, _CODEX_SESSION_GENERATIONS_MIGRATION),
                (12, _CODEX_ALL_SEATS_MIGRATION),
                (13, _PUBLIC_DECKS_MIGRATION),
                (14, _PUBLIC_DECK_FOLLOWS_MIGRATION),
                (15, _SYSTEM_ACCOUNTS_AND_AI_HISTORY_MIGRATION),
                (16, _PUBLIC_DECK_LIKES_MIGRATION),
            ):
                if connection.execute(
                    "SELECT 1 FROM server_schema_migrations WHERE version = ?", (version,)
                ).fetchone() is not None:
                    continue
                for statement in statements:
                    connection.execute(statement)
                connection.execute("INSERT INTO server_schema_migrations(version) VALUES (?)", (version,))
    finally:
        connection.close()


class SqliteIdempotencyRepository(IdempotencyRepository):
    """Durable idempotency adapter containing no bearer capabilities."""

    def __init__(self, path: str | Path, *, initialized: bool = False) -> None:
        self.path = Path(path)
        if not initialized:
            initialize_sqlite(self.path)

    def get(
        self, game_id: str, principal: str, command_id: str
    ) -> IdempotencyRecord | None:
        connection = sqlite3.connect(self.path)
        try:
            row = connection.execute(
                """
                SELECT request_fingerprint, receipt_json
                FROM idempotency_records
                WHERE game_id = ? AND principal = ? AND command_id = ?
                """,
                (game_id, principal, command_id),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        receipt = json.loads(str(row[1]))
        if not isinstance(receipt, dict):
            raise ValueError("Stored idempotency receipt is malformed")
        return IdempotencyRecord(
            request_fingerprint=str(row[0]),
            receipt=CommandReceipt.from_dict(receipt),
        )

    def put(
        self,
        game_id: str,
        principal: str,
        command_id: str,
        record: IdempotencyRecord,
    ) -> None:
        self.put_many(game_id, ((principal, command_id, record),))

    def put_many(
        self, game_id: str, records: Iterable[tuple[str, str, IdempotencyRecord]],
    ) -> None:
        """Restore a verified game's receipts in one database transaction."""
        rows = [
            (principal, command_id, record.request_fingerprint,
             json.dumps(record.receipt.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")))
            for principal, command_id, record in records
        ]
        if not rows:
            return
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            for principal, command_id, fingerprint, receipt_json in rows:
                existing = connection.execute(
                    """
                    SELECT request_fingerprint, receipt_json
                    FROM idempotency_records
                    WHERE game_id = ? AND principal = ? AND command_id = ?
                    """,
                    (game_id, principal, command_id),
                ).fetchone()
                if existing is None:
                    connection.execute(
                        """
                        INSERT INTO idempotency_records(
                            game_id, principal, command_id, request_fingerprint, receipt_json
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (game_id, principal, command_id, fingerprint, receipt_json),
                    )
                elif str(existing[0]) != fingerprint or str(existing[1]) != receipt_json:
                    raise RuntimeError("Idempotency record changed after commit")
            connection.commit()
        finally:
            connection.close()


class DirectoryGamePersistence:
    """Durable Game Record v3 adapter for a single-node server.

    Each game is stored below a fixed server-owned root.  The repository never
    accepts a filesystem path from a client, and a game ID must pass the public
    identifier grammar before it is resolved.  Live command acknowledgements
    persist the replayable core only; derived review artifacts are generated
    for terminal or paused records and by explicit direct/finalization saves.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._trust_lock = Lock()
        self._runtime_trust: dict[str, Any] | None = None
        self._record_locks = {}
        self.rules_cache = VerifiedRecordRulesCache()

    def _record_lock(self, game_id: str):
        with self._trust_lock:
            return self._record_locks.setdefault(game_id, Lock())

    def game_directory(self, game_id: str) -> Path:
        if not GAME_ID_RE.fullmatch(game_id):
            raise ValueError("Invalid game id")
        target = (self.root / game_id).resolve()
        if target.parent != self.root:
            raise ValueError("Game path escaped the persistence root")
        return target

    def acquire_writer(self, game_id: str) -> BinaryIO:
        """Hold the shared Python/Rust writer lease until the handle closes."""
        self.game_directory(game_id)
        # A rewind can replace the record directory while retaining the lease.
        locks = self.root / ".writer-locks"
        locks.mkdir(exist_ok=True)
        path = locks / f"{game_id}.lock"
        if locks.resolve() != locks or path.resolve() != path:
            raise ValueError("Game writer lease path escaped the persistence root")
        handle = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                # Rust locks the whole file. Lock the overlapping byte at zero.
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}:
                raise GameWriterBusy("The match has another writable owner") from exc
            raise
        return handle

    @contextmanager
    def initial_save(
        self, service: GameService, confirmed_absent: Callable[[str], bool],
    ) -> Iterator[Callable[[], None]]:
        """Caller holds the writer lease through commit and any compensation."""
        game_id = service.session.state.game_id
        directory = self.root / game_id
        if self.game_directory(game_id) != directory:
            raise ValueError("Invalid initial game directory")
        created = None

        def publish() -> None:
            nonlocal created
            directory.mkdir()  # Never adopt even an incomplete existing record.
            created = directory.lstat()
            self.save(service)

        try:
            yield publish
        except BaseException as failure:
            # A commit acknowledgement can be lost. Require a fresh negative
            # lookup after the store transaction closes, and the original inode.
            try:
                if created is not None and confirmed_absent(game_id) is True and os.path.samestat(
                    created, directory.lstat(),
                ):
                    with TemporaryDirectory(prefix=".failed-start-", dir=self.root) as scratch:
                        _rename_record_directory(directory, Path(scratch) / "record")
            except Exception as recovery_error:
                raise failure from recovery_error
            raise

    def save(self, service: GameService, *, defer_terminal_review: bool = False) -> dict[str, float]:
        session = service.session
        if defer_terminal_review and (not session.state.game_over or session.record_status != "complete"):
            raise ValueError("Only an immutable completed match can defer its review.")
        # Server deployments use an immutable code revision for the lifetime of the writer.
        with self._trust_lock:
            if self._runtime_trust is None:
                self._runtime_trust = runtime_trust_provenance()
            trust = self._runtime_trust
        game_id = session.state.game_id
        directory = self.game_directory(game_id)
        with self._record_lock(game_id), _record_save_transaction(directory):
            timing = session.save(
                directory,
                runtime_trust_snapshot=trust,
                reuse_semantic_snapshot=True,
                include_review=not defer_terminal_review and (
                    session.state.game_over or session.record_status not in {"created", "in_progress"}
                ),
            )
            marker = directory / _TERMINAL_REVIEW_PENDING
            if defer_terminal_review:
                manifest = json.loads((directory / "manifest.json").read_bytes())
                temporary = marker.with_suffix(".tmp")
                temporary.write_text(json.dumps({
                    "v": 1, "game_id": game_id, "revision": session.state.revision,
                    "final_state_hash": manifest["final_state_hash"],
                }), encoding="utf-8")
                temporary.replace(marker)
            else:
                marker.unlink(missing_ok=True)
            return timing

    def save_shortcut_terminal(self, service: GameService) -> dict[str, float]:
        return self.save(service, defer_terminal_review=True)

    def pending_terminal_review_game_ids(self) -> tuple[str, ...]:
        return tuple(sorted(
            marker.parent.name for marker in self.root.glob(f"*/{_TERMINAL_REVIEW_PENDING}")
            if GAME_ID_RE.fullmatch(marker.parent.name) and marker.is_file() and not marker.is_symlink()
        ))

    @_capability_validation_snapshot()
    def finish_shortcut_review(self, service: GameService) -> None:
        """Derive reports without blocking normal readers of the committed game."""
        session = service.session
        if not session.state.game_over or session.record_status != "complete":
            raise ValueError("A terminal review requires a complete game.")
        game_id = session.state.game_id
        directory = self.game_directory(game_id)
        marker_path = directory / _TERMINAL_REVIEW_PENDING
        state_hash = authoritative_state_hash(session.state)
        expected = {"v": 1, "game_id": game_id, "revision": session.state.revision, "final_state_hash": state_hash}
        derived = ("review.json", "review.md", "hidden-information-audit.json")
        lock = self._record_lock(game_id)

        def committed_manifest():
            _restore_interrupted_record(directory)
            if not marker_path.is_file():
                return None
            marker = json.loads(marker_path.read_bytes())
            manifest = json.loads((directory / "manifest.json").read_bytes())
            if (manifest.get("game_id") != game_id or manifest.get("status") != "complete"
                    or manifest.get("final_state_hash") != state_hash or marker != expected):
                raise ValueError("The terminal review no longer identifies the committed game.")
            return manifest

        with TemporaryDirectory(prefix=".shortcut-review-", dir=directory, ignore_cleanup_errors=True) as temporary:
            staged = Path(temporary)
            with lock:
                manifest = committed_manifest()
                if manifest is None:
                    return
                for name in _REPLACED_RECORD_FILES:
                    current = directory / name
                    if name not in (*derived, _TERMINAL_REVIEW_PENDING) and current.is_file():
                        _retain_replaced_file(current, staged / name)
                for name in _IN_PLACE_RECORD_FILES:
                    current = directory / name
                    if current.is_file():
                        copyfile(current, staged / name)

            write_record_privacy_audit(staged, session.decisions)
            write_review_artifacts(staged, session.engine, decisions=session.decisions, manifest=manifest)
            staged_manifest = staged / "manifest.json"
            updated = json.loads(staged_manifest.read_bytes())
            review = updated.get("review")
            if (not isinstance(review, dict) or set(review) != {"classification", "eligible", "matchup_evidence"}
                    or {key: value for key, value in updated.items() if key != "review"}
                    != {key: value for key, value in manifest.items() if key != "review"}):
                raise ValueError("Derived review generation changed authoritative manifest data.")
            with lock:
                current = committed_manifest()
                if current is None:
                    return
                if current != manifest:
                    raise ValueError("The committed game metadata changed during review generation.")
                for name in derived:
                    (staged / name).replace(directory / name)
                staged_manifest.replace(directory / "manifest.json")
                marker_path.unlink()

    def abandon_saved_record(self, game_id: str, reason: str) -> int:
        """Close the committed record without constructing an engine or changing its checkpoint."""
        directory = self.game_directory(game_id)
        manifest_path = directory / "manifest.json"
        with self._record_lock(game_id):
            _restore_interrupted_record(directory)
            manifest = json.loads(manifest_path.read_bytes())
            checkpoint = json.loads((directory / "checkpoint.json").read_bytes())
            state = checkpoint.get("state") if isinstance(checkpoint, dict) else None
            if (not isinstance(manifest, dict) or not isinstance(state, dict)
                    or manifest.get("schema_version") != RECORD_SCHEMA_VERSION
                    or checkpoint.get("schema_version") != RECORD_SCHEMA_VERSION
                    or manifest.get("game_id") != game_id or state.get("game_id") != game_id
                    or not manifest.get("final_state_hash")
                    or checkpoint.get("state_hash") != manifest["final_state_hash"]
                    or type(state.get("revision")) is not int or state["revision"] < 0):
                raise ValueError("Saved record metadata does not match its committed checkpoint")
            status = manifest.get("status")
            if (status not in {"created", "in_progress", "paused", "aborted"}
                    or state.get("game_over") is not False
                    or manifest.get("winner") is not None or manifest.get("draw") is not False):
                raise ValueError("Only an active or paused match can be abandoned")
            if status != "aborted":
                now = utc_now()
                manifest.pop("pause_reason", None)
                manifest.update(
                    status="aborted", updated_at=now, ended_at=now,
                    abort_reason={"kind": "aborted", "label": reason[:500]},
                )
                _atomic_json(manifest_path, manifest)
            return state["revision"]

    def recover_interrupted_save(self, game_id: str) -> None:
        directory = self.game_directory(game_id)
        with self._record_lock(game_id):
            _restore_interrupted_record(directory)

    def exists(self, game_id: str) -> bool:
        return (self.game_directory(game_id) / "manifest.json").is_file()

    def load(
        self,
        card_db: CardDatabase,
        game_id: str,
        *,
        idempotency: IdempotencyRepository | None = None,
        verify_rules: bool = False,
        service_type: type[GameService] = GameService,
    ) -> GameService:
        directory = self.game_directory(game_id)
        with self._record_lock(game_id):
            _restore_interrupted_record(directory)
            if not (directory / "manifest.json").is_file():
                raise KeyError(f"Unknown persisted game {game_id}")
            session = CommanderSession.load(
                card_db, directory, verify_rules=verify_rules, rules_cache=self.rules_cache,
            )
        if session.state.game_id != game_id:
            raise ValueError("Persisted game id does not match its directory")
        if session._verified_runtime_trust is not None:
            with self._trust_lock:
                if self._runtime_trust is None:
                    self._runtime_trust = deepcopy(session._verified_runtime_trust)
        return service_type(session, idempotency=idempotency)

    def game_ids(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                path.name
                for path in self.root.iterdir()
                if path.is_dir()
                and GAME_ID_RE.fullmatch(path.name)
                and (path / "manifest.json").is_file()
            )
        )
