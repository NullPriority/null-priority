from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Iterable, Mapping

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckLoader, parse_deck_text
from quorune.record import database_fingerprint
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, PreparedDeckRules, PreparedSessionRules
from quorune.util import stable_json

from .community_games import current_runtime_capability_fingerprints
from .deck_readiness import assess_deck, has_integrity_blocker
from .store import RoomStartSpec, ServerStore, StoreConflict, StoreForbidden, StoreNotFound


BROWSER_REVIEW_PROFILE = "commander_review"
# Keep a complete checked roster for up to eight four-seat tables.
MAX_WARM_ROOMS = 8
MAX_PREPARED_DECKS = MAX_WARM_ROOMS * 4
MAX_PARALLEL_REVIEWS = 4
_PRESET_SOURCE = "local-ai-preset"
LOG = logging.getLogger(__name__)
Roster = tuple[tuple[str, str, str, int], ...]
SavedRevision = tuple[str, str]
WarmKey = tuple[str, Roster]
ReviewResult = tuple[dict[str, Any], PreparedDeckRules | None]
CatalogFilePin = tuple[int, int, int, int, int]
ReviewTask = asyncio.Task[tuple[ReviewResult, CatalogFilePin | None]]


@dataclass(frozen=True, slots=True)
class _CheckedSavedDeck:
    deck_hash: str
    catalog_pin: CatalogFilePin
    report: dict[str, Any]
    prepared: PreparedDeckRules


def _deck_review_hash(deck: DeckDefinition) -> str:
    return sha256(stable_json(deck.to_dict()).encode("utf-8")).hexdigest()


def _public_presets(path: Path) -> dict[str, DeckDefinition]:
    # The public manifest uses canonical names. Register complete, ordered
    # definitions before doing hundreds of catalogue lookups, so an immediate
    # click can start (or join) the very same check as background preparation.
    decks: dict[str, DeckDefinition] = {}
    for row in json.loads(path.read_text(encoding="utf-8"))[:MAX_PREPARED_DECKS]:
        try:
            if not all(isinstance(row[key], str) for key in ("list", "name", "commander")):
                raise ValueError("A preset needs a name, a commander and a list")
            deck = parse_deck_text(row["list"], name=row["name"], commander=row["commander"], source="browser-upload")
        except (KeyError, ValueError, TypeError) as exc:
            LOG.warning("Demo deck unavailable for warmup (%s)", type(exc).__name__)
            continue
        decks[_deck_review_hash(deck)] = deck
    return decks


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
    """Keep deck reviews and ready-room preparation off the game event loop."""

    def __init__(self, store: ServerStore, card_db: CardDatabase) -> None:
        self._store = store
        self._card_db = card_db
        self._active_catalog_pin = _catalog_file_pin(card_db)
        self._cold_seed: tuple[CatalogFilePin, PreparedSessionRules] | None = None
        self._warmups: OrderedDict[WarmKey, asyncio.Task[PreparedSessionRules | None]] = OrderedDict()
        self._recent_starts: deque[WarmKey] = deque(maxlen=MAX_WARM_ROOMS)
        self._starts = asyncio.Semaphore(2)
        self._review_slots = asyncio.Semaphore(MAX_PARALLEL_REVIEWS)
        self._reviews: set[ReviewTask] = set()
        self._pending: dict[tuple[SavedRevision, str], ReviewTask] = {}
        self._submitted_decks: OrderedDict[str, PreparedDeckRules] = OrderedDict()
        self._checked_revisions: OrderedDict[SavedRevision, _CheckedSavedDeck] = OrderedDict()
        self._checked_lock = Lock()
        self._presets: frozenset[str] = frozenset()
        self._preset_index: asyncio.Event | None = None

    async def warm_local_presets(self, path: Path) -> None:
        """Check only shipped public lists in the dedicated local demo process."""
        index = self._preset_index = asyncio.Event()
        try:
            decks = await asyncio.to_thread(_public_presets, path)
            self._presets = frozenset(decks)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            LOG.warning("Demo list warmup unavailable (%s)", type(exc).__name__)
            return
        finally:
            index.set()
            self._preset_index = None
        # Leave worker slots for actual players. A submit can join the exact
        # review already in flight or check a later preset immediately.
        loader = DeckLoader(self._card_db)
        for deck in decks.values():
            try:
                await asyncio.to_thread(loader.resolve_names, deck)
                self._presets |= {_deck_review_hash(deck)}
                await self.review_submission(deck, retained_snapshots=tuple)
            except Exception as exc:
                LOG.warning("Demo list review unavailable (%s)", type(exc).__name__)

    def current_preset_report(
        self, card_db: CardDatabase, deck: DeckDefinition, prepared: PreparedSessionRules | None,
        roster: Mapping[str, DeckDefinition], *, campaign_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Recheck the complete catalog, roster and rule inputs before reuse."""
        if not (self._presets or campaign_id) or card_db is not self._card_db or prepared is None:
            return None
        digest = _deck_review_hash(deck)
        if (not campaign_id and digest not in self._presets) or card_db.connection.in_transaction:
            return None
        try:
            if not prepared.matches_runtime_inputs(
                card_db, roster, BROWSER_REVIEW_PROFILE, current_runtime_capability_fingerprints(),
            ):
                return None
            key = "campaign/" + campaign_id if campaign_id else _PRESET_SOURCE
            checked = self._reuse_checked_revision((key, digest), deck)
        except (OSError, ValueError, RuntimeError) as exc:
            LOG.debug("Demo deck review needs a fresh check (%s)", type(exc).__name__)
            return None
        return checked[0] if checked else None

    def check_saved_deck(
        self, revision: SavedRevision, deck: DeckDefinition, *, retained_snapshots: Callable[[], Iterable[CardDatabase]],
    ) -> dict[str, Any]:
        """Retain a Check only after its caller has matched the owned saved revision."""
        return self._remember_review(revision, deck, retained_snapshots)[0]

    def review_lesson_deck(
        self, deck: DeckDefinition, *, retained_snapshots: Callable[[], Iterable[CardDatabase]],
    ) -> ReviewResult:
        """Cache only immutable teaching decks, keyed by their entire ordered definition."""
        return self._remember_review(("built-in-lesson", _deck_review_hash(deck)), deck, retained_snapshots)

    def _remember_review(self, revision, deck, retained_snapshots) -> ReviewResult:
        catalog_pin = _catalog_file_pin(self._card_db)
        report, prepared = self.review_deck(
            deck, retained_snapshots=retained_snapshots, checked_revision=revision,
        )
        if prepared is not None and prepared.capability_fingerprints[1] is not None and (
            not self._card_db.connection.in_transaction and catalog_pin is not None
            and catalog_pin == self._active_catalog_pin == _catalog_file_pin(self._card_db)
        ):
            checked = _CheckedSavedDeck(_deck_review_hash(deck), catalog_pin, deepcopy(report), prepared)
            with self._checked_lock:
                self._checked_revisions[revision] = checked
                self._checked_revisions.move_to_end(revision)
                if len(self._checked_revisions) > MAX_PREPARED_DECKS:
                    self._checked_revisions.popitem(last=False)
        return report, prepared

    def _reuse_checked_revision(
        self, revision: SavedRevision, deck: DeckDefinition,
    ) -> tuple[dict[str, Any], PreparedDeckRules] | None:
        with self._checked_lock:
            checked = self._checked_revisions.get(revision)
        if (checked is None or checked.deck_hash != _deck_review_hash(deck)
                or checked.catalog_pin != _catalog_file_pin(self._card_db)):
            return None
        return self._copy_current_review(checked.report, checked.prepared, checked.catalog_pin)

    def _copy_current_review(
        self, report: dict[str, Any], prepared: PreparedDeckRules, pin: CatalogFilePin,
    ) -> ReviewResult | None:
        if self._card_db.connection.in_transaction or not prepared.matches_runtime_inputs(
            self._card_db, database_fingerprint(self._card_db)["metadata_hash"], BROWSER_REVIEW_PROFILE,
            current_runtime_capability_fingerprints(), SemanticRegistry.builtin_pack_fingerprints(),
        ) or pin != _catalog_file_pin(self._card_db):
            return None
        return deepcopy(report), prepared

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

    async def review_submission(
        self, deck: DeckDefinition, *, retained_snapshots: Callable[[], Iterable[CardDatabase]],
        checked_revision: SavedRevision | None = None, campaign_id: str | None = None,
    ) -> ReviewResult:
        """Join a review only for exact public presets, owned revisions or the same private campaign."""
        if campaign_id:
            if checked_revision is not None:
                raise ValueError("A campaign submission cannot refer to another revision")
            checked_revision = ("campaign/" + campaign_id, _deck_review_hash(deck))
        if checked_revision is None and self._preset_index is not None:
            # This event covers manifest parsing only, never a deck's rules work.
            await self._preset_index.wait()
        digest = _deck_review_hash(deck) if self._presets or checked_revision else None
        preset = checked_revision is None and digest in self._presets
        if preset:
            checked_revision = (_PRESET_SOURCE, digest)
        key = (checked_revision, digest) if checked_revision else None
        other = self._pending.get(key) if key else None
        if other is not None:
            try:
                (report, prepared), pin = await asyncio.shield(other)
                if prepared and prepared.capability_fingerprints[1] is not None and pin is not None:
                    copy = await asyncio.to_thread(self._copy_current_review, report, prepared, pin)
                    if copy is not None:
                        return copy
            except Exception as exc:
                if not preset:
                    raise
                LOG.debug("A preset submission needs its own review (%s)", type(exc).__name__)
            # A failed pin, data blocker or absent evidence needs a fresh independent check.

        def review() -> tuple[ReviewResult, CatalogFilePin | None]:
            pin = _catalog_file_pin(self._card_db) if key else None
            if preset or campaign_id:
                result = self._remember_review(checked_revision, deck, retained_snapshots)
            else:
                result = self.review_deck(deck, retained_snapshots=retained_snapshots, checked_revision=checked_revision)
            if pin is None or pin != self._active_catalog_pin or pin != _catalog_file_pin(self._card_db):
                return result, None
            return result, pin

        async def run() -> tuple[ReviewResult, CatalogFilePin | None]:
            async with self._review_slots:
                return await asyncio.to_thread(review)

        task = asyncio.create_task(run(), name="room-deck-review")
        self._reviews.add(task)
        if key:
            self._pending[key] = task

        def done(job: ReviewTask) -> None:
            self._reviews.discard(job)
            if key and self._pending.get(key) is job:
                del self._pending[key]
            if not job.cancelled():
                job.exception()  # Observe a failed review even when its request disconnected.

        task.add_done_callback(done)
        # Disconnect must not let a replacement into a still-occupied worker slot.
        (report, prepared), pin = await asyncio.shield(task)
        # Keep the worker's result private from any one submitting route.
        return (await asyncio.to_thread(deepcopy, report) if pin is not None else report), prepared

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
        if key in self._warmups or key in self._recent_starts:
            return
        if len(self._warmups) >= MAX_WARM_ROOMS:
            finished = next((k for k, job in self._warmups.items() if job.done()), None)
            if finished is None:
                return
            del self._warmups[finished]
        self._queue(key, owner=room["owner_guest_id"], submitted=self._checked_roster(roster))

    def _queue(
        self, key: WarmKey, *, owner: str = "", spec: RoomStartSpec | None = None,
        submitted: tuple[PreparedDeckRules, ...] | None,
    ) -> asyncio.Task[PreparedSessionRules | None]:
        room_id, roster = key

        async def prepare() -> PreparedSessionRules | None:
            async with self._starts:
                return await asyncio.to_thread(self._prepare, room_id, owner, roster, spec, submitted)

        task = asyncio.create_task(prepare(), name=f"room-rules-warmup-{room_id}")
        self._warmups[key] = task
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
        # A poll can still see an open lobby while the game record is being committed.
        self._recent_starts.append(key)
        task = self._warmups.get(key)
        if task is None:
            submitted = self._checked_roster(spec.roster)
            if submitted is None:
                if self._cold_seed is None:
                    return None
                return await asyncio.to_thread(self._reuse_cold_seed, spec.decks)
            task = self._queue(key, spec=spec, submitted=submitted)
        prepared = await asyncio.shield(task)
        if self._warmups.get(key) is task:
            del self._warmups[key]
        return prepared

    async def close(self) -> None:
        await asyncio.gather(*self._warmups.values(), *self._reviews, return_exceptions=True)
