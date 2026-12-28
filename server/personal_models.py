"""Volatile, session-bound grants for personal MCP clients."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import hmac
import secrets
import sqlite3
from threading import RLock
import time
from typing import TYPE_CHECKING

from .lobby_lifecycle import lobby_is_active, lobby_time
from .personal_seats import PERSONAL_MODEL, personal_seats
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .store import ServerStore

PAIR_SECONDS = 300
TASK_SECONDS = 1800


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(slots=True, repr=False)
class PersonalTask:
    kind: str
    prompt: str
    deck_id: str
    oracle: str | None = None
    face: int = 0
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    expires: float = field(default_factory=lambda: time.monotonic() + TASK_SECONDS)
    result: str | None = None


@dataclass(slots=True, frozen=True, repr=False)
class SeatBinding:
    room: str
    seat: str
    participant: str
    ticket: str = field(default_factory=lambda: secrets.token_hex(16))


@dataclass(slots=True, repr=False)
class Device:
    owner: str
    session: str
    name: str
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    expires: float = field(default_factory=lambda: time.monotonic() + PAIR_SECONDS)
    proof: str | None = None
    attempts: int = 0
    ready: bool = False
    seat: SeatBinding | None = None
    task: PersonalTask | None = None
    polling: bool = False

    def forget(self) -> None:
        self.ready = False
        self.seat = self.task = self.proof = None


class PersonalModels:
    """One pairing per browser credential. Never persist credentials or task contents."""

    def __init__(self, store: ServerStore):
        self.store = store
        self.lock = RLock()
        self.devices: dict[str, Device] = {}

    def eligible(self, db: sqlite3.Connection, owner: str) -> bool:
        from .permissions import bootstrap_admin

        return not bootstrap_admin(db, self.store, owner) and db.execute("""
            SELECT 1 FROM guest_sessions g JOIN guest_discord_identities d USING (guest_id)
            WHERE g.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
        """, (owner,)).fetchone() is not None

    def _live(self, db: sqlite3.Connection, device: Device) -> bool:
        from .store import _active_session

        try:
            return (
                (device.ready or device.expires > time.monotonic())
                and _active_session(db, device.session)["guest_id"] == device.owner
                and self.eligible(db, device.owner)
            )
        except StoreForbidden:
            return False

    def _drop(self, key: str) -> None:
        self.devices.pop(key).forget()

    def _clean(self, db: sqlite3.Connection, owner: str | None = None) -> None:
        now = time.monotonic()
        for key, device in list(self.devices.items()):
            if owner is not None and device.owner != owner:
                continue
            if not self._live(db, device):
                self._drop(key)
            elif device.task and device.task.expires <= now:
                device.task = None
            elif device.seat and not _seated(db, device):
                device.seat = None

    def _sweep(self) -> None:
        with self.store._connection() as db, self.lock:
            self._clean(db)

    async def maintain(self) -> None:
        while True:
            await asyncio.sleep(30)
            await asyncio.to_thread(self._sweep)

    def revoke_session(self, session: str) -> None:
        with self.lock:
            for key, device in list(self.devices.items()):
                if device.session == session:
                    self._drop(key)

    def begin(self, owner: str, session: str, name: str) -> dict:
        secret = "np_model_" + secrets.token_urlsafe(32)
        with self.store._connection() as db, self.lock:
            self._clean(db, owner)
            device = Device(owner, session, name)
            if not self._live(db, device):
                raise StoreForbidden("Sign in with a linked Discord account to pair your model.")
            if any(d.session == session and d.ready for d in self.devices.values()):
                raise StoreConflict("Disconnect your current model first.")
            self.revoke_session(session)
            if sum(d.owner == owner for d in self.devices.values()) >= 5 or len(self.devices) >= 2048:
                raise StoreConflict("The connection limit was reached. Remove an old connection first.")
            self.devices[_digest(secret)] = device
            return {"id": device.id, "credential": secret, "expires_in": PAIR_SECONDS}

    def describe(self, owner: str, session: str) -> dict:
        with self.store._connection() as db, self.lock:
            self._clean(db, owner)
            return {
                "eligible": self.eligible(db, owner),
                "ticket": next((d.seat.ticket for d in self.devices.values()
                                if d.owner == owner and d.session == session and d.seat), None),
                "room_id": next((d.seat.room for d in self.devices.values()
                                 if d.owner == owner and d.session == session and d.seat), None),
                "task": next(({"id": d.task.id, "kind": d.task.kind, "deck_id": d.task.deck_id,
                               "oracle": d.task.oracle, "face": d.task.face}
                              for d in self.devices.values() if d.owner == owner and d.session == session and d.task), None),
                "devices": [
                    {"id": d.id, "name": d.name, "current": d.session == session, "ready": d.ready,
                     "confirm": d.proof is not None, "seat": d.seat.seat if d.seat else None}
                    for d in self.devices.values() if d.owner == owner
                ],
            }

    def revoke(self, owner: str, device_id: str) -> None:
        with self.lock:
            for key, d in self.devices.items():
                if d.id == device_id and d.owner == owner:
                    self._drop(key)
                    return
            raise StoreNotFound("Connection not found.")

    def authenticate(self, credential: str, *, setup: bool = False) -> Device:
        key = _digest(credential)
        with self.store._connection() as db, self.lock:
            device = self.devices.get(key)
            if device and not self._live(db, device):
                self._drop(key)
            elif device and (device.ready or setup):
                return device
        raise StoreForbidden("Connect your model again in Account settings.")

    def challenge(self, device: Device) -> str:
        with self.lock:
            if device.ready or device.proof is not None or device.expires <= time.monotonic():
                raise StoreConflict("Already connected or waiting for confirmation. Restart setup if needed.")
            code = f"{secrets.randbelow(1_000_000):06d}"
            device.proof = _digest(code)
            return code

    def confirm(self, owner: str, session: str, device_id: str, code: str) -> None:
        with self.store._connection() as db, self.lock:
            self._clean(db, owner)
            for key, d in self.devices.items():
                if d.id == device_id and d.session == session and d.owner == owner and d.proof:
                    if not hmac.compare_digest(d.proof, _digest(code)):
                        d.attempts += 1
                        if d.attempts >= 5:
                            self._drop(key)
                        raise StoreForbidden("Check the code shown by your model.")
                    d.ready, d.proof = True, None
                    return
            raise StoreNotFound("No pending confirmation for this sign-in.")

    def current(self, owner: str, session: str) -> Device:
        with self.store._connection() as db, self.lock:
            self._clean(db, owner)
            for device in self.devices.values():
                if device.owner == owner and device.session == session and device.ready:
                    return device
        raise StoreForbidden("Pair your model in Account settings first.")

    def require(self, db: sqlite3.Connection, d: Device, binding: SeatBinding | None = None) -> None:
        with self.lock:
            if not d.ready or not self._live(db, d) or (binding and d.seat != binding):
                raise StoreForbidden("Personal model access ended.")

    def bind(self, db: sqlite3.Connection, d: Device, binding: SeatBinding) -> None:
        with self.lock:
            self.require(db, d)
            if not any(p.seat == binding.seat and p.participant == binding.participant
                       for p in personal_seats(db, room=binding.room, owner=d.owner)):
                raise StoreForbidden("The personal seat is no longer available.")
            if d.seat or d.task:
                raise StoreConflict("Finish or disconnect the previous task first.")
            for other in self.devices.values():
                previous = other.seat
                if previous and previous.room == binding.room and previous.seat == binding.seat:
                    if previous.participant == binding.participant:
                        raise StoreConflict("Disconnect the previous pilot first.")
                    # A removed system participant's ticket cannot follow a
                    # replacement or block its independent owner's assignment.
                    other.seat = None
            d.seat = binding

    def set_task(self, d: Device, task: PersonalTask) -> None:
        with self.store._connection() as db, self.lock:
            self.require(db, d)
            if d.seat or d.task:
                raise StoreConflict("Finish or disconnect the previous task first.")
            d.task = task

    def task(self, d: Device, ticket: str) -> PersonalTask:
        with self.store._connection() as db, self.lock:
            self.require(db, d)
            if d.task and d.task.id == ticket and d.task.expires > time.monotonic():
                return d.task
        raise StoreNotFound("Task not found.")

    def complete(self, d: Device, task: PersonalTask, result: str) -> None:
        with self.store._connection() as db, self.lock:
            self.require(db, d)
            if d.task is not task or task.expires <= time.monotonic() or task.result is not None:
                raise StoreConflict("Task no longer available.")
            task.result = result
            task.prompt = ""

    def cancel(self, d: Device, ticket: str) -> None:
        with self.lock:
            if d.task and d.task.id == ticket:
                d.task = None
            elif d.seat and d.seat.ticket == ticket:
                d.seat = None
            else:
                raise StoreNotFound("Task not found.")

    def require_roster(self, db: sqlite3.Connection, owner: str, room: str, session: str) -> None:
        with self.lock:
            expected = db.execute(
                "SELECT COUNT(*) FROM room_codex_seats WHERE room_id=? AND model=?", (room, PERSONAL_MODEL),
            ).fetchone()[0]
            if not expected:
                return
            roster = personal_seats(db, room=room)
            if len(roster) != expected:
                raise StoreForbidden("Remove or reassign the unavailable personal seat before starting.")
            for row in roster:
                device = next((d for d in self.devices.values() if d.owner == row.owner
                               and (row.owner != owner or d.session == session)
                               and d.seat and d.seat.room == room and d.seat.seat == row.seat
                               and d.seat.participant == row.participant), None)
                if device is None:
                    raise StoreForbidden(f"The player for seat {row.seat} must reconnect their personal pilot.")
                self.require(db, device)


def _seated(db: sqlite3.Connection, device: Device) -> bool:
    binding = device.seat
    if binding is None:
        return False
    return any(
        row.seat == binding.seat and row.participant == binding.participant
        and (row.game_id or lobby_is_active(db, binding.room, lobby_time()))
        for row in personal_seats(db, room=binding.room, owner=device.owner)
    )
