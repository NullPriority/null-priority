"""Serialized owner for explicitly started native matches and their private saves."""

from __future__ import annotations

import asyncio
from base64 import b64decode, b64encode
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
from tempfile import NamedTemporaryFile
from threading import Lock
from time import perf_counter
from typing import Any, BinaryIO, Protocol
from uuid import uuid4

from quorune.carddb import CardDatabase
from quorune.deck import CommanderDeckInventory, DeckDefinition
from quorune.persistence import DirectoryGamePersistence, GAME_ID_RE, GameWriterBusy
from quorune.priority_hold_sync import PriorityPolicyConflict
from quorune.protocol import PROTOCOL_VERSION, view_hash
from quorune.runtime import GameActorUnavailable, GameLifecycleConflict
from quorune.service import CommandEnvelope, CommandReceipt

from .codex_seat_config import LOCAL_AI_MODEL
from .local_ai import _local_assignments
from .native_game_control import MatchNotifications, NativePilotSchedule, PilotProgress
from .practice import lesson_for_room
from .room_rules import BROWSER_REVIEW_PROFILE
from .spectator_delay import room_delay_seconds
from .store import RoomStartSpec, ServerStore, StoreConflict, StoreForbidden, StoreNotFound


_GAME_PREFIX = "native_"
_SAVE_NAME = "native-match.json"
_SAVE_VERSION = 1
_PILOT_VERSION = "bounded-tactics-v2"
_CURRENT_PILOT_VERSION = "bounded-tactics-v3"


class _Match(Protocol):
    def observe(self, seat: int | None = None, include_events: bool = False) -> bytes: ...
    def activity(self, seat: int | None, after: int, limit: int, newest: bool, before: int | None) -> bytes: ...
    def submit(self, seat: int, data: bytes) -> bytes: ...
    def quote_payment(self, seat: int, data: bytes) -> bytes: ...
    def _snapshot(self) -> bytes: ...
    def _snapshot_bundle(self) -> tuple[bytes, bytes | None]: ...
    def _configure_pilot(self, seat: int, seed: int, version: str, config_epoch: int) -> None: ...
    def _pilot_step(self) -> bytes: ...
    def _priority_holds(self, seat: int, seats: list[str], settings: bytes | None, legacy_nonce: str) -> bytes: ...


class _Catalog(Protocol):
    def fingerprint(self) -> str: ...
    def profile(self) -> str: ...
    def schema_version(self) -> int: ...
    def supports_priority_controls(self) -> bool: ...
    def card_snapshot(self) -> tuple[str, str]: ...
    def create(self, setup: bytes) -> _Match: ...
    def restore(self, snapshot: bytes) -> _Match: ...
    def _restore_bundle(
        self, snapshot: bytes, companion: bytes | None, configurations: list[tuple[int, str, int]],
    ) -> tuple[_Match, bool]: ...


@dataclass(slots=True)
class _OwnedMatch:
    match: _Match
    lease: BinaryIO
    seats: tuple[str, ...]
    revision: int
    status: str
    receipts: dict[str, tuple[str, CommandReceipt]] = field(default_factory=dict)
    pause_reason: str | None = None
    pause_kind: str = "administrative_stop"
    local_ai: tuple[str, ...] = ()
    pilot_version: str = _PILOT_VERSION
    pilot_recovery_required: bool = False
    last_persistence_seconds: float | None = None
    grant: tuple[str, str, int, str] | None = field(default=None, repr=False)
    cursors: dict[str, int] = field(default_factory=dict)


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


class _PriorityInputError(ValueError):
    """The scoped native settings parser rejected a request."""


class NativeGames:
    """Keep native ownership, durable receipts and control-plane indexing in one queue."""

    def __init__(
        self, pack: Path | None, records: DirectoryGamePersistence, database: CardDatabase,
        store: ServerStore, hub: MatchNotifications,
    ) -> None:
        self._pack = pack
        self._records = records
        self._root = records.root / ".native-games"
        self._database = database
        self._store = store
        self._hub = hub
        self._pilots = NativePilotSchedule(hub, self._advance_local_ai)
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

    @staticmethod
    def _require_review_profile(catalog: _Catalog) -> None:
        if catalog.profile() != BROWSER_REVIEW_PROFILE:
            raise StoreConflict("The native pack is outside the browser's verified review profile")

    def _verify_catalog_snapshot(self, catalog: _Catalog) -> None:
        self._require_review_profile(catalog)
        metadata = self._database.metadata()
        if catalog.card_snapshot() != (metadata.get("oracle_source_sha256"), metadata.get("rulings_source_sha256")):
            raise StoreConflict("The pinned native pack requires its original card snapshot")

    async def profile_available(self) -> bool:
        if self._pack is None or self._closing:
            return False

        def verify() -> None:
            self._verify_catalog_snapshot(self._load_catalog())

        try:
            await asyncio.to_thread(verify)
        except (ImportError, OSError, RuntimeError, StoreConflict, sqlite3.DatabaseError):
            return False
        return True

    @property
    def priority_controls_available(self) -> bool:
        catalog = self._catalog
        return catalog is not None and catalog.supports_priority_controls()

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

    def _check_compatible_room(self, room_id: str, spec: RoomStartSpec) -> dict[str, tuple[int, str]]:
        if spec.codex_seats or spec.campaign_id or len(spec.decks) not in {2, 4}:
            raise StoreConflict("The native profile requires an ordinary duel or four-player room")
        local_ai = _local_assignments(self._store, room_id=room_id)
        with self._store._connection() as connection:
            if room_delay_seconds(connection, room_id) is not None:
                raise StoreConflict("The native table does not support a delayed spectator room")
            assigned = connection.execute(
                "SELECT seat, model FROM room_codex_seats WHERE room_id=?", (room_id,),
            )
            if any(row["model"] != LOCAL_AI_MODEL or row["seat"] not in local_ai for row in assigned):
                raise StoreConflict("Native tables support human players and assigned Local AI seats")
        if lesson_for_room(self._store, room_id=room_id):
            raise StoreConflict("Guided practice uses the reference runtime")
        return local_ai

    @staticmethod
    def _pilot_configs(
        game_id: str, seats: tuple[str, ...], preset: str, assignments: dict[str, tuple[int, str]],
    ) -> list[tuple[int, str, int]]:
        result = []
        for label, (_, occupant) in assignments.items():
            scope = _encode([game_id, label, preset, occupant])
            epoch = int.from_bytes(sha256(scope).digest()[:8], "little")
            result.append((seats.index(label), preset, epoch))
        return result

    def _configure_pilots(
        self, game_id: str, owner: _OwnedMatch, assignments: dict[str, tuple[int, str]],
    ) -> None:
        seed = int.from_bytes(sha256(game_id.encode("ascii")).digest()[:8], "little")
        for seat, preset, epoch in self._pilot_configs(game_id, owner.seats, owner.pilot_version, assignments):
            owner.match._configure_pilot(seat, seed, preset, epoch)

    def _start(
        self, room_id: str, spec: RoomStartSpec, first_player: str, starting_life: int | None,
        token: str, priority_controls: bool,
    ) -> tuple[dict[str, Any], bool]:
        local_ai = self._check_compatible_room(room_id, spec)
        catalog = self._load_catalog()
        self._verify_catalog_snapshot(catalog)
        if priority_controls and not catalog.supports_priority_controls():
            raise StoreConflict("Native priority controls are unavailable for this verified profile")
        seats = tuple(spec.decks)
        players = [self._setup_seat(seat, spec.decks[seat]) for seat in seats]
        game_id = _GAME_PREFIX + uuid4().hex
        setup = {
            "game_id": game_id, "seed": spec.seed, "players": players,
            "first_player": seats.index(first_player),
            "config": {
                **({"starting_life": starting_life} if starting_life is not None else {}),
                **({"priority_controls": True} if priority_controls else {}),
            },
        }
        try:
            match = catalog.create(_encode(setup))
        except RuntimeError as exc:
            raise StoreConflict("The native rules profile cannot start one or more of the submitted decks.") from exc
        directory = self._directory(game_id)
        with self._records.acquire_writer(game_id) as lease:
            capture = self._capture(match)
            lifecycle = capture["lifecycle"]
            revision = int(lifecycle["state_revision"])
            owner = _OwnedMatch(
                match, lease, seats, revision, "active", local_ai=tuple(local_ai),
                pilot_version=_CURRENT_PILOT_VERSION if priority_controls or catalog.schema_version() >= 3 else _PILOT_VERSION,
            )
            self._configure_pilots(game_id, owner, local_ai)

            def save_start() -> None:
                if self._check_compatible_room(room_id, spec) != local_ai:
                    raise StoreConflict("The Local AI assignments changed while starting")
                self._write(game_id, owner, catalog.fingerprint())

            self._store.commit_started_game(
                room_id, game_id, str(directory), revision, expected_roster=spec.roster,
                save_record=save_start, token=token,
            )
        return {"game_id": game_id, "room_id": room_id, "profile": spec.profile, "state_revision": revision}, bool(local_ai)

    async def start(
        self, room_id: str, spec: RoomStartSpec, first_player: str, starting_life: int | None,
        token: str, *, priority_controls: bool = False,
    ) -> dict[str, Any]:
        if self._pack is None or self._closing:
            raise StoreConflict("The experimental native runtime is unavailable")

        async def run_start() -> dict[str, Any]:
            result, has_pilot = await asyncio.to_thread(
                self._start, room_id, spec, first_player, starting_life, token, priority_controls,
            )
            if has_pilot:
                self._pilots.ensure(result["game_id"])
            return result

        task = asyncio.create_task(run_start())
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
        if owner.local_ai and not owner.pilot_recovery_required:
            snapshot, companion = owner.match._snapshot_bundle()
            if companion is None:
                raise GameActorUnavailable("The native Local AI companion is missing")
        else:
            snapshot, companion = owner.match._snapshot(), None
        record = {
            "version": _SAVE_VERSION, "game_id": game_id, "catalog": fingerprint, "seats": owner.seats,
            "revision": owner.revision, "status": owner.status, "pause_reason": owner.pause_reason,
            "pause_kind": owner.pause_kind, "local_ai": owner.local_ai, "pilot_version": owner.pilot_version,
            "snapshot": b64encode(snapshot).decode("ascii"),
            **({"policy_checkpoint": b64encode(companion).decode("ascii")} if companion is not None else {}),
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
            self._require_review_profile(catalog)
            save = directory / _SAVE_NAME
            if save.resolve() != save:
                raise GameActorUnavailable("The native save path changed")
            data = json.loads(save.read_bytes())
            if (data["version"] != _SAVE_VERSION or data["game_id"] != game_id
                    or data["catalog"] != catalog.fingerprint()):
                raise GameActorUnavailable("The native save needs its original game pack or codec")
            snapshot = b64decode(data["snapshot"], validate=True)
            seats = tuple(data["seats"])
            local_ai = tuple(data.get("local_ai", ()))
            preset = data.get("pilot_version", _PILOT_VERSION)
            active_saved = data["status"] in {"active", "paused"}
            assignments = _local_assignments(self._store, game_id) if active_saved else {}
            if active_saved and local_ai != tuple(assignments):
                raise GameActorUnavailable("The native Local AI assignments differ from the saved match")
            pilot_recovery = False
            if local_ai and active_saved:
                configurations = self._pilot_configs(game_id, seats, preset, assignments)
                try:
                    companion = b64decode(data["policy_checkpoint"], validate=True)
                except (KeyError, TypeError, ValueError):
                    companion = None
                match, ready = catalog._restore_bundle(snapshot, companion, configurations)
                pilot_recovery = not ready
            else:
                match = catalog.restore(snapshot)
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
            owner = _OwnedMatch(
                match, lease, seats, revision, status, receipts, data["pause_reason"],
                pause_kind=data.get("pause_kind", "administrative_stop"), local_ai=local_ai,
                pilot_version=preset, pilot_recovery_required=pilot_recovery,
            )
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
        started = perf_counter()
        try:
            self._write(game_id, owner, self._load_catalog().fingerprint())
            self._sync_index(game_id, owner)
            owner.last_persistence_seconds = round(perf_counter() - started, 6)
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
            # The native app owner records one accepted decision per revision.
            # Native rejected submissions leave revision and journals unchanged.
            "commands": owner.revision,
            "decisions": owner.revision,
            "events": capture["state"]["event"],
            "native_pilot_recovery_required": owner.pilot_recovery_required,
            "persistence": {
                "pending": False,
                "pending_seconds": None,
                "last_total_seconds": owner.last_persistence_seconds,
                "last_authoritative_seconds": owner.last_persistence_seconds,
                "last_derived_review_seconds": None,
            },
            "pause_reason": {"kind": owner.pause_kind, "label": owner.pause_reason}
            if owner.status == "paused" else None,
        }

    def _observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str,
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owners.get(game_id) or self._open(game_id)
        capture = json.loads(owner.match.observe(self._seat(owner, seat), True))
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
                "decision": decision, "events": capture["events"],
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

    def _priority_holds(
        self, game_id: str, token: str, guest_id: str, seat: str,
        settings: dict[str, Any] | None, admit: Callable[[], None],
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        admit()
        owner = self._owners.get(game_id) or self._open(game_id)
        if owner.status in {"aborted", "complete"}:
            raise GameLifecycleConflict("This seat cannot change priority settings now")
        seat_index = self._seat(owner, seat)
        assert seat_index is not None
        try:
            reply = json.loads(owner.match._priority_holds(
                seat_index, list(owner.seats), _encode(settings) if settings is not None else None,
                uuid4().hex if settings is not None and "policy" not in settings else "",
            ))
            accepted = reply["ok"]
            if accepted and reply["changed"]:
                self._commit(game_id, owner)
        except BaseException:
            if settings is not None:
                self._evict(game_id)
            raise
        if accepted:
            return reply["receipt"]
        code = reply["code"]
        if code == "stale_revision":
            raise PriorityPolicyConflict("Priority settings changed. Review the current match settings and retry.")
        if code in {"foreign_pilot", "terminal_game", "illegal_action", "priority_controls_unavailable"}:
            raise GameLifecycleConflict("This seat cannot use priority settings now")
        if code == "invalid_selection":
            raise _PriorityInputError("Priority settings are outside the admitted native controls")
        raise GameActorUnavailable("The native priority settings are unavailable")

    async def priority_holds(
        self, game_id: str, token: str, guest_id: str, seat: str, *,
        settings: dict[str, Any] | None, admit: Callable[[], None],
    ) -> dict[str, Any]:
        return await self._run(game_id, self._priority_holds, game_id, token, guest_id, seat, settings, admit)

    @staticmethod
    def _grant_error(owner: _OwnedMatch, seat: str, revision: int, decision: str, capability: str) -> str | None:
        if revision != owner.revision:
            return "stale_view"
        grant = owner.grant
        if (grant is None or grant[0] != seat
                or not capability.isascii() or not secrets.compare_digest(grant[3], capability)):
            return "unauthorized_capability"
        if (decision, revision) != grant[1:3]:
            return "stale_decision"
        return None

    @staticmethod
    def _offer_index(action_id: str) -> int | None:
        if not action_id.isascii() or not action_id.isdecimal() or len(action_id) > 10:
            return None
        index = int(action_id)
        return index if action_id == str(index) and index < 1 << 32 else None

    def _quote_payment(
        self, game_id: str, token: str, guest_id: str, seat: str, revision: int,
        decision: str, action: str, capability: str, choices: dict[str, Any],
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owners.get(game_id) or self._open(game_id)
        if owner.status != "active":
            return {"ok": False, "code": "game_inactive"}
        if (error := self._grant_error(owner, seat, revision, decision, capability)) is not None:
            return {"ok": False, "code": error}
        offer = self._offer_index(action)
        if offer is None:
            return {"ok": False, "code": "stale_action"}
        seat_id = self._seat(owner, seat)
        assert seat_id is not None
        return json.loads(owner.match.quote_payment(seat_id, _encode({
            "expected_revision": revision, "decision_id": int(decision), "offer_id": offer, "choices": choices,
        })))

    async def quote_payment(
        self, game_id: str, token: str, guest_id: str, seat: str, *,
        revision: int, decision: str, action: str, capability: str, choices: dict[str, Any],
    ) -> dict[str, Any]:
        return await self._run(
            game_id, self._quote_payment, game_id, token, guest_id, seat, revision, decision, action, capability, choices,
        )

    def _pilot_step(self, game_id: str) -> PilotProgress:
        owner = self._owners.get(game_id) or self._open(game_id)
        if not owner.local_ai or owner.pilot_recovery_required or owner.status in {"complete", "aborted"}:
            return "closed"
        if owner.status != "active":
            return "waiting"
        try:
            step = json.loads(owner.match._pilot_step())
            if not step["ok"]:
                owner.status = "paused"
                owner.pause_kind = "native_pilot_stop"
                owner.pause_reason = "Native Local AI paused at a decision it could not complete."
                owner.grant = None
                self._commit(game_id, owner)
                return "waiting"
            if not step["advanced"]:
                return "waiting"
            owner.revision = step["revision"]
            owner.status = step["status"]
            owner.grant = None
            self._commit(game_id, owner)
        except BaseException:
            self._evict(game_id)
            raise
        return "advanced"

    async def _advance_local_ai(self, game_id: str) -> PilotProgress:
        try:
            return await self._run(game_id, self._pilot_step, game_id)
        except StoreNotFound:
            return "closed"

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
        if (error := self._grant_error(owner, seat, envelope.expected_view_revision,
                                      envelope.decision_id, envelope.capability)) is not None:
            summary = {
                "stale_view": "The projected view revision is stale",
                "unauthorized_capability": "The capability is unknown, stale or unauthorized",
                "stale_decision": "The decision is no longer current",
            }
            return reject(error, summary[error])
        offer = self._offer_index(envelope.action_id)
        if offer is None:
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
        if status == "active" and (owner.pause_kind != "administrative_stop" or owner.pilot_recovery_required):
            raise GameLifecycleConflict("The native Local AI needs support to resume this decision")
        owner.status = status
        owner.pause_reason = reason
        owner.pause_kind = "administrative_stop"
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
            # A second transport cancellation still cannot release the owner
            # while its admitted worker writes the native checkpoint.
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
            if not task.cancelled():
                task.exception()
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
                    self._hub.notify(game_id)
                if ((owner := self._owners.get(game_id)) is not None and owner.local_ai
                        and not owner.pilot_recovery_required and owner.status == "active"):
                    self._pilots.ensure(game_id)
                return result

            task = asyncio.create_task(run())
            try:
                return await self._shielded(task)
            except (StoreForbidden, StoreNotFound, PriorityPolicyConflict, _PriorityInputError):
                raise
            except (ImportError, KeyError, ValueError, GameWriterBusy, OSError, RuntimeError, sqlite3.DatabaseError) as exc:
                if isinstance(exc, (GameActorUnavailable, GameLifecycleConflict)):
                    raise
                raise GameActorUnavailable("The native match could not recover its saved position") from exc

    async def close(self) -> None:
        self._closing = True
        await asyncio.gather(*self._starts, return_exceptions=True)
        await self._pilots.close()
        for game_id, lock in self._locks.items():
            async with lock:
                self._evict(game_id)
