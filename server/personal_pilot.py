"""A personal pilot gets one room participant, never a browser or Codex credential."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from hashlib import sha256
from typing import Any
from uuid import uuid4

from quorune import deck_list_fingerprint
from quorune.protocol import PROTOCOL_VERSION
from quorune.runtime import GameActorClosed, GameActorUnavailable
from quorune.service import CommandEnvelope

from .codex_lobby import _prepare_deck, _SeatRequest
from .codex_seat_config import CodexSeatConfig
from .codex_seat_framing import (
    _DecisionUnavailable, _full_decision_frame, _read_decision, _validate_response,
)
from .codex_seat_shortcuts import (
    _answer_shortcut, _available_shortcut, _shortcut_current, _shortcut_decision,
)
from .deck_readiness import has_integrity_blocker, programs_ready
from .lobby_lifecycle import lobby_is_active, lobby_time
from .personal_models import Device, PERSONAL_MODEL, SeatBinding
from .personal_seats import PERSONAL_PROFILE, personal_seats, reclaim
from .store import StoreConflict, StoreForbidden, StoreNotFound, require_session, utc_now
from .store_codex import assign_codex_seat


async def assign(runtime, device: Device, token: str, room: str, seat: str, deck_id: str, replace: bool) -> dict:
    owner = device.owner
    lobby = await asyncio.to_thread(runtime.store.room, room, owner)
    if lobby["status"] != "open":
        raise StoreConflict("Personal seats can only be assigned before the game starts.")
    if replace:
        if not any(row["mine"] and row["seat"] == seat for row in lobby["seats"]):
            raise StoreForbidden("Choose your own occupied seat.")
    elif lobby["owner_guest_id"] != owner:
        raise StoreForbidden("Only the host can fill an empty seat.")
    choice = _SeatRequest(
        saved_deck_id=deck_id, model="personal", reasoning_effort="personal", ultrafast=False,
    )
    deck, _ = await asyncio.to_thread(_prepare_deck, runtime, choice, owner)
    preflight, prepared = await runtime.room_rules.review_submission(
        deck, retained_snapshots=runtime.retained_card_databases, checked_revision=(owner, deck_id),
    )
    if has_integrity_blocker(preflight) or not programs_ready(preflight):
        raise StoreConflict("Choose a saved deck with reviewed card data and full rules support.")
    assigned = await asyncio.to_thread(
        assign_codex_seat, runtime.store, room, owner, seat,
        CodexSeatConfig(PERSONAL_MODEL, PERSONAL_PROFILE, False, 1), deck,
        fingerprint=deck_list_fingerprint(deck), preflight=preflight, replace_own_seat=replace,
        source_deck_id=deck_id, token=token, device=device,
    )
    runtime.room_rules.remember_deck(assigned, prepared, room_id=room, revision=(owner, deck_id))
    runtime.warm_room_artwork(room)
    return await asyncio.to_thread(runtime.store.room, room, owner)


def recoverable(store, owner: str) -> list[dict]:
    with store._connection() as db:
        now = lobby_time()
        return [{"room_id": row.room, "seat": row.seat, "name": row.name, "game_id": row.game_id}
                for row in personal_seats(db, owner=owner) if row.game_id or lobby_is_active(db, row.room, now)][:20]


def reconnect(store, device: Device, room: str, seat: str) -> None:
    with store._connection() as db:
        row = next((p for p in personal_seats(db, room=room, owner=device.owner) if p.seat == seat), None)
        if not row or (not row.game_id and not lobby_is_active(db, room, lobby_time())):
            raise StoreNotFound("No personal seat to reconnect.")
        store.personal_models.bind(db, device, SeatBinding(room, seat, row.participant))


def reclaim_seat(store, owner: str, token: str, room: str, seat: str, submitted: str) -> dict:
    with store._connection(write=True) as db:
        require_session(db, owner, token)
        row = next((p for p in personal_seats(db, room=room, owner=owner)
                    if p.seat == seat and p.submitted == submitted), None)
        if row is None:
            raise StoreNotFound("This personal seat is no longer yours to reclaim.")
        reclaim(db, row, utc_now())
    return store.room(room, owner)


def _admit(store, device: Device, binding: SeatBinding, game_id: str | None = None):
    with store._connection() as db:
        row = next((p for p in personal_seats(db, room=binding.room, owner=device.owner, include_closed=True)
                    if p.seat == binding.seat and p.participant == binding.participant), None)
        store.personal_models.require(db, device, binding)
        if not row or (game_id and (row.game_id != game_id or row.status != "active")):
            raise StoreForbidden("The seat is no longer active.")
        if not row.game_id and (row.status != "open" or not lobby_is_active(db, row.room, lobby_time())):
            raise StoreForbidden("The lobby closed.")
        return row.game_id, row.status if row.game_id else None


async def pilot(runtime, device: Device, binding: SeatBinding, move: dict[str, Any] | None) -> dict:
    game_id, status = await asyncio.to_thread(_admit, runtime.store, device, binding)
    if not game_id and not move:
        await asyncio.sleep(5)
        game_id, status = await asyncio.to_thread(_admit, runtime.store, device, binding)
    if not game_id or status != "active":
        return {"status": status or "waiting_for_start"}

    def admit() -> None:
        _admit(runtime.store, device, binding, game_id)

    actor = await runtime.actor(game_id)
    principal = f"pilot:{binding.seat}"
    version = runtime.hub.version(game_id)
    life = await actor.inspect()
    shortcut = await _available_shortcut(actor, [binding.seat]) if life.get("loop_pending") else None
    decision = _shortcut_decision(shortcut, binding.seat) if shortcut else None
    if decision is None and (shortcut or principal not in life["pending_principals"]):
        if move:
            raise StoreConflict("The decision changed. Ask for the next task.")
        with suppress(TimeoutError):
            await runtime.hub.wait(game_id, version, timeout=10)
        return {"status": "waiting", "instruction": "Call next_task again."}

    cursor = "personal:" + uuid4().hex
    try:
        capture = await actor.observe(principal, full=True, include_lifecycle=True, cursor_key=cursor)
    finally:
        with suppress(GameActorClosed, GameActorUnavailable):
            await actor.drop_projection_cursor(cursor)
    packet = capture["packet"]
    if packet.get("principal") != principal or capture["lifecycle"]["status"] != "active":
        raise StoreConflict("The decision changed. Ask for the next task.")
    if decision is None:
        try:
            decision = _read_decision(packet, binding.seat)
        except _DecisionUnavailable:
            return {"status": "waiting"}
    elif not await _shortcut_current(actor, principal, decision):
        raise StoreConflict("The decision changed. Ask for the next task.")

    # The client references only this projection. The actor's capability stays server-side.
    ref = sha256(
        f"{binding.ticket}:{game_id}:{decision.revision}:{decision.decision_id}:{decision.capability}".encode()
    ).hexdigest()
    if move is None:
        known = {item["cid"]: item for item in packet.get("defs", ()) if "cid" in item}
        _, frame = _full_decision_frame(binding.seat, packet, decision, "", known, (), None)
        starting = await asyncio.to_thread(runtime.codex_lobby._starting_list, game_id, binding.seat)
        await asyncio.to_thread(admit)
        return {"status": "choose", "turn": ref, "position": frame, "starting_deck": starting}

    if move["turn"] != ref:
        raise StoreConflict("The decision changed. Ask for the next task.")
    action, choices = _validate_response(
        {"action_index": move["action_index"], "choices_json": move["choices_json"]}, decision,
    )
    if shortcut:
        await _answer_shortcut(actor, principal, decision, action, choices, {"admit": admit})
    else:
        result = await actor.command(principal, CommandEnvelope(
            protocol_version=PROTOCOL_VERSION, game_id=game_id, command_id="personal-" + uuid4().hex,
            decision_id=decision.decision_id, action_id=action, capability=decision.capability,
            expected_view_revision=decision.revision, choices=choices,
        ), admit=admit)
        if not result.ok:
            raise StoreConflict("The action was declined. Ask for the next task and review its offers.")
    runtime.hub.notify(game_id)
    return {"status": "accepted", "instruction": "Call next_task again."}
