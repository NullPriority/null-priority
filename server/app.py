from __future__ import annotations

import asyncio
from contextlib import ExitStack, asynccontextmanager, suppress
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time
from typing import TYPE_CHECKING, Any, AsyncIterator, BinaryIO, Callable, Literal, Mapping
import uuid

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    Field,
    field_validator,
)

from .local_prepared_loop import LocalPreparedLoop

if TYPE_CHECKING:
    from .managed_restart import RestartControl

from quorune import (
    __version__,
    CardDatabase,
    CommandEnvelope,
    CommandReceipt,
    CommanderSession,
    DirectoryGamePersistence,
    GameConfig,
    GameManager,
    GameService,
    SqliteIdempotencyRepository,
)
from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.persistence import GAME_ID_RE, GameWriterBusy
from quorune.record import database_fingerprint, verify_record_integrity
from quorune.record_trust import RecordRulesMismatch
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.turn_priority_model import (
    PRIORITY_STOP_IDS, PRIORITY_WINDOW_HOLDS_FIELD, PriorityWindowHolds, priority_window_holds_from_record,
)
from quorune.runtime import (
    BROWSER_RESUMABLE_PAUSE_KINDS,
    GameActor,
    GameActorClosed,
    GameActorUnavailable,
    GameLifecycleConflict,
    GamePersistence,
)
from quorune.card_printing import CardPrinting
from quorune.session import PreparedSessionRules

from .account_routes import register_account_routes
from .ai_match_history import register_ai_match_history_routes
from .codex_artwork_provider import CodexArtworkProvider, CodexArtworkSettings
from .codex_lobby import CodexLobby, CodexLobbySettings, register_codex_lobby_routes
from .community_games import describe_game_open_status, warm_game_list_availability
from .community_routes import register_community_routes
from .decision_bookmark_routes import register_decision_bookmark_routes
from .deck_library_routes import editor_card_summary, register_deck_library_routes
from .game_deck_routes import register_game_deck_routes
from .game_event_routes import register_game_event_routes
from .game_recap_routes import register_game_recap_routes
from .game_recaps import initialize_game_recaps
from .game_reconnect_presence import BrowserGameReconnect, GameReconnectPresence
from .game_response_time_routes import register_game_response_time_routes
from .game_rewinds import GameRewinds, register_rewind_routes
from .game_response_times import GameResponseTimes, initialize_game_response_times
from .match_profile_metrics import PROFILE_METRIC_KEYS
from .profile_metrics import ProfileMetrics
from .profile_social import initialize_profile_social, register_profile_social_routes
from .lobby_lifecycle import APPROVAL_REQUIRED
from .room_deck_routes import register_room_deck_routes
from .room_presence import initialize_room_presence, maintain_lobby_leases, register_room_presence_routes
from .deck_artwork_batch import DEFAULT_BATCH_REQUEST_LIMIT
from .deck_artwork_routes import CodexArtworkPairing, register_deck_artwork_routes
from .match_artwork_routes import register_match_artwork_routes
from .openai_artwork_provider import OpenAIArtworkProvider, OpenAIArtworkSettings
from .practice import practice_game_view
from .practice_routes import register_practice_routes
from .practice_seat import attach_practice_runner
from .discord_auth import DiscordOAuthSettings
from .replay_clip_routes import register_replay_clip_routes
from .replay_playlist_routes import register_replay_playlist_routes
from .replay_playlists import initialize_replay_playlists
from .resident_commands import ResidentCommands
from .request_body_limit import RequestBodyLimit
from .request_auth import (
    COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders, StrictModel,
    TAB_HEADER_NAME, TAB_ID_RE, TAB_PROTOCOL_PREFIX,
    _bearer, _csrf, _guest, _request_tab_id, _runtime, _tab_cookie_name, _translate_store_error, _websocket_origin_allowed,
)
from .spectator_admission_routes import register_spectator_admission_routes
from .spectator_delay import SpectatorDelay, may_publish_public_spectator_result
from .spectator_share_routes import register_spectator_share_routes
from .system_accounts import register_system_account_routes
from .permissions import effective_permissions, require_live_permission
from .user_admin import register_user_admin_routes
from .table_emotes import register_table_emote_routes
from .turn_clock import TurnClockRegistry
from .turn_clock_routes import register_turn_clock_routes
from .store import (
    RoomJoinNeedsApproval,
    RoomStartSpec,
    ServerStore,
    StoreConflict,
    StoreForbidden,
    StoreNotFound,
    require_session,
)
from .data import CardImageCache, IMAGE_SIZES, ManagedScryfallData
from .deck_readiness import reviewed_match_snapshot
from .room_rules import BROWSER_REVIEW_PROFILE, RoomRulesWarmup


def _codex_artwork_environment(environment: Mapping[str, str]) -> tuple[CodexArtworkSettings, CodexArtworkPairing] | None:
    if environment.get("QUORUNE_ARTWORK_PROVIDER", "").strip().casefold() != "codex":
        return None
    binary = _local_file_setting(environment, "QUORUNE_ARTWORK_CODEX_BINARY")
    pairing_file = _local_file_setting(environment, "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE")
    return CodexArtworkSettings(binary, project_parent=pairing_file.parent), CodexArtworkPairing.from_file(pairing_file)


def _local_file_setting(environment: Mapping[str, str], name: str) -> Path:
    path = Path(environment.get(name, ""))
    if not path.is_absolute() or path.anchor.startswith(("//", "\\\\")) or not path.is_file():
        raise ValueError(f"{name} must name an absolute local file.")
    return path


@dataclass(frozen=True, slots=True)
class ServerSettings:
    card_db: Path
    database: Path
    game_root: Path
    bulk_dir: Path = Path("data/bulk")
    card_snapshot_dir: Path = Path("data/card-snapshots")
    image_cache: Path = Path("data/images")
    static_dir: Path = Path("web/dist")
    auto_update_cards: bool = False
    card_update_interval_seconds: int = 24 * 60 * 60
    allowed_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )
    secure_cookies: bool = False
    build_id: str = __version__
    card_image_db: Path | None = None
    auto_pass_empty_priority: bool = False
    discord_oauth: DiscordOAuthSettings | None = None
    artwork_openai: OpenAIArtworkSettings | None = None
    artwork_codex: tuple[CodexArtworkSettings, CodexArtworkPairing] | None = None
    system_refresh_token: str | None = field(default=None, repr=False)
    codex_pilots: CodexLobbySettings | None = None
    system_account_operator: str | None = field(default=None, repr=False)
    artwork_batch_request_limit: int = DEFAULT_BATCH_REQUEST_LIMIT
    admin_guest_id: str | None = field(default=None, repr=False)
    resident_command_games: tuple[str, ...] = ()
    resident_priority_preparations: Mapping[str, bytes] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        token = self.system_refresh_token
        if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            raise ValueError("MTG_SYSTEM_REFRESH_TOKEN must be 32 to 128 URL-safe characters")
        if self.system_account_operator is not None and not re.fullmatch(r"[0-9a-f]{32}", self.system_account_operator):
            raise ValueError("MTG_SYSTEM_ACCOUNT_OPERATOR must name the linked manager guest ID")
        if self.admin_guest_id is not None and not re.fullmatch(r"[0-9a-f]{32}", self.admin_guest_id):
            raise ValueError("MTG_ADMIN_GUEST_ID must name the linked administrator guest ID")
        if self.artwork_openai is not None and self.artwork_codex is not None:
            raise ValueError("Choose one artwork generation provider.")
        if any(not GAME_ID_RE.fullmatch(game_id) for game_id in self.resident_command_games):
            raise ValueError("MTG_RESIDENT_COMMAND_GAMES requires valid saved game IDs.")
        if set(self.resident_priority_preparations) - set(self.resident_command_games):
            raise ValueError("Priority preparations must belong to explicitly assigned resident matches.")

    @classmethod
    def from_environment(cls) -> "ServerSettings":
        data_root = Path(os.environ.get("MTG_SERVER_DATA", "local/server"))
        managed_data_root = Path(os.environ.get("MTG_DATA_ROOT", "data"))
        explicit_card_db = "MTG_CARD_DB" in os.environ
        card_image_db = os.environ.get("MTG_CARD_IMAGE_DB")
        return cls(
            card_db=Path(os.environ.get("MTG_CARD_DB", managed_data_root / "scryfall-current.sqlite3")),
            database=data_root / "server.sqlite3",
            game_root=data_root / "games",
            bulk_dir=Path(os.environ.get("MTG_BULK_DIR", managed_data_root / "bulk")),
            card_snapshot_dir=Path(
                os.environ.get("MTG_CARD_SNAPSHOT_DIR", managed_data_root / "card-snapshots")
            ),
            image_cache=Path(os.environ.get("MTG_IMAGE_CACHE", managed_data_root / "images")),
            static_dir=Path(os.environ.get("MTG_WEB_DIST", "web/dist")),
            auto_update_cards=os.environ.get(
                "MTG_AUTO_UPDATE_CARDS", "0" if explicit_card_db else "1"
            ) == "1",
            card_update_interval_seconds=int(
                os.environ.get("MTG_CARD_UPDATE_SECONDS", str(24 * 60 * 60))
            ),
            allowed_origins=tuple(
                origin.strip()
                for origin in os.environ.get(
                    "MTG_ALLOWED_ORIGINS",
                    "http://localhost:5173,http://127.0.0.1:5173",
                ).split(",")
                if origin.strip()
            ),
            secure_cookies=os.environ.get("MTG_SECURE_COOKIES") == "1",
            build_id=_source_build_id(),
            card_image_db=Path(card_image_db) if card_image_db else None,
            auto_pass_empty_priority=os.environ.get("MTG_AUTO_PASS_EMPTY_PRIORITY", "1") == "1",
            discord_oauth=DiscordOAuthSettings.from_environment(os.environ),
            artwork_openai=OpenAIArtworkSettings.from_environment(os.environ),
            artwork_codex=_codex_artwork_environment(os.environ),
            system_refresh_token=os.environ.get("MTG_SYSTEM_REFRESH_TOKEN") or None,
            codex_pilots=CodexLobbySettings.from_environment(os.environ),
            system_account_operator=os.environ.get("MTG_SYSTEM_ACCOUNT_OPERATOR") or None,
            admin_guest_id=os.environ.get("MTG_ADMIN_GUEST_ID") or None,
            resident_command_games=tuple(
                game_id.strip() for game_id in os.environ.get("MTG_RESIDENT_COMMAND_GAMES", "").split(",")
                if game_id.strip()
            ),
            artwork_batch_request_limit=int(os.environ.get("QUORUNE_ARTWORK_BATCH_REQUEST_LIMIT", str(DEFAULT_BATCH_REQUEST_LIMIT))),
        )


def _register_artwork_routes(app: FastAPI, settings: ServerSettings) -> None:
    storage = settings.database.with_name("deck-artwork.sqlite3")
    provider = None
    pairing = None
    if settings.artwork_codex is not None:
        codex_settings, pairing = settings.artwork_codex
        provider = CodexArtworkProvider(codex_settings)
    elif settings.artwork_openai is not None:
        provider = OpenAIArtworkProvider(settings.artwork_openai)
    register_deck_artwork_routes(app, storage, provider=provider, codex_pairing=pairing,
                                 batch_request_limit=settings.artwork_batch_request_limit)
    register_match_artwork_routes(app, storage)


def _source_build_id() -> str:
    stamp = Path(".quorune-build")
    try:
        value = os.environ.get("QUORUNE_BUILD_ID") or stamp.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return __version__
    return value.lower() if re.fullmatch(r"[0-9a-fA-F]{40}", value) else __version__


class RoomRequest(StrictModel):
    seed: int | None = Field(default=None, ge=0, le=2**63 - 1)
    player_count: Literal[2, 4] = 4
    visibility: Literal["invite", "public"] = "public"


class RoomStartRequest(StrictModel):
    use_reviewed_card_data: bool = Field(default=False, strict=True)
    first_player: Literal["random", "A", "B", "C", "D"] = "random"
    starting_life: int | None = Field(default=None, strict=True, ge=1, le=2**53 - 1)


class PriorityWindowRequest(StrictModel):
    steps: list[str] = Field(max_length=len(PRIORITY_STOP_IDS))
    preserve_empty: bool = Field(strict=True)


class JoinRoomRequest(StrictModel):
    invite_code: str = Field(min_length=20, max_length=64)
    seat: str = Field(pattern=r"^[A-Da-d]$")


class WatchRoomRequest(StrictModel):
    invite_code: str = Field(min_length=20, max_length=64)


class StopGameRequest(StrictModel):
    reason: str = Field(
        default="Match stopped by the room owner",
        min_length=1,
        max_length=500,
    )

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Stop reason cannot be blank")
        return normalized


class ResumeGameRequest(StrictModel):
    pass


def _server_game_status(service: GameService) -> str:
    session = service.session
    if session.state.game_over:
        return "complete"
    if session.record_status in {"created", "in_progress"}:
        return "active"
    return session.record_status


def _pause_browser_rules_boundary(service: GameService) -> bool:
    """Fail closed when a browser game requires the separate arbiter role.

    The transport-neutral engine intentionally supports explicit arbiter
    clients.  The browser table does not: its authenticated principals are
    seated pilots or spectators.  Leaving an arbiter-only decision active
    therefore makes every player appear to be waiting on priority forever.
    """

    session = service.session
    decision = session.state.pending_decision
    if (
        session.record_status not in {"created", "in_progress"}
        or decision is None
        or decision.role != "arbiter"
    ):
        return False
    arbiter_payload = decision.payload_by_actor.get("arbiter", {})
    label = str(
        arbiter_payload.get("label") or "the current stack item"
    )[:200]
    session.pause(
        {
            "kind": "browser_rules_boundary",
            "label": (
                f"Rules support is required before {label} can continue. "
                "The match is paused; no player is passing priority."
            ),
            "decision_kind": decision.kind,
            "decision_id": decision.decision_id,
        }
    )
    return True


class _BrowserGameService(GameService):
    """Game service that enforces the browser's no-arbiter boundary."""

    def command(
        self,
        envelope: CommandEnvelope,
        *,
        principal: str,
        commit_idempotency: bool = True,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
    ) -> CommandReceipt:
        receipt = super().command(
            envelope,
            principal=principal,
            commit_idempotency=commit_idempotency,
            priority_window_holds=priority_window_holds,
        )
        if receipt.ok:
            _pause_browser_rules_boundary(self)
        return receipt

    def poll(self) -> list[str]:
        principals = super().poll()
        return [] if _pause_browser_rules_boundary(self) else principals


class _StoreGamePersistence(GamePersistence):
    def __init__(
        self, records: DirectoryGamePersistence, store: ServerStore,
        notify_completed: Callable[[], None] | None = None,
    ) -> None:
        self.records = records
        self.store = store
        self.notify_completed = notify_completed

    def save(self, service: GameService) -> dict[str, float]:
        return self._save(service)

    def save_shortcut_terminal(self, service: GameService) -> dict[str, float]:
        return self._save(service, shortcut_terminal=True)

    def finish_shortcut_review(self, service: GameService) -> None:
        self.records.finish_shortcut_review(service)

    def _save(self, service: GameService, *, shortcut_terminal: bool = False) -> dict[str, float]:
        started = time.perf_counter()
        _pause_browser_rules_boundary(service)
        writer = self.records.save_shortcut_terminal if shortcut_terminal else self.records.save
        timing = dict(writer(service))
        store_started = time.perf_counter()
        status = _server_game_status(service)
        self.store.update_game_state(
            service.session.state.game_id,
            service.session.state.revision,
            status,
        )
        if status == "complete" and self.notify_completed is not None:
            self.notify_completed()
        timing["authoritative_seconds"] = (
            float(timing.get("authoritative_seconds") or 0.0)
            + time.perf_counter()
            - store_started
        )
        timing["total_seconds"] = time.perf_counter() - started
        return timing


class ProjectionHub:
    def __init__(self) -> None:
        self._versions: dict[str, int] = {}
        self._events: dict[str, asyncio.Event] = {}

    def version(self, game_id: str) -> int:
        return self._versions.get(game_id, 0)

    def notify(self, game_id: str) -> None:
        self._versions[game_id] = self.version(game_id) + 1
        event = self._events.pop(game_id, None)
        if event is not None:
            event.set()

    async def wait(self, game_id: str, after: int, timeout: float = 15) -> int:
        if self.version(game_id) > after:
            return self.version(game_id)
        event = self._events.setdefault(game_id, asyncio.Event())
        # No await occurs between the version check and event registration, so
        # notify() cannot race past this waiter on the event loop. Event waits
        # also cancel cleanly when a WebSocket disconnects; Condition.wait()
        # under wait_for() could fail while reacquiring its lock on affected
        # runtimes.
        if self.version(game_id) <= after:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        return self.version(game_id)


class GameRulesBuildRequired(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=409, detail={
            "code": "game_rules_build_required",
            "message": "This saved match needs its original rules build to resume.",
        })


class ServerRuntime:
    def __init__(self, settings: ServerSettings) -> None:
        self.settings = settings
        self.replay_clip_lock = asyncio.Lock()
        self.store = ServerStore(settings.database, admin_guest_id=settings.admin_guest_id or settings.system_account_operator)
        with self.store._connection(write=True) as connection:
            initialize_profile_social(connection)
            initialize_room_presence(connection)
            initialize_game_recaps(connection)
            initialize_replay_playlists(connection)
            initialize_game_response_times(connection)
        self.rewinds = GameRewinds(self.store)
        self.profile_metrics = ProfileMetrics(settings.database, settings.game_root)
        self.game_response_times = GameResponseTimes(self.store)
        self.card_db = CardDatabase(settings.card_db)
        self.room_rules = RoomRulesWarmup(self.store, self.card_db)
        self._card_database_lock = Lock()
        self._card_databases: dict[str, CardDatabase] = {
            str(database_fingerprint(self.card_db)["metadata_hash"]): self.card_db
        }
        self.records = DirectoryGamePersistence(settings.game_root)
        self.idempotency = SqliteIdempotencyRepository(settings.database)
        self.persistence = _StoreGamePersistence(self.records, self.store, self.profile_metrics.notify_completed)
        self.manager = GameManager()
        self._prepared_loop_source: LocalPreparedLoop | None = None
        prepared_path = os.environ.get("QUORUNE_PREPARED_LOOP_REFERENCE")
        if prepared_path:
            self._prepared_loop_source = LocalPreparedLoop.load(
                prepared_path, os.environ.get("QUORUNE_PREPARED_LOOP_REFERENCE_SHA256", ""),
            )
        self.hub = ProjectionHub()
        self.resident_commands = ResidentCommands(
            settings.resident_command_games, self.records.root, settings.database, self.store, self.hub.notify,
            settings.resident_priority_preparations,
        )
        self.turn_clocks = TurnClockRegistry()
        self.spectator_delay = SpectatorDelay(self.store, self.hub, extras=self._delayed_readouts)
        self.game_reconnects = GameReconnectPresence(self.hub.notify)
        self.codex_lobby = CodexLobby(settings.codex_pilots, self.store, self.hub)
        self._game_loads: dict[str, tuple[asyncio.Lock, int]] = {}
        self._recovering_games: dict[str, dict[str, PriorityWindowHolds]] = {}
        self._invalid_recovery: set[str] = set()
        self._background: set[asyncio.Task[Any]] = set()
        self._warming_spectator_games: set[str] = set()
        self._starting_games: set[asyncio.Task[tuple[GameService, BinaryIO]]] = set()

    def spawn(self, coroutine: Any, *, name: str) -> None:
        task = asyncio.create_task(coroutine, name=name)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def recover_shortcut_reviews(self) -> None:
        for game_id in await asyncio.to_thread(self.records.pending_terminal_review_game_ids):
            if game_id in self.resident_commands:
                continue
            def restore():
                with self.records.acquire_writer(game_id):
                    service = self._load_game_service(game_id, recovering=False)
                    if service.session.state.game_over:
                        self.profile_metrics.notify_completed()
                        self.records.finish_shortcut_review(service)

            task = asyncio.create_task(asyncio.to_thread(restore))
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                await asyncio.gather(task, return_exceptions=True)
                raise
            except (KeyError, ValueError, OSError, sqlite3.DatabaseError):
                # An old rules build or unavailable snapshot leaves the
                # durable marker for a runtime that can verify that record.
                continue

    async def start_game(
        self,
        room_id: str,
        spec: RoomStartSpec,
        *,
        config: GameConfig,
        first_player: str,
        use_reviewed_card_data: bool,
        token: str | None = None,
    ) -> CommanderSession:
        prepared = (
            None if use_reviewed_card_data else await self.room_rules.for_start(room_id, spec)
        )
        task = asyncio.create_task(asyncio.to_thread(
            self._create_and_commit_game, room_id, spec, config, first_player,
            use_reviewed_card_data, prepared, token,
        ))
        self._starting_games.add(task)
        task.add_done_callback(self._starting_games.discard)
        try:
            service, lease = await asyncio.shield(task)
        except asyncio.CancelledError:
            result, = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, tuple):
                result[1].close()
            raise
        game_id = service.session.state.game_id
        with ExitStack() as opening:
            opening.callback(lease.close)
            async with self._game_load_scope(game_id):
                actor = await self.manager.add(
                    service, persistence=self.persistence, publish_command_change=self.hub.notify,
                    publish_turn_boundary=self.turn_clocks.observe, record_response_time=self.game_response_times.observe,
                    release_writer=lease.close,
                )
                opening.pop_all()
                try:
                    await attach_practice_runner(self, actor)
                    self.codex_lobby.start(game_id, actor, spec.codex_seats)
                    self.spectator_delay.activate(actor)
                except BaseException:
                    await self.manager.remove(game_id)
                    raise
        return service.session

    def _create_and_commit_game(
        self,
        room_id: str,
        spec: RoomStartSpec,
        config: GameConfig,
        first_player: str,
        use_reviewed_card_data: bool,
        prepared: PreparedSessionRules | None,
        token: str | None,
    ) -> tuple[GameService, BinaryIO]:
        card_db = self.card_db
        if use_reviewed_card_data:
            reviewed = reviewed_match_snapshot(
                card_db, self.retained_card_databases(), spec.decks.values(),
            )
            if reviewed is None:
                raise StoreConflict(
                    "No retained card data passed the checks for every submitted deck. "
                    "Have each player check their saved deck again."
                )
            card_db = reviewed
        with _capability_validation_snapshot():
            session = CommanderSession.create(
                card_db, spec.decks, first_player=first_player, config=config,
                prepared_rules=prepared,
            )
            # Assemble rule groups before the SQLite write transaction.
            session.engine.semantics.card_programs()
            service = _BrowserGameService(session, idempotency=self.idempotency)
            game_id = session.state.game_id
            with ExitStack() as opening:
                lease = opening.enter_context(self._acquire_game_writer(game_id))
                self.store.commit_started_game(
                    room_id,
                    game_id,
                    str(self.records.game_directory(game_id)),
                    session.state.revision,
                    expected_roster=spec.roster,
                    save_record=lambda: self.records.save(service),
                    token=token,
                )
                opening.pop_all()
                return service, lease

    def game_control_access(self, game_id: str, guest_id: str, token: str, permission: str) -> bool:
        with self.store._connection() as connection:
            try:
                require_session(connection, guest_id, token)
            except StoreForbidden as exc:
                raise HTTPException(401, str(exc)) from exc
            if permission in effective_permissions(connection, self.store, guest_id, game_id):
                return True
        if permission == "match.pause":
            self.store.require_game_owner(game_id, guest_id)
        elif permission == "match.resume":
            member = self.store.game_summary(game_id, guest_id)
            if not member["owner"] and member["seat"] is None:
                raise StoreForbidden("Only seated players or the room owner can resume this game")
        else:
            raise StoreForbidden("Match abandonment requires moderator access")
        return False

    def _game_actor(self, game_id: str) -> GameActor | None:
        try:
            return self.manager.get(game_id)
        except KeyError:
            return None

    def _acquire_game_writer(self, game_id: str) -> BinaryIO:
        if game_id in self.resident_commands:
            raise GameActorUnavailable("The match is assigned to the resident command owner")
        try:
            return self.records.acquire_writer(game_id)
        except GameWriterBusy as exc:
            raise GameActorUnavailable("The match is owned by another runtime") from exc

    def _load_game_service(self, game_id: str, *, recovering: bool) -> GameService:
        self.records.recover_interrupted_save(game_id)
        database = self._database_for_game(game_id)
        if recovering:
            directory = self.records.game_directory(game_id)
            if not verify_record_integrity(directory, database, replay=False)["ok"]:
                raise ValueError("The saved game did not pass recovery verification")
        service = self.records.load(
            database, game_id, idempotency=self.idempotency, verify_rules=True,
            service_type=_BrowserGameService,
        )
        if _pause_browser_rules_boundary(service):
            self.records.save(service)
        self.store.update_game_state(
            game_id, service.session.state.revision, _server_game_status(service),
        )
        return service

    @asynccontextmanager
    async def _game_load_scope(self, game_id: str) -> AsyncIterator[None]:
        # Only one worker may load or register a particular game. Count
        # waiting callers too, so cancellation cannot strand or split a lock.
        entry = self._game_loads.get(game_id)
        lock, users = entry if entry is not None else (asyncio.Lock(), 0)
        self._game_loads[game_id] = lock, users + 1
        try:
            async with lock:
                yield
        finally:
            _, users = self._game_loads[game_id]
            if users == 1:
                del self._game_loads[game_id]
            else:
                self._game_loads[game_id] = lock, users - 1

    async def actor(self, game_id: str) -> GameActor:
        if game_id in self.resident_commands:
            raise GameActorUnavailable("The match is assigned to the resident command owner")
        actor = self._game_actor(game_id)
        if actor is not None and not actor.requires_recovery:
            return actor
        async with self._game_load_scope(game_id):
            if (self.rewinds.public_state(game_id) or {}).get("status") == "applying":
                await self._restore_game_rewind(game_id)
            actor = self._game_actor(game_id)
            if actor is not None and not actor.requires_recovery:
                return actor
            if game_id in self._invalid_recovery:
                raise GameActorUnavailable("The saved match requires operator recovery")
            if actor is not None:
                self._recovering_games[game_id] = actor.priority_window_holds
                await self.manager.remove(game_id)
            previous_holds = self._recovering_games.get(game_id)
            recovering = previous_holds is not None
            with ExitStack() as opening:
                lease = opening.enter_context(self._acquire_game_writer(game_id))
                try:
                    load = asyncio.create_task(asyncio.to_thread(self._load_game_service, game_id, recovering=recovering))
                    try:
                        service = await asyncio.shield(load)
                    except asyncio.CancelledError:
                        await asyncio.gather(load, return_exceptions=True)
                        raise
                except RecordRulesMismatch as exc:
                    raise GameRulesBuildRequired() from exc
                except (KeyError, ValueError, OSError, sqlite3.DatabaseError) as exc:
                    if not recovering:
                        raise
                    if isinstance(exc, (KeyError, ValueError)):
                        self._invalid_recovery.add(game_id)
                    raise GameActorUnavailable("The saved match could not be recovered yet") from exc
                latest = service.session.commands[-1] if service.session.commands else {}
                holds = previous_holds if previous_holds is not None else priority_window_holds_from_record(
                    latest.get(PRIORITY_WINDOW_HOLDS_FIELD, {}), service.session.state.turn_order,
                )
                codex_seats = await asyncio.to_thread(self.store.game_codex_seats, game_id)
                actor = await self.manager.add(
                    service, persistence=self.persistence, publish_command_change=self.hub.notify,
                    priority_window_holds=holds, publish_turn_boundary=self.turn_clocks.observe,
                    record_response_time=self.game_response_times.observe, response_time_recovered=True,
                    prepared_loop_source=self._prepared_loop_source, release_writer=lease.close,
                )
                opening.pop_all()
                self._recovering_games.pop(game_id, None)
            try:
                await self.codex_lobby.restore(game_id, actor, codex_seats)
                await attach_practice_runner(self, actor)
            except BaseException:
                await self.manager.remove(game_id)
                raise
            self.spectator_delay.activate(actor)
            return actor

    async def _restore_game_rewind(self, game_id: str) -> None:
        if (self.rewinds.public_state(game_id) or {}).get("status") != "applying":
            return
        self.spectator_delay.reset(game_id)
        await self.manager.remove(game_id)
        directory = self.records.game_directory(game_id)
        with self._acquire_game_writer(game_id):
            restoring = asyncio.create_task(asyncio.to_thread(
                self.rewinds.restore, game_id, directory, lambda: self._database_for_game(game_id),
            ))
            try:
                await asyncio.shield(restoring)
            except asyncio.CancelledError:
                await asyncio.gather(restoring, return_exceptions=True)
                raise
            except (ValueError, OSError, sqlite3.DatabaseError):
                logging.getLogger(__name__).exception("The approved rewind could not be installed")
                vote = self.rewinds.public_state(game_id)
                archive = directory.parent / ".rewinds" / game_id / vote["id"] / "original"
                if directory.is_dir() and not archive.exists():
                    self.rewinds.fail(game_id)
                else:
                    raise GameActorUnavailable("The approved rewind needs recovery")
            finally:
                self.hub.notify(game_id)

    async def apply_game_rewind(self, game_id: str) -> None:
        async with self._game_load_scope(game_id):
            await self._restore_game_rewind(game_id)

    async def abandon_game(
        self, game_id: str, reason: str, *, admit: Callable[[], object],
    ) -> None:
        try:
            actor = await self.actor(game_id)
        except GameRulesBuildRequired:
            async with self._game_load_scope(game_id):
                admit()
                row = self.store.game_row(game_id)
                if row["status"] not in {"active", "paused"}:
                    raise GameLifecycleConflict("Only an active or paused match can be abandoned")
                if self._game_actor(game_id) is not None or game_id in self._recovering_games:
                    raise GameLifecycleConflict("The saved match requires operator recovery")
                # Keep the same load boundary through the manifest commit and index update.
                # A retry can finish updating the index if the manifest was already closed.
                with self._acquire_game_writer(game_id):
                    try:
                        revision = self.records.abandon_saved_record(game_id, reason)
                    except (OSError, ValueError) as exc:
                        raise GameLifecycleConflict("The saved match could not be abandoned from its record") from exc
                    self.store.update_game_state(game_id, revision, "aborted")
        else:
            await actor.abort(reason, admit=admit)
        self.hub.notify(game_id)

    def _database_for_game(self, game_id: str) -> CardDatabase:
        manifest_path = self.records.game_directory(game_id) / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            expected = str(manifest.get("scryfall", {}).get("metadata_hash") or "")
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise ValueError(f"Persisted game manifest is unreadable: {exc}") from exc
        if not expected:
            raise ValueError("Persisted game does not pin a card-database fingerprint")
        return self._retained_card_database(expected)

    def _retained_card_database(self, expected: str) -> CardDatabase:
        with self._card_database_lock:
            existing = self._card_databases.get(expected)
        if existing is not None:
            return existing
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError("Persisted game card-database fingerprint is invalid")
        path = self.settings.card_snapshot_dir / f"{expected}.sqlite3"
        if not path.is_file():
            path = self.settings.card_snapshot_dir / "reviewed" / path.name
        if not path.is_file():
            raise ValueError(
                "The card-database snapshot required by this Game Record is unavailable"
            )
        database = CardDatabase(path)
        try:
            if database_fingerprint(database)["metadata_hash"] != expected:
                raise ValueError("Retained card-database snapshot fingerprint mismatch")
        except (ValueError, sqlite3.DatabaseError):
            database.close()
            raise
        with self._card_database_lock:
            retained = self._card_databases.setdefault(expected, database)
        if retained is not database:
            database.close()
        return retained

    def card_databases(self) -> tuple[CardDatabase, ...]:
        with self._card_database_lock:
            return tuple(self._card_databases.values())

    def retained_card_databases(self) -> tuple[CardDatabase, ...]:
        root = self.settings.card_snapshot_dir
        fingerprints = {
            path.stem
            for directory in (root, root / "reviewed")
            for path in directory.glob("*.sqlite3")
            if re.fullmatch(r"[0-9a-f]{64}", path.stem)
        }
        snapshots = []
        for fingerprint in sorted(fingerprints):
            try:
                candidate = self._retained_card_database(fingerprint)
            except (OSError, ValueError, sqlite3.DatabaseError):
                continue
            if candidate is not self.card_db:
                snapshots.append(candidate)
        return tuple(sorted(
            snapshots,
            key=lambda database: database.metadata().get("scryfall_rulings_updated_at", ""),
            reverse=True,
        ))

    async def game_summary(
        self, game_id: str, guest_id: str, *, token: str | None = None,
    ) -> dict[str, Any]:
        # Authorize before a request can cause a persisted game to be loaded.
        member = self.store.game_membership(game_id, guest_id)
        if self.delayed_delivery(game_id, guest_id, member):
            self.warm_delayed_game(game_id)
            return self.spectator_delay.state(game_id)["game"]
        if game_id in self.resident_commands and token is not None:
            summary_cursor = f"network:summary:{member['seat'] or 'spectator'}"
            capture = await self.observe_resident_game(
                game_id, token, guest_id, member, summary_cursor, full=True,
            )
            lifecycle = capture["lifecycle"]
        else:
            actor = await self.actor(game_id)
            lifecycle = await actor.inspect()
        result = self.describe_game(game_id, guest_id, lifecycle)
        if (result["spectator"], result["seat"]) != (member["spectator"], member["seat"]):
            raise StoreForbidden("Game membership changed during the observation")
        return result

    async def observe_resident_game(
        self, game_id: str, token: str, guest_id: str, member: Mapping[str, Any], cursor_key: str,
        *, full: bool,
    ) -> dict[str, Any]:
        if member["spectator"] and self.delayed_delivery(game_id, guest_id, member):
            raise GameActorUnavailable("The spectator projection is waiting for its release window")
        capture = await self.resident_commands.observe(
            game_id, token, guest_id, member["seat"], cursor_key, full=full,
        )
        if member["spectator"] and self.delayed_delivery(game_id, guest_id, member):
            raise GameActorUnavailable("The spectator projection is waiting for its release window")
        return capture

    def delayed_delivery(self, game_id: str, guest_id: str, member: Mapping[str, Any]) -> bool:
        current = self.store.game_membership(game_id, guest_id)
        if (current["spectator"], current["seat"]) != (member["spectator"], member["seat"]):
            raise StoreForbidden("Game membership changed during the observation")
        return self.spectator_delay.requires_delayed_delivery(game_id, guest_id, current)

    def warm_delayed_game(self, game_id: str) -> None:
        """Hydrate without making an observer response wait for current game data."""
        if game_id in self._warming_spectator_games or game_id in self.resident_commands:
            return
        self._warming_spectator_games.add(game_id)
        self.spawn(self._hydrate_delayed_game(game_id), name=f"warm-spectator-delay:{game_id}")

    async def _hydrate_delayed_game(self, game_id: str) -> None:
        try:
            self.spectator_delay.activate(await self.actor(game_id))
        except Exception:
            logging.getLogger(__name__).debug("Delayed spectator observation is unavailable", exc_info=True)
        finally:
            self._warming_spectator_games.discard(game_id)

    def _delayed_readouts(self, game_id: str, lifecycle: Mapping[str, Any]) -> dict[str, Any]:
        clock = self.turn_clocks.snapshot(game_id, lifecycle["turn_sequence"], lifecycle["status"])
        return {"turn_clock": clock} if clock is not None else {}

    def spectator_room_status(self, room: dict[str, Any], guest_id: str) -> dict[str, Any]:
        game_id = room["game_id"]
        if room["spectator"] and game_id:
            member = self.store.game_membership(game_id, guest_id)
            if self.spectator_delay.requires_delayed_delivery(game_id, guest_id, member):
                released = self.spectator_delay.released_game(game_id)
                return {**room, "status": released["status"] if released else "active"}
        return room

    def describe_game(self, game_id: str, guest_id: str, lifecycle: Mapping[str, Any]) -> dict[str, Any]:
        control = self.store.game_summary(game_id, guest_id)
        resident = game_id in self.resident_commands
        speeds = self.codex_lobby.speed_controls(game_id) if control["owner"] and lifecycle["status"] in {"active", "paused"} else []
        reconnecting = self.game_reconnects.seats_for_game(self.store, game_id) if lifecycle["status"] in {"active", "paused"} else []
        clock = self.turn_clocks.snapshot(game_id, lifecycle["turn_sequence"], lifecycle["status"])
        practice = practice_game_view(self.store, game_id, guest_id, lifecycle["state_revision"]) if control["owner"] else None
        rewind = self.rewinds.public_state(game_id) if control["seat"] is not None and not resident else None
        return {
            **control,
            **lifecycle,
            **({"practice": practice} if practice is not None else {}),
            **({"rewind": rewind} if rewind is not None else {}),
            **({"codex_seats": speeds} if speeds else {}),
            **({"reconnecting_seats": reconnecting} if reconnecting else {}),
            **({"turn_clock": clock} if clock is not None else {}),
            "can_stop": bool(
                not resident and control["owner"] and lifecycle["status"] == "active"
            ),
            "can_resume": bool(
                not resident and (control["owner"] or control["seat"] is not None)
                and lifecycle["status"] == "paused"
                and not self.rewinds.pending(game_id)
                and (lifecycle.get("pause_reason") or {}).get("kind") in BROWSER_RESUMABLE_PAUSE_KINDS
            ),
        }

    def can_restart(self) -> bool:
        if self._starting_games:
            return False
        with self.store._connection() as connection:
            return connection.execute(
                "SELECT 1 FROM games WHERE status NOT IN ('paused', 'complete', 'aborted') LIMIT 1"
            ).fetchone() is None

    async def close(self) -> None:
        self.game_reconnects.close()
        await self.codex_lobby.close()
        for task in self._background:
            task.cancel()
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)
        await self.room_rules.close()
        if self._starting_games:
            await asyncio.gather(*self._starting_games, return_exceptions=True)
        await self.spectator_delay.close()
        await self.manager.close()
        await self.resident_commands.close()
        await self.game_response_times.close()
        await self.profile_metrics.close()
        for database in set(self.card_databases()):
            database.close()


async def _inspect_game_payload(
    runtime: ServerRuntime, game_id: str, guest_id: str, *, token: str | None = None,
) -> dict[str, Any]:
    try:
        return {"game": await runtime.game_summary(game_id, guest_id, token=token)}
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def _game_progress_payload(
    runtime: ServerRuntime, game_id: str, guest_id: str
) -> dict[str, Any]:
    """Return actor progress and the requesting pilot's last command timing."""

    try:
        membership = runtime.store.game_membership(game_id, guest_id)
        if runtime.spectator_delay.is_delayed_viewer(game_id, guest_id, membership):
            raise StoreForbidden("Live match progress is unavailable in the delayed spectator view.")
        principal = None if membership["spectator"] else f"pilot:{membership['seat']}"
        actor = await runtime.actor(game_id)
        current = runtime.store.game_membership(game_id, guest_id)
        if (current["spectator"], current["seat"]) != (membership["spectator"], membership["seat"]):
            raise StoreForbidden("Game membership changed while reading progress")
        return actor.progress_snapshot(principal)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def _close_stream_access_lost(websocket: WebSocket) -> None:
    await websocket.send_json({
        "type": "terminal",
        "code": "game_access_lost",
        "message": "This browser tab no longer has access to that game. Return to the lobby.",
    })
    await websocket.close(code=4401, reason="Game access lost")


def _register_game_loop_route(app: FastAPI) -> None:
    async def shortcut_actor(runtime: ServerRuntime, game_id: str, guest_id: str) -> tuple[GameActor, str]:
        try:
            _, seat = runtime.store.game_access(game_id, guest_id)
            actor = await runtime.actor(game_id)
            if runtime.store.game_access(game_id, guest_id)[1] != seat:
                raise StoreForbidden("Game membership changed during the shortcut.")
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return actor, f"pilot:{seat}"

    @app.get("/api/v1/games/{game_id}/loop-shortcut")
    async def loop_shortcut_status(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        if game_id in runtime.resident_commands:
            try:
                runtime.store.game_access(game_id, guest["guest_id"])
            except (StoreForbidden, StoreNotFound) as exc:
                raise _translate_store_error(exc) from exc
            # The resident priority profile currently executes single passes.
            return {"loop": None}
        actor, principal = await shortcut_actor(runtime, game_id, guest["guest_id"])
        return {"loop": await actor.loop_shortcut(principal)}

    @app.post("/api/v1/games/{game_id}/loop-shortcut", dependencies=[Depends(_csrf)])
    async def respond_to_loop_shortcut(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        actor, principal = await shortcut_actor(runtime, game_id, guest["guest_id"])
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("A loop shortcut response must be an object.")
            return {"loop": await actor.loop_shortcut(principal, data)}
        except (ValueError, TypeError, RecursionError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def _register_game_progress_route(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/progress")
    async def game_progress(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _game_progress_payload(
            runtime, game_id, guest["guest_id"]
        )


def _register_catalog_routes(app: FastAPI, resolved: ServerSettings) -> None:
    @app.get("/api/v1/health")
    async def health(request: Request) -> dict[str, str]:
        data: ManagedScryfallData = request.app.state.data
        return {
            "status": "ok" if data.ready else "starting",
            "authority": "server",
            "protocol": "3.0",
            "build": resolved.build_id,
        }

    @app.get("/api/v1/system")
    async def system_status(request: Request) -> dict[str, Any]:
        data: ManagedScryfallData = request.app.state.data
        images: CardImageCache = request.app.state.images
        return {
            "server": "ready" if data.ready else "starting",
            "protocol": "3.0",
            "build": resolved.build_id,
            "card_data": data.status(),
            "images": {
                "mode": "local_on_demand_cache",
                "downloaded": images.downloaded,
                "ready": data.ready,
            },
            "browser": {
                "served_by_server": (resolved.static_dir / "index.html").is_file()
            },
        }

    @app.post("/api/v1/system/refresh", status_code=202)
    async def refresh_system(request: Request) -> dict[str, Any]:
        token = resolved.system_refresh_token
        authorization = request.headers.getlist("authorization")
        scheme, _, credential = authorization[0].partition(" ") if len(authorization) == 1 else ("", "", "")
        if token is None or scheme.lower() != "bearer" or not secrets.compare_digest(
            credential.encode("utf-8"), token.encode("ascii"),
        ):
            raise HTTPException(status_code=403, detail="Operator authorization required")
        data: ManagedScryfallData = request.app.state.data
        if not data.enabled:
            raise HTTPException(status_code=409, detail="Automatic card-data updates are disabled")
        data.request_refresh()
        return {"accepted": True, "card_data": data.status()}

    @app.get("/api/v1/cards/{oracle_prefix}/image")
    async def card_image(
        oracle_prefix: str,
        request: Request,
        face: int = 0,
        size: str = "normal",
        printing: str | None = Query(default=None, max_length=36),
        edition: str | None = Query(default=None, max_length=16),
        collector: str | None = Query(default=None, max_length=25),
        language: str | None = Query(default=None, max_length=12),
        token_name: str | None = Query(default=None, min_length=1, max_length=160),
        token_art: str | None = Query(default=None, pattern=r"^[0-9a-f]{24}$"),
        fallback: bool = False,
    ) -> FileResponse:
        if not re.fullmatch(r"[0-9a-fA-F-]{8,36}", oracle_prefix) and not (oracle_prefix == "token" and token_name):
            raise HTTPException(status_code=404, detail="Unknown card image")
        if face < 0 or face > 9 or size not in IMAGE_SIZES:
            raise HTTPException(status_code=422, detail="Unsupported card image variant")
        images: CardImageCache = request.app.state.images
        used_default = False
        try:
            printed = CardPrinting.from_dict({
                "scryfall_id": printing, "set_code": edition, "collector_number": collector, "language": language,
            })
            if printed is not None and oracle_prefix == "token":
                raise KeyError("A selected printing requires a card identifier")
            if printed is None and token_name:
                path, media_type = await images.get(
                    oracle_prefix, face=face, size=size, token_name=token_name, token_art=token_art,
                )
            elif printed is None:
                path, media_type = await images.get(oracle_prefix, face=face, size=size)
            else:
                try:
                    path, media_type = await images.get(oracle_prefix, face=face, size=size, printing=printed)
                except (KeyError, OSError, ValueError):
                    if not fallback:
                        raise
                    path, media_type = await images.get(oracle_prefix, face=face, size=size)
                    used_default = True
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        if used_default:
            cache_control = "public, max-age=300"
        elif token_name:
            cache_control = "public, max-age=86400"
        else:
            cache_control = "public, max-age=31536000, immutable"
        return FileResponse(
            path,
            media_type=media_type,
            headers={"Cache-Control": cache_control},
        )


def _register_game_history_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/games")
    async def recent_games(
        availability: Literal["summary", "verified"] = "verified",
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        rows = await asyncio.to_thread(runtime.store.recent_games, guest["guest_id"])
        games = runtime.spectator_delay.discovery_rows(rows)
        if availability == "verified":
            games = await asyncio.to_thread(describe_game_open_status, games, runtime.settings.game_root)
        return {"games": games}

    @app.delete("/api/v1/games/{game_id}/room-membership", dependencies=[Depends(_csrf)])
    async def leave_game_room(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        try:
            await asyncio.to_thread(runtime.store.leave_game_room, game_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        runtime.game_reconnects.leave(game_id, guest["guest_id"], _request_tab_id(request))
        return {"left": True}

    @app.get("/api/v1/games/{game_id}/rematch")
    def rematch_room(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            return {"room": runtime.store.rematch_room(game_id, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/games/{game_id}/rematch", dependencies=[Depends(_csrf)])
    def rematch(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room, invite = runtime.store.rematch(game_id, guest["guest_id"], seed=secrets.randbits(63))
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room, "invite_code": invite}


def create_app(settings: ServerSettings | None = None, *, restart_control: RestartControl | None = None) -> FastAPI:
    resolved = settings or ServerSettings.from_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.runtime = None
        runtime_lock = asyncio.Lock()

        async def initialize_runtime(_database: Path) -> None:
            async with runtime_lock:
                if app.state.runtime is None:
                    runtime = ServerRuntime(resolved)
                    app.state.runtime = runtime
                    runtime.profile_metrics.start()
                    runtime.spawn(maintain_lobby_leases(runtime.store), name="room-lobby-leases")
                    runtime.spawn(runtime.recover_shortcut_reviews(), name="shortcut-review-recovery")
                    runtime.spawn(asyncio.to_thread(warm_game_list_availability, runtime.store),
                                  name="game-list-availability")

        art = CardDatabase(resolved.card_image_db) if resolved.card_image_db is not None else None

        def image_databases() -> tuple[CardDatabase, ...]:
            runtime: ServerRuntime | None = app.state.runtime
            active = runtime.card_databases() if runtime is not None else ()
            return (*active, art) if art is not None else active

        data = ManagedScryfallData(
            resolved.card_db,
            resolved.bulk_dir,
            resolved.card_snapshot_dir,
            resolved.game_root,
            enabled=resolved.auto_update_cards,
            interval_seconds=resolved.card_update_interval_seconds,
        )
        images = CardImageCache(resolved.image_cache, image_databases)
        app.state.data = data
        app.state.images = images
        try:
            await data.start(initialize_runtime)
            yield
        finally:
            await data.close()
            runtime: ServerRuntime | None = app.state.runtime
            if runtime is not None:
                await runtime.close()
            if art is not None:
                art.close()

    app = FastAPI(
        title="Null Priority Server",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(PrivateResponseHeaders)
    app.add_middleware(RequestBodyLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", TAB_HEADER_NAME],
    )

    @app.exception_handler(GameActorUnavailable)
    @app.exception_handler(GameActorClosed)
    async def game_temporarily_unavailable(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": {
            "code": "game_recovery_required",
            "message": "The match is recovering. An unacknowledged move can be retried with the same command ID.",
        }})

    _register_catalog_routes(app, resolved)
    if restart_control is not None:
        restart_control.install(app)
    register_deck_library_routes(app)
    _register_game_history_routes(app)
    register_game_deck_routes(app, editor_card_summary)
    register_game_response_time_routes(app)
    register_spectator_share_routes(app, editor_card_summary)
    _register_artwork_routes(app, resolved)
    register_account_routes(app, resolved)
    register_user_admin_routes(app)
    register_community_routes(app, resolved.game_root)
    register_practice_routes(app)
    register_turn_clock_routes(app)
    register_game_recap_routes(app, may_release_public_result=may_publish_public_spectator_result)
    register_table_emote_routes(app, can_receive_live_emotes=lambda runtime, game_id, guest_id, membership:
        not runtime.spectator_delay.is_delayed_viewer(game_id, guest_id, membership))
    register_decision_bookmark_routes(app)
    register_ai_match_history_routes(app, resolved.game_root)
    register_system_account_routes(app, resolved.system_account_operator)
    register_spectator_admission_routes(app)
    register_profile_social_routes(app, metric_keys=PROFILE_METRIC_KEYS)
    register_room_presence_routes(app)
    register_codex_lobby_routes(app)
    register_rewind_routes(app)

    @app.post("/api/v1/rooms", status_code=201, dependencies=[Depends(_csrf)])
    async def create_room(
        body: RoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        seed = body.seed if body.seed is not None else secrets.randbits(63)
        room, invite = runtime.store.create_room(
            guest["guest_id"],
            seed=seed,
            player_count=body.player_count,
            visibility=body.visibility,
        )
        return {"room": room, "invite_code": invite}

    @app.post("/api/v1/rooms/join", dependencies=[Depends(_csrf)])
    async def join_room(
        body: JoinRoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.join_room(
                guest["guest_id"],
                invite_code=body.invite_code,
                seat=body.seat,
            )
        except RoomJoinNeedsApproval as exc:
            raise HTTPException(409, APPROVAL_REQUIRED) from exc
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.post("/api/v1/rooms/watch", dependencies=[Depends(_csrf)])
    async def watch_room(
        body: WatchRoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.join_spectator(
                guest["guest_id"],
                invite_code=body.invite_code,
            )
            room = runtime.spectator_room_status(room, guest["guest_id"])
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.get("/api/v1/rooms/{room_id}")
    async def get_room(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.room(room_id, guest["guest_id"])
            runtime.room_rules.schedule(room)
            return {"room": runtime.spectator_room_status(room, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(
        "/api/v1/rooms/{room_id}/invite",
        dependencies=[Depends(_csrf)],
    )
    async def rotate_room_invite(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, str]:
        try:
            invite_code = runtime.store.rotate_invite(
                room_id,
                guest["guest_id"],
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"invite_code": invite_code}

    @app.post(
        "/api/v1/rooms/{room_id}/replace",
        dependencies=[Depends(_csrf)],
    )
    async def replace_room(
        room_id: str,
        body: RoomRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        seed = body.seed if body.seed is not None else secrets.randbits(63)
        try:
            room, invite_code = runtime.store.replace_room(
                room_id,
                guest["guest_id"],
                seed=seed,
                player_count=body.player_count,
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room, "invite_code": invite_code}

    @app.delete(
        "/api/v1/rooms/{room_id}/seats/{seat}",
        dependencies=[Depends(_csrf)],
    )
    async def remove_room_seat(
        room_id: str,
        seat: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
        expected_token: str | None = Query(default=None, pattern=r"^[a-f0-9]{32}$"),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.remove_seat(room_id, guest["guest_id"], seat, expected_token=expected_token)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

    @app.delete(
        "/api/v1/rooms/{room_id}/membership",
        dependencies=[Depends(_csrf)],
    )
    async def leave_room(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        try:
            runtime.store.leave_room(room_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"left": True}

    register_room_deck_routes(app)

    @app.post(
        "/api/v1/rooms/{room_id}/start",
        dependencies=[Depends(_csrf)],
    )
    async def start_game(
        room_id: str,
        request: Request,
        body: RoomStartRequest | None = None,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            options = body or RoomStartRequest()
            start_spec = runtime.store.start_spec(
                room_id,
                guest["guest_id"],
                use_reviewed_card_data=options.use_reviewed_card_data,
            )
            if start_spec.codex_seats:
                require_live_permission(runtime.store, guest["guest_id"], _bearer(request) or "", "match.codex")
                runtime.codex_lobby.require_provider()
            profile = start_spec.profile
            if profile not in {"commander_duel", "commander_multiplayer"}:
                raise StoreConflict("Room has an unsupported format profile")
            first_player: str = options.first_player
            if first_player == "random":
                first_player = secrets.choice(tuple(start_spec.decks))
            elif first_player not in start_spec.decks:
                raise HTTPException(status_code=422, detail="Choose an occupied starting seat in this room")
            config = GameConfig(
                seed=start_spec.seed,
                profile=profile,
                review_profile=BROWSER_REVIEW_PROFILE,
                semantic_policy="trusted_only",
                auto_pass_empty_priority=resolved.auto_pass_empty_priority,
                manual_active_main_phase=True,
                # Retain every event for the browser's filtered public log.
                trace_level="debug",
            )
            if options.starting_life is not None:
                config.starting_life = options.starting_life
            session = await runtime.start_game(
                room_id, start_spec, config=config, first_player=first_player,
                use_reviewed_card_data=options.use_reviewed_card_data, token=_bearer(request) or "",
            )
        except CardProgramSourceMismatch as exc:
            raise HTTPException(status_code=409, detail={
                "code": "card_data_review_required",
                "message": "A submitted deck needs a card data review. Have each player check their deck before starting again.",
                "diagnostic_id": exc.diagnostic_id,
            }) from exc
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {
            "game_id": session.state.game_id,
            "room_id": room_id,
            "profile": profile,
            "state_revision": session.state.revision,
        }

    @app.get("/api/v1/games/{game_id}/state")
    async def game_state(
        game_id: str,
        request: Request,
        full: bool = False,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            guest_id = guest["guest_id"]
            membership = runtime.store.game_membership(game_id, guest_id)
            if runtime.delayed_delivery(game_id, guest_id, membership):
                runtime.warm_delayed_game(game_id)
                return runtime.spectator_delay.state(game_id)
            principal = "spectator" if membership["spectator"] else f"pilot:{membership['seat']}"
            cursor_key = f"network:http:{principal}"
            if game_id in runtime.resident_commands:
                capture = await runtime.observe_resident_game(
                    game_id, _bearer(request) or "", guest_id, membership, cursor_key, full=full,
                )
            else:
                actor = await runtime.actor(game_id)
                capture = await actor.observe(
                    principal, full=full, cursor_key=cursor_key,
                    include_lifecycle=True, include_token_art=True,
                )
            game = runtime.describe_game(game_id, guest_id, capture["lifecycle"])
            if game["spectator"] != membership["spectator"] or game["seat"] != membership["seat"]:
                raise StoreForbidden("Game membership changed during the observation")
            art = capture.get("token_art")
            return {"packet": capture["packet"], "game": game, **({"token_art": art} if art else {})}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/games/{game_id}")
    async def inspect_game(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _inspect_game_payload(
            runtime, game_id, guest["guest_id"], token=_bearer(request) or "",
        )

    _register_game_progress_route(app)
    _register_game_loop_route(app)
    register_game_event_routes(app)
    register_replay_clip_routes(app)
    register_replay_playlist_routes(app)

    @app.post(
        "/api/v1/games/{game_id}/stop",
        dependencies=[Depends(_csrf)],
    )
    async def stop_game(
        game_id: str,
        body: StopGameRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit() -> bool:
            return runtime.game_control_access(game_id, guest_id, token, "match.pause")

        try:
            moderator = admit()
            actor = await runtime.actor(game_id)
            result = await actor.pause(body.reason, admit=admit)
            if result["changed"]:
                runtime.hub.notify(game_id)
            if moderator:
                try:
                    runtime.store.game_membership(game_id, guest["guest_id"])
                except StoreForbidden:
                    return {"game": {"game_id": game_id, "status": result["status"]}}
            return {"game": await runtime.game_summary(game_id, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/v1/games/{game_id}/abandon", dependencies=[Depends(_csrf)])
    async def abandon_game(
        game_id: str, request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit() -> None:
            require_live_permission(runtime.store, guest_id, token, "match.abandon", game_id=game_id)

        try:
            admit()
            await runtime.abandon_game(game_id, "Match abandoned by a moderator", admit=admit)
            return {"game": {"game_id": game_id, "status": "aborted"}}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post(
        "/api/v1/games/{game_id}/resume",
        dependencies=[Depends(_csrf)],
    )
    async def resume_game(
        game_id: str,
        body: ResumeGameRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id, token = guest["guest_id"], _bearer(request) or ""

        def admit() -> bool:
            if runtime.rewinds.pending(game_id):
                raise GameLifecycleConflict("Finish the rewind vote before resuming")
            return runtime.game_control_access(game_id, guest_id, token, "match.resume")

        try:
            moderator = admit()
            codex_seats = await asyncio.to_thread(runtime.store.game_codex_seats, game_id)
            if codex_seats:
                runtime.codex_lobby.require_provider()
            actor = await runtime.actor(game_id)
            if codex_seats:
                await runtime.codex_lobby.resume(game_id, actor, codex_seats, admit=admit)
            elif (await actor.resume(admit=admit))["changed"]:
                runtime.hub.notify(game_id)
            if moderator:
                try:
                    runtime.store.game_membership(game_id, guest["guest_id"])
                except StoreForbidden:
                    return {"game": {"game_id": game_id, "status": (await actor.inspect())["status"]}}
            return {"game": await runtime.game_summary(game_id, guest["guest_id"])}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.put("/api/v1/games/{game_id}/priority-holds", dependencies=[Depends(_csrf)])
    async def update_priority_holds(
        game_id: str,
        body: PriorityWindowRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            _, seat = runtime.store.game_access(game_id, guest["guest_id"])
            holds = PriorityWindowHolds(tuple(body.steps), body.preserve_empty)
            actor = await runtime.actor(game_id)
            actor.set_priority_window_holds(seat, holds)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"holds": holds.to_dict()}

    @app.post(
        "/api/v1/games/{game_id}/commands",
        dependencies=[Depends(_csrf)],
        response_model=dict[str, Any],
    )
    async def submit_command(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any] | Response:
        try:
            _, seat = runtime.store.game_access(game_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        guest_id, token = guest["guest_id"], _bearer(request) or ""
        if game_id in runtime.resident_commands:
            status, wire = await runtime.resident_commands.submit(game_id, token, guest_id, seat, await request.body())
            return Response(wire, status_code=status, media_type="application/json")
        principal = f"pilot:{seat}"
        try:
            raw = await request.json()
            if not isinstance(raw, dict):
                raise ValueError("Command envelope must be an object")
            envelope = CommandEnvelope.from_mapping(raw)
        except RecursionError as exc:
            raise HTTPException(status_code=422, detail="Command data is nested too deeply") from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        def admit() -> None:
            if runtime.store.authenticate(token)["guest_id"] != guest_id:
                raise StoreForbidden("The guest session is no longer available")
            if runtime.store.game_access(game_id, guest_id)[1] != seat:
                raise StoreForbidden("The game seat changed")

        try:
            actor = await runtime.actor(game_id)
            receipt = await actor.command(principal, envelope, response_guest_id=guest_id, admit=admit)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        return {"receipt": receipt.to_dict()}

    @app.websocket("/api/v1/games/{game_id}/stream")
    async def game_stream(websocket: WebSocket, game_id: str) -> None:
        runtime: ServerRuntime | None = websocket.app.state.runtime
        if runtime is None:
            await websocket.close(code=1013, reason="Card data is still being prepared")
            return
        origins = websocket.headers.getlist("origin")
        if len(origins) > 1 or not _websocket_origin_allowed(
            origins[0] if origins else None,
            websocket.headers.get("host", ""),
            websocket.scope.get("scheme", "ws"),
            resolved.allowed_origins,
        ):
            await websocket.close(code=1008, reason="Origin not allowed")
            return
        selected_protocol: str | None = None
        tab_id: str | None = None
        token = ""
        offered_protocols = (
            value.strip()
            for header in websocket.headers.getlist("sec-websocket-protocol")
            for value in header.split(",")
        )
        tab_protocols = [protocol for protocol in offered_protocols if protocol.startswith(TAB_PROTOCOL_PREFIX)]
        if not tab_protocols:
            token = websocket.cookies.get(COOKIE_NAME) or ""
        elif len(tab_protocols) == 1:
            protocol = tab_protocols[0]
            tab_id = protocol[len(TAB_PROTOCOL_PREFIX):].lower()
            if TAB_ID_RE.fullmatch(tab_id):
                token = websocket.cookies.get(_tab_cookie_name(tab_id)) or ""
                if token:
                    selected_protocol = protocol
        resident = game_id in runtime.resident_commands
        try:
            guest = runtime.store.authenticate(token)
            membership = runtime.store.game_membership(
                game_id, guest["guest_id"]
            )
            delayed = runtime.spectator_delay.requires_delayed_delivery(game_id, guest["guest_id"], membership)
            actor = None if delayed or resident else await runtime.actor(game_id)
        except GameRulesBuildRequired as exc:
            await websocket.accept(subprotocol=selected_protocol)
            await websocket.send_json({"type": "terminal", **exc.detail})
            await websocket.close(code=4409, reason="Saved rules build required")
            return
        except (GameActorUnavailable, GameActorClosed):
            await websocket.accept(subprotocol=selected_protocol)
            await websocket.close(code=1013, reason="Match recovery")
            return
        except (StoreForbidden, StoreNotFound, KeyError, ValueError):
            # Accept once so browser clients receive a terminal protocol
            # message. Rejecting the HTTP upgrade as 403 gives JavaScript no
            # useful status and previously caused an endless reconnect loop
            # for stale game tabs after a local server reset.
            await websocket.accept(subprotocol=selected_protocol)
            await _close_stream_access_lost(websocket)
            return
        def require_current_stream_credential() -> None:
            if runtime.store.authenticate(token)["guest_id"] != guest["guest_id"]:
                raise StoreForbidden("Game stream credential changed identity")

        def require_current_stream_membership() -> None:
            require_current_stream_credential()
            current = runtime.store.game_membership(game_id, guest["guest_id"])
            if (current["spectator"], current["seat"]) != (membership["spectator"], membership["seat"]):
                raise StoreForbidden("Game membership changed during the connection")

        if delayed:
            runtime.warm_delayed_game(game_id)
            await runtime.spectator_delay.serve(websocket, game_id, selected_protocol, require_current_stream_membership)
            return
        principal = "spectator" if membership["spectator"] else f"pilot:{membership['seat']}"
        cursor_key = f"network:{principal}:{uuid.uuid4().hex}"
        await websocket.accept(subprotocol=selected_protocol)
        reconnect = BrowserGameReconnect(runtime.game_reconnects, runtime.store, game_id, guest["guest_id"], membership["seat"], tab_id)
        version = runtime.hub.version(game_id)

        async def send_projection(*, full: bool = False) -> dict[str, Any]:
            require_current_stream_membership()
            if resident:
                capture = await runtime.observe_resident_game(
                    game_id, token, guest["guest_id"], membership, cursor_key, full=full,
                )
            else:
                assert actor is not None
                capture = await actor.observe(
                    principal, full=full, cursor_key=cursor_key, include_lifecycle=True, include_token_art=True,
                )
            game = runtime.describe_game(game_id, guest["guest_id"], capture["lifecycle"])
            if game["spectator"] != membership["spectator"] or game["seat"] != membership["seat"]:
                raise StoreForbidden("Game membership changed during the connection")
            packet = capture["packet"]
            art = capture.get("token_art")
            require_current_stream_credential()
            reconnect.observe(packet["principal"])
            await websocket.send_json(
                {
                    "type": "projection",
                    "packet": packet,
                    "game": game,
                    **({"token_art": art} if art else {}),
                }
            )
            return packet

        try:
            packet = await send_projection(full=True)
            receive_task = asyncio.create_task(websocket.receive())
            while True:
                hub_task = asyncio.create_task(
                    runtime.hub.wait(game_id, version)
                )
                try:
                    done, _ = await asyncio.wait(
                        {receive_task, hub_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if receive_task in done:
                        hub_task.cancel()
                        await asyncio.gather(hub_task, return_exceptions=True)
                        message = receive_task.result()
                        if message["type"] == "websocket.disconnect":
                            reconnect.transport_lost()
                            return
                        receive_task = asyncio.create_task(
                            websocket.receive()
                        )
                        continue
                    version = hub_task.result()
                    packet = await send_projection()
                except TimeoutError:
                    require_current_stream_membership()
                    await websocket.send_json(
                        {"type": "ping", "view_revision": packet["view_revision"]}
                    )
        except WebSocketDisconnect:
            reconnect.transport_lost()
            return
        except (GameActorUnavailable, GameActorClosed):
            await websocket.close(code=1013, reason="Match recovery")
        except (StoreForbidden, StoreNotFound):
            with suppress(WebSocketDisconnect):
                await _close_stream_access_lost(websocket)
        finally:
            reconnect.finish(require_current_stream_membership)
            tasks = [
                task
                for task in (
                    locals().get("receive_task"),
                    locals().get("hub_task"),
                )
                if isinstance(task, asyncio.Task)
            ]
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            try:
                if resident:
                    await runtime.resident_commands.drop_cursor(game_id, cursor_key)
                elif actor is not None:
                    await actor.drop_projection_cursor(cursor_key)
            except (GameActorUnavailable, GameActorClosed):
                pass

    index_path = resolved.static_dir / "index.html"
    assets_path = resolved.static_dir / "assets"
    if index_path.is_file():
        if assets_path.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_path), name="browser-assets")

        @app.get("/{browser_path:path}", include_in_schema=False)
        async def browser_application(browser_path: str) -> FileResponse:
            if browser_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Unknown API route")
            root = resolved.static_dir.resolve()
            candidate = (root / browser_path).resolve()
            if candidate != root and root in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_path)

    return app
