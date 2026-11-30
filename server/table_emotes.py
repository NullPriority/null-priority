"""Short-lived, authenticated table reactions outside the game journal."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
import math
from threading import Lock
from time import monotonic
from typing import Annotated, Any, Literal, Protocol, TypedDict
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response

from quorune.runtime import GameActorClosed, GameActorUnavailable, GameManager

from .game_reconnect_presence import HumanGameSeat, current_human_game_seats
from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreForbidden, StoreNotFound


EmotePreset = Literal["hello", "nice_play", "thanks", "good_game"]
_COOLDOWN_SECONDS = 3
_TTL_SECONDS = 12
_MAX_LIVE = 1_024
_MAX_PER_FEED = 16
_GAME_PATH = "/api/v1/games/{game_id}/emotes"
_GameID = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class _EmoteRuntime(RequestRuntime, Protocol):
    manager: GameManager


LiveEmoteEligibility = Callable[[_EmoteRuntime, str, str, Mapping[str, Any]], bool]


class _EmotePost(StrictModel):
    preset: EmotePreset


class _EmoteView(TypedDict):
    id: str
    seat: str
    preset: EmotePreset
    expires_in_ms: int


class _EmoteFeed(TypedDict):
    available: bool
    can_send: bool
    emotes: list[_EmoteView]


@dataclass(frozen=True, slots=True)
class _Emote:
    id: str
    sender: HumanGameSeat
    preset: EmotePreset
    sent_at: float

    def view(self, now: float) -> _EmoteView:
        return {
            "id": self.id, "seat": self.sender.seat, "preset": self.preset,
            "expires_in_ms": math.ceil((_TTL_SECONDS - (now - self.sent_at)) * 1000),
        }


class _TableEmotes:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._live: deque[_Emote] = deque()
        self._lock = Lock()

    def _expire(self, now: float) -> None:
        while self._live and now - self._live[0].sent_at >= _TTL_SECONDS:
            self._live.popleft()

    def _check_cooldown(self, sender: HumanGameSeat, now: float) -> None:
        last = next((emote for emote in reversed(self._live) if emote.sender == sender), None)
        if last is None:
            return
        remaining = _COOLDOWN_SECONDS - (now - last.sent_at)
        if remaining > 0:
            raise HTTPException(
                429, detail={"retry_after_ms": math.ceil(remaining * 1000)},
                headers={"Retry-After": str(math.ceil(remaining))},
            )

    def check_cooldown(self, sender: HumanGameSeat) -> None:
        with self._lock:
            now = self._clock()
            self._expire(now)
            self._check_cooldown(sender, now)

    def send(self, sender: HumanGameSeat, preset: EmotePreset) -> _EmoteView:
        with self._lock:
            now = self._clock()
            self._expire(now)
            self._check_cooldown(sender, now)
            if len(self._live) >= _MAX_LIVE:
                raise HTTPException(503, "Table emotes are temporarily unavailable.")
            emote = _Emote(uuid4().hex, sender, preset, now)
            self._live.append(emote)
            return emote.view(now)

    def list(self, game_id: str) -> list[_EmoteView]:
        with self._lock:
            now = self._clock()
            self._expire(now)
            entries = [emote for emote in self._live if emote.sender.game_id == game_id][-_MAX_PER_FEED:]
            return [emote.view(now) for emote in entries]


def _seated_member(membership: Mapping[str, Any]) -> bool:
    return membership.get("spectator") is False and isinstance(membership.get("seat"), str)


def _human_sender(
    store: ServerStore, game_id: str, guest_id: str, membership: Mapping[str, Any],
) -> HumanGameSeat | None:
    if not _seated_member(membership):
        return None
    sender = HumanGameSeat(game_id, guest_id, membership["seat"])
    return sender if sender in current_human_game_seats(store, game_id) else None


def _require_sender(
    store: ServerStore, game_id: str, guest_id: str, membership: Mapping[str, Any],
) -> HumanGameSeat:
    if not _seated_member(membership):
        raise StoreForbidden("Only a seated player can send table emotes.")
    if store.game_row(game_id)["status"] != "active":
        raise HTTPException(409, "Table emotes require an active game.")
    sender = _human_sender(store, game_id, guest_id, membership)
    if sender is None:
        raise StoreForbidden("Only a seated human player can send table emotes.")
    return sender


def register_table_emote_routes(
    app: FastAPI, *,
    can_receive_live_emotes: LiveEmoteEligibility | None = None,
    clock: Callable[[], float] = monotonic,
) -> None:
    emotes = _TableEmotes(clock)

    def receives(runtime: _EmoteRuntime, game_id: str, guest_id: str, membership: Mapping[str, Any]) -> bool:
        if can_receive_live_emotes is None:
            return _seated_member(membership)
        return can_receive_live_emotes(runtime, game_id, guest_id, membership)

    @app.get(_GAME_PATH)
    def table_emotes(
        game_id: _GameID, response: Response, guest: dict[str, Any] = Depends(_guest),
        runtime: _EmoteRuntime = Depends(_runtime),
    ) -> _EmoteFeed:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        try:
            membership = runtime.store.game_membership(game_id, guest_id)
            # Eligibility precedes any access to the live sidecar or lifecycle.
            if not receives(runtime, game_id, guest_id, membership):
                return {"available": False, "can_send": False, "emotes": []}
            if runtime.store.game_row(game_id)["status"] != "active":
                return {"available": False, "can_send": False, "emotes": []}
            return {
                "available": True,
                "can_send": _human_sender(runtime.store, game_id, guest_id, membership) is not None,
                "emotes": emotes.list(game_id),
            }
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(_GAME_PATH, status_code=201, dependencies=[Depends(_csrf)])
    async def send_table_emote(
        game_id: _GameID, body: _EmotePost, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        store = runtime.store
        try:
            membership = store.game_membership(game_id, guest_id)
            if not receives(runtime, game_id, guest_id, membership):
                raise StoreForbidden("Table emotes are unavailable for this viewer.")
            sender = _require_sender(store, game_id, guest_id, membership)
            emotes.check_cooldown(sender)
            actor = runtime.manager.get(game_id)
            principal = f"pilot:{sender.seat}"
            cursor_key = f"table-emote:{uuid4().hex}"
            try:
                capture = await actor.observe(principal, cursor_key=cursor_key, include_lifecycle=True)
                if capture["packet"]["principal"] != principal:
                    raise StoreForbidden("Only a player still in the game can send table emotes.")
                if capture["lifecycle"]["status"] != "active":
                    raise HTTPException(409, "Table emotes require an active game.")
                if store.authenticate(_bearer(request) or "")["guest_id"] != guest_id:
                    raise StoreForbidden("The table emote session changed.")
                current = store.game_membership(game_id, guest_id)
                if not receives(runtime, game_id, guest_id, current) or _require_sender(store, game_id, guest_id, current) != sender:
                    raise StoreForbidden("The table emote seat changed.")
                if runtime.manager.get(game_id) is not actor:
                    raise HTTPException(409, "Table emotes require an active game.")
                return {"emote": emotes.send(sender, body.preset), "cooldown_ms": _COOLDOWN_SECONDS * 1000}
            finally:
                with suppress(GameActorClosed, GameActorUnavailable):
                    await actor.drop_projection_cursor(cursor_key)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, GameActorClosed, GameActorUnavailable) as exc:
            raise HTTPException(409, "Table emotes require an active game.") from exc
