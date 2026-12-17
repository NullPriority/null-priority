"""Authenticated seat chat and explicitly addressed Codex messages."""

from __future__ import annotations

from contextlib import suppress
import re
from typing import Any
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import Field, field_validator

from quorune.errors import GameRuleError
from quorune.runtime import GameActorClosed, GameActorUnavailable

from .game_reconnect_presence import HumanGameSeat, current_human_game_seats
from .request_auth import StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreForbidden, StoreNotFound
from .table_emotes import _EmoteRuntime, _GameID, _human_sender


_CHAT_PATH = "/api/v1/games/{game_id}/chat"
_MENTION = re.compile(r"^@([A-D])(?=\s|$)", re.IGNORECASE)


class ChatPost(StrictModel):
    message: str = Field(min_length=1, max_length=280)

    @field_validator("message")
    @classmethod
    def printable_message(cls, value: str) -> str:
        message = value.strip()
        if not message or not message.isprintable():
            raise ValueError("Enter a short, printable chat message")
        return message

    def addressed_message(self) -> tuple[str, str]:
        mention = _MENTION.match(self.message)
        if not mention:
            return "", self.message
        message = self.message[mention.end():].strip()
        if not message:
            raise HTTPException(422, "Type a message after the seat mention.")
        return mention.group(1).upper(), message


def _sender(runtime: _EmoteRuntime, game_id: str, guest_id: str) -> HumanGameSeat:
    membership = runtime.store.game_membership(game_id, guest_id)
    sender = _human_sender(runtime.store, game_id, guest_id, membership)
    if sender is None:
        raise StoreForbidden("Only seated human players can use chat.")
    return sender


class ConsultationPost(ChatPost):
    teammate: str = Field(min_length=1, max_length=32)


async def _consultation(runtime, game_id, guest_id, request, response, body=None):
    """Seat-only ephemeral delivery. Never publish via table history or Codex mentions."""
    response.headers["Cache-Control"] = "private, no-store"
    try:
        sender = _sender(runtime, game_id, guest_id)
        actor = await runtime.actor(game_id)
        principal = f"pilot:{sender.seat}"

        def admit():
            if (runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id
                    or _sender(runtime, game_id, guest_id) != sender):
                raise StoreForbidden("Your chat seat changed.")
            if body is not None and not any(
                human.seat == body.teammate for human in current_human_game_seats(runtime.store, game_id)
            ):
                raise StoreForbidden("Expected a seated human teammate.")

        if body is None:
            notes = await actor.take_consultations(principal, admit=admit)
            return {"messages": [{"seat": seat, "message": text} for seat, text in notes]}
        await actor.consult(principal, body.teammate, body.message, admit=admit)
        return {"sent": True}
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except GameRuleError as exc:
        raise HTTPException(409, "Private consultation unavailable.") from exc
    except (KeyError, GameActorClosed, GameActorUnavailable) as exc:
        raise HTTPException(409, "This match is temporarily unavailable.") from exc


def register_table_chat_routes(app: FastAPI) -> None:
    @app.post(_CHAT_PATH + "/team", status_code=201, dependencies=[Depends(_csrf)])
    async def send_consultation(
        game_id: _GameID, body: ConsultationPost, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _consultation(runtime, game_id, guest["guest_id"], request, response, body)

    # Draining the inbox is a mutation. Keep it out of GET and browser prefetch.
    @app.post(_CHAT_PATH + "/team/take", dependencies=[Depends(_csrf)])
    async def take_consultations(
        game_id: _GameID, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        return await _consultation(runtime, game_id, guest["guest_id"], request, response)

    @app.get(_CHAT_PATH)
    async def read_chat(
        game_id: _GameID, response: Response, guest: dict[str, Any] = Depends(_guest),
        runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        try:
            _sender(runtime, game_id, guest["guest_id"])
            active = runtime.store.game_row(game_id)["status"] in {"active", "paused"}
            codex_seats = sorted(runtime.store.game_codex_seats(game_id)) if active and runtime.codex_lobby.provider else []
            return {"messages": runtime.codex_lobby.table_talk.chat_history(game_id), "codex_seats": codex_seats}
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc

    @app.post(_CHAT_PATH, status_code=201, dependencies=[Depends(_csrf)])
    async def send_chat(
        game_id: _GameID, body: ChatPost, request: Request, response: Response,
        guest: dict[str, Any] = Depends(_guest), runtime: _EmoteRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        guest_id = guest["guest_id"]
        target, message = body.addressed_message()
        try:
            sender = _sender(runtime, game_id, guest_id)
            if runtime.store.game_row(game_id)["status"] not in {"active", "paused"}:
                raise HTTPException(409, "Chat requires a live match.")
            actor = await runtime.actor(game_id)
            cursor = f"table-chat:{uuid4().hex}"
            principal = f"pilot:{sender.seat}"
            try:
                capture = await actor.observe(principal, full=True, cursor_key=cursor, include_lifecycle=True)
                packet = capture["packet"]
                players = packet.get("state", {}).get("players", {})
                if packet["principal"] != principal or not players.get(sender.seat, {}).get("in"):
                    raise StoreForbidden("Only human players still in the match can send chat.")
                if target and not players.get(target, {}).get("in"):
                    raise HTTPException(422, "That seat is not in the match.")
                if capture["lifecycle"]["status"] not in {"active", "paused"}:
                    raise HTTPException(409, "Chat requires a live match.")
                if (runtime.store.authenticate(_bearer(request) or "")["guest_id"] != guest_id
                        or _sender(runtime, game_id, guest_id) != sender):
                    raise StoreForbidden("Your chat seat changed.")
                codex = bool(target and target in runtime.store.game_codex_seats(game_id))
                if codex and not runtime.codex_lobby.provider:
                    raise HTTPException(409, "That Codex seat is unavailable.")
                return {"message": runtime.codex_lobby.table_talk.send_chat(sender, target, message, notify_codex=codex)}
            finally:
                with suppress(GameActorClosed, GameActorUnavailable):
                    await actor.drop_projection_cursor(cursor)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, GameActorClosed, GameActorUnavailable) as exc:
            raise HTTPException(409, "This match is temporarily unavailable.") from exc
