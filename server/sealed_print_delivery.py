"""Authenticated delivery of optional encrypted print packs and visible-face grants."""

from __future__ import annotations

from collections.abc import Mapping
import os

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from .deck_image_preload import submitted_lists
from .request_auth import private_no_store, _translate_store_error
from .room_admission import deck_hash
from .store import StoreForbidden, StoreNotFound


def pool(runtime):
    if os.environ.get("MTG_SEALED_PRINTS", "1") == "0":
        return None
    return getattr(getattr(runtime, "room_artwork", None), "sealed", None)


def enabled(request):
    return (request.headers.get("X-Commander-Preload") == "sealed-v1"
            and os.environ.get("MTG_SEALED_PRINTS", "1") != "0")


def offers(runtime, room, viewer, submitted, request):
    cache = pool(runtime)
    if not cache or not enabled(request):
        return {}
    try:
        seat = runtime.store.guest_seat(room, viewer)
    except (StoreForbidden, StoreNotFound):
        return {}
    decks = submitted_lists(runtime.store, room, viewer=None)
    handles = cache.offer(room, decks, {seat, *submitted})
    return {"sealed": handles} if handles else {}


def _request(runtime, viewer, room, game, handle):
    try:
        if game is not None:
            membership = runtime.store.game_membership(game, viewer)
            if membership["spectator"]:
                return None
            room = membership["room_id"]
        membership = runtime.store.room(room, viewer)
        if membership["spectator"] or (game and membership["game_id"] != game):
            return None
        seat = runtime.store.guest_seat(room, viewer)
        cache = pool(runtime)
        ticket = cache and cache.find(room, handle)
        if not ticket or ticket.seat == seat:
            return None
        submitted = submitted_lists(runtime.store, room, viewer=None).get(ticket.seat)
        if not submitted or (submitted[0], deck_hash(submitted[1])) != ticket.version:
            return None
        return seat, ticket, submitted[1]
    except (StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc


async def download(runtime, viewer, request, handle, *, room=None, game=None):
    denied = HTTPException(404, "The preview pack is unavailable.")
    if not enabled(request):
        raise denied
    args = runtime, viewer, room, game, handle
    grant = await run_in_threadpool(_request, *args)
    if not grant:
        raise denied
    seat, ticket, deck = grant
    ticket.viewers.add((viewer, seat))
    try:
        pack = await pool(runtime).build(ticket, deck)
    except (KeyError, OSError, ValueError):
        raise denied from None
    fresh = await run_in_threadpool(_request, *args)
    if not fresh or fresh[0] != seat or fresh[1] is not ticket:
        raise denied
    response = StreamingResponse(pack.blocks(), media_type="application/octet-stream",
                                 headers={"Content-Length": str(pack.size)})
    private_no_store(response)
    return response


def attach_visible_prints(runtime, access, capture: Mapping, frame: dict) -> None:
    """Key only the already projected physical print. Never a caller-supplied identity."""
    cache = pool(runtime)
    seat = access.membership.get("seat")
    if (not cache or not seat or access.membership.get("spectator")
            or frame["packet"].get("principal") != f"pilot:{seat}"):
        access.prints.clear()
        return
    packs = cache.current(access.membership["room_id"], access.game_id, (access.guest_id, seat))
    current = {}
    for ref, owner, identity in capture.get("print_faces", ()):
        pack = packs.get(owner)
        if pack and owner != seat and (entry := pack.records.get(identity)):
            current[ref] = entry.payload(pack.handle)
    if current != access.prints:
        access.prints.clear()
        access.prints.update(current)
        frame["sealed_prints"] = current
