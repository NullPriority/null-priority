"""Positive Commander construction checks for immutable, already-authorized deck revisions.

This is a process-local optimization. An ID, a client's ready flag and a stored
preflight report are never authority. The caller must resolve access each time.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from typing import Any, Callable

from quorune.carddb import CardDatabase, pinned_catalog_reads
from quorune.deck import CommanderDeckInventory, DeckDefinition, DeckLoader
from quorune.record import ENGINE_VERSION, database_fingerprint
from quorune.util import stable_json


SavedRevision = tuple[str, str]
CatalogFilePin = tuple[int, int, int, int, int]
Issues = tuple[list[str], list[dict[str, Any]]]


def deck_hash(deck: DeckDefinition) -> str:
    # Includes ordered entries, quantities, boards, printing choices, pairing,
    # declarations and all metadata, including a requested format or override.
    return sha256(stable_json(deck.to_dict()).encode("utf-8")).hexdigest()


def catalog_file_pin(card_db: CardDatabase) -> CatalogFilePin | None:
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


def commander_issues(loader: DeckLoader, deck: DeckDefinition) -> Issues:
    return loader.check_commander_deck(deck)


def _policy() -> tuple:
    functions = (DeckLoader.check_commander_deck, DeckLoader._commander_review,
                 DeckLoader.validate_commander_deck, DeckLoader.commander_legality_issues,
                 CommanderDeckInventory.resolve.__func__, DeckDefinition.commander_format_issue,
                 commander_issues, CardDatabase.lookup)
    return ENGINE_VERSION, tuple((fn, getattr(fn, "__code__", None)) for fn in functions)


_CATALOG_LOOKUP = CardDatabase.lookup
_CATALOG_CODE = _CATALOG_LOOKUP.__code__
_METHODS = ("check_commander_deck", "_commander_review", "validate_commander_deck", "commander_legality_issues")


@dataclass(frozen=True, slots=True)
class _Approval:
    digest: str
    pin: CatalogFilePin
    catalog: str
    rules: tuple
    policy: tuple


class CommanderAdmission:
    """Share clean checks across editor, lobby and Start without retaining any list."""

    def __init__(self, catalog: CardDatabase, versions: Callable[[], tuple | None], capacity: int = 512):
        self._db = catalog
        self._pin = catalog_file_pin(catalog)
        self._versions = versions
        self._entries: OrderedDict[SavedRevision, _Approval] = OrderedDict()
        self._limit = capacity
        self._guard = Lock()
        # Bound lock storage independently of the number of private uploads.
        self._lanes = tuple(Lock() for _ in range(32))

    def _snapshot(self, deck: DeckDefinition, versions: tuple | None = None) -> _Approval | None:
        if (not self._pin or self._db.connection.in_transaction or "format_legality" in deck.metadata
                or (type(self._db) is CardDatabase and "lookup" in vars(self._db))
                or self._pin != catalog_file_pin(self._db)):
            return None
        try:
            versions = versions or self._versions()
        except (OSError, RuntimeError, ValueError):
            # A missing approval never replaces the ordinary review path.
            return None
        if versions is None:
            return None
        result = _Approval(deck_hash(deck), self._pin, database_fingerprint(self._db)["metadata_hash"],
                           versions, _policy())
        return result if self._pin == catalog_file_pin(self._db) else None

    def current(self, revision: SavedRevision, deck: DeckDefinition, *, versions: tuple | None = None) -> bool:
        with self._guard:
            old = self._entries.get(revision)
        return old is not None and old == self._snapshot(deck, versions)

    def check(
        self, loader: DeckLoader, deck: DeckDefinition, revision: SavedRevision | None, *, strict: bool = False,
    ) -> Issues:
        def validate() -> Issues:
            if strict:
                return loader.validate_commander_deck(deck), []
            return commander_issues(loader, deck)

        if (revision is None or loader.card_db is not self._db or type(loader) is not DeckLoader
                or any(name in vars(loader) for name in _METHODS)
                or type(deck) is not DeckDefinition):
            return validate()
        with self._lanes[hash(revision) % len(self._lanes)]:
            with self._guard:
                previous = self._entries.get(revision)
            # Do not pay the cold registry cost before rejecting an invalid deck.
            key = self._snapshot(deck) if previous else None
            if previous is not None and key == previous:
                return [], []
            original = deck_hash(deck), catalog_file_pin(self._db), _policy()
            construction, legality = validate()
            if not construction and not legality and "format_legality" not in deck.metadata:
                # Stock inventory and legality already looked up ordinary slots.
                # 'fuzzy' only adds suggestions on a miss. Start also requires
                # exact names for supplements and special physical printings.
                stock = (type(self._db) is CardDatabase and CardDatabase.lookup is _CATALOG_LOOKUP
                         and _CATALOG_LOOKUP.__code__ is _CATALOG_CODE)
                extra = [entry for entry in deck.entries if not stock or entry.circled
                         or entry.board not in {"commander", "mainboard", "companion"}]
                try:
                    if extra:
                        with pinned_catalog_reads(self._db):
                            for entry in extra:
                                self._db.lookup(entry.name, fuzzy=False)
                except KeyError:
                    return construction, legality
                checked = self._snapshot(deck)
                if checked and (checked.digest, checked.pin, checked.policy) == original:
                    with self._guard:
                        self._entries[revision] = checked
                        self._entries.move_to_end(revision)
                        while len(self._entries) > self._limit:
                            self._entries.popitem(last=False)
            return construction, legality
