"""Share finalized JSON journal rows without changing their wire representation."""

from copy import deepcopy
from contextlib import contextmanager
import hashlib
from operator import index
from typing import Any

from .util import stable_json
from . import native_rules

_ATOMS = frozenset((str, bool, int, float, type(None)))


def _reject_mutation(*args, **kwargs):
    raise TypeError("A finalized journal row is immutable")


class _SealedArray(list):
    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _reject_mutation
    append = clear = extend = insert = pop = remove = reverse = sort = _reject_mutation

    def __deepcopy__(self, memo):
        result = []
        memo[id(self)] = result
        result.extend(deepcopy(value, memo) for value in self)
        return result


class SealedJournalRow(dict):
    __slots__ = ("_encoded",)
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _reject_mutation
    __setattr__ = __delattr__ = _reject_mutation

    def __deepcopy__(self, memo):
        result = {}
        memo[id(self)] = result
        result.update((key, deepcopy(value, memo)) for key, value in self.items())
        return result

    def canonical_bytes(self) -> bytes:
        encoded = getattr(self, "_encoded", None)
        if encoded is None:
            native = native_rules.native
            if native is not None and type(self) is SealedJournalRow:
                encoded = native.canonical_sealed_bytes(self, SealedJournalRow, _SealedArray)
            if encoded is None:
                encoded = stable_json(self).encode("utf-8")
            object.__setattr__(self, "_encoded", encoded)
        return encoded


def _seal(value: Any) -> Any:
    kind = type(value)
    if kind in _ATOMS or kind is SealedJournalRow or kind is _SealedArray:
        return value
    if kind is list:
        return _SealedArray(_seal(item) for item in value)
    if kind is tuple:
        return tuple(_seal(item) for item in value)
    if kind is dict and all(type(key) is str for key in value):
        return SealedJournalRow((key, _seal(item)) for key, item in value.items())
    raise TypeError("Journal rows can share only JSON-compatible values")


def seal_journal_row(row: dict[str, Any]) -> dict[str, Any]:
    """Keep unsupported historical or caller-supplied values on the copy path."""
    try:
        return _seal(row)
    except (TypeError, RecursionError):
        return row


class SealedJournal(list):
    """A journal of finalized rows with stable identity between appends."""

    _sealed_type = SealedJournalRow
    _seal_entry = staticmethod(seal_journal_row)

    def __init__(self, rows=()):
        super().__init__()
        self._generation = object()
        self._verified_length = 0
        self._rollback_floor = 0
        self._shareable = True
        self.extend(rows)

    @property
    def shareable(self) -> bool:
        return self._shareable

    @property
    def prefix_identity(self) -> object:
        return self._generation

    def protect_verified_prefix(self, length: int) -> None:
        self._verified_length = max(self._verified_length, length)

    def append(self, row):
        if type(row) is not self._sealed_type:
            row = self._seal_entry(row)
        self._shareable = self._shareable and type(row) is self._sealed_type
        super().append(row)

    def extend(self, rows):
        for row in tuple(rows) if rows is self else rows:
            self.append(row)

    def __deepcopy__(self, memo):
        result = []
        memo[id(self)] = result
        result.extend(deepcopy(row, memo) for row in self)
        return result

    def __setitem__(self, key, value):
        changed_at = self._first_changed_index(key)
        self._require_mutable_tail(changed_at)
        replacement = type(self)(value if isinstance(key, slice) else (value,))
        super().__setitem__(key, replacement if isinstance(key, slice) else replacement[0])
        self._invalidate_prefix(changed_at)
        self._shareable = self._shareable and replacement.shareable

    def __delitem__(self, key):
        changed_at = self._first_changed_index(key)
        self._require_mutable_tail(changed_at)
        super().__delitem__(key)
        self._invalidate_prefix(changed_at)

    def _first_changed_index(self, key) -> int:
        if isinstance(key, slice):
            start, _, step = key.indices(len(self))
            return start if step == 1 else 0
        position = index(key)
        return position if position >= 0 else position + len(self)

    def _invalidate_prefix(self, changed_at: int) -> None:
        if changed_at < self._verified_length:
            self._generation = object()
            self._verified_length = 0

    def _require_mutable_tail(self, changed_at: int) -> None:
        if changed_at < self._rollback_floor:
            raise TypeError("Cannot rewrite committed journal rows during a rules transaction")

    def _discard_tail(self, length: int) -> None:
        list.__delitem__(self, slice(length, None))
        self._invalidate_prefix(length)

    @contextmanager
    def rollback_tail(self):
        """Borrow finalized rows and remove this transaction's tail on failure."""
        floor = self._rollback_floor
        length, shareable = len(self), self._shareable
        self._rollback_floor = length
        try:
            yield
        except Exception:
            self._discard_tail(length)
            self._shareable = shareable
            raise
        finally:
            self._rollback_floor = floor

    __iadd__ = __imul__ = _reject_mutation
    clear = insert = pop = remove = reverse = sort = _reject_mutation


class OpportunityJournal(SealedJournal):
    """Append-only priority history with a reusable canonical SHA-256 prefix."""

    def __init__(self, rows=()):
        self._prefix = None
        super().__init__(rows)

    def snapshot(self):
        result = OpportunityJournal()
        list.extend(result, self)
        result._prefix = self._prefix
        return result

    __setitem__ = __delitem__ = _reject_mutation

    def _discard_tail(self, length: int) -> None:
        super()._discard_tail(length)
        if self._prefix is not None and self._prefix[1] > length:
            self._prefix = None

    def hash_through_rows(self, opening: bytes):
        """Return an independent hash after the opening bracket and row bytes."""
        if self._prefix is not None and self._prefix[0] == opening:
            _, count, prior = self._prefix
            digest = prior.copy()
        else:
            count = 0
            digest = hashlib.sha256(opening)
        for row in self[count:]:
            if count:
                digest.update(b",")
            digest.update(row.canonical_bytes())
            count += 1
        self._prefix = (opening, count, digest)
        return digest.copy()
