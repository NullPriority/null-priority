"""Authenticated WebSocket admission and principal-scoped game delivery."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from time import perf_counter_ns
from typing import TYPE_CHECKING, Any
import uuid

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from quorune.runtime import GameActor, GameActorClosed, GameActorUnavailable

from .game_reconnect_presence import BrowserGameReconnect
from .sealed_print_delivery import attach_visible_prints, pool as print_pool
from .projection_text import DISPLAY_TEXT_PROTOCOL, projection_with_display_text
from .request_auth import COOKIE_NAME, TAB_ID_RE, TAB_PROTOCOL_PREFIX, _tab_cookie_name, _websocket_origin_allowed
from .store import ServerStore, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .app import ServerRuntime


class GameRulesBuildRequired(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=409, detail={
            "code": "game_rules_build_required",
            "message": "This saved match needs its original rules build to resume.",
        })


@dataclass(frozen=True, slots=True)
class _StreamAccess:
    store: ServerStore
    game_id: str
    token: str = field(repr=False)
    guest_id: str
    membership: Mapping[str, Any]
    prints: dict = field(default_factory=dict, compare=False, repr=False)

    def require_current_credential(self) -> None:
        if self.store.authenticate(self.token)["guest_id"] != self.guest_id:
            raise StoreForbidden("Game stream credential changed identity")

    def require_current_membership(self) -> None:
        self.require_current_credential()
        current = self.store.game_membership(self.game_id, self.guest_id)
        if (current["spectator"], current["seat"]) != (self.membership["spectator"], self.membership["seat"]):
            raise StoreForbidden("Game membership changed during the connection")


def _stream_credentials(websocket: WebSocket) -> tuple[str, str | None, str | None, bool]:
    offered_protocols = [
        value.strip()
        for header in websocket.headers.getlist("sec-websocket-protocol")
        for value in header.split(",")
    ]
    tab_protocols = [protocol for protocol in offered_protocols if protocol.startswith(TAB_PROTOCOL_PREFIX)]
    display_text = DISPLAY_TEXT_PROTOCOL in offered_protocols
    if not tab_protocols:
        return websocket.cookies.get(COOKIE_NAME) or "", None, None, display_text
    if len(tab_protocols) != 1:
        return "", None, None, False
    protocol, = tab_protocols
    tab_id = protocol[len(TAB_PROTOCOL_PREFIX):].lower()
    token = (websocket.cookies.get(_tab_cookie_name(tab_id)) or "") if TAB_ID_RE.fullmatch(tab_id) else ""
    return token, tab_id, protocol if token else None, display_text


async def scoped_game_packet(runtime: ServerRuntime, game_id: str, guest_id: str, token: str,
                             *, full: bool, cursor: str = "network:http") -> dict[str, Any]:
    """Use the same membership and spectator delay for snapshots and bug reports."""
    membership = runtime.store.game_membership(game_id, guest_id)
    if runtime.delayed_delivery(game_id, guest_id, membership):
        runtime.warm_delayed_game(game_id)
        return runtime.spectator_delay.state(game_id)
    principal = "spectator" if membership["spectator"] else f"pilot:{membership['seat']}"
    cursor_key = f"{cursor}:{principal}"
    if runtime.projection_owner(game_id) is not None:
        capture = await runtime.observe_external_game(
            game_id, token, guest_id, membership, cursor_key, full=full,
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


async def _close_stream_access_lost(websocket: WebSocket) -> None:
    await websocket.send_json({
        "type": "terminal",
        "code": "game_access_lost",
        "message": "This browser tab no longer has access to that game. Return to the lobby.",
    })
    await websocket.close(code=4401, reason="Game access lost")


async def _send_live_projection(
    websocket: WebSocket,
    runtime: ServerRuntime,
    access: _StreamAccess,
    reconnect: BrowserGameReconnect,
    *,
    principal: str,
    cursor_key: str,
    actor: GameActor | None,
    external_owner: bool,
    tab_id: str | None,
    display_text: bool,
    full: bool = False,
) -> dict[str, Any]:
    game_id, membership = access.game_id, access.membership
    started_at_ns = perf_counter_ns()
    access.require_current_membership()
    observation_started_at_ns = perf_counter_ns()
    if external_owner:
        capture = await runtime.observe_external_game(
            game_id, access.token, access.guest_id, membership, cursor_key, full=full,
        )
    else:
        assert actor is not None
        previews = print_pool(runtime)
        has_prints = (principal != "spectator" and previews and previews.current(
            membership["room_id"], game_id, (access.guest_id, membership["seat"])
        ))
        capture = await actor.observe(
            principal, full=full, cursor_key=cursor_key, include_lifecycle=True, include_token_art=True,
            **({"include_print_faces": True} if has_prints else {}),
        )
        if runtime._game_actor(game_id) is not actor:
            raise GameActorClosed("The match timeline changed during observation")
    actor_observation_ns = perf_counter_ns() - observation_started_at_ns
    game = runtime.describe_game(game_id, access.guest_id, capture["lifecycle"])
    if game["spectator"] != membership["spectator"] or game["seat"] != membership["seat"]:
        raise StoreForbidden("Game membership changed during the connection")
    packet = capture["packet"]
    art = capture.get("token_art")
    access.require_current_credential()
    reconnect.observe(packet["principal"])
    decision = packet.get("decision")
    if actor is not None and tab_id is not None and packet["principal"] == principal and isinstance(decision, Mapping):
        decision_id = decision.get("id")
        if isinstance(decision_id, str):
            actor.mark_stream_send(principal, decision_id, tab_id, started_at_ns=started_at_ns,
                                   actor_observation_ns=actor_observation_ns)
    frame = {"type": "projection", "packet": packet, "game": game, **({"token_art": art} if art else {})}
    attach_visible_prints(runtime, access, capture, frame)
    await websocket.send_json(projection_with_display_text(frame, display_text))
    return packet


async def _serve_live_game_stream(
    websocket: WebSocket,
    runtime: ServerRuntime,
    access: _StreamAccess,
    *,
    actor: GameActor | None,
    external_owner: bool,
    tab_id: str | None,
    selected_protocol: str | None,
    accepted: bool,
    display_text: bool,
) -> None:
    game_id, membership = access.game_id, access.membership
    principal = "spectator" if membership["spectator"] else f"pilot:{membership['seat']}"
    cursor_key = f"network:{principal}:{uuid.uuid4().hex}"
    if not accepted:
        await websocket.accept(subprotocol=selected_protocol)
    reconnect = BrowserGameReconnect(
        runtime.game_reconnects, runtime.store, game_id, access.guest_id, membership["seat"], tab_id,
    )
    version = runtime.hub.version(game_id)

    async def send_projection(*, full: bool = False) -> dict[str, Any]:
        return await _send_live_projection(
            websocket, runtime, access, reconnect,
            principal=principal, cursor_key=cursor_key, actor=actor,
            external_owner=external_owner, tab_id=tab_id, display_text=display_text, full=full,
        )

    receive_task = None
    hub_task = None
    try:
        packet = await send_projection(full=True)
        receive_task = asyncio.create_task(websocket.receive())
        while True:
            hub_task = asyncio.create_task(runtime.hub.wait(game_id, version))
            try:
                done, _ = await asyncio.wait({receive_task, hub_task}, return_when=asyncio.FIRST_COMPLETED)
                if receive_task in done:
                    hub_task.cancel()
                    await asyncio.gather(hub_task, return_exceptions=True)
                    if receive_task.result()["type"] == "websocket.disconnect":
                        reconnect.transport_lost()
                        return
                    receive_task = asyncio.create_task(websocket.receive())
                    continue
                version = hub_task.result()
                if principal == "spectator":
                    # The next packet is projected from the current state. Fold
                    # in notifications that arrived before it even starts.
                    version = max(version, runtime.hub.version(game_id))
                packet = await send_projection()
            except TimeoutError:
                access.require_current_membership()
                await websocket.send_json({"type": "ping", "view_revision": packet["view_revision"]})
    except WebSocketDisconnect:
        reconnect.transport_lost()
    except (GameActorUnavailable, GameActorClosed):
        await websocket.close(code=1013, reason="Match recovery")
    except (StoreForbidden, StoreNotFound):
        with suppress(WebSocketDisconnect):
            await _close_stream_access_lost(websocket)
    finally:
        reconnect.finish(access.require_current_membership)
        tasks = tuple(task for task in (receive_task, hub_task) if task is not None)
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        try:
            if (owner := runtime.projection_owner(game_id)) is not None:
                await owner.drop_cursor(game_id, cursor_key)
            elif actor is not None:
                await actor.drop_projection_cursor(cursor_key)
        except (GameActorUnavailable, GameActorClosed):
            pass


def register_game_stream_routes(app: FastAPI, *, allowed_origins: tuple[str, ...]) -> None:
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
            allowed_origins,
        ):
            await websocket.close(code=1008, reason="Origin not allowed")
            return
        token, tab_id, selected_protocol, display_text = _stream_credentials(websocket)
        external_owner = runtime.projection_owner(game_id) is not None
        accepted = False
        try:
            guest = runtime.store.authenticate(token)
            guest_id = guest["guest_id"]
            membership = runtime.store.game_membership(game_id, guest_id)
            delayed = runtime.spectator_delay.requires_delayed_delivery(game_id, guest_id, membership)
            if not delayed and not external_owner and (runtime.rewinds.public_state(game_id) or {}).get("status") == "applying":
                await websocket.accept(subprotocol=selected_protocol)
                accepted = True
                await websocket.send_json({"type": "rewind_waiting"})
            actor = None if delayed or external_owner else await runtime.actor(game_id)
        except WebSocketDisconnect:
            return
        except GameRulesBuildRequired as exc:
            if not accepted:
                await websocket.accept(subprotocol=selected_protocol)
            await websocket.send_json({"type": "terminal", **exc.detail})
            await websocket.close(code=4409, reason="Saved rules build required")
            return
        except (GameActorUnavailable, GameActorClosed):
            if not accepted:
                await websocket.accept(subprotocol=selected_protocol)
            await websocket.close(code=1013, reason="Match recovery")
            return
        except (StoreForbidden, StoreNotFound, KeyError, ValueError):
            # Accept once so stale and unauthorized clients receive a terminal message.
            if not accepted:
                await websocket.accept(subprotocol=selected_protocol)
            await _close_stream_access_lost(websocket)
            return
        access = _StreamAccess(runtime.store, game_id, token, guest_id, membership)
        if delayed:
            runtime.warm_delayed_game(game_id)
            await runtime.spectator_delay.serve(
                websocket, game_id, selected_protocol, access.require_current_membership, display_text=display_text,
            )
            return
        await _serve_live_game_stream(
            websocket, runtime, access, actor=actor, external_owner=external_owner,
            tab_id=tab_id, selected_protocol=selected_protocol, accepted=accepted, display_text=display_text,
        )
