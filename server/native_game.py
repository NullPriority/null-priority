"""Serialized owner for explicitly started native matches and their private saves."""

from __future__ import annotations

import asyncio
from base64 import b64decode, b64encode
from collections import OrderedDict
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import perf_counter
from typing import Any, BinaryIO, Protocol
from uuid import uuid4

from quorune.carddb import CardDatabase
from quorune.deck import CommanderDeckInventory, DeckDefinition
from quorune.native_rules import native as projection_runtime
from quorune.persistence import DirectoryGamePersistence, GAME_ID_RE, GameWriterBusy
from quorune.priority_hold_sync import PriorityPolicyConflict
from quorune.protocol import PROTOCOL_VERSION, view_hash
from quorune.runtime import GameActorUnavailable, GameLifecycleConflict
from quorune.service import CommandEnvelope, CommandReceipt

from .codex_seat_config import LOCAL_AI_MODEL
from .local_ai import _local_assignments
from .native_catalog_archive import CatalogIdentity, CatalogPin, NativeCatalogArchive
from .native_game_control import MatchNotifications, NativePilotSchedule, PilotProgress
from .native_game_history import (
    HistorySource, NativeBoundary, NativeCheckpointPrefix, NativeHistoryIndex, SAVE_NAME, atomic_bytes,
    checkpoint_hashes, decode_checkpoint_pair, decode_json_object, paired_checkpoint, policy_wire_revision,
    read_prefix, read_record, read_tape_head, resolve_save_file, rewind_rows, scheduler_policy_revision,
    validate_wire_index, verify_checkpoint_scope,
)
from .native_rewind_tape import AcceptedStep, NativeRewindTape, TapeHead
from .practice import lesson_for_room
from .room_rules import BROWSER_REVIEW_PROFILE
from .spectator_delay import room_delay_seconds
from .store import RoomStartSpec, ServerStore, StoreConflict, StoreForbidden, StoreNotFound


_GAME_PREFIX = "native_"
_SAVE_NAME = SAVE_NAME
_SAVE_VERSION = 1
_SUPPORTED_ROOM_PROFILES = frozenset({"commander_duel", "commander_multiplayer"})
_MATCH_STATUSES = frozenset({"active", "paused", "complete", "aborted"})
_LIFECYCLE_TARGETS = frozenset({"active", "paused", "aborted"})
_PILOT_VERSION = "bounded-tactics-v2"
_CURRENT_PILOT_VERSION = "bounded-tactics-v3"
_CONTINUATION_PILOT_VERSION = "bounded-context-v4"
_PRIVATE_CHOICE_PILOT_VERSION = "bounded-continuations-v5"
_COMBINATION_PILOT_VERSION = "bounded-combinations-v6"
_ARCHIVED_CATALOG_CACHE = 8
_CHECKPOINT_INTERVAL = 12
_MAX_U32 = (1 << 32) - 1
_ATTACK_AIM_RE = re.compile(r"^aim:(0|[1-9]\d*):(0|[1-9]\d*):(planeswalker|battle)$")
_LIBRARY_PARTITION_PAIRS = (
    ("surveil_top", "surveil_graveyard"),
    ("explore_top", "explore_graveyard"),
)
_ORDERED_NATIVE_SLOTS = frozenset({
    "mana_sources", "trigger_order", "bottom_order", "bottom",
    "surveil_top", "replacement", "choose_cards_apnap",
})
_PUBLIC_FACE_DOWN_KEYS = frozenset({
    "id", "owner", "ctl", "tap", "fd", "face_down", "phased_out", "protect",
    "t", "k", "p", "q", "ctr", "dmg", "at", "paired_with", "foretold", "tok",
})
_ZONE_CARD_LIST_KEYS = ("bf", "gy", "ex", "exile", "cmd", "hand", "known_hand", "known_top")


class _Match(Protocol):
    def observe(self, seat: int | None = None, include_events: bool = False, principal: str | None = None) -> bytes: ...
    def _observe_transport(self, seat: int | None, cursor: object | None, timeline: str | None,
                           principal: str | None = None, rebind: bool = False) -> tuple[bytes, object]: ...
    def activity(self, seat: int | None, after: int, limit: int, newest: bool, before: int | None) -> bytes: ...
    def _submit_authorized(self, seat: int, principal: str, capability: str, data: bytes) -> tuple[bytes, bytes | None]: ...
    def _quote_authorized(self, seat: int, principal: str, capability: str, data: bytes) -> bytes: ...
    def _invalidate_capabilities(self) -> None: ...
    def _snapshot_record(self, include_pilots: bool) -> tuple[bytes, bytes | None, bytes]: ...
    def _fork_timeline(self, epoch: int) -> None: ...
    def _configure_pilot(self, seat: int, seed: int, version: str, config_epoch: int) -> None: ...
    def _pilot_step_recorded(self) -> tuple[bytes, bytes | None]: ...
    def _priority_holds_recorded(self, seat: int, seats: list[str], settings: bytes | None, legacy_nonce: str) -> tuple[bytes, bytes | None]: ...
    def _replay_recorded(self, input: bytes) -> None: ...


class _Catalog(Protocol):
    def fingerprint(self) -> str: ...
    def profile(self) -> str: ...
    def schema_version(self) -> int: ...
    def _archive_identity(self) -> bytes: ...
    def supports_priority_controls(self) -> bool: ...
    def card_snapshot(self) -> tuple[str, str]: ...
    def create(self, setup: bytes) -> _Match: ...
    def restore(self, snapshot: bytes) -> _Match: ...
    def _restore_bundle(
        self, snapshot: bytes, companion: bytes | None, configurations: list[tuple[int, str, int]],
    ) -> tuple[_Match, bool]: ...


@dataclass(slots=True)
class _MotionCursor:
    guest_id: str
    seat: str | None
    timeline: str | None
    principal: str
    revision: int
    state: dict[str, Any]
    view_hash: str
    boundary: object


@dataclass(slots=True)
class _OwnedMatch:
    match: _Match
    lease: BinaryIO
    seats: tuple[str, ...]
    revision: int
    status: str
    catalog_pin: CatalogPin
    receipts: dict[str, tuple[str, CommandReceipt]] = field(default_factory=dict)
    pause_reason: str | None = None
    pause_kind: str = "administrative_stop"
    local_ai: tuple[str, ...] = ()
    pilot_version: str = _PILOT_VERSION
    pilot_recovery_required: bool = False
    timeline: str | None = None
    history: tuple[NativeBoundary, ...] = ()
    saved_revision: int | None = None
    saved_boundary: dict[str, Any] | None = None
    tape_head: TapeHead | None = None
    tape_origin: str | None = None
    history_parent: dict[str, Any] | None = None
    last_persistence_seconds: float | None = None
    cursors: dict[str, int] = field(default_factory=dict)
    motion_cursors: dict[str, _MotionCursor] = field(default_factory=dict)


def _encode(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _is_valid_attack_aim(value: object) -> bool:
    if type(value) is not str:
        return False
    match = _ATTACK_AIM_RE.fullmatch(value)
    if match is None:
        return False
    return int(match.group(2)) <= _MAX_U32


def _aim_role_suffix(value: str) -> str | None:
    match = _ATTACK_AIM_RE.fullmatch(value)
    if match is None or int(match.group(2)) > _MAX_U32:
        return None
    return "Planeswalker" if match.group(3) == "planeswalker" else "Battle"


def _is_face_down_card(card: Mapping[str, Any]) -> bool:
    fd = card.get("fd")
    return fd == 1 or fd is True or card.get("face_down") is True


def _redact_face_down_card(card: dict[str, Any], seat: str | None) -> tuple[dict[str, Any], bool]:
    if not _is_face_down_card(card):
        return card, False
    # Spectators and non-controllers/non-owners (and explicit "?" placeholders)
    # must never receive hidden identity fields.
    authorized = (
        seat is not None
        and (card.get("ctl") == seat or card.get("owner") == seat)
        and card.get("n") != "?"
        and card.get("name") != "?"
    )
    if authorized:
        return card, False
    safe = {k: v for k, v in card.items() if k in _PUBLIC_FACE_DOWN_KEYS}
    if card.get("n") == "?" or card.get("name") == "?":
        safe["n"] = "?"
    return safe, True


def _is_player_eliminated(pdata: Mapping[str, Any]) -> bool:
    in_game = pdata.get("in")
    return in_game == 0 or in_game is False or pdata.get("eliminated") is True


def _sanitize_observation_state(
    state: dict[str, Any],
    seat: str | None,
) -> tuple[dict[str, Any], set[str], dict[str, Mapping[str, Any]]]:
    hidden_refs: set[str] = set()
    cards_by_ref: dict[str, Mapping[str, Any]] = {}
    players = state.get("players")
    effective_seat = seat
    if isinstance(players, dict):
        own_data = players.get(seat) if seat is not None else None
        if isinstance(own_data, Mapping) and _is_player_eliminated(own_data):
            effective_seat = None
        valid_seats = set(players)
        for player_label, pdata in players.items():
            if not isinstance(pdata, dict):
                continue
            # Strict seat isolation: foreign and eliminated hands are never projected.
            if player_label != effective_seat or _is_player_eliminated(pdata):
                pdata.pop("hand", None)
            for zone_key in _ZONE_CARD_LIST_KEYS:
                cards = pdata.get(zone_key)
                if not isinstance(cards, list):
                    continue
                sanitized_zone: list[Any] = []
                for card in cards:
                    if isinstance(card, dict):
                        if zone_key == "bf" and "protect" in card and card["protect"] not in valid_seats:
                            card.pop("protect", None)
                        card, redacted = _redact_face_down_card(card, effective_seat)
                        ref = card.get("id")
                        if type(ref) is str and ref:
                            cards_by_ref[ref] = card
                            if redacted:
                                hidden_refs.add(ref)
                    sanitized_zone.append(card)
                pdata[zone_key] = sanitized_zone
    stack = state.get("stack")
    if isinstance(stack, list):
        for item in stack:
            if not isinstance(item, dict):
                continue
            if _is_face_down_card(item) or item.get("n") == "?":
                if effective_seat is None or item.get("ctl") != effective_seat or item.get("n") == "?":
                    for hidden_key in ("n", "name", "cid", "printing", "notes", "trace"):
                        item.pop(hidden_key, None)
                    item["label"] = "Face-down spell"
    return state, hidden_refs, cards_by_ref


def _sanitize_decision(
    decision: Any,
    seat: str | None,
    hidden_refs: set[str],
    cards_by_ref: dict[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(decision, dict):
        return None
    # Strict seat isolation: spectators and foreign seats never receive an active decision.
    if seat is None or decision.get("actor") != seat:
        return None
    actions = decision.get("legal_actions")
    if not isinstance(actions, list):
        return decision
    for action in actions:
        if not isinstance(action, dict):
            continue
        form = action.get("form")
        if not isinstance(form, dict):
            continue
        fields = form.get("fields")
        if not isinstance(fields, list):
            continue
        for field in fields:
            if not isinstance(field, dict):
                continue
            fname = field.get("name")
            if type(fname) is str and fname in _ORDERED_NATIVE_SLOTS and field.get("ordered") is not True:
                field["ordered"] = True
            if field.get("control") == "targets" and isinstance(field.get("schema"), dict):
                schema = field["schema"]
                mode_count = schema.get("mode_count")
                if type(mode_count) is int and mode_count > 1:
                    schema.setdefault("min_modes", mode_count)
                    schema.setdefault("max_modes", mode_count)
            options = field.get("options")
            if not isinstance(options, list):
                continue
            for opt in options:
                if not isinstance(opt, dict):
                    continue
                val = opt.get("value")
                if type(val) is str:
                    if val in hidden_refs:
                        card = cards_by_ref.get(val)
                        opt["label"] = "Foretold card" if card and card.get("foretold") else "Face-down card"
                    elif val.startswith("aim:"):
                        role = _aim_role_suffix(val)
                        raw_label = opt.get("label")
                        if role is not None and (type(raw_label) is not str or not raw_label.strip() or raw_label == val):
                            opt["label"] = f"Attack as {role}"
    return decision


def _validate_choice_domain_invariants(choices: object) -> str | None:
    if not isinstance(choices, dict):
        return "Command choices must be a JSON object"
    for key, value in choices.items():
        if type(key) is not str or not key:
            return "Command choice keys must be nonempty strings"
        if isinstance(value, list):
            for entry in value:
                if type(entry) is str and entry.startswith("aim:") and not _is_valid_attack_aim(entry):
                    return "Invalid dual-role attack aim option"
    for top_key, grave_key in _LIBRARY_PARTITION_PAIRS:
        if top_key in choices and grave_key in choices:
            top = choices[top_key]
            grave = choices[grave_key]
            if not isinstance(top, list) or not isinstance(grave, list):
                return "Library partition slots must be lists of card references"
            if any(type(ref) is not str or not ref for ref in (*top, *grave)):
                return "Library partition entries must be nonempty strings"
            if len(set(top)) != len(top) or len(set(grave)) != len(grave):
                return "Library partition cannot assign a card more than once"
            if set(top) & set(grave):
                return "Library partition cannot place the same card on top and in the graveyard"
    return None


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
        self._history_index = NativeHistoryIndex(self._root)
        self._database = database
        self._store = store
        self._hub = hub
        self._pilots = NativePilotSchedule(hub, self._advance_local_ai)
        self._catalog: _Catalog | None = None
        self._catalog_bytes: bytes | None = None
        self._catalog_archive = NativeCatalogArchive(records.root)
        self._archived_catalogs: OrderedDict[str, tuple[_Catalog, CatalogPin]] = OrderedDict()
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

    def _load_catalog_locked(self) -> _Catalog:
        if self._catalog is None:
            if self._pack is None:
                raise GameActorUnavailable("The native match requires its pinned game pack")
            raw = self._pack.read_bytes()
            self._catalog, _ = self._verify_pack(raw)
            self._catalog_bytes = raw
        return self._catalog

    def _load_catalog(self) -> _Catalog:
        with self._catalog_lock:
            return self._load_catalog_locked()

    @staticmethod
    def _catalog_identity(catalog: _Catalog) -> CatalogIdentity:
        if not hasattr(catalog, "_archive_identity"):
            raise GameActorUnavailable("The native extension needs its matching archive adapter")
        try:
            payload = decode_json_object(catalog._archive_identity(), "Invalid native catalog identity payload")
            return CatalogIdentity(**payload)
        except (TypeError, ValueError) as exc:
            raise GameActorUnavailable("The native catalog provenance is invalid") from exc

    @classmethod
    def _verify_pack(cls, raw: bytes) -> tuple[_Catalog, CatalogIdentity]:
        from _np_rules_native import NativeGameCatalog

        catalog = NativeGameCatalog(raw)
        return catalog, cls._catalog_identity(catalog)

    def _retain_current_catalog_locked(self, catalog: _Catalog) -> CatalogPin:
        if catalog is not self._catalog or self._catalog_bytes is None:
            raise GameActorUnavailable("The selected native catalog changed")
        identity = self._catalog_identity(catalog)
        try:
            pin = self._catalog_archive.retain(self._catalog_bytes, identity)
        except ValueError as exc:
            raise GameActorUnavailable("The verified native catalog could not be archived") from exc
        self._remember_catalog(catalog, pin)
        return pin

    def _retain_current_catalog(self, catalog: _Catalog) -> CatalogPin:
        with self._catalog_lock:
            return self._retain_current_catalog_locked(catalog)

    def _remember_catalog(self, catalog: _Catalog, pin: CatalogPin) -> None:
        fingerprint = pin.identity.fingerprint
        self._archived_catalogs[fingerprint] = (catalog, pin)
        self._archived_catalogs.move_to_end(fingerprint)
        if len(self._archived_catalogs) > _ARCHIVED_CATALOG_CACHE:
            self._archived_catalogs.popitem(last=False)

    def _load_saved_catalog(self, data: dict[str, Any]) -> tuple[_Catalog, CatalogPin]:
        if self._pack is None or not self._pack.is_file():
            raise GameActorUnavailable("The native match requires its pinned game pack")
        fingerprint = data.get("catalog")
        if not isinstance(fingerprint, str) or not fingerprint:
            raise GameActorUnavailable("The native save is missing its catalog identity")
        raw_pin = data.get("catalog_pin")
        expected = CatalogPin.from_saved(raw_pin) if raw_pin is not None else None
        with self._catalog_lock:
            try:
                catalog, pin = self._catalog_archive.open(
                    fingerprint, expected, self._verify_pack, cached=self._archived_catalogs.get(fingerprint),
                )
            except FileNotFoundError:
                # Old saves predate archival pins. Only the original exact selected catalog can seed an absent archive.
                selected = self._load_catalog_locked()
                self._require_review_profile(selected)
                if expected is not None or selected.fingerprint() != fingerprint:
                    raise GameActorUnavailable("The match requires its original approved native catalog")
                return selected, self._retain_current_catalog_locked(selected)
            self._require_review_profile(catalog)
            self._remember_catalog(catalog, pin)
            return catalog, pin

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

    def _save_path(self, game_id: str) -> Path:
        try:
            return resolve_save_file(self._directory(game_id))
        except ValueError as exc:
            raise GameActorUnavailable("The native save path changed") from exc

    def _owner(self, game_id: str) -> _OwnedMatch:
        return self._owners.get(game_id) or self._open(game_id)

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
        if spec.profile not in _SUPPORTED_ROOM_PROFILES:
            raise StoreConflict("The native profile does not support this room format")
        if spec.codex_seats or spec.campaign_id or len(spec.decks) not in {2, 3, 4}:
            raise StoreConflict("The native profile requires an ordinary room with two to four players")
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
        if starting_life is not None and (type(starting_life) is not int or starting_life < 1):
            raise StoreConflict("The native profile requires a positive integer starting life")
        seats = tuple(spec.decks)
        if first_player not in seats:
            raise StoreConflict("Choose an occupied starting seat in this room")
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
        pin = self._retain_current_catalog(catalog)
        directory = self._directory(game_id)
        with self._records.acquire_writer(game_id) as lease:
            capture = self._capture(match)
            lifecycle = capture["lifecycle"]
            revision = int(lifecycle["state_revision"])
            schema = catalog.schema_version()
            preset = (_COMBINATION_PILOT_VERSION if schema >= 6 else
                      _PRIVATE_CHOICE_PILOT_VERSION if schema >= 5 else
                      _CONTINUATION_PILOT_VERSION if schema >= 4 else
                      _CURRENT_PILOT_VERSION if priority_controls or schema >= 3 else _PILOT_VERSION)
            owner = _OwnedMatch(
                match, lease, seats, revision, "active", pin, local_ai=tuple(local_ai),
                pilot_version=preset,
            )
            self._configure_pilots(game_id, owner, local_ai)

            def save_start() -> None:
                if self._check_compatible_room(room_id, spec) != local_ai:
                    raise StoreConflict("The Local AI assignments changed while starting")
                self._write(game_id, owner)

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

    def _write(self, game_id: str, owner: _OwnedMatch, issued: bytes | None = None,
               client_receipt: tuple[str, str, dict[str, Any]] | None = None) -> None:
        fingerprint = owner.catalog_pin.identity.fingerprint
        directory = self._directory(game_id)
        directory.mkdir(parents=True, exist_ok=True)
        save = self._save_path(game_id)
        include_pilots = bool(owner.local_ai and not owner.pilot_recovery_required)
        snapshot, companion, descriptor = owner.match._snapshot_record(include_pilots)
        if include_pilots and companion is None:
            raise GameActorUnavailable("The native Local AI companion is missing")
        boundary = decode_json_object(descriptor, "Invalid native checkpoint boundary descriptor")
        if boundary.get("revision") != owner.revision:
            raise GameActorUnavailable("The native checkpoint boundary changed")
        tape = NativeRewindTape(directory, owner.timeline)
        head = owner.tape_head
        tape_origin = owner.tape_origin
        root_checkpoint = head is None and not owner.pilot_recovery_required
        if root_checkpoint:
            head = TapeHead()
            if owner.saved_revision is not None:
                previous = read_record(save)
                verify_checkpoint_scope(
                    previous, game_id=game_id, catalog=fingerprint,
                    revision=owner.saved_revision, timeline=owner.timeline,
                )
                if owner.saved_boundary is None:
                    raise GameActorUnavailable("The native rewind prefix changed")
                previous.update(boundary=owner.saved_boundary, tape_head=asdict(head), catalog_pin=asdict(owner.catalog_pin))
                anchor = _encode(previous)
                atomic_bytes(tape.checkpoint_path(head), anchor)
                tape_origin = sha256(anchor).hexdigest()
        if issued is not None and head is not None and not owner.pilot_recovery_required:
            if owner.saved_boundary is None:
                raise GameActorUnavailable("The native rewind command has no committed predecessor")
            step = AcceptedStep(owner.saved_boundary, owner.revision, sha256(snapshot).hexdigest(),
                                sha256(companion).hexdigest() if companion is not None else None, issued, client_receipt)
            head = tape.stage(head, step.encode())
        record = {
            "version": _SAVE_VERSION, "game_id": game_id, "catalog": fingerprint, "seats": owner.seats,
            "catalog_pin": asdict(owner.catalog_pin),
            "revision": owner.revision, "status": owner.status, "pause_reason": owner.pause_reason,
            "pause_kind": owner.pause_kind, "local_ai": owner.local_ai, "pilot_version": owner.pilot_version,
            "snapshot": b64encode(snapshot).decode("ascii"),
            **({"policy_checkpoint": b64encode(companion).decode("ascii")} if companion is not None else {}),
            "receipts": {key: [digest, receipt.to_dict()] for key, (digest, receipt) in owner.receipts.items()},
            "timeline": owner.timeline, "boundary": boundary, "history": [asdict(row) for row in owner.history],
            **({"tape_head": asdict(head)} if head is not None else {}),
            **({"history_parent": owner.history_parent} if owner.history_parent is not None else {}),
        }
        if head is not None and root_checkpoint and owner.saved_revision is None:
            anchor = _encode(record)
            atomic_bytes(tape.checkpoint_path(head), anchor)
            tape_origin = sha256(anchor).hexdigest()
        if tape_origin is not None:
            record["tape_origin"] = tape_origin
        raw = _encode(record)
        if head is not None and issued is not None and head != owner.tape_head and head.rows % _CHECKPOINT_INTERVAL == 0:
            atomic_bytes(tape.checkpoint_path(head), raw)
        atomic_bytes(save, raw)
        owner.saved_revision = owner.revision
        owner.saved_boundary = boundary
        owner.tape_head = head
        owner.tape_origin = tape_origin

    @staticmethod
    def _capture(match: _Match, seat: int | None = None) -> dict[str, Any]:
        return decode_json_object(match.observe(seat), "Invalid native match observation")

    def _match_from_checkpoint(self, game_id: str, catalog: _Catalog, data: dict[str, Any]) -> tuple[_Match, bool]:
        if (data["version"] != _SAVE_VERSION or data["game_id"] != game_id
                or data["catalog"] != catalog.fingerprint()):
            raise GameActorUnavailable("The native save needs its original game pack or codec")
        snapshot = b64decode(data["snapshot"], validate=True)
        seats = tuple(data["seats"])
        local_ai = tuple(data.get("local_ai", ()))
        active = data["status"] in {"active", "paused"}
        assignments = _local_assignments(self._store, game_id) if active else {}
        if active and local_ai != tuple(assignments):
            raise GameActorUnavailable("The native Local AI assignments differ from the saved match")
        if not local_ai or not active:
            return catalog.restore(snapshot), False
        preset = data.get("pilot_version", _PILOT_VERSION)
        configurations = self._pilot_configs(game_id, seats, preset, assignments)
        try:
            companion = b64decode(data["policy_checkpoint"], validate=True)
        except (KeyError, TypeError, ValueError):
            companion = None
        match, ready = catalog._restore_bundle(snapshot, companion, configurations)
        return match, not ready

    def _open(self, game_id: str) -> _OwnedMatch:
        row = self._store.game_row(game_id)
        directory = self._directory(game_id)
        if Path(row["record_path"]) != directory:
            raise GameActorUnavailable("The match does not bind this native save")
        lease = self._records.acquire_writer(game_id)
        try:
            save = self._save_path(game_id)
            data = read_record(save)
            catalog, pin = self._load_saved_catalog(data)
            match, pilot_recovery = self._match_from_checkpoint(game_id, catalog, data)
            seats = tuple(data["seats"])
            local_ai = tuple(data.get("local_ai", ()))
            preset = data.get("pilot_version", _PILOT_VERSION)
            capture = self._capture(match)
            lifecycle = capture["lifecycle"]
            revision = lifecycle["state_revision"]
            status = data["status"]
            raw_receipts = data.get("receipts")
            if (revision != data["revision"] or row["state_revision"] > revision
                    or lifecycle["game_id"] != game_id
                    or tuple(data["seats"]) != tuple(capture["state"]["players"])
                    or status not in _MATCH_STATUSES
                    or (status == "complete") != lifecycle["game_over"]
                    or not isinstance(raw_receipts, dict)):
                raise GameActorUnavailable("The native save and control plane describe different states")
            receipts = {key: (digest, CommandReceipt.from_dict(receipt))
                        for key, (digest, receipt) in raw_receipts.items()}
            owner = _OwnedMatch(
                match, lease, seats, revision, status, pin, receipts, data["pause_reason"],
                pause_kind=data.get("pause_kind", "administrative_stop"), local_ai=local_ai,
                pilot_version=preset, pilot_recovery_required=pilot_recovery,
                timeline=data.get("timeline"), history=read_prefix(data.get("history", [])), saved_revision=revision,
                saved_boundary=data.get("boundary") or decode_json_object(
                    match._snapshot_record(False)[2], "Invalid native checkpoint boundary descriptor",
                ),
                tape_head=read_tape_head(data) if "tape_head" in data else None,
                tape_origin=data.get("tape_origin"),
                history_parent=data.get("history_parent"),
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

    def _commit(self, game_id: str, owner: _OwnedMatch, issued: bytes | None = None,
                client_receipt: tuple[str, str, dict[str, Any]] | None = None) -> None:
        started = perf_counter()
        try:
            self._write(game_id, owner, issued, client_receipt)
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

    @classmethod
    def _player_seat(cls, owner: _OwnedMatch, seat: str | None) -> int:
        seat_index = cls._seat(owner, seat)
        if seat_index is None:
            raise StoreForbidden("Only a seated player can access this native action")
        return seat_index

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
            "native_rewind_ready": (len(owner.seats) - len(owner.local_ai) >= 2 and not owner.pilot_recovery_required
                                    and bool(owner.history or owner.revision and owner.tape_head and owner.tape_head.rows)),
            "timeline_id": owner.timeline,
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
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str, full: bool, live: bool,
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owner(game_id)
        seat_id = self._seat(owner, seat)
        prior = owner.motion_cursors.get(cursor_key) if live and not full else None
        if prior is not None and (prior.guest_id, prior.seat, prior.timeline) != (guest_id, seat, owner.timeline):
            owner.motion_cursors.pop(cursor_key, None)
            prior = None
        principal_binding = guest_id if seat_id is not None and owner.status == "active" else None
        if live:
            raw, boundary = owner.match._observe_transport(seat_id, prior.boundary if prior else None, owner.timeline,
                                                           principal_binding, full)
        else:
            raw, boundary = owner.match.observe(seat_id, True, principal_binding), None
        capture = decode_json_object(raw, "Invalid native match observation")
        state = capture.get("state")
        if not isinstance(state, dict):
            raise GameActorUnavailable("The native observation is missing its state object")
        state, hidden_refs, cards_by_ref = _sanitize_observation_state(state, seat)
        players = state.get("players")
        own_data = players.get(seat) if seat is not None and isinstance(players, dict) else None
        decision_seat = None if isinstance(own_data, Mapping) and _is_player_eliminated(own_data) else seat
        raw_decision = capture.get("decision") if owner.status == "active" else None
        decision = _sanitize_decision(raw_decision, decision_seat, hidden_refs, cards_by_ref)
        packet_no = owner.cursors.get(cursor_key, 0) + 1
        owner.cursors[cursor_key] = packet_no
        principal = capture["principal"]
        digest = view_hash(state)
        packet = None
        if (prior is not None and prior.principal == principal and owner.status in {"active", "complete"}
                and capture.get("motion_from") == prior.revision):
            delta = projection_runtime.begin_projection_packet(
                PROTOCOL_VERSION, principal, False, False, prior.view_hash, digest, state, prior.state,
                decision, None, deepcopy, True,
            )
            if delta is not None:
                packet, _ = delta
                packet.update(pkt=packet_no, events=capture["events"])
        if packet is None:
            packet = {
                "v": PROTOCOL_VERSION, "mode": "full", "pkt": packet_no, "principal": principal,
                "view_revision": owner.revision, "base": None, "view": digest, "state": state,
                "decision": decision, "events": capture.get("snapshot_events", capture["events"]),
            }
        if live and boundary is not None:
            owner.motion_cursors[cursor_key] = _MotionCursor(guest_id, seat, owner.timeline, principal, owner.revision, state, digest, boundary)
        return {
            "packet": packet,
            "lifecycle": self._lifecycle(owner, capture),
        }

    async def observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str, *, full: bool, live: bool = False,
    ) -> dict[str, Any]:
        return await self._run(game_id, self._observe, game_id, token, guest_id, seat, cursor_key, full, live)

    def _activity(
        self, game_id: str, token: str, guest_id: str, seat: str | None,
        after: int, limit: int, newest: bool, before: int | None,
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owner(game_id)
        return decode_json_object(
            owner.match.activity(self._seat(owner, seat), after, limit, newest, before),
            "Invalid native activity payload",
        )

    async def public_events(
        self, game_id: str, token: str, guest_id: str, seat: str | None, *,
        after: int, limit: int, newest: bool, before: int | None,
    ) -> dict[str, Any]:
        return await self._run(game_id, self._activity, game_id, token, guest_id, seat, after, limit, newest, before)

    async def rewind_inspect(self, game_id: str) -> dict[str, Any]:
        def inspect() -> dict[str, Any]:
            owner = self._owner(game_id)
            return self._lifecycle(owner, self._capture(owner.match))
        return await self._run(game_id, inspect)

    async def rewind_targets(self, game_id: str, *, offset: int = 0, command: int | None = None) -> list[dict[str, Any]]:
        def targets() -> list[dict[str, Any]]:
            owner = self._owner(game_id)
            if owner.pilot_recovery_required:
                return []
            save = self._save_path(game_id)
            data = read_record(save)
            candidates = self._history_index.candidates(game_id, save.parent, data)
            return rewind_rows(tuple(row for _, row, _ in candidates), offset, command=command)
        return await self._run(game_id, targets)

    def _replay_to_boundary(self, game_id: str, catalog: _Catalog, source: HistorySource, position: TapeHead) -> dict[str, Any]:
        tape = NativeRewindTape(source.directory, source.record.get("timeline"))
        anchors = [TapeHead(), *(head for head, _ in source.steps
                     if head.rows <= position.rows and head.rows > 0 and head.rows % _CHECKPOINT_INTERVAL == 0)]
        root = next((head for head in reversed(anchors) if tape.checkpoint_path(head).is_file()), None)
        if root is None:
            raise ValueError("The native rewind has no paired starting checkpoint")
        anchor_bytes = tape.checkpoint_path(root).read_bytes()
        if root.rows == 0 and sha256(anchor_bytes).hexdigest() != source.record.get("tape_origin"):
            raise ValueError("The native rewind starting checkpoint changed")
        anchor = decode_json_object(anchor_bytes, "Invalid paired native checkpoint")
        verify_checkpoint_scope(
            anchor, game_id=game_id, catalog=catalog.fingerprint(),
            timeline=source.record.get("timeline"),
        )
        if anchor.get("tape_head") != asdict(root):
            raise ValueError("The paired native checkpoint changed its replay boundary")
        if (anchor.get("seats") != source.record.get("seats")
                or anchor.get("local_ai", []) != source.record.get("local_ai", [])):
            raise ValueError("The paired native checkpoint seats differ from this match")
        if not isinstance(anchor.get("receipts"), dict) or not isinstance(source.record.get("receipts"), dict):
            raise ValueError("The native rewind receipts are invalid")
        snapshot, companion = decode_checkpoint_pair(anchor, require_companion=True)
        if root.rows:
            accepted = source.steps[root.rows - 1][1]
            if (anchor.get("revision") != accepted.revision
                    or checkpoint_hashes(snapshot, companion) != (accepted.snapshot, accepted.companion)):
                raise ValueError("The paired native checkpoint does not verify its accepted receipt")
        scratch, recovery = self._match_from_checkpoint(game_id, catalog, anchor)
        if recovery:
            raise ValueError("The native rewind cannot restore the original Local AI state")
        includes_pilots = bool(anchor.get("local_ai"))
        receipts = dict(anchor["receipts"])
        selected = None
        for offset in range(root.rows, len(source.steps) + 1):
            if offset == position.rows:
                snapshot, companion, boundary = scratch._snapshot_record(includes_pilots)
                point = decode_json_object(boundary, "Invalid native rewind boundary descriptor")
                selected = {**anchor, "snapshot": b64encode(snapshot).decode("ascii"), "boundary": point,
                            "revision": point["revision"], "receipts": dict(receipts)}
                if companion is not None:
                    selected["policy_checkpoint"] = b64encode(companion).decode("ascii")
            if offset == len(source.steps):
                break
            step = source.steps[offset][1]
            scratch._replay_recorded(step.issued)
            snapshot, companion, _ = scratch._snapshot_record(includes_pilots)
            if checkpoint_hashes(snapshot, companion) != (step.snapshot, step.companion):
                raise ValueError("The native rewind replay diverged from a committed paired checkpoint")
            if step.client_receipt is not None:
                key, digest, receipt = step.client_receipt
                if key in receipts:
                    raise ValueError("The native rewind replay reused a response receipt")
                receipts[key] = [digest, receipt]
        if selected is None or receipts != source.record["receipts"]:
            raise ValueError("The native rewind did not verify the complete committed response prefix")
        return selected

    def rewind_directory(self, game_id: str) -> Path:
        return self._directory(game_id)

    async def exchange_rewind(self, game_id: str, exchange: Callable[[], None]) -> None:
        def replace_record() -> Exception | None:
            self._evict(game_id)
            with self._records.acquire_writer(game_id):
                try:
                    exchange()
                except (KeyError, TypeError, ValueError, OSError, RuntimeError, sqlite3.DatabaseError) as exc:
                    return exc
            return None
        if (failure := await self._run(game_id, replace_record)) is not None:
            raise ValueError("The approved native rewind could not be installed") from failure

    def prepare_rewind(self, game_id: str, original: Path, prepared: Path, vote: dict[str, Any]) -> list[str]:
        current_bytes = resolve_save_file(original).read_bytes()
        current = decode_json_object(current_bytes, "Invalid native rewind source record")
        if not isinstance(current.get("receipts"), dict):
            raise ValueError("Invalid native rewind source record")
        if (current.get("status") != "paused" or current.get("revision") != vote["from_revision"]
                or current.get("timeline") != vote.get("timeline_id")):
            raise ValueError("The native rewind source is no longer at its authorized pause")
        verify_checkpoint_scope(current, game_id=game_id)
        target = vote["target"]
        candidate = next((item for item in self._history_index.candidates(game_id, original, current)
                          if item[1].public_row() == target), None)
        if candidate is None:
            raise ValueError("The selected native rewind boundary is no longer available")
        source, chosen, position = candidate
        catalog, pin = self._load_saved_catalog(current)
        if position is None:
            prefix = NativeCheckpointPrefix(source.directory)
            data = paired_checkpoint(prefix.read(chosen), game_id=game_id, catalog=catalog.fingerprint(),
                                     revision=chosen.revision, timeline=chosen.timeline)
        else:
            data = self._replay_to_boundary(game_id, catalog, source, position)
            if data["revision"] != chosen.revision or data.get("timeline") != chosen.timeline:
                raise ValueError("The replay changed the selected native boundary")
        if data["seats"] != current["seats"] or data.get("local_ai", []) != current.get("local_ai", []):
            raise ValueError("The native rewind seats differ from this match")
        if data.get("catalog_pin") is not None and CatalogPin.from_saved(data["catalog_pin"]) != pin:
            raise ValueError("The native rewind requires its original verified catalog pin")
        match, recovery = self._match_from_checkpoint(game_id, catalog, data)
        if recovery:
            raise ValueError("The native rewind checkpoint cannot restore its Local AI authority")
        timeline = vote["id"]
        epoch = int(policy_wire_revision(timeline, "0" * 32)[:16], 16)
        match._fork_timeline(epoch)
        snapshot, companion, descriptor = match._snapshot_record(bool(data.get("local_ai")))
        boundary = decode_json_object(descriptor, "Invalid native rewind boundary descriptor")
        if boundary != data["boundary"] or data.get("local_ai") and companion is None:
            raise ValueError("The native rewind changed the selected Game boundary")
        initial = TapeHead()
        restored = {**data, "timeline": timeline, "catalog_pin": asdict(pin), "history": [],
                    "tape_head": asdict(initial), "history_parent": {"archive": vote["id"], "before_revision": chosen.revision,
                                                                           "record_sha256": sha256(current_bytes).hexdigest()},
                    "status": "paused", "pause_reason": "Match rewound by a unanimous vote",
                    "pause_kind": "administrative_stop", "snapshot": b64encode(snapshot).decode("ascii")}
        if companion is not None:
            restored["policy_checkpoint"] = b64encode(companion).decode("ascii")
        restored.pop("tape_origin", None)
        raw = _encode(restored)
        atomic_bytes(NativeRewindTape(prepared, timeline).checkpoint_path(initial), raw)
        atomic_bytes(prepared / _SAVE_NAME, _encode({**restored, "tape_origin": sha256(raw).hexdigest()}))
        return [receipt["command_id"] for key, (_, receipt) in current["receipts"].items() if key not in data["receipts"]]

    @staticmethod
    def installed_rewind(directory: Path) -> str | None:
        return read_record(resolve_save_file(directory)).get("timeline")

    def _priority_holds(
        self, game_id: str, token: str, guest_id: str, seat: str,
        settings: dict[str, Any] | None, admit: Callable[[], None],
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        admit()
        owner = self._owner(game_id)
        if owner.status in {"aborted", "complete"}:
            raise GameLifecycleConflict("This seat cannot change priority settings now")
        seat_index = self._player_seat(owner, seat)
        if owner.timeline is not None and settings is not None and "policy" not in settings:
            raise PriorityPolicyConflict("Review the current priority settings before updating a rewound match.")
        if settings is not None and (policy := settings.get("policy")) is not None:
            try:
                revision = scheduler_policy_revision(owner.timeline, policy["expected_revision"])
            except ValueError as exc:
                raise PriorityPolicyConflict("The match timeline changed. Review the current priority settings.") from exc
            settings = {**settings, "policy": {**policy, "expected_revision": revision}}
        try:
            response, issued = owner.match._priority_holds_recorded(
                seat_index, list(owner.seats), _encode(settings) if settings is not None else None,
                uuid4().hex if settings is not None and "policy" not in settings else "",
            )
            reply = decode_json_object(response, "Invalid native priority reply")
            accepted = reply["ok"]
            if type(accepted) is not bool:
                raise GameActorUnavailable("The native priority reply has an invalid status flag")
            if accepted and reply["changed"]:
                if issued is None:
                    raise GameActorUnavailable("The native priority change has no replay receipt")
                self._commit(game_id, owner, issued)
        except BaseException:
            if settings is not None:
                self._evict(game_id)
            raise
        if accepted:
            receipt = reply["receipt"]
            if (policy := receipt.get("policy")) is not None:
                policy["revision"] = policy_wire_revision(owner.timeline, policy["revision"])
            return receipt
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

    def _prepare_authorized_payload(
        self,
        owner: _OwnedMatch,
        seat: str,
        *,
        revision: int,
        decision: str,
        action: str,
        choices: dict[str, Any],
    ) -> tuple[int, bytes | None, str | None]:
        if type(revision) is not int or revision < 0:
            return -1, None, "stale_revision"
        decision_id = validate_wire_index(decision, 64)
        if decision_id is None:
            return -1, None, "stale_decision"
        offer = validate_wire_index(action, 32)
        if offer is None:
            return -1, None, "stale_action"
        if _validate_choice_domain_invariants(choices) is not None:
            return -1, None, "invalid_selection"
        seat_id = self._player_seat(owner, seat)
        try:
            payload = _encode({
                "expected_revision": revision, "decision_id": decision_id, "offer_id": offer, "choices": choices,
            })
        except (ValueError, TypeError, RecursionError):
            return -1, None, "invalid_selection"
        return seat_id, payload, None

    def _quote_payment(
        self, game_id: str, token: str, guest_id: str, seat: str, revision: int,
        decision: str, action: str, capability: str, choices: dict[str, Any],
    ) -> dict[str, Any]:
        self._membership(game_id, token, guest_id, seat)
        owner = self._owner(game_id)
        if owner.status != "active":
            return {"ok": False, "code": "game_inactive"}
        seat_id, payload, error_code = self._prepare_authorized_payload(
            owner, seat, revision=revision, decision=decision, action=action, choices=choices,
        )
        if error_code is not None or payload is None:
            return {"ok": False, "code": error_code}
        reply = decode_json_object(
            owner.match._quote_authorized(seat_id, guest_id, capability, payload),
            "Invalid native payment quote reply",
        )
        if type(reply.get("ok")) is not bool:
            raise GameActorUnavailable("The native payment quote reply is malformed")
        return reply

    async def quote_payment(
        self, game_id: str, token: str, guest_id: str, seat: str, *,
        revision: int, decision: str, action: str, capability: str, choices: dict[str, Any],
    ) -> dict[str, Any]:
        return await self._run(
            game_id, self._quote_payment, game_id, token, guest_id, seat, revision, decision, action, capability, choices,
        )

    def _pilot_step(self, game_id: str) -> PilotProgress:
        owner = self._owner(game_id)
        if not owner.local_ai or owner.pilot_recovery_required or owner.status in {"complete", "aborted"}:
            return "closed"
        if owner.status != "active":
            return "waiting"
        try:
            response, issued = owner.match._pilot_step_recorded()
            step = decode_json_object(response, "Invalid native pilot step reply")
            if not step["ok"]:
                owner.status = "paused"
                owner.pause_kind = "native_pilot_stop"
                owner.pause_reason = "Native Local AI paused at a decision it could not complete."
                owner.match._invalidate_capabilities()
                self._commit(game_id, owner)
                return "waiting"
            if not step["advanced"]:
                return "waiting"
            owner.revision = step["revision"]
            owner.status = step["status"]
            if issued is None:
                raise GameActorUnavailable("The native pilot move has no replay receipt")
            self._commit(game_id, owner, issued)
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
        owner = self._owner(game_id)
        seat_id = self._player_seat(owner, seat)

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
        if (choice_error := _validate_choice_domain_invariants(envelope.choices)) is not None:
            return reject("invalid_choices", choice_error)
        _, payload, prep_error = self._prepare_authorized_payload(
            owner, seat, revision=envelope.expected_view_revision,
            decision=envelope.decision_id, action=envelope.action_id, choices=envelope.choices,
        )
        if prep_error is not None or payload is None:
            messages = {
                "stale_revision": ("stale_view", "The view revision is no longer current"),
                "stale_decision": ("stale_decision", "The decision is no longer current"),
                "stale_action": ("stale_action", "The action is not in the current native catalog"),
                "invalid_selection": ("invalid_choices", "Expected finite UTF-8 JSON command data"),
            }
            code, msg = messages.get(prep_error or "", ("invalid_envelope", "Invalid command request"))
            return reject(code, msg)
        try:
            response, issued = owner.match._submit_authorized(seat_id, guest_id, envelope.capability, payload)
            native = decode_json_object(response, "Invalid native submission reply")
            accepted = native["ok"]
            if type(accepted) is not bool:
                raise GameActorUnavailable("The native submission reply has an invalid status flag")
        except BaseException:
            self._evict(game_id)
            raise
        if not accepted:
            code = {
                "stale_revision": "stale_view", "stale_decision": "stale_decision",
                "foreign_pilot": "unauthorized_capability", "unauthorized_capability": "unauthorized_capability",
                "unknown_offer": "stale_action", "invalid_selection": "invalid_choices",
                "unsupported_capability": "unsupported_capability",
                "budget_exceeded": "budget_exceeded", "bounded_incumbent": "bounded_incumbent",
                "terminal_game": "game_inactive", "game_inactive": "game_inactive",
            }.get(native.get("code"), "action_rejected")
            return reject(code, "The native rules did not accept this response")
        try:
            next_revision = native["revision"]
            next_status = native["status"]
            event_ids = native["event_ids"]
            if (type(next_revision) is not int or next_revision < 0
                    or next_status not in _MATCH_STATUSES
                    or not isinstance(event_ids, list)):
                raise GameActorUnavailable("The native acceptance receipt is malformed")
            owner.revision = next_revision
            owner.status = next_status
            receipt = CommandReceipt(True, "accepted", "Accepted native action", game_id, envelope.command_id,
                                     envelope.decision_id, owner.revision, True, tuple(event_ids))
            owner.receipts[key] = digest, receipt
            if issued is None:
                raise GameActorUnavailable("The native response has no replay receipt")
            self._commit(game_id, owner, issued, (key, digest, receipt.to_dict()))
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
        if status not in _LIFECYCLE_TARGETS:
            raise GameLifecycleConflict("Unsupported native match lifecycle transition")
        owner = self._owner(game_id)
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
        owner.match._invalidate_capabilities()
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
                owner.motion_cursors.pop(cursor_key, None)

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
