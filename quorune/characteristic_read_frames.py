from __future__ import annotations

"""Scoped characteristic reads and detached source views."""

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Mapping
from functools import wraps


@dataclass(frozen=True,slots=True)
class CharacteristicStateView:
    original: Any
    cards: Mapping
    players: Mapping

    def __getattr__(self,name):return getattr(self.original,name)


@dataclass(frozen=True,slots=True)
class CharacteristicReadHost:
    original: Any
    state: Any

    def __getattr__(self,name):
        value=getattr(self.original,name)
        if getattr(value,'__self__',None) is self.original and hasattr(value,'__func__'):
            return value.__func__.__get__(self,type(self))
        return value


@dataclass(slots=True)
class _CharacteristicReadFrame:
    host: Any
    values: dict = field(default_factory=dict)
    active: set = field(default_factory=set)
    identities: dict = field(default_factory=dict)
    oracle_programs: dict[tuple[object, str], tuple[Any, ...]] | None = None
    card_rows: dict[tuple[object, int, str], Any] | None = None


_FRAME = ContextVar('quorune_characteristic_read_frame', default=None)


@dataclass(slots=True)
class _PinnedProgramReads:
    registry: Any
    oracle_programs: dict[tuple[object, str], tuple[Any, ...]] = field(default_factory=dict)
    trigger_events: dict[object, frozenset[str] | None] = field(default_factory=dict)


_ORACLE_BATCH: ContextVar[_PinnedProgramReads | None] = ContextVar(
    "quorune_characteristic_oracle_batch", default=None,
)


@contextmanager
def pinned_oracle_program_reads(registry):
    """Share Oracle candidate lookups while one verified rules batch owns the registry."""
    existing = _ORACLE_BATCH.get()
    if existing is not None and existing.registry is registry:
        yield
        return
    token = _ORACLE_BATCH.set(_PinnedProgramReads(registry))
    try:
        yield
    finally:
        _ORACLE_BATCH.reset(token)


def characteristic_oracle_program_cache(registry):
    batch = _ORACLE_BATCH.get()
    if batch is not None and batch.registry is registry:
        return batch.oracle_programs
    frame = _FRAME.get()
    if frame is None or getattr(frame.host, "semantics", None) is not registry:
        return None
    if frame.oracle_programs is None:
        frame.oracle_programs = {}
    return frame.oracle_programs


def read_pinned_trigger_events(registry, build) -> frozenset[str] | None:
    batch = _ORACLE_BATCH.get()
    if batch is None or batch.registry is not registry:
        return None
    identity = registry._oracle_lookup_identity
    if identity not in batch.trigger_events:
        batch.trigger_events[identity] = build(registry)
    return batch.trigger_events[identity]


def characteristic_card_row_cache(database):
    frame = _FRAME.get()
    if frame is None or getattr(frame.host, "card_db", None) is not database:
        return None
    if frame.card_rows is None:
        frame.card_rows = {}
    return frame.card_rows


@contextmanager
def characteristic_read_frame(host):
    current = _FRAME.get()
    if current is not None and current.host is host:
        yield current
        return
    token = _FRAME.set(_CharacteristicReadFrame(host))
    try:
        yield _FRAME.get()
    finally:
        _FRAME.reset(token)


@contextmanager
def release_characteristic_reads(host):
    """Suspend clockless read reuse before exposing a possibly mutating observer."""
    current = _FRAME.get()
    if current is None or current.host is not host:
        yield
        return
    token = _FRAME.set(None)
    try:
        yield
    finally:
        _FRAME.reset(token)
        current.values.clear()


_READ_ATOMS = frozenset((type(None), bool, int, float, str, bytes))


def _copy_read_value(value, memo):
    # Characteristic payloads are mostly plain JSON values. Keep the standard
    # copy protocol for typed rules objects and preserve graph aliases from
    # either path, including tuples that participate in a cycle.
    kind = type(value)
    if kind in _READ_ATOMS:
        return value
    identity = id(value)
    if identity in memo:
        return memo[identity]
    if kind is dict and all(type(key) is str for key in value):
        result = {}
        memo[identity] = result
        for key, item in value.items():
            result[key] = item if type(item) in _READ_ATOMS else _copy_read_value(item, memo)
        return result
    if kind is list:
        result = []
        memo[identity] = result
        result.extend(item if type(item) in _READ_ATOMS else _copy_read_value(item, memo) for item in value)
        return result
    if kind is tuple:
        if all(type(item) in _READ_ATOMS for item in value):
            return value
        result = tuple(_copy_read_value(item, memo) for item in value)
        return memo.setdefault(identity, result)
    return deepcopy(value, memo)


def memoized_characteristic_read(host, key, read, *, identity=None):
    outer_frame = _FRAME.get()
    with characteristic_read_frame(host) as frame:
        if identity is not None:
            frame.identities[id(identity)] = identity
        if key in frame.values:
            return _copy_read_value(frame.values[key], {})
        # An in-progress read retains its existing recursion/error behavior;
        # no provisional value becomes authority for another query.
        if key in frame.active:
            return read()
        frame.active.add(key)
        try:
            value = read()
            if frame is outer_frame:
                frame.values[key] = _copy_read_value(value, {})
            return value
        finally:
            frame.active.remove(key)


def characteristic_read_method(read):
    @wraps(read)
    def scoped(host, *args, **kwargs):
        with characteristic_read_frame(host):
            return read(host, *args, **kwargs)
    return scoped
