"""Short-lived, authenticated table reactions outside the game journal."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
import math
from threading import Lock
from time import monotonic
from typing import Annotated, Any, Literal, NotRequired, Protocol, TypedDict
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Request, Response
from pydantic import Field, field_validator

from quorune.runtime import GameActorClosed, GameActorUnavailable, GameManager

from .account_sessions import can_use_keeper
from .game_reconnect_presence import HumanGameSeat, current_human_game_seats
from .request_auth import HEX_ID_32_PATTERN, RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error, private_no_store
from .store import ServerStore, StoreForbidden, StoreNotFound


EmotePreset = Literal[
    "hello", "nice_play", "thanks", "good_game", "taunt", "laugh", "surprise", "think", "celebrate", "challenge",
]
_COOLDOWN_SECONDS = 3
_TTL_SECONDS = 12
_MAX_LIVE = 1_024
_MAX_PER_FEED = 16
_GAME_PATH = "/api/v1/games/{game_id}/emotes"
_TALK_PATH = "/api/v1/games/{game_id}/table-talk"
_TALK_TTL_SECONDS = 10 * 60
_TALK_COOLDOWN_SECONDS = 6
_CHAT_COOLDOWN_SECONDS = 1
_GameID = Annotated[str, Path(pattern=HEX_ID_32_PATTERN)]


class _EmoteRuntime(RequestRuntime, Protocol):
    manager: GameManager
    codex_lobby: Any

    async def actor(self, game_id: str) -> Any: ...


LiveEmoteEligibility = Callable[[_EmoteRuntime, str, str, Mapping[str, Any]], bool]


class _EmotePost(StrictModel):
    preset: EmotePreset


Figure = Literal["keeper", "rook", "golem", "goblin", "elf", "hart", "moth", "drake", "ram", "owl", "lynx", "fox", "sprout", "orrery"]


class _FigurePost(StrictModel):
    figure: Figure


class _TalkPost(StrictModel):
    target: Literal["A", "B", "C", "D"]
    message: str = Field(min_length=1, max_length=280)

    @field_validator("message")
    @classmethod
    def visible_message(cls, value: str) -> str:
        message = value.strip()
        if not message or not message.isprintable():
            raise ValueError("Enter a short, printable table message")
        return message


@dataclass(frozen=True, slots=True)
class _TableNote:
    id: str
    sender: HumanGameSeat
    target: str
    message: str
    sent_at: float
    chat: bool = False
    notify_codex: bool = True

    def view(self, *, for_codex: bool = False) -> dict[str, str]:
        message = self.message
        if for_codex and self.chat:
            message = f"Seat {self.sender.seat} pinged you in the chat and said: {message}"
        return {"id": self.id, "from_seat": self.sender.seat, "to_seat": self.target, "message": message}


class CodexTableTalk:
    """Bounded, table-visible advice. The rules engine never consumes it."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._notes: deque[_TableNote] = deque(maxlen=256)
        self._lock = Lock()

    def _expire(self, now: float) -> None:
        while self._notes and now - self._notes[0].sent_at >= _TALK_TTL_SECONDS:
            self._notes.popleft()

    def send(self, sender: HumanGameSeat, target: str, message: str) -> dict[str, str]:
        return self._append(sender, target, message, chat=False, notify_codex=True)

    def send_chat(self, sender: HumanGameSeat, target: str, message: str, *, notify_codex: bool) -> dict[str, str]:
        return self._append(sender, target, message, chat=True, notify_codex=notify_codex)

    def _append(
        self, sender: HumanGameSeat, target: str, message: str, *, chat: bool, notify_codex: bool,
    ) -> dict[str, str]:
        cooldown = _TALK_COOLDOWN_SECONDS if notify_codex else _CHAT_COOLDOWN_SECONDS
        with self._lock:
            now = self._clock()
            self._expire(now)
            last = next((
                note for note in reversed(self._notes)
                if note.sender == sender and (not notify_codex or note.notify_codex)
            ), None)
            if last is not None and now - last.sent_at < cooldown:
                raise HTTPException(429, "Wait a few seconds before sending another table message.")
            note = _TableNote(uuid4().hex, sender, target, message, now, chat=chat, notify_codex=notify_codex)
            self._notes.append(note)
            return note.view()

    def visible(self, game_id: str, *, target: str | None = None) -> list[dict[str, str]]:
        limit = 4 if target else 16
        with self._lock:
            self._expire(self._clock())
            return [
                note.view(for_codex=target is not None) for note in self._notes
                if note.sender.game_id == game_id
                and (note.notify_codex and note.target == target if target is not None else not note.chat)
            ][-limit:]

    def chat_history(self, game_id: str) -> list[dict[str, str]]:
        with self._lock:
            self._expire(self._clock())
            return [note.view() for note in self._notes if note.sender.game_id == game_id][-40:]


class _EmoteView(TypedDict):
    id: str
    seat: str
    preset: EmotePreset
    expires_in_ms: int


class _EmoteFeed(TypedDict):
    available: bool
    can_send: bool
    emotes: list[_EmoteView]
    figures: NotRequired[dict[str, Figure]]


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
        self._figures: dict[HumanGameSeat, Figure] = {}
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

    def select(self, sender: HumanGameSeat, figure: Figure) -> None:
        with self._lock:
            if len(self._figures) >= _MAX_LIVE and sender not in self._figures:
                del self._figures[next(iter(self._figures))]
            self._figures[sender] = figure

    def public_figures(self, store: ServerStore, seats: set[HumanGameSeat]) -> dict[str, Figure]:
        with self._lock:
            selected = {player: self._figures[player] for player in seats if player in self._figures}
        # A link may be removed after selection. Check the wearer, never the viewer.
        return {player.seat: figure for player, figure in selected.items()
                if figure != "keeper" or can_use_keeper(store, player.guest_id)}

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


def _talk_sender(runtime: _EmoteRuntime, game_id: str, guest_id: str) -> HumanGameSeat:
    store = runtime.store
    member = store.game_membership(game_id, guest_id)
    sender = _human_sender(store, game_id, guest_id, member)
    if sender is None:
        raise StoreForbidden("Only seated human players can use table talk.")
    return sender


def _register_table_talk_routes(app: FastAPI) -> None:
    @app.get(_TALK_PATH)
    async def table_talk(
        game_id: _GameID, response: Response, guest: dict[str, Any] = Depends(_guest),
        runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        private_no_store(response)
        try:
            _talk_sender(runtime, game_id, guest["guest_id"])
            active = runtime.store.game_row(game_id)["status"] in {"active", "paused"}
            targets = sorted(runtime.store.game_codex_seats(game_id)) if active and runtime.codex_lobby.provider else []
            return {"targets": targets, "messages": runtime.codex_lobby.table_talk.visible(game_id)}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(_TALK_PATH, status_code=201, dependencies=[Depends(_csrf)])
    async def send_table_talk(
        game_id: _GameID, body: _TalkPost, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        private_no_store(response)
        guest_id = guest["guest_id"]
        try:
            sender = _talk_sender(runtime, game_id, guest_id)
            if runtime.store.game_row(game_id)["status"] not in {"active", "paused"}:
                raise HTTPException(409, "Table talk requires a live match.")
            if not runtime.codex_lobby.provider or body.target not in runtime.store.game_codex_seats(game_id):
                raise HTTPException(422, "Choose a Codex seat in this match.")
            actor = await runtime.actor(game_id)
            cursor = f"table-talk:{uuid4().hex}"
            principal = f"pilot:{sender.seat}"
            try:
                capture = await actor.observe(principal, full=True, cursor_key=cursor, include_lifecycle=True)
                packet = capture["packet"]
                players = packet.get("state", {}).get("players", {})
                if packet["principal"] != principal or not players.get(sender.seat, {}).get("in"):
                    raise StoreForbidden("Only human players still in the match can send advice.")
                if not players.get(body.target, {}).get("in"):
                    raise HTTPException(409, "That Codex player has left the match.")
                if capture["lifecycle"]["status"] not in {"active", "paused"}:
                    raise HTTPException(409, "Table talk requires a live match.")
                if (runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id
                        or _talk_sender(runtime, game_id, guest_id) != sender):
                    raise StoreForbidden("Your table talk seat changed.")
                if body.target not in runtime.store.game_codex_seats(game_id):
                    raise HTTPException(422, "Choose a Codex seat in this match.")
                return {"message": runtime.codex_lobby.table_talk.send(sender, body.target, body.message)}
            finally:
                with suppress(GameActorClosed, GameActorUnavailable):
                    await actor.drop_projection_cursor(cursor)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, GameActorClosed, GameActorUnavailable) as exc:
            raise HTTPException(409, "This match is temporarily unavailable.") from exc


def _register_table_emote_feed_routes(
    app: FastAPI, emotes: _TableEmotes, can_receive_live_emotes: LiveEmoteEligibility | None,
) -> None:
    def receives(runtime: _EmoteRuntime, game_id: str, guest_id: str, membership: Mapping[str, Any]) -> bool:
        if can_receive_live_emotes is None:
            return _seated_member(membership)
        return can_receive_live_emotes(runtime, game_id, guest_id, membership)

    @app.get(_GAME_PATH)
    def table_emotes(
        game_id: _GameID, response: Response, guest: dict[str, Any] = Depends(_guest),
        runtime: _EmoteRuntime = Depends(_runtime),
    ) -> _EmoteFeed:
        private_no_store(response)
        guest_id = guest["guest_id"]
        try:
            membership = runtime.store.game_membership(game_id, guest_id)
            if not receives(runtime, game_id, guest_id, membership) or runtime.store.game_row(game_id)["status"] != "active":
                return {"available": False, "can_send": False, "emotes": []}
            figures = emotes.public_figures(runtime.store, current_human_game_seats(runtime.store, game_id))
            return {
                "available": True,
                "can_send": _human_sender(runtime.store, game_id, guest_id, membership) is not None,
                "emotes": emotes.list(game_id),
                **({"figures": figures} if figures else {}),
            }
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(_GAME_PATH, status_code=201, dependencies=[Depends(_csrf)])
    async def send_table_emote(
        game_id: _GameID, body: _EmotePost | _FigurePost, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        private_no_store(response)
        guest_id = guest["guest_id"]
        store = runtime.store
        try:
            membership = store.game_membership(game_id, guest_id)
            if not receives(runtime, game_id, guest_id, membership):
                raise StoreForbidden("Table emotes are unavailable for this viewer.")
            sender = _require_sender(store, game_id, guest_id, membership)
            if isinstance(body, _EmotePost):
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
                if isinstance(body, _FigurePost):
                    if body.figure == "keeper" and not can_use_keeper(store, sender.guest_id):
                        raise StoreForbidden("This figure is reserved for its owner.")
                    emotes.select(sender, body.figure)
                    return {"figure": body.figure}
                return {"emote": emotes.send(sender, body.preset), "cooldown_ms": _COOLDOWN_SECONDS * 1000}
            finally:
                with suppress(GameActorClosed, GameActorUnavailable):
                    await actor.drop_projection_cursor(cursor_key)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, GameActorClosed, GameActorUnavailable) as exc:
            raise HTTPException(409, "Table emotes require an active game.") from exc


def register_table_emote_routes(
    app: FastAPI, *,
    can_receive_live_emotes: LiveEmoteEligibility | None = None,
    clock: Callable[[], float] = monotonic,
) -> None:
    from .table_chat import register_table_chat_routes

    register_table_chat_routes(app)
    emotes = _TableEmotes(clock)
    _register_table_talk_routes(app)
    _register_table_emote_feed_routes(app, emotes, can_receive_live_emotes)
