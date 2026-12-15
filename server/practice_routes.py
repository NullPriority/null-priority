"""Private setup and launch routes over the standard browser match path."""

from __future__ import annotations

import asyncio
from pathlib import Path as FilePath
from typing import Annotated, Any, Iterable, Protocol

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import Field

from quorune import CardDatabase, CommanderSession, DeckLoader, GameConfig
from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.deck import DeckDefinition
from quorune.record import database_fingerprint
from quorune.session import PreparedDeckRules

from .community_games import describe_game_open_status
from .deck_readiness import has_integrity_blocker, programs_ready
from .guided_practice import COURSES, DUEL, TABLE, opponent_decks
from .lesson_warmup import LessonPool
from .lesson_positions import RECIPES, TOPICS, position
from .practice import (
    StartingSeat, close_unstarted_practice_room, create_practice_room, practice_library,
    lesson_setup, practice_opponent_deck, practice_setup, save_practice_setup,
)
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .room_rules import BROWSER_REVIEW_PROFILE, RoomRulesWarmup
from .store import RoomStartSpec, StoreConflict, StoreForbidden, StoreNotFound


_HEX_ID = r"^[0-9a-f]{32}$"


class _Settings(Protocol):
    game_root: FilePath


class _Runtime(RequestRuntime, Protocol):
    card_db: CardDatabase
    lesson_pool: LessonPool
    room_rules: RoomRulesWarmup
    settings: _Settings

    def spawn(self, coroutine: Any, *, name: str) -> None: ...

    def retained_card_databases(self) -> Iterable[CardDatabase]: ...

    async def start_game(
        self, room_id: str, spec: RoomStartSpec, *, config: GameConfig,
        first_player: str, use_reviewed_card_data: bool, lesson_session: CommanderSession | None = None,
    ) -> CommanderSession: ...


class _NewSetup(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    deck_id: str = Field(pattern=_HEX_ID)
    first_player: StartingSeat = "A"


def _catalog_hash(runtime: _Runtime) -> str:
    catalog_hash = database_fingerprint(runtime.card_db)["metadata_hash"]
    if not isinstance(catalog_hash, str) or not catalog_hash:
        raise StoreConflict("Practice needs a pinned card catalog.")
    return catalog_hash


def _validate_deck(runtime: _Runtime, deck: DeckDefinition) -> None:
    try:
        errors = DeckLoader(runtime.card_db).validate_commander_deck(deck)
    except KeyError as exc:
        raise StoreConflict("The current card catalog is missing a card used by this practice setup.") from exc
    if errors:
        raise StoreConflict("Practice requires a Commander-legal deck. " + errors[0])


def _review_deck(runtime: _Runtime, deck: DeckDefinition, guided: bool = False) -> tuple[dict[str, Any], PreparedDeckRules | None]:
    _validate_deck(runtime, deck)
    review = runtime.room_rules.review_lesson_deck if guided else runtime.room_rules.review_deck
    report, prepared = review(deck, retained_snapshots=runtime.retained_card_databases)
    if has_integrity_blocker(report):
        raise StoreConflict("A practice deck needs its original card data reviewed before starting.")
    if not programs_ready(report):
        raise StoreConflict("Check the practice decks in the visual editor. Every card needs a trusted program.")
    return report, prepared


def _current_owner(runtime: _Runtime, request: Request, owner: str) -> None:
    if runtime.store.authenticate(_bearer(request) or "")["guest_id"] != owner:
        raise StoreForbidden("The practice session changed.")


async def prepare_first_duel(runtime: _Runtime) -> None:
    try:
        await runtime.lesson_pool.warm(runtime, "duel", _review_deck)
    except (StoreConflict, CardProgramSourceMismatch, KeyError, ValueError, OSError):
        # The normal start path reports unavailable or invalid catalog data.
        return


def register_practice_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/practice")
    def owner_practice(
        response: Response, guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        library = practice_library(runtime.store, guest["guest_id"])
        library["runs"] = describe_game_open_status(library["runs"], runtime.settings.game_root)
        return library

    @app.post("/api/v1/me/practice/setups", status_code=201, dependencies=[Depends(_csrf)])
    async def new_practice_setup(
        body: _NewSetup, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        owner, name = guest["guest_id"], body.name.strip()
        if not name:
            raise HTTPException(422, "Enter a setup name.")
        try:
            deck = await asyncio.to_thread(runtime.store.saved_deck, owner, body.deck_id)
            await asyncio.to_thread(_validate_deck, runtime, deck)
            catalog_hash = await asyncio.to_thread(_catalog_hash, runtime)
            _current_owner(runtime, request, owner)
            setup = save_practice_setup(
                runtime.store, owner, name=name, deck_id=body.deck_id, deck=deck,
                catalog_hash=catalog_hash, first_player=body.first_player,
            )
            return {"setup": setup.summary()}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/me/practice/learn/{lesson}/prepare", dependencies=[Depends(_csrf)])
    async def prepare_position(
        lesson: Annotated[str, Path(pattern="^(duel|" + "|".join(TOPICS) + ")$")],
        request: Request, guest=Depends(_guest), runtime=Depends(_runtime),
    ) -> dict[str, bool]:
        _current_owner(runtime, request, guest["guest_id"])
        try:
            return {"ready": await runtime.lesson_pool.warm(runtime, lesson, _review_deck)}
        except (StoreConflict, CardProgramSourceMismatch, KeyError, ValueError, OSError):
            return {"ready": False}

    @app.post("/api/v1/me/practice/learn/{lesson}", status_code=201, dependencies=[Depends(_csrf)])
    async def guided_game(
        lesson: Annotated[str, Path(pattern="^(duel|table|" + "|".join(TOPICS) + ")$")], request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        owner = guest["guest_id"]
        recipe = next(key for key, value in (COURSES | RECIPES).items() if value == lesson)
        try:
            catalog = await asyncio.to_thread(_catalog_hash, runtime)
            _current_owner(runtime, request, owner)
            setup = await asyncio.to_thread(lesson_setup, runtime.store, owner, recipe, catalog)
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        return await start_practice(setup.setup_id, request, response, guest, runtime)

    @app.post("/api/v1/me/practice/setups/{setup_id}/start", status_code=201, dependencies=[Depends(_csrf)])
    async def start_practice(
        setup_id: Annotated[str, Path(pattern=_HEX_ID)], request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _Runtime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        owner = guest["guest_id"]
        try:
            setup = await asyncio.to_thread(practice_setup, runtime.store, owner, setup_id)
            if setup.catalog_hash != await asyncio.to_thread(_catalog_hash, runtime):
                raise StoreConflict("This setup needs its original card catalog. You can resume its saved games.")
            topic = RECIPES.get(setup.opponent_recipe)
            guided = setup.opponent_recipe in COURSES or topic is not None
            if topic:
                opponents = (position(topic)[2][1],)
            else:
                opponents = opponent_decks(setup.opponent_recipe) if guided else (practice_opponent_deck(setup.opponent_recipe),)
            profile = "commander_multiplayer" if setup.opponent_recipe == TABLE else "commander_duel"
            config = GameConfig(
                seed=setup.seed, profile=profile, review_profile=BROWSER_REVIEW_PROFILE,
                semantic_policy="trusted_only", auto_pass_empty_priority=guided,
                realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
                manual_active_main_phase=True, trace_level="debug",
            )
            pool_key = "duel" if setup.opponent_recipe == DUEL else topic
            ready = await runtime.lesson_pool.take(
                runtime, pool_key, (setup.deck, *opponents), setup.first_player, config,
            ) if pool_key else None
            reviews = ready.reviews if ready else await asyncio.gather(*(
                asyncio.to_thread(_review_deck, runtime, deck, guided) for deck in (setup.deck, *opponents)
            ))
            _current_owner(runtime, request, owner)
            room = create_practice_room(runtime.store, owner, setup, opponents[0],
                                        tuple(report for report, _ in reviews), extra=opponents[1:])
            try:
                decks = (room.owner_deck_id, room.opponent_deck_id, *room.extra_deck_ids)
                for deck_id, (_, preparation) in zip(decks, reviews, strict=True):
                    runtime.room_rules.remember_deck(deck_id, preparation)
                spec = runtime.store.start_spec(room.room_id, owner)
                expected_decks = tuple(zip("ABCD"[:len(decks)], decks, strict=True))
                if (
                    spec.codex_seats or spec.profile != profile or spec.seed != setup.seed
                    or tuple((seat, deck_id) for seat, _, deck_id, _ in spec.roster) != expected_decks
                ):
                    raise StoreConflict("The practice roster changed before the game could start.")
                session = await runtime.start_game(
                    room.room_id, spec, config=config, first_player=setup.first_player, use_reviewed_card_data=False,
                    **({"lesson_session": ready.session} if ready else {}),
                )
            finally:
                close_unstarted_practice_room(runtime.store, room.room_id)
            if pool_key == "duel" and ready:
                runtime.spawn(prepare_first_duel(runtime), name="replenish-first-duel")
            return {"game_id": session.state.game_id, "room_id": room.room_id}
        except CardProgramSourceMismatch as exc:
            raise HTTPException(409, "Practice decks need a card data review.") from exc
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
