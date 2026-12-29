from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
from time import monotonic
from typing import Any, Awaitable, Callable, Literal, Mapping, Protocol, TypeVar
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import Field, ValidationError, model_validator

from quorune import CardDatabase, DeckLoader, deck_list_fingerprint, parse_deck_text
from quorune.deck import DeckDefinition, MoxfieldFetchError, is_moxfield_source
from quorune.deck_imports import PUBLIC_DECK_SITES, DeckImportError, public_deck_source
from quorune.runtime import BROWSER_RESUMABLE_PAUSE_KINDS, GameActor

from .browser_deck_input import RoomDeckChoice
from .codex_seat_config import CodexSeatConfig, DEFAULT_CODEX_CALL_LIMIT, MAX_CODEX_CALL_LIMIT
from .codex_pilot_provider import CodexPilotProviderError
from .deck_follows import SharedDeckSource
from .deck_readiness import has_integrity_blocker, programs_ready
from .precon_catalog import PreconCatalog
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .permissions import has_permission, require_live_permission
from .room_rules import RoomRulesWarmup
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound
from .table_emotes import CodexTableTalk


_PAIRING_FORMAT = r"[A-Za-z0-9_-]{32,128}"
_DISABLED = "Codex seats are unavailable on this server."
_LOG = logging.getLogger(__name__)
_Body = TypeVar("_Body", bound=StrictModel)
_DECK_ADVICE_JOB_LIMIT = 64
_DECK_ADVICE_JOB_TTL = 15 * 60
DeckAdvicePurpose = Literal["review", "primer"]
DeckAdviceScope = tuple[str, str | None, str | None]


@dataclass(slots=True)
class _DeckAdviceJob:
    scope: DeckAdviceScope
    purpose: DeckAdvicePurpose
    primer_draft_key: str | None = None
    task: asyncio.Task[None] | None = None
    finished_at: float | None = None
    result: dict | None = None
    error: tuple[int, Any] | None = None


@dataclass(frozen=True, slots=True)
class CodexLobbySettings:
    binary: Path
    pairing_key: bytes = field(repr=False)
    project_parent: Path | None = None

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> CodexLobbySettings | None:
        binary = environment.get("QUORUNE_CODEX_PILOT_EXECUTABLE")
        pairing_file = environment.get("QUORUNE_CODEX_PILOT_PAIRING_CODE_FILE")
        if not binary and not pairing_file:
            return None
        if not binary or not Path(binary).is_absolute() or not pairing_file:
            raise ValueError("Configure the Codex pilot executable and pairing-code file.")
        pairing_path = Path(pairing_file)
        try:
            with pairing_path.open("rb") as stream:
                raw = stream.read(131)
            code = raw.rstrip(b"\r\n").decode("ascii")
            if len(raw) > 130 or not re.fullmatch(_PAIRING_FORMAT, code):
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("The Codex pilot pairing-code file is invalid.") from None
        # A legacy relative file location can change with each release directory.
        project_parent = pairing_path.parent if pairing_path.is_absolute() else None
        return cls(Path(binary), sha256(code.encode("ascii")).digest(), project_parent)



class CodexLobby:
    def __init__(self, settings: CodexLobbySettings | None, store: ServerStore, hub: Any):
        self.settings = settings
        self.store = store
        self.hub = hub
        self.table_talk = CodexTableTalk()
        self.provider = None
        if settings and settings.pairing_key:
            from .codex_pilot_provider import CodexPilotProvider

            from functools import partial
            from .admin_dashboard import meter
            self.provider = CodexPilotProvider(settings.binary, project_parent=settings.project_parent)
            self.provider.usage_sink = partial(meter, store)
        self._catalog: list[dict[str, Any]] = []
        self._catalog_until = 0.0
        self._catalog_lock = asyncio.Lock()
        self._resume_lock = asyncio.Lock()
        self._provider_slots = asyncio.Semaphore(2)
        self._game_slots: dict[str, asyncio.Semaphore] = {}
        self._game_profiles: dict[str, dict[str, CodexSeatConfig]] = {}
        self._tasks: dict[str, tuple[GameActor, asyncio.Task[None]]] = {}
        self._closed = False
        self._retirements: set[asyncio.Task[None]] = set()
        self._deck_advice_jobs: dict[str, _DeckAdviceJob] = {}
        self._deck_advice_running: set[tuple[DeckAdviceScope, DeckAdvicePurpose]] = set()

    def require_provider(self) -> None:
        if self.provider is None:
            raise HTTPException(503, _DISABLED)

    async def catalog(self) -> list[dict[str, Any]]:
        if self.provider is None:
            return []
        async with self._catalog_lock:
            if monotonic() >= self._catalog_until:
                try:
                    async with self._provider_slots:
                        self._catalog = await asyncio.to_thread(self.provider.catalog)
                except (RuntimeError, OSError, TimeoutError):
                    raise HTTPException(503, "The Codex model list is temporarily unavailable.") from None
                self._catalog_until = monotonic() + 300
            return self._catalog

    @staticmethod
    def _deck_model_settings(catalog: list[dict[str, Any]], model_id: str | None = None,
                             reasoning_effort: str | None = None) -> tuple[str, str]:
        if not catalog:
            raise HTTPException(503, "No Codex model is available for deck advice.")
        model = next((item for item in catalog if item["id"] == model_id), None) if model_id else catalog[0]
        if model is None:
            raise HTTPException(422, "The selected Codex model is unavailable.")
        efforts = model["reasoning_efforts"]
        default_effort = "medium" if "medium" in efforts else efforts[0]
        if reasoning_effort is not None and reasoning_effort not in efforts:
            raise HTTPException(422, "The selected thought level is unavailable for this Codex model.")
        return model["id"], reasoning_effort or default_effort

    async def deck_advice_models(self) -> dict:
        catalog = await self.catalog()
        if not catalog:
            return {"models": [], "defaults": None}
        model, effort = self._deck_model_settings(catalog)
        return {"models": catalog, "defaults": {"model": model, "reasoning_effort": effort}}

    async def deck_advice(self, *, prompt: str, schema: dict, authorize: Callable[[], None],
                          background: bool = False, model_id: str | None = None,
                          reasoning_effort: str | None = None) -> dict:
        self.require_provider()
        provider = self.provider
        assert provider is not None
        catalog = await self.catalog()
        model, effort = self._deck_model_settings(catalog, model_id, reasoning_effort)

        def request():
            authorize()
            return provider.choose(
                prompt=prompt, schema=schema, model=model, reasoning_effort=effort,
                ultrafast=False, thread_id=None, deck_task=True, background=background,
            )[0]

        try:
            async with self._provider_slots:
                return await asyncio.to_thread(request)
        except CodexPilotProviderError as exc:
            _LOG.warning("Codex deck request failed stage=%s kind=%s", exc.stage, exc.kind)
            if exc.kind == "instructions":
                raise HTTPException(503, "Codex found unapproved instructions. Ask the host to check the pilot configuration.") from None
            if exc.kind == "timeout":
                raise HTTPException(504, "Codex ran out of time while preparing this deck report. Try again.") from None
            raise HTTPException(503, "Codex could not complete this deck request. Try again.") from None
        except (RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, "Codex could not complete this deck request. Try again.") from None

    def _prune_deck_advice_jobs(self) -> None:
        cutoff = monotonic() - _DECK_ADVICE_JOB_TTL
        for identity, job in tuple(self._deck_advice_jobs.items()):
            if job.finished_at is not None and job.finished_at <= cutoff:
                del self._deck_advice_jobs[identity]

    def _claim_deck_advice(self, scope: DeckAdviceScope, purpose: DeckAdvicePurpose) -> None:
        if self._closed:
            raise HTTPException(503, "Codex deck advice is temporarily unavailable.")
        if (scope, purpose) in self._deck_advice_running:
            raise HTTPException(409, f"A Codex deck {purpose} is already running in this deck editor.")
        self._deck_advice_running.add((scope, purpose))

    async def run_deck_advice(
        self, scope: DeckAdviceScope, purpose: DeckAdvicePurpose, operation: Callable[[], Awaitable[dict]],
    ) -> dict:
        self._claim_deck_advice(scope, purpose)
        try:
            return await operation()
        finally:
            self._deck_advice_running.discard((scope, purpose))

    def start_deck_advice(
        self, scope: DeckAdviceScope, purpose: DeckAdvicePurpose, operation: Callable[[], Awaitable[dict]],
        *, primer_draft_key: str | None = None,
    ) -> str:
        self._prune_deck_advice_jobs()
        if len(self._deck_advice_jobs) >= _DECK_ADVICE_JOB_LIMIT:
            oldest = min(
                (identity for identity, job in self._deck_advice_jobs.items() if job.finished_at is not None),
                key=lambda identity: self._deck_advice_jobs[identity].finished_at or 0,
                default=None,
            )
            if oldest is None:
                raise HTTPException(503, "The deck advice queue is busy. Try again shortly.")
            del self._deck_advice_jobs[oldest]
        self._claim_deck_advice(scope, purpose)

        identity = uuid4().hex
        job = _DeckAdviceJob(scope, purpose, primer_draft_key)
        self._deck_advice_jobs[identity] = job

        async def run() -> None:
            try:
                job.result = await operation()
            except HTTPException as exc:
                job.error = (exc.status_code, exc.detail)
            except Exception as exc:
                _LOG.error("Unexpected deck advice job failure purpose=%s type=%s", purpose, type(exc).__name__)
                job.error = (500, "Codex could not complete this deck request.")
            finally:
                job.finished_at = monotonic()
                self._deck_advice_running.discard((scope, purpose))

        job.task = asyncio.create_task(run(), name="codex-deck-" + purpose + "-" + identity)
        return identity

    def active_deck_advice(self, scope: DeckAdviceScope) -> dict:
        self._prune_deck_advice_jobs()
        jobs = []
        latest_primer = None
        for identity, job in self._deck_advice_jobs.items():
            if job.scope != scope:
                continue
            reference = {"job_id": identity, "purpose": job.purpose}
            if job.primer_draft_key is not None:
                reference["primer_draft_key"] = job.primer_draft_key
            if job.finished_at is None:
                jobs.append(reference)
            if job.purpose == "primer":
                latest_primer = (reference, job)
        if latest_primer:
            reference, job = latest_primer
            if job.primer_draft_key and job.result is not None:
                jobs.append(reference)
        return {"jobs": jobs}

    def deck_advice_job(self, owner: str, identity: str) -> _DeckAdviceJob:
        self._prune_deck_advice_jobs()
        job = self._deck_advice_jobs.get(identity)
        if job is None or job.scope[0] != owner:
            raise HTTPException(404, "Codex deck request not found.")
        return job

    def deck_advice_status(self, owner: str, identity: str) -> dict:
        job = self.deck_advice_job(owner, identity)
        if job.error is not None:
            status, detail = job.error
            raise HTTPException(status, detail)
        if job.result is not None:
            return {"status": "complete", "result": job.result}
        return {"status": "pending"}

    def _starting_list(self, game_id: str, seat: str):
        """Only this pilot's submitted list, with no current locations or draw order."""
        with self.store._connection() as db:
            row = db.execute("""
                SELECT d.definition_json FROM games g JOIN room_codex_seats c USING(room_id)
                JOIN room_seats s ON s.room_id=c.room_id AND s.seat=c.seat
                JOIN decks d ON d.deck_id=s.deck_id
                WHERE g.game_id=? AND c.seat=? AND g.status='active'
                """, (game_id, seat)).fetchone()
        if not row:
            return None
        deck = json.loads(row[0])
        return {"commanders": deck.get("commanders", []), "main": sorted(
            (item["name"], item["quantity"]) for item in deck["entries"] if item["board"] == "mainboard"
        )}

    def start(
        self, game_id: str, actor: GameActor, seats: Mapping[str, CodexSeatConfig],
    ) -> None:
        if self._closed or not seats or self.provider is None:
            return
        self._game_profiles[game_id] = dict(seats)
        prior = self._tasks.get(game_id)
        if prior and not prior[1].done():
            if prior[0] is actor:
                return
            prior[1].cancel()
        from .codex_seat_runner import run_codex_seats

        task = asyncio.create_task(run_codex_seats(
            game_id=game_id, seats=seats, actor=actor, hub=self.hub, provider=self.provider,
            reserve_call=self.store.reserve_authorized_codex_call, remember_thread=self.store.remember_codex_thread,
            require_thread=partial(self.store.remember_codex_thread, bind_if_missing=False),
            release_call=self.store.release_codex_call, forget_thread=self.store.forget_codex_thread,
            authorize=lambda: self.store.require_codex_host_permission(game_id),
            starting_list=self._starting_list, provider_slots=self._provider_slots,
            game_slot=self._game_slots.setdefault(game_id, asyncio.Semaphore(1)),
            table_talk=lambda seat: self.table_talk.visible(game_id, target=seat),
        ), name=f"codex-pilots-{game_id}")
        self._tasks[game_id] = actor, task
        task.add_done_callback(lambda done: self._finish(game_id, done))

    def _finish(self, game_id: str, task: asyncio.Task[None]) -> None:
        current = self._tasks.get(game_id)
        if current is not None and current[1] is task:
            del self._tasks[game_id]
            if self.provider is not None:
                retire = asyncio.create_task(asyncio.to_thread(self.provider.retire_game, game_id))
                self._retirements.add(retire)
                retire.add_done_callback(self._retirements.discard)
        if not task.cancelled() and task.exception() is not None:
            _LOG.error("Codex pilot runner ended unexpectedly for game %s", game_id)

    async def resume(
        self, game_id: str, actor: GameActor, seats: Mapping[str, CodexSeatConfig],
        *, admit: Callable[[], object],
    ) -> None:
        self.require_provider()
        # If the HTTP call is interrupted, complete the same handoff before releasing its lock.
        handoff = asyncio.create_task(self._resume_with_new_threads(game_id, actor, seats, admit))
        try:
            await asyncio.shield(handoff)
        except asyncio.CancelledError:
            await asyncio.gather(handoff, return_exceptions=True)
            raise

    async def _resume_with_new_threads(
        self, game_id: str, actor: GameActor, seats: Mapping[str, CodexSeatConfig],
        admit: Callable[[], object],
    ) -> None:
        def authorize() -> None:
            admit()
            self.store.require_codex_host_permission(game_id)

        async with self._resume_lock:
            authorize()
            lifecycle = await actor.inspect()
            if (lifecycle["status"] == "paused"
                    and (lifecycle.get("pause_reason") or {}).get("kind") in BROWSER_RESUMABLE_PAUSE_KINDS):
                prior = self._tasks.get(game_id)
                if prior:
                    prior[1].cancel()
                    await asyncio.gather(prior[1], return_exceptions=True)
                authorize()
                await asyncio.to_thread(self.store.rotate_paused_codex_threads, game_id)
            if (await actor.resume(admit=authorize))["changed"]:
                self.hub.notify(game_id)
                self.start(game_id, actor, seats)

    async def restore(
        self, game_id: str, actor: GameActor, seats: Mapping[str, CodexSeatConfig],
    ) -> None:
        if not seats:
            return
        if self.provider is None:
            if (await actor.inspect())["status"] == "active":
                await actor.pause(_DISABLED)
                self.hub.notify(game_id)
            return
        self.start(game_id, actor, seats)

    def speed_controls(self, game_id: str) -> list[dict[str, Any]]:
        return [
            {"seat": seat, "ultrafast": config.ultrafast, "ultrafast_available": config.ultrafast_available}
            for seat, config in self._game_profiles.get(game_id, {}).items()
        ]

    def update_speed_control(self, game_id: str, seat: str, config: CodexSeatConfig) -> None:
        self._game_profiles.setdefault(game_id, {})[seat] = config

    async def close(self) -> None:
        self._closed = True
        tasks = [task for _, task in self._tasks.values()]
        tasks.extend(job.task for job in self._deck_advice_jobs.values() if job.task is not None and not job.task.done())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._retirements:
            await asyncio.gather(*self._retirements)
        if self.provider is not None:
            await asyncio.to_thread(self.provider.close)


class _Runtime(RequestRuntime, Protocol):
    codex_lobby: CodexLobby
    card_db: CardDatabase
    precons: PreconCatalog
    room_rules: RoomRulesWarmup
    settings: Any

    def retained_card_databases(self) -> tuple[CardDatabase, ...]: ...


class _SpeedRequest(StrictModel):
    ultrafast: bool = Field(strict=True)


class _SeatRequest(RoomDeckChoice):
    model: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9._-]+$")
    reasoning_effort: str = Field(min_length=1, max_length=16)
    ultrafast: bool = Field(strict=True)
    call_limit: int = Field(default=DEFAULT_CODEX_CALL_LIMIT, strict=True, ge=1, le=MAX_CODEX_CALL_LIMIT)
    name: str = Field(default="", max_length=100)
    commander: str | None = Field(default=None, max_length=160)
    decklist: str | None = Field(default=None, max_length=32000)
    source_url: str | None = Field(default=None, max_length=400)
    instructions: str = Field(default="", max_length=2000)
    replace_own_seat: bool = Field(default=False, strict=True)
    backfill: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_source(self) -> _SeatRequest:
        self.validate_deck_choice(self.decklist, self.source_url)
        if any(self.deck_ids) and (self.name.strip() or (self.commander or "").strip()):
            raise ValueError("Use the selected deck as listed.")
        if self.backfill and (not self.saved_deck_id or self.replace_own_seat):
            raise ValueError("Fill a vacant seat with an owned saved deck.")
        if not any(self.deck_ids) and not self.name.strip():
            raise ValueError("Enter a deck name.")
        return self


async def _read_body(request: Request, model: type[_Body], limit: int) -> _Body:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "The Codex seat request is too large.")
        body.extend(chunk)
    try:
        return model.model_validate_json(bytes(body))
    except (ValidationError, RecursionError):
        raise HTTPException(422, "Check the Codex seat settings and try again.") from None


def _require_host(runtime: _Runtime, room_id: str, guest_id: str) -> dict[str, Any]:
    try:
        room = runtime.store.room(room_id, guest_id)
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    if room["owner_guest_id"] != guest_id:
        raise HTTPException(403, "Only the room host can configure Codex seats.")
    if room["status"] != "open":
        raise HTTPException(409, "Codex seats can only be configured before the game starts.")
    return room


def _prepare_deck(
    runtime: _Runtime, body: _SeatRequest, guest_id: str,
) -> tuple[DeckDefinition, SharedDeckSource | None]:
    loader = DeckLoader(runtime.card_db, cache_dir=runtime.settings.game_root.parent / "deck-cache")
    name = body.name.strip()
    commander = (body.commander or "").strip() or None
    source = (body.source_url or "").strip()
    shared = body.shared_source(runtime.store, guest_id)
    if shared is not None:
        deck = shared.deck
    elif body.precon_id:
        deck = runtime.precons.deck_for_play(body.precon_id, body.precon_commander)
        deck.metadata.pop("format_legality", None)
    elif body.saved_deck_id:
        deck = runtime.store.saved_deck(guest_id, body.saved_deck_id)
    elif source:
        parsed = public_deck_source(source)
        if not is_moxfield_source(source) and parsed is None:
            raise ValueError(f"Enter a public {PUBLIC_DECK_SITES} deck URL.")
        deck = loader.load(source, commander=commander, deck_name=name)
    else:
        deck = parse_deck_text(
            body.decklist or "", commander=commander, name=name, source="browser-upload", card_db=loader.card_db,
        )
    if not source:
        loader.resolve_names(deck)
    revision = runtime.room_rules.revision_for(guest_id, deck, body.saved_deck_id, shared)
    issues, _ = runtime.room_rules.admission.check(loader, deck, revision, strict=True)
    if issues:
        raise StoreConflict(". ".join(issues))
    return deck, shared


async def _assign_codex_seat(
    runtime: _Runtime, room_id: str, seat: Literal["A", "B", "C", "D"],
    request: Request, guest_id: str,
) -> dict[str, Any]:
    room = await asyncio.to_thread(_require_host, runtime, room_id, guest_id)
    lobby = runtime.codex_lobby
    token = _bearer(request) or ""
    await asyncio.to_thread(require_live_permission, runtime.store, guest_id, token, "match.codex")
    lobby.require_provider()
    target = next((row for row in room["seats"] if row["seat"] == seat), None)
    if target is None:
        raise HTTPException(404, "Seat not found.")
    body = await _read_body(request, _SeatRequest, 160 * 1024)
    if body.replace_own_seat:
        if not target["mine"] or target.get("codex"):
            raise HTTPException(409, "You can only hand your own occupied seat to Codex.")
    elif target["guest_id"] is not None or target.get("codex"):
        raise HTTPException(409, f"Seat {seat} is already occupied.")
    model = next((row for row in await lobby.catalog() if row["id"] == body.model), None)
    if (model is None or body.reasoning_effort not in model["reasoning_efforts"]
            or (body.ultrafast and not model["ultrafast"])):
        raise HTTPException(422, "This Codex model does not offer the selected reasoning or speed.")
    config = CodexSeatConfig(
        body.model, body.reasoning_effort, body.ultrafast, body.call_limit, body.instructions.strip(),
        ultrafast_available=model["ultrafast"],
    )
    try:
        deck, shared_source = await asyncio.to_thread(_prepare_deck, runtime, body, guest_id)
        revision = runtime.room_rules.revision_for(guest_id, deck, body.saved_deck_id, shared_source)
        preflight, prepared = await runtime.room_rules.review_submission(
            deck, retained_snapshots=runtime.retained_card_databases,
            checked_revision=revision,
        )
        if has_integrity_blocker(preflight):
            raise StoreConflict("This deck needs a card data review before Codex can use it.")
        if not programs_ready(preflight):
            if shared_source is not None or body.precon_id:
                raise StoreConflict("Codex needs rules support for every card. Choose another deck.")
            raise StoreConflict("Check this deck in the visual editor. Codex needs trusted programs for every card.")
        await asyncio.to_thread(require_live_permission, runtime.store, guest_id, token, "match.codex")
        deck_id = await asyncio.to_thread(
            runtime.store.assign_codex_seat,
            room_id, guest_id, seat, config, deck, fingerprint=deck_list_fingerprint(deck), preflight=preflight,
            replace_own_seat=body.replace_own_seat, source_deck_id=body.saved_deck_id,
            token=token, backfill=body.backfill, shared_source=shared_source,
        )
        runtime.room_rules.remember_deck(deck_id, prepared, room_id=room_id, revision=revision)
        runtime.warm_room_artwork(room_id)
        return {"room": await asyncio.to_thread(runtime.store.room, room_id, guest_id)}
    except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
        raise _translate_store_error(exc) from exc
    except (KeyError, ValueError, MoxfieldFetchError, DeckImportError) as exc:
        raise HTTPException(422, str(exc).strip("'")[:600]) from None


def register_codex_lobby_routes(app: FastAPI) -> None:
    router = APIRouter(prefix="/api/v1/rooms/{room_id}/codex-seats")

    @router.get("")
    async def options(
        room_id: str, request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id = guest["guest_id"]
        await asyncio.to_thread(_require_host, runtime, room_id, guest_id)
        lobby = runtime.codex_lobby
        connected = lobby.provider is not None and await asyncio.to_thread(has_permission, runtime.store, guest_id, "match.codex")
        return {
            "enabled": connected, "connected": connected,
            "models": await lobby.catalog() if connected else [],
            "default_call_limit": DEFAULT_CODEX_CALL_LIMIT, "max_call_limit": MAX_CODEX_CALL_LIMIT,
        }

    @router.put("/{seat}", dependencies=[Depends(_csrf)])
    async def assign(
        room_id: str, seat: Literal["A", "B", "C", "D"], request: Request, guest: dict[str, Any] = Depends(_guest),
        runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _assign_codex_seat(runtime, room_id, seat, request, guest["guest_id"])

    @router.patch("/{seat}/speed", dependencies=[Depends(_csrf)])
    async def room_speed(
        room_id: str, seat: Literal["A", "B", "C", "D"], body: _SpeedRequest, request: Request,
        guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id = guest["guest_id"]
        await asyncio.to_thread(_require_host, runtime, room_id, guest_id)
        require_live_permission(runtime.store, guest_id, _bearer(request) or "", "match.codex")
        runtime.codex_lobby.require_provider()
        try:
            config = await asyncio.to_thread(
                runtime.store.set_codex_speed, room_id, guest_id, seat, body.ultrafast, token=_bearer(request) or "",
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return {"seat": seat, "ultrafast": config.ultrafast}

    app.include_router(router)

    @app.patch("/api/v1/games/{game_id}/codex-seats/{seat}/speed", dependencies=[Depends(_csrf)])
    async def game_speed(
        game_id: str, seat: Literal["A", "B", "C", "D"], body: _SpeedRequest, request: Request,
        guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        guest_id = guest["guest_id"]
        try:
            require_live_permission(runtime.store, guest_id, _bearer(request) or "", "match.codex")
            await asyncio.to_thread(runtime.store.require_game_owner, game_id, guest_id)
            game = await asyncio.to_thread(runtime.store.game_row, game_id)
            config = await asyncio.to_thread(
                runtime.store.set_codex_speed, game["room_id"], guest_id, seat, body.ultrafast,
                game_id=game_id, token=_bearer(request) or "",
            )
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        runtime.codex_lobby.update_speed_control(game_id, seat, config)
        return {"seat": seat, "ultrafast": config.ultrafast}
