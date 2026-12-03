from __future__ import annotations

import asyncio
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import logging
from threading import Lock
from typing import Any, Callable, Iterable, Mapping

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition
from quorune.record import database_fingerprint
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, PreparedDeckRules, PreparedSessionRules
from quorune.util import stable_json

from .community_games import current_runtime_capability_fingerprints
from .deck_readiness import assess_deck, has_integrity_blocker
from .store import RoomStartSpec, ServerStore, StoreConflict, StoreForbidden, StoreNotFound


BROWSER_REVIEW_PROFILE = "commander_review"
MAX_PREPARED_DECKS = 16
LOG = logging.getLogger(__name__)
Roster = tuple[tuple[str, str, str, int], ...]
SavedRevision = tuple[str, str]
CatalogFilePin = tuple[int, int, int, int, int]


@dataclass(frozen=True, slots=True)
class _CheckedSavedDeck:
    deck_hash: str
    catalog_pin: CatalogFilePin
    report: dict[str, Any]
    prepared: PreparedDeckRules


def _deck_review_hash(deck: DeckDefinition) -> str:
    return sha256(stable_json(deck.to_dict()).encode("utf-8")).hexdigest()


def _catalog_file_pin(card_db: CardDatabase) -> CatalogFilePin | None:
    """Reuse reviews only while the active SQLite snapshot has no pending writes."""
    path = card_db.path
    try:
        stat = path.stat()
        for suffix in ("-wal", "-journal"):
            try:
                if path.with_name(path.name + suffix).stat().st_size:
                    return None
            except FileNotFoundError:
                continue
    except OSError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class RoomRulesWarmup:
    """Prepare at most one exact ready room off the HTTP event loop."""

    def __init__(self, store: ServerStore, card_db: CardDatabase) -> None:
        self._store = store
        self._card_db = card_db
        self._active_catalog_pin = _catalog_file_pin(card_db)
        self._cold_seed: tuple[CatalogFilePin, PreparedSessionRules] | None = None
        self._key: tuple[str, Roster] | None = None
        self._task: asyncio.Task[PreparedSessionRules | None] | None = None
        self._submitted_decks: OrderedDict[str, PreparedDeckRules] = OrderedDict()
        self._checked_revisions: OrderedDict[SavedRevision, _CheckedSavedDeck] = OrderedDict()
        self._checked_lock = Lock()

    def check_saved_deck(
        self, revision: SavedRevision, deck: DeckDefinition, *, retained_snapshots: Callable[[], Iterable[CardDatabase]],
    ) -> dict[str, Any]:
        """Retain a Check only after its caller has matched the owned saved revision."""
        catalog_pin = _catalog_file_pin(self._card_db)
        report, prepared = self.review_deck(
            deck, retained_snapshots=retained_snapshots, checked_revision=revision,
        )
        if prepared is not None and prepared.capability_fingerprints[1] is not None and (
            catalog_pin is not None and catalog_pin == self._active_catalog_pin == _catalog_file_pin(self._card_db)
        ):
            checked = _CheckedSavedDeck(_deck_review_hash(deck), catalog_pin, deepcopy(report), prepared)
            with self._checked_lock:
                self._checked_revisions[revision] = checked
                self._checked_revisions.move_to_end(revision)
                if len(self._checked_revisions) > MAX_PREPARED_DECKS:
                    self._checked_revisions.popitem(last=False)
        return report

    def _reuse_checked_revision(
        self, revision: SavedRevision, deck: DeckDefinition,
    ) -> tuple[dict[str, Any], PreparedDeckRules] | None:
        with self._checked_lock:
            checked = self._checked_revisions.get(revision)
        if (checked is None or checked.deck_hash != _deck_review_hash(deck)
                or checked.catalog_pin != _catalog_file_pin(self._card_db)):
            return None
        if not checked.prepared.matches_runtime_inputs(
            self._card_db, database_fingerprint(self._card_db)["metadata_hash"], BROWSER_REVIEW_PROFILE,
            current_runtime_capability_fingerprints(), SemanticRegistry.builtin_pack_fingerprints(),
        ) or checked.catalog_pin != _catalog_file_pin(self._card_db):
            return None
        return deepcopy(checked.report), checked.prepared

    @_capability_validation_snapshot()
    def review_deck(
        self, deck: DeckDefinition, *, retained_snapshots: Callable[[], Iterable[CardDatabase]],
        checked_revision: SavedRevision | None = None,
    ) -> tuple[dict[str, Any], PreparedDeckRules | None]:
        if checked_revision is not None:
            cached = self._reuse_checked_revision(checked_revision, deck)
            if cached is not None:
                return cached
        registry = SemanticRegistry()
        checked: dict[str, Any] = {}
        report = assess_deck(
            self._card_db, deck, retained_snapshots=retained_snapshots,
            registry=registry, checked_card_programs=checked,
        )
        prepared = None if has_integrity_blocker(report) else PreparedDeckRules.from_preflight(
            self._card_db, deck, registry, report, checked,
        )
        return report, prepared

    def remember_deck(self, deck_id: str, prepared: PreparedDeckRules | None) -> None:
        if prepared is None:
            return
        self._submitted_decks[deck_id] = prepared
        if len(self._submitted_decks) > MAX_PREPARED_DECKS:
            self._submitted_decks.popitem(last=False)

    def _checked_roster(self, roster: Roster) -> tuple[PreparedDeckRules, ...] | None:
        deck_ids = tuple(deck_id for _, _, deck_id, _ in roster)
        if not self._submitted_decks.keys() >= set(deck_ids):
            return None
        return tuple(self._submitted_decks[deck_id] for deck_id in deck_ids)

    def schedule(self, room: Mapping[str, Any]) -> None:
        if room["status"] != "open" or room["spectator"]:
            return
        occupied = [seat for seat in room["seats"] if seat["guest_id"] is not None]
        if len(occupied) < (2 if room["seat_count"] == 2 else 3) or any(
            not seat["ready"] or seat["deck"] is None for seat in occupied
        ):
            return
        roster = tuple(
            (seat["seat"], seat["guest_id"], seat["deck"]["deck_id"], int(seat["ready"]))
            for seat in occupied
        )
        room_id = room["room_id"]
        key = (room_id, roster)
        if key == self._key or (self._task is not None and not self._task.done()):
            return
        self._queue(key, owner=room["owner_guest_id"], submitted=self._checked_roster(roster))

    def _queue(
        self, key: tuple[str, Roster], *, owner: str = "", spec: RoomStartSpec | None = None,
        submitted: tuple[PreparedDeckRules, ...] | None,
    ) -> asyncio.Task[PreparedSessionRules | None]:
        room_id, roster = key
        task = asyncio.create_task(
            asyncio.to_thread(self._prepare, room_id, owner, roster, spec, submitted),
            name=f"room-rules-warmup-{room_id}",
        )
        self._key, self._task = key, task
        return task

    def _reuse_cold_seed(self, decks: Mapping[str, DeckDefinition]) -> PreparedSessionRules | None:
        cached = self._cold_seed
        if cached is None:
            return None
        pin, rules = cached
        try:
            if pin != _catalog_file_pin(self._card_db) or self._card_db.connection.in_transaction:
                return None
            fingerprints = current_runtime_capability_fingerprints()
            if fingerprints[1] is not None and rules.matches_runtime_inputs(
                self._card_db, decks, BROWSER_REVIEW_PROFILE, fingerprints,
            ) and pin == _catalog_file_pin(self._card_db):
                return rules
        except Exception as exc:
            LOG.debug("Cold room rules seed unavailable (%s)", type(exc).__name__)
        return None

    def _prepare(
        self, room_id: str, owner: str, roster: Roster, spec: RoomStartSpec | None,
        submitted: tuple[PreparedDeckRules, ...] | None,
    ) -> PreparedSessionRules | None:
        try:
            if spec is None:
                spec = self._store.start_spec(room_id, owner)
            if spec.roster != roster:
                return None
            pin = _catalog_file_pin(self._card_db) if submitted is None and not self._card_db.connection.in_transaction else None
            if pin is not None and pin == self._active_catalog_pin:
                cached = self._reuse_cold_seed(spec.decks)
                if cached is not None:
                    return cached
            prepared = CommanderSession.prepare_rules(
                self._card_db, spec.decks, review_profile=BROWSER_REVIEW_PROFILE, submitted_decks=submitted,
            )
            # Submitted groups have their own checked provenance. Only cache
            # deterministic compilations from the active catalog and shipped rules.
            if (pin is not None and not self._card_db.connection.in_transaction
                    and pin == self._active_catalog_pin == _catalog_file_pin(self._card_db)):
                self._cold_seed = (pin, prepared)
            return prepared
        except (StoreConflict, StoreForbidden, StoreNotFound):
            pass
        except Exception as exc:
            # Start still applies the ordinary validation and reports its error.
            LOG.warning("Room rules warmup failed (%s)", type(exc).__name__)
        return None

    async def for_start(self, room_id: str, spec: RoomStartSpec) -> PreparedSessionRules | None:
        key = (room_id, spec.roster)
        task = self._task
        if task is None or self._key != key:
            submitted = self._checked_roster(spec.roster)
            if submitted is None:
                if self._cold_seed is None:
                    return None
                return await asyncio.to_thread(self._reuse_cold_seed, spec.decks)
            if task is not None and not task.done():
                return None
            task = self._queue(key, spec=spec, submitted=submitted)
        prepared = await asyncio.shield(task)
        if self._task is task:
            self._task = None
        return prepared

    async def close(self) -> None:
        if self._task is not None:
            await self._task
