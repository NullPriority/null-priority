from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import Any, AsyncIterator, Callable, Literal, Mapping
from urllib.parse import urlsplit
import uuid

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    Field,
    field_validator,
)

from quorune import (
    __version__,
    CardDatabase,
    CommandEnvelope,
    CommandReceipt,
    CommanderSession,
    DeckLoader,
    DirectoryGamePersistence,
    GameConfig,
    GameManager,
    GameService,
    SqliteIdempotencyRepository,
    deck_list_fingerprint,
)
from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.record import database_fingerprint, verify_record_integrity
from quorune.record_trust import RecordRulesMismatch
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.turn_priority_model import (
    PRIORITY_STOP_IDS, PRIORITY_WINDOW_HOLDS_FIELD, PriorityWindowHolds, priority_window_holds_from_record,
)
from quorune.runtime import (
    GameActor,
    GameActorClosed,
    GameActorUnavailable,
    GameLifecycleConflict,
    GamePersistence,
)
from quorune.deck import MoxfieldFetchError
from quorune.deck_imports import DeckImportError
from quorune.card_printing import CardPrinting
from quorune.session import PreparedSessionRules

from .account_routes import register_account_routes
from .browser_deck_input import DeckRequest, _browser_deck_input
from .codex_artwork_provider import CodexArtworkProvider, CodexArtworkSettings
from .codex_lobby import CodexLobby, CodexLobbySettings, register_codex_lobby_routes
from .community_routes import register_community_routes
from .match_profile_metrics import PROFILE_METRIC_KEYS
from .profile_metrics import ProfileMetrics
from .profile_social import initialize_profile_social, register_profile_social_routes
from .room_presence import initialize_room_presence, register_room_presence_routes
from .deck_artwork_routes import CodexArtworkPairing, register_deck_artwork_routes
from .match_artwork_routes import register_match_artwork_routes
from .openai_artwork_provider import OpenAIArtworkProvider, OpenAIArtworkSettings
from .discord_auth import DiscordOAuthSettings
from .replay_clip_routes import register_replay_clip_routes
from .request_body_limit import RequestBodyLimit
from .request_auth import (
    COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders, StrictModel,
    TAB_HEADER_NAME, TAB_ID_RE, TAB_PROTOCOL_PREFIX,
    _csrf, _guest, _runtime, _tab_cookie_name, _translate_store_error,
)
from .store import (
    RoomStartSpec,
    ServerStore,
    StoreConflict,
    StoreForbidden,
    StoreNotFound,
)
from .data import CardImageCache, IMAGE_SIZES, ManagedScryfallData
from .deck_readiness import compact_deck_preflight, has_integrity_blocker, reviewed_match_snapshot
from .room_rules import BROWSER_REVIEW_PROFILE, RoomRulesWarmup


def _codex_artwork_environment(environment: Mapping[str, str]) -> tuple[CodexArtworkSettings, CodexArtworkPairing] | None:
    if environment.get("QUORUNE_ARTWORK_PROVIDER", "").strip().casefold() != "codex":
        return None
    binary = _local_file_setting(environment, "QUORUNE_ARTWORK_CODEX_BINARY")
    pairing_file = _local_file_setting(environment, "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE")
    return CodexArtworkSettings(binary), CodexArtworkPairing.from_file(pairing_file)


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

    def __post_init__(self) -> None:
        token = self.system_refresh_token
        if token is not None and not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            raise ValueError("MTG_SYSTEM_REFRESH_TOKEN must be 32 to 128 URL-safe characters")
        if self.artwork_openai is not None and self.artwork_codex is not None:
            raise ValueError("Choose one artwork generation provider.")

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
                                 secure_cookies=settings.secure_cookies)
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
    visibility: Literal["invite", "public"] = "invite"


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
        started = time.perf_counter()
        _pause_browser_rules_boundary(service)
        timing = dict(self.records.save(service))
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
        self.store = ServerStore(settings.database)
        with self.store._connection(write=True) as connection:
            initialize_profile_social(connection)
            initialize_room_presence(connection)
        self.profile_metrics = ProfileMetrics(settings.database, settings.game_root)
        self.card_db = CardDatabase(settings.card_db)
        self.room_rules = RoomRulesWarmup(self.store, self.card_db)
        self._card_databases: dict[str, CardDatabase] = {
            str(database_fingerprint(self.card_db)["metadata_hash"]): self.card_db
        }
        self.records = DirectoryGamePersistence(settings.game_root)
        self.idempotency = SqliteIdempotencyRepository(settings.database)
        self.persistence = _StoreGamePersistence(self.records, self.store, self.profile_metrics.notify_completed)
        self.manager = GameManager()
        self.hub = ProjectionHub()
        self.codex_lobby = CodexLobby(settings.codex_pilots, self.store, self.hub)
        self._load_lock = asyncio.Lock()
        self._invalid_recovery: set[str] = set()
        self._background: set[asyncio.Task[Any]] = set()
        self._starting_games: set[asyncio.Task[GameService]] = set()

    def spawn(self, coroutine: Any, *, name: str) -> None:
        task = asyncio.create_task(coroutine, name=name)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def start_game(
        self,
        room_id: str,
        spec: RoomStartSpec,
        *,
        config: GameConfig,
        first_player: str,
        use_reviewed_card_data: bool,
    ) -> CommanderSession:
        prepared = (
            None if use_reviewed_card_data else await self.room_rules.for_start(room_id, spec)
        )
        task = asyncio.create_task(asyncio.to_thread(
            self._create_and_commit_game, room_id, spec, config, first_player,
            use_reviewed_card_data, prepared,
        ))
        self._starting_games.add(task)
        task.add_done_callback(self._starting_games.discard)
        try:
            service = await asyncio.shield(task)
        except asyncio.CancelledError:
            await asyncio.gather(task, return_exceptions=True)
            raise
        # A room poll can discover the committed game before this worker returns.
        async with self._load_lock:
            game_id = service.session.state.game_id
            actor = self._game_actor(game_id)
            if actor is None:
                actor = await self.manager.add(
                    service, persistence=self.persistence, publish_command_change=self.hub.notify,
                )
            self.codex_lobby.start(game_id, actor, spec.codex_seats)
        return service.session

    def _create_and_commit_game(
        self,
        room_id: str,
        spec: RoomStartSpec,
        config: GameConfig,
        first_player: str,
        use_reviewed_card_data: bool,
        prepared: PreparedSessionRules | None,
    ) -> GameService:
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
            self.store.commit_started_game(
                room_id,
                session.state.game_id,
                str(self.records.game_directory(session.state.game_id)),
                session.state.revision,
                expected_roster=spec.roster,
                save_record=lambda: self.records.save(service),
            )
            return service

    def _game_actor(self, game_id: str) -> GameActor | None:
        try:
            return self.manager.get(game_id)
        except KeyError:
            return None

    def _load_game_service(self, game_id: str, *, recovering: bool) -> GameService:
        self.records.recover_interrupted_save(game_id)
        database = self._database_for_game(game_id)
        if recovering:
            directory = self.records.game_directory(game_id)
            if not verify_record_integrity(directory, database, replay=False)["ok"]:
                raise ValueError("The saved game did not pass recovery verification")
        loaded = self.records.load(
            database, game_id, idempotency=self.idempotency, verify_rules=True,
        )
        service = _BrowserGameService(loaded.session, idempotency=self.idempotency)
        if _pause_browser_rules_boundary(service):
            self.records.save(service)
        self.store.update_game_state(
            game_id, service.session.state.revision, _server_game_status(service),
        )
        return service

    async def actor(self, game_id: str) -> GameActor:
        actor = self._game_actor(game_id)
        if actor is not None and not actor.requires_recovery:
            return actor
        async with self._load_lock:
            actor = self._game_actor(game_id)
            if actor is not None and not actor.requires_recovery:
                return actor
            if game_id in self._invalid_recovery:
                raise GameActorUnavailable("The saved match requires operator recovery")
            recovering = actor is not None
            try:
                service = await asyncio.to_thread(self._load_game_service, game_id, recovering=recovering)
            except RecordRulesMismatch as exc:
                raise GameRulesBuildRequired() from exc
            except (KeyError, ValueError, OSError, sqlite3.DatabaseError) as exc:
                if not recovering:
                    raise
                if isinstance(exc, (KeyError, ValueError)):
                    self._invalid_recovery.add(game_id)
                raise GameActorUnavailable("The saved match could not be recovered yet") from exc
            if actor is not None:
                await self.manager.remove(game_id)
            latest = service.session.commands[-1] if service.session.commands else {}
            holds = actor.priority_window_holds if actor is not None else priority_window_holds_from_record(
                latest.get(PRIORITY_WINDOW_HOLDS_FIELD, {}), service.session.state.turn_order,
            )
            codex_seats = await asyncio.to_thread(self.store.game_codex_seats, game_id)
            actor = await self.manager.add(
                service, persistence=self.persistence, publish_command_change=self.hub.notify,
                priority_window_holds=holds,
            )
            try:
                await self.codex_lobby.restore(game_id, actor, codex_seats)
            except Exception:
                await self.manager.remove(game_id)
                raise
            return actor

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
        self._card_databases[expected] = database
        return database

    def card_databases(self) -> tuple[CardDatabase, ...]:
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
        self, game_id: str, guest_id: str
    ) -> dict[str, Any]:
        # Authorize before a request can cause a persisted game to be loaded.
        self.store.game_membership(game_id, guest_id)
        actor = await self.actor(game_id)
        return self.describe_game(game_id, guest_id, await actor.inspect())

    def describe_game(self, game_id: str, guest_id: str, lifecycle: Mapping[str, Any]) -> dict[str, Any]:
        control = self.store.game_summary(game_id, guest_id)
        speeds = self.codex_lobby.speed_controls(game_id) if control["owner"] and lifecycle["status"] in {"active", "paused"} else []
        return {
            **control,
            **lifecycle,
            **({"codex_seats": speeds} if speeds else {}),
            "can_stop": bool(
                control["owner"] and lifecycle["status"] == "active"
            ),
            "can_resume": bool(
                control["owner"]
                and lifecycle["status"] == "paused"
                and (lifecycle.get("pause_reason") or {}).get("kind")
                == "administrative_stop"
            ),
        }

    async def close(self) -> None:
        await self.codex_lobby.close()
        for task in self._background:
            task.cancel()
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)
        await self.room_rules.close()
        if self._starting_games:
            await asyncio.gather(*self._starting_games, return_exceptions=True)
        await self.manager.close()
        await self.profile_metrics.close()
        for database in set(self._card_databases.values()):
            database.close()


def _websocket_origin_allowed(
    origin: str | None,
    host: str,
    configured_origins: tuple[str, ...],
) -> bool:
    if not origin:
        return True
    if origin in configured_origins:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    return (
        parsed.scheme in {"http", "https"}
        and bool(host)
        and parsed.netloc.lower() == host.lower()
        and not parsed.path
        and not parsed.query
        and not parsed.fragment
    )


async def _inspect_game_payload(
    runtime: ServerRuntime, game_id: str, guest_id: str
) -> dict[str, Any]:
    try:
        return {"game": await runtime.game_summary(game_id, guest_id)}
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
        principal = None if membership["spectator"] else f"pilot:{membership['seat']}"
        actor = await runtime.actor(game_id)
        return actor.progress_snapshot(principal)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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


def _legality_confirmation_fingerprint(
    deck_fingerprint: str,
    issues: list[dict[str, Any]],
) -> str:
    payload = json.dumps(
        {
            "schema_version": 1,
            "deck_list_fingerprint": deck_fingerprint,
            "issues": issues,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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
                path, media_type = await images.get(oracle_prefix, face=face, size=size, token_name=token_name)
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


def _register_library_routes(app: FastAPI) -> None:
    from .deck_workspace import register_deck_workspace_routes

    register_deck_workspace_routes(app, _editor_card_summary)

    @app.get("/api/v1/me/decks")
    def saved_decks(
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return {"decks": runtime.store.saved_decks(guest["guest_id"])}

    @app.get("/api/v1/me/decks/{deck_id}")
    def saved_deck(
        deck_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            definition = runtime.store.saved_deck(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        cards = {
            name: _editor_card_summary(card)
            for name in dict.fromkeys(entry.name for entry in definition.entries)
            if (card := _editor_card(runtime.card_db, name)) is not None
        }
        return {
            "deck": definition.to_dict(),
            "card_refs": {name: summary["cid"] for name, summary in cards.items()},
            "card_details": cards,
        }

    @app.delete("/api/v1/me/decks/{deck_id}", dependencies=[Depends(_csrf)])
    def delete_saved_deck(
        deck_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, bool]:
        try:
            runtime.store.delete_saved_deck(guest["guest_id"], deck_id)
        except (StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"deleted": True}

    @app.get("/api/v1/me/deck-editor/printings")
    async def deck_editor_printings(
        request: Request,
        name: str = Query(min_length=1, max_length=200),
        page: int = Query(default=1, ge=1),
        include_other_languages: bool = Query(default=False),
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        del guest  # Only signed-in guests can request a printing page.
        card = _editor_card(runtime.card_db, name)
        if card is None:
            raise HTTPException(status_code=404, detail="This card name is unavailable in the current catalog")
        images: CardImageCache = request.app.state.images
        try:
            options = await images.printing_options(
                card.oracle_id, page, include_other_languages=include_other_languages,
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=502, detail="The printing lookup is temporarily unavailable") from exc
        return {"name": card.name, **_editor_card_summary(card), **options}

    @app.get("/api/v1/me/games")
    def recent_games(
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return {"games": runtime.store.recent_games(guest["guest_id"])}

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


def _editor_card_summary(card) -> dict[str, Any]:
    return {"cid": card.oracle_id[:8], "mana_cost": card.mana_cost,
            "mana_value": card.mana_value, "type_line": card.type_line, "color_identity": list(card.color_identity),
            "produced_mana": list(card.produced_mana)}


def _editor_card(database: CardDatabase, name: str):
    try:
        return database.lookup(name, fuzzy=False)
    except KeyError:
        return None


def create_app(settings: ServerSettings | None = None) -> FastAPI:
    resolved = settings or ServerSettings.from_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.runtime = None
        runtime_lock = asyncio.Lock()

        async def initialize_runtime(_database: Path) -> None:
            async with runtime_lock:
                if app.state.runtime is None:
                    app.state.runtime = ServerRuntime(resolved)
                    app.state.runtime.profile_metrics.start()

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
    _register_library_routes(app)
    _register_artwork_routes(app, resolved)
    register_account_routes(app, resolved)
    register_community_routes(app, resolved.game_root)
    register_profile_social_routes(app, metric_keys=PROFILE_METRIC_KEYS)
    register_room_presence_routes(app)
    register_codex_lobby_routes(app)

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
            return {"room": room}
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
    ) -> dict[str, Any]:
        try:
            room = runtime.store.remove_seat(room_id, guest["guest_id"], seat)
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

    @app.put(
        "/api/v1/rooms/{room_id}/deck",
        dependencies=[Depends(_csrf)],
    )
    async def upload_deck(
        room_id: str,
        body: DeckRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            loader = DeckLoader(
                runtime.card_db,
                cache_dir=runtime.settings.game_root.parent / "deck-cache",
            )
            deck = await asyncio.to_thread(_browser_deck_input, loader, runtime.store, guest["guest_id"], body)
            issues = loader.validate_commander_deck(deck, check_legality=False)
            legality_issues = loader.commander_legality_issues(deck)
            issues.extend(
                issue["message"]
                for issue in legality_issues
                if not issue["confirmable"]
            )
            if issues:
                raise StoreConflict("; ".join(issues))
            deck_fingerprint = deck_list_fingerprint(deck)
            legality_confirmation = None
            if legality_issues:
                legality_confirmation = _legality_confirmation_fingerprint(
                    deck_fingerprint,
                    legality_issues,
                )
                if body.legality_confirmation != legality_confirmation:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "code": "legality_confirmation_required",
                            "message": (
                                "This list contains preview cards that are present "
                                "in Scryfall but are not yet Commander-legal."
                            ),
                            "confirmation": legality_confirmation,
                            "deck_list_fingerprint": deck_fingerprint,
                            "issues": legality_issues,
                        },
                    )
                deck.metadata["format_legality"] = {
                    "schema_version": 1,
                    "profile": "commander",
                    "status": "preview_override_confirmed",
                    "confirmation_fingerprint": legality_confirmation,
                    "issues": legality_issues,
                }
            preflight, prepared = await asyncio.to_thread(
                runtime.room_rules.review_deck, deck, retained_snapshots=runtime.retained_card_databases,
                checked_revision=(guest["guest_id"], body.saved_deck_id) if body.saved_deck_id else None,
            )
            saved = runtime.store.save_deck(
                guest["guest_id"],
                room_id,
                deck,
                fingerprint=deck_fingerprint,
                preflight=preflight,
            )
            runtime.room_rules.remember_deck(saved["deck_id"], prepared)
            if not has_integrity_blocker(preflight):
                oracle_ids = [
                    runtime.card_db.lookup(name, fuzzy=False).oracle_id
                    for name in deck.expanded()
                ]
                images: CardImageCache = request.app.state.images
                runtime.spawn(images.prefetch(oracle_ids), name=f"deck-image-prefetch-{room_id}")
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError, MoxfieldFetchError, DeckImportError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "deck": saved,
            "preflight": compact_deck_preflight(preflight),
            "format_legality": preflight["format_legality"],
        }

    @app.delete(
        "/api/v1/rooms/{room_id}/deck",
        dependencies=[Depends(_csrf)],
    )
    async def clear_deck(
        room_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            room = runtime.store.clear_deck(guest["guest_id"], room_id)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"room": room}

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
                runtime.codex_lobby.require_connection(request, guest["guest_id"])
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
                use_reviewed_card_data=options.use_reviewed_card_data,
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
        full: bool = False,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            guest_id = guest["guest_id"]
            membership = runtime.store.game_membership(game_id, guest_id)
            principal = "spectator" if membership["spectator"] else f"pilot:{membership['seat']}"
            actor = await runtime.actor(game_id)
            capture = await actor.observe(
                principal, full=full, cursor_key=f"network:http:{principal}", include_lifecycle=True,
            )
            game = runtime.describe_game(game_id, guest_id, capture["lifecycle"])
            if game["spectator"] != membership["spectator"] or game["seat"] != membership["seat"]:
                raise StoreForbidden("Game membership changed during the observation")
            return {"packet": capture["packet"], "game": game}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/v1/games/{game_id}")
    async def inspect_game(
        game_id: str,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _inspect_game_payload(
            runtime, game_id, guest["guest_id"]
        )

    _register_game_progress_route(app)
    register_replay_clip_routes(app)

    @app.get("/api/v1/games/{game_id}/events")
    async def public_game_events(
        game_id: str,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            runtime.store.game_membership(game_id, guest["guest_id"])
            actor = await runtime.actor(game_id)
            return await actor.public_events(after=after, limit=limit)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/api/v1/games/{game_id}/stop",
        dependencies=[Depends(_csrf)],
    )
    async def stop_game(
        game_id: str,
        body: StopGameRequest,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            runtime.store.require_game_owner(game_id, guest["guest_id"])
            actor = await runtime.actor(game_id)
            result = await actor.pause(body.reason)
            if result["changed"]:
                runtime.hub.notify(game_id)
            return {
                "game": await runtime.game_summary(
                    game_id, guest["guest_id"]
                )
            }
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
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            runtime.store.require_game_owner(game_id, guest["guest_id"])
            codex_seats = await asyncio.to_thread(runtime.store.game_codex_seats, game_id)
            if codex_seats:
                runtime.codex_lobby.require_provider()
            actor = await runtime.actor(game_id)
            result = await actor.resume()
            if result["changed"]:
                runtime.hub.notify(game_id)
                runtime.codex_lobby.start(game_id, actor, codex_seats, after_current=True)
            return {
                "game": await runtime.game_summary(
                    game_id, guest["guest_id"]
                )
            }
        except (StoreForbidden, StoreNotFound) as exc:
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
    )
    async def submit_command(
        game_id: str,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            _, seat = runtime.store.game_access(game_id, guest["guest_id"])
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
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
        actor = await runtime.actor(game_id)
        receipt = await actor.command(principal, envelope)
        return {"receipt": receipt.to_dict()}

    @app.websocket("/api/v1/games/{game_id}/stream")
    async def game_stream(websocket: WebSocket, game_id: str) -> None:
        runtime: ServerRuntime | None = websocket.app.state.runtime
        if runtime is None:
            await websocket.close(code=1013, reason="Card data is still being prepared")
            return
        origin = websocket.headers.get("origin")
        if not _websocket_origin_allowed(
            origin,
            websocket.headers.get("host", ""),
            resolved.allowed_origins,
        ):
            await websocket.close(code=1008, reason="Origin not allowed")
            return
        selected_protocol: str | None = None
        token = ""
        offered_tab_protocol = False
        offered_protocols = {
            value.strip()
            for value in websocket.headers.get("sec-websocket-protocol", "").split(",")
            if value.strip()
        }
        for protocol in offered_protocols:
            if not protocol.startswith(TAB_PROTOCOL_PREFIX):
                continue
            tab_id = protocol[len(TAB_PROTOCOL_PREFIX):].lower()
            if not TAB_ID_RE.fullmatch(tab_id):
                continue
            offered_tab_protocol = True
            token = websocket.cookies.get(_tab_cookie_name(tab_id)) or ""
            if token:
                selected_protocol = protocol
                break
        if not token and not offered_tab_protocol:
            token = websocket.cookies.get(COOKIE_NAME) or ""
        try:
            guest = runtime.store.authenticate(token)
            membership = runtime.store.game_membership(
                game_id, guest["guest_id"]
            )
            actor = await runtime.actor(game_id)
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
            await websocket.send_json(
                {
                    "type": "terminal",
                    "code": "game_access_lost",
                    "message": (
                        "This browser tab no longer has access to that game. "
                        "Return to the lobby and open the current room."
                    ),
                }
            )
            await websocket.close(code=4401, reason="Game access lost")
            return
        principal = (
            "spectator"
            if membership["spectator"]
            else f"pilot:{membership['seat']}"
        )
        cursor_key = f"network:{principal}:{uuid.uuid4().hex}"
        await websocket.accept(subprotocol=selected_protocol)
        version = runtime.hub.version(game_id)

        def require_current_stream_credential() -> None:
            if runtime.store.authenticate(token)["guest_id"] != guest["guest_id"]:
                raise StoreForbidden("Game stream credential changed identity")

        async def send_projection(*, full: bool = False) -> dict[str, Any]:
            capture = await actor.observe(
                principal, full=full, cursor_key=cursor_key, include_lifecycle=True,
            )
            game = runtime.describe_game(game_id, guest["guest_id"], capture["lifecycle"])
            if game["spectator"] != membership["spectator"] or game["seat"] != membership["seat"]:
                raise StoreForbidden("Game membership changed during the connection")
            packet = capture["packet"]
            require_current_stream_credential()
            await websocket.send_json(
                {
                    "type": "projection",
                    "packet": packet,
                    "game": game,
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
                            return
                        receive_task = asyncio.create_task(
                            websocket.receive()
                        )
                        continue
                    version = hub_task.result()
                    packet = await send_projection()
                except TimeoutError:
                    require_current_stream_credential()
                    await websocket.send_json(
                        {"type": "ping", "view_revision": packet["view_revision"]}
                    )
        except WebSocketDisconnect:
            return
        except (GameActorUnavailable, GameActorClosed):
            await websocket.close(code=1013, reason="Match recovery")
        except (StoreForbidden, StoreNotFound):
            await websocket.close(code=4401, reason="Game access lost")
        finally:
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
