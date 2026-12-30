"""Serialized owner for explicitly started native matches and their private saves."""

from __future__ import annotations

import asyncio
from base64 import b64decode, b64encode
from collections.abc import Callable
from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any, BinaryIO, Protocol
from uuid import uuid4

from quorune.carddb import CardDatabase
from quorune.deck import CommanderDeckInventory, DeckDefinition
from quorune.persistence import DirectoryGamePersistence, GAME_ID_RE, GameWriterBusy
from quorune.protocol import PROTOCOL_VERSION, view_hash
from quorune.runtime import GameActorUnavailable, GameLifecycleConflict
from quorune.service import CommandEnvelope, CommandReceipt

from .practice import lesson_for_room
from .spectator_delay import room_delay_seconds
from .store import RoomStartSpec, ServerStore, StoreConflict, StoreForbidden, StoreNotFound


_GAME_PREFIX = "native_"
_SAVE_NAME = "native-match.json"
_SAVE_VERSION = 1


class _Match(Protocol):
    def observe(self, seat: int | None = None) -> bytes: ...
    def activity(self, seat: int | None, after: int, limit: int, newest: bool, before: int | None) -> bytes: ...
    def submit(self, seat: int, data: bytes) -> bytes: ...
    def _snapshot(self) -> bytes: ...


class _Catalog(Protocol):
    def fingerprint(self) -> str: ...
    def card_snapshot(self) -> tuple[str, str]: ...
    def create(self, setup: bytes) -> _Match: ...
    def restore(self, snapshot: bytes) -> _Match: ...


@dataclass(slots=True)
class _OwnedMatch:
    match: _Match
    lease: BinaryIO
    seats: tuple[str, ...]
    revision: int
    status: str
    receipts: dict[str, tuple[str, CommandReceipt]] = field(default_factory=dict)
    pause_reason: str | None = None
    grant: tuple[str, str, int, str] | None = field(default=None, repr=False)
    cursors: dict[str, int] = field(default_factory=dict)


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


class NativeGames:
    """Keep native ownership, durable receipts and control-plane indexing in one queue."""

    def __init__(
        self, pack: Path | None, records: DirectoryGamePersistence, database: CardDatabase,
        store: ServerStore, notify: Callable[[str], None],
    ) -> None:
        self._pack = pack
        self._records = records
        self._root = records.root / ".native-games"
        self._database = database
        self._store = store
        self._notify = notify
        self._catalog: _Catalog | None = None
        self._catalog_lock = Lock()
        self._locks: dict[str, asyncio.Lock] = {}
        self._owners: dict[str, _OwnedMatch] = {}
        self._starts: set[asyncio.Task[dict[str, Any]]] = set()
        self._changed: set[str] = set()
        self._closing = False

    def __contains__(self, game_id: str) -> bool:
        # A durable ID namespace directs old matches to native recovery even if
        # the adapter or its artifact is disabled after restart.
        return game_id.startswith(_GAME_PREFIX) and GAME_ID_RE.fullmatch(game_id) is not None

    @property
    def starting(self) -> bool:
        return bool(self._starts)

    def _load_catalog(self) -> _Catalog:
        with self._catalog_lock:
            if self._catalog is None:
                if self._pack is None:
                    raise GameActorUnavailable("The native match requires its pinned game pack")
                from _quorune_rules_native import NativeGameCatalog

                self._catalog = NativeGameCatalog(self._pack.read_bytes())
            return self._catalog

    def _directory(self, game_id: str) -> Path:
        if game_id not in self:
            raise StoreNotFound("Native match not found")
        directory = self._root / game_id
        if directory.resolve() != directory:
            raise GameActorUnavailable("The native save path changed")
        return directory

    def _setup_seat(self, label: str, deck: DeckDefinition) -> dict[str, Any]:
        if (deck.represented_slots or deck.color_declaration or deck.commander_pairing
                or any(entry.board not in {"commander", "mainboard"} or entry.circled for entry in deck.entries)):
            raise StoreConflict("This deck uses registration features outside the native profile")
        try:
            inventory = CommanderDeckInventory.resolve(self._database, deck)
            commander, = inventory.commanders(required=True, seat=label)
            library = [
                inventory.records[name].oracle_id
                for _, name, quantity in inventory.physical_entries
                for _ in range(quantity)
            ]
            library.remove(commander.oracle_id)
        except (KeyError, ValueError) as exc:
            raise StoreConflict("The native profile requires a single registered commander") from exc
        return {"label": label, "library": library, "commanders": [commander.oracle_id]}

    def _check_compatible_room(self, room_id: str, spec: RoomStartSpec) -> None:
        if spec.codex_seats or spec.campaign_id or len(spec.decks) not in {2, 4}:
            raise StoreConflict("The native profile requires an ordinary human duel or four-player room")
        with self._store._connection() as connection:
            if room_delay_seconds(connection, room_id) is not None:
                raise StoreConflict("The native table does not support a delayed spectator room")
            if connection.execute(
                "SELECT 1 FROM room_codex_seats WHERE room_id=? LIMIT 1", (room_id,),
            ).fetchone():
                raise StoreConflict("Native tables require human seats")
        if lesson_for_room(self._store, room_id=room_id):
            raise StoreConflict("Guided practice uses the reference runtime")

    def _start(
        self, room_id: str, spec: RoomStartSpec, first_player: str, starting_life: int | None,
        token: str,
    ) -> dict[str, Any]:
        self._check_compatible_room(room_id, spec)
        catalog = self._load_catalog()
        metadata = self._database.metadata()
        if catalog.card_snapshot() != (metadata.get("oracle_source_sha256"), metadata.get("rulings_source_sha256")):
            raise StoreConflict("The pinned native pack requires its original card snapshot")
        seats = tuple(spec.decks)
        players = [self._setup_seat(seat, spec.decks[seat]) for seat in seats]
        game_id = _GAME_PREFIX + uuid4().hex
        setup = {
            "game_id": game_id, "seed": spec.seed, "players": players,
            "first_player": seats.index(first_player),
            "config": {} if starting_life is None else {"starting_life": starting_life},
        }
        try:
            match = catalog.create(_encode(setup))
        except RuntimeError as exc:
            raise StoreConflict("The pinned native game pack cannot start this match") from exc
        directory = self._directory(game_id)
        with self._records.acquire_writer(game_id) as lease:
            capture = self._capture(match)
            lifecycle = capture["lifecycle"]
            revision = int(lifecycle["state_revision"])
            owner = _OwnedMatch(match, lease, seats, revision, "active")

            def save_start() -> None:
                self._check_compatible_room(room_id, spec)
                self._write(game_id, owner, catalog.fingerprint())

            self._store.commit_started_game(
                room_id, game_id, str(directory), revision, expected_roster=spec.roster,
                save_record=save_start, token=token,
            )
        return {"game_id": game_id, "room_id": room_id, "profile": spec.profile, "state_revision": revision}

    async def start(
        self, room_id: str, spec: RoomStartSpec, first_player: str, starting_life: int | None,
        token: str,
    ) -> dict[str, Any]:
        if self._pack is None or self._closing:
            raise StoreConflict("The experimental native runtime is unavailable")
        task = asyncio.create_task(asyncio.to_thread(self._start, room_id, spec, first_player, starting_life, token))
        self._starts.add(task)
        task.add_done_callback(self._starts.discard)
        try:
            return await self._shielded(task)
        except (StoreForbidden, StoreNotFound):
            raise
        except (ImportError, OSError, RuntimeError, sqlite3.DatabaseError) as exc:
            raise GameActorUnavailable("The native match could not be created") from exc

    def _write(self, game_id: str, owner: _OwnedMatch, fingerprint: str) -> None:
        directory = self._directory(game_id)
        directory.mkdir(parents=True, exist_ok=True)
        record = {
            "version": _SAVE_VERSION, "game_id": game_id, "catalog": fingerprint, "seats": owner.seats,
            "revision": owner.revision, "status": owner.status, "pause_reason": owner.pause_reason,
            "snapshot": b64encode(owner.match._snapshot()).decode("ascii"),
            "receipts": {key: [digest, receipt.to_dict()] for key, (digest, receipt) in owner.receipts.items()},
        }
        with NamedTemporaryFile("wb", dir=directory, delete=False) as temporary:
            scratch = Path(temporary.name)
            try:
                temporary.write(_encode(record))
                temporary.flush()
                os.fsync(temporary.fileno())
            except BaseException:
                temporary.close()
                scratch.unlink(missing_ok=True)
                raise
        try:
            scratch.replace(directory / _SAVE_NAME)
        finally:
            scratch.unlink(missing_ok=True)

    @staticmethod
    def _capture(match: _Match, seat: int | None = None) -> dict[str, Any]:
        return json.loads(match.observe(seat))

    def _open(self, game_id: str) -> _OwnedMatch:
        row = self._store.game_row(game_id)
        directory = self._directory(game_id)
        if Path(row["record_path"]) != directory:
            raise GameActorUnavailable("The match does not bind this native save")
        lease = self._records.acquire_writer(game_id)
        try:
            catalog = self._load_catalog()
            save = directory / _SAVE_NAME
            if save.resolve() != save:
                raise GameActorUnavailable("The native save path changed")
            data = json.loads(save.read_bytes())
            if (data["version"] != _SAVE_VERSION or data["game_id"] != game_id
                    or data["catalog"] != catalog.fingerprint()):
                raise GameActorUnavailable("The native save needs its original game pack or codec")
            match = catalog.restore(b64decode(data["snapshot"], validate=True))
            capture = self._capture(match)
            lifecycle = capture["lifecycle"]
            revision = lifecycle["state_revision"]
            status = data["status"]
            if (revision != data["revision"] or row["state_revision"] > revision
                    or lifecycle["game_id"] != game_id
                    or tuple(data["seats"]) != tuple(capture["state"]["players"])
                    or status not in {"active", "paused", "complete", "aborted"}
                    or (status == "complete") != lifecycle["game_over"]):
                raise GameActorUnavailable("The native save and control plane describe different states")
            receipts = {key: (digest, CommandReceipt.from_dict(receipt))
                        for key, (digest, receipt) in data["receipts"].items()}
            owner = _OwnedMatch(match, lease, tuple(data["seats"]), revision, status, receipts, data["pause_reason"])
            self._sync_index(game_id, owner)
            if (row["state_revision"], row["status"]) != (owner.revision, owner.status):
                self._changed.add(game_id)
        except BaseException:
            lease.close()
            raise
        self._owners[game_id] = owner
        return owner

    def _sync_index(self, game_id: str, owner: _OwnedMatch) -> None:
        self._store.update_game_state(game_id, owner.revision, owner.status)

    def _evict(self, game_id: str) -> None:
        if (owner := self._owners.pop(game_id, None)) is not None:
            owner.lease.close()

    def _commit(self, game_id: str, owner: _OwnedMatch) -> None:
        try:
            self._write(game_id, owner, self._load_catalog().fingerprint())
            self._sync_index(game_id, owner)
            self._changed.add(game_id)
        except BaseException:
            # In-memory mutation may already have finished. Reacquire from the
            # last committed bytes before serving any new command or read.
            self._evict(game_id)
            raise

    def _membership(self, game_id: str, token: str, guest_id: str, seat: str | None) -> None:
        if self._store.authenticate(token)["guest_id"] != guest_id:
            raise StoreForbidden("The guest session is no longer available")
        member = self._store.game_membership(game_id, guest_id)
        if member["seat"] != seat or member["spectator"] != (seat is None):
            raise StoreForbidden("Game membership changed before admission")

    @staticmethod
    def _seat(owner: _OwnedMatch, seat: str | None) -> int | None:
        if seat is None:
            return None
        if seat not in owner.seats:
            raise StoreForbidden("The authenticated seat is outside this match")
        return owner.seats.index(seat)

    @staticmethod
    def _lifecycle(owner: _OwnedMatch, capture: dict[str, Any]) -> dict[str, Any]:
        lifecycle = capture["lifecycle"]
        return {
            **lifecycle, "status": owner.status,
            "pause_reason": {"kind": "administrative_stop", "label": owner.pause_reason}
            if owner.status == "paused" else None,
        }

    def _observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str,
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owners.get(game_id) or self._open(game_id)
        capture = self._capture(owner.match, self._seat(owner, seat))
        decision = capture["decision"] if owner.status == "active" else None
        if decision is not None and seat is not None:
            key = (seat, decision["id"], owner.revision)
            if owner.grant is None or owner.grant[:3] != key:
                owner.grant = (*key, secrets.token_urlsafe(32))
            decision["cap"] = owner.grant[3]
        packet_no = owner.cursors.get(cursor_key, 0) + 1
        owner.cursors[cursor_key] = packet_no
        state = capture["state"]
        return {
            "packet": {
                "v": PROTOCOL_VERSION, "mode": "full", "pkt": packet_no, "principal": capture["principal"],
                "view_revision": owner.revision, "base": None, "view": view_hash(state), "state": state,
                "decision": decision,
            },
            "lifecycle": self._lifecycle(owner, capture),
        }

    async def observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str, *, full: bool,
    ) -> dict[str, Any]:
        return await self._run(game_id, self._observe, game_id, token, guest_id, seat, cursor_key)

    def _activity(
        self, game_id: str, token: str, guest_id: str, seat: str | None,
        after: int, limit: int, newest: bool, before: int | None,
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owners.get(game_id) or self._open(game_id)
        return json.loads(owner.match.activity(self._seat(owner, seat), after, limit, newest, before))

    async def public_events(
        self, game_id: str, token: str, guest_id: str, seat: str | None, *,
        after: int, limit: int, newest: bool, before: int | None,
    ) -> dict[str, Any]:
        return await self._run(game_id, self._activity, game_id, token, guest_id, seat, after, limit, newest, before)

    def _submit(
        self, game_id: str, token: str, guest_id: str, seat: str, envelope: CommandEnvelope,
    ) -> CommandReceipt:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owners.get(game_id) or self._open(game_id)
        seat_id = self._seat(owner, seat)

        def reject(code: str, summary: str) -> CommandReceipt:
            return CommandReceipt(False, code, summary, game_id, envelope.command_id,
                                  envelope.decision_id, owner.revision, False)

        if envelope.protocol_version != PROTOCOL_VERSION or envelope.game_id != game_id:
            return reject("invalid_envelope", "The command does not identify this native match")
        try:
            digest = envelope.request_fingerprint()
        except (ValueError, TypeError, RecursionError):
            return reject("invalid_envelope", "Expected finite UTF-8 JSON command data")
        key = f"{seat}:{envelope.command_id}"
        if (prior := owner.receipts.get(key)) is not None:
            if prior[0] != digest:
                return reject("idempotency_conflict", "The command ID was used for another request")
            return replace(prior[1], replayed=True)
        if owner.status != "active":
            return reject("game_paused" if owner.status == "paused" else "game_inactive", "The match is not active")
        if envelope.expected_view_revision != owner.revision:
            return reject("stale_view", "The projected view revision is stale")
        grant = owner.grant
        if (grant is None or grant[0] != seat
                or not envelope.capability.isascii() or not secrets.compare_digest(grant[3], envelope.capability)):
            return reject("unauthorized_capability", "The capability is unknown, stale or unauthorized")
        if (envelope.decision_id, envelope.expected_view_revision) != grant[1:3]:
            return reject("stale_decision", "The decision is no longer current")
        if not envelope.action_id.isascii() or not envelope.action_id.isdecimal() or len(envelope.action_id) > 10:
            return reject("stale_action", "The action is not in the current native catalog")
        offer = int(envelope.action_id)
        if envelope.action_id != str(offer) or offer >= 1 << 32:
            return reject("stale_action", "The action is not in the current native catalog")
        assert seat_id is not None
        try:
            native = json.loads(owner.match.submit(seat_id, _encode({
                "expected_revision": envelope.expected_view_revision, "decision_id": int(envelope.decision_id),
                "offer_id": offer, "choices": envelope.choices,
            })))
            accepted = native["ok"]
        except BaseException:
            self._evict(game_id)
            raise
        if not accepted:
            code = {
                "stale_revision": "stale_view", "stale_decision": "stale_decision",
                "foreign_pilot": "unauthorized_capability", "unknown_offer": "stale_action",
                "invalid_selection": "invalid_choices", "unsupported_capability": "unsupported_capability",
                "terminal_game": "game_inactive",
            }.get(native["code"], "action_rejected")
            return reject(code, "The native rules did not accept this response")
        try:
            owner.revision = native["revision"]
            owner.status = native["status"]
            owner.grant = None
            receipt = CommandReceipt(True, "accepted", "Accepted native action", game_id, envelope.command_id,
                                     envelope.decision_id, owner.revision, True, tuple(native["event_ids"]))
            owner.receipts[key] = digest, receipt
            self._commit(game_id, owner)
        except BaseException:
            self._evict(game_id)
            raise
        return receipt

    async def submit(
        self, game_id: str, token: str, guest_id: str, seat: str, envelope: CommandEnvelope,
    ) -> CommandReceipt:
        return await self._run(game_id, self._submit, game_id, token, guest_id, seat, envelope)

    def _change_lifecycle(
        self, game_id: str, status: str, reason: str | None, admit: Callable[[dict[str, Any]], object],
    ) -> dict[str, Any]:
        owner = self._owners.get(game_id) or self._open(game_id)
        capture = self._capture(owner.match)
        admit(self._lifecycle(owner, capture))
        if owner.status == status:
            return {**self._lifecycle(owner, capture), "changed": False}
        if owner.status not in {"active", "paused"} or (status == "active" and owner.status != "paused"):
            raise GameLifecycleConflict("This native match cannot change to the requested lifecycle")
        owner.status = status
        owner.pause_reason = reason
        owner.grant = None
        self._commit(game_id, owner)
        return {**self._lifecycle(owner, capture), "changed": True}

    async def change_lifecycle(
        self, game_id: str, status: str, reason: str | None, admit: Callable[[dict[str, Any]], object],
    ) -> dict[str, Any]:
        return await self._run(game_id, self._change_lifecycle, game_id, status, reason, admit)

    async def drop_cursor(self, game_id: str, cursor_key: str) -> None:
        async with self._locks.setdefault(game_id, asyncio.Lock()):
            if (owner := self._owners.get(game_id)) is not None:
                owner.cursors.pop(cursor_key, None)

    @staticmethod
    async def _shielded[T](task: asyncio.Task[T]) -> T:
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            await asyncio.gather(task, return_exceptions=True)
            raise

    async def _run[T](self, game_id: str, worker: Callable[..., T], *args: Any) -> T:
        if game_id not in self:
            raise StoreNotFound("Native match not found")
        async with self._locks.setdefault(game_id, asyncio.Lock()):
            if self._closing:
                raise GameActorUnavailable("The native game owner is closing")
            async def run() -> T:
                result = await asyncio.to_thread(worker, *args)
                if game_id in self._changed:
                    self._changed.discard(game_id)
                    self._notify(game_id)
                return result

            task = asyncio.create_task(run())
            try:
                return await self._shielded(task)
            except (StoreForbidden, StoreNotFound):
                raise
            except (ImportError, KeyError, ValueError, GameWriterBusy, OSError, RuntimeError, sqlite3.DatabaseError) as exc:
                if isinstance(exc, (GameActorUnavailable, GameLifecycleConflict)):
                    raise
                raise GameActorUnavailable("The native match could not recover its saved position") from exc

    async def close(self) -> None:
        self._closing = True
        await asyncio.gather(*self._starts, return_exceptions=True)
        for game_id, lock in self._locks.items():
            async with lock:
                self._evict(game_id)
