from __future__ import annotations

"""Scoped characteristic reads and detached source views."""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Mapping
from functools import cache, wraps
from inspect import getattr_static
from types import GetSetDescriptorType, MemberDescriptorType
from weakref import WeakKeyDictionary

from .native_rules import native as _quorune_rules_native
from .native_rules import same_ordered_objects
from .transaction_snapshot import frozen_snapshot_protocol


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

    @property
    def semantics(self):
        return self.original.semantics

    @property
    def card_db(self):
        return self.original.card_db

    def __getattr__(self,name):
        value=getattr(self.original,name)
        if getattr(value,'__self__',None) is self.original and hasattr(value,'__func__'):
            return value.__func__.__get__(self,type(self))
        return value


@dataclass(slots=True)
class _ObjectTableRead:
    original: Any
    members: tuple
    queries: int = 1
    failed_shapes: set[tuple[bool, bool, bool]] = field(default_factory=set)
    has_keywords: bool = False
    has_state: bool = False
    has_counters: bool = False
    table: Any = None


@dataclass(slots=True)
class _CharacteristicReadFrame:
    host: Any
    values: dict = field(default_factory=dict)
    active: set = field(default_factory=set)
    identities: dict = field(default_factory=dict)
    oracle_programs: dict[tuple[object, str], tuple[Any, ...]] | None = None
    card_rows: dict[tuple[object, int, str], Any] | None = None
    source_rulings_hashes: dict[tuple, str] | None = None
    compiled_descriptors: dict[object, dict[str, Any]] | None = None
    object_table: _ObjectTableRead | None = None


_FRAME = ContextVar('quorune_characteristic_read_frame', default=None)


@dataclass(slots=True)
class _PinnedProgramReads:
    registry: Any
    spec_capabilities: Mapping[str, frozenset[str]] | None = None
    oracle_programs: dict[tuple[object, str], tuple[Any, ...]] = field(default_factory=dict)
    oracle_groups: dict[object, dict[str, tuple[Any, ...]] | None] = field(default_factory=dict)
    oracle_group_misses: dict[object, int] = field(default_factory=dict)
    trigger_events: dict[object, frozenset[str] | None] = field(default_factory=dict)
    state_observer_interest: dict[object, Any] = field(default_factory=dict)
    compiled_descriptors: dict[object, dict[str, Any]] = field(default_factory=dict)
    source_rulings_hashes: dict[tuple, str] = field(default_factory=dict)


_ORACLE_BATCH: ContextVar[_PinnedProgramReads | None] = ContextVar(
    "quorune_characteristic_oracle_batch", default=None,
)
_UNPREPARED_ORACLE_GROUPS = object()


@contextmanager
def pinned_oracle_program_reads(registry, *, catalog=None):
    """Share program and catalog inputs while one verified rules batch owns them."""
    pin = getattr(type(catalog), 'pinned_reads', None)
    with pin(catalog) if pin is not None else nullcontext():
        existing = _ORACLE_BATCH.get()
        if existing is not None and existing.registry is registry:
            yield
            return
        token = _ORACLE_BATCH.set(_PinnedProgramReads(registry))
        try:
            yield
        finally:
            _ORACLE_BATCH.reset(token)


def pinned_engine_program_reads(engine):
    """Pin the catalog and Oracle program inputs for an engine action."""
    registry = getattr(engine, "semantics", None)
    if registry is None:
        return nullcontext()
    return pinned_oracle_program_reads(registry, catalog=getattr(engine, "card_db", None))


def read_default_spec_capability_index(current, discover):
    """Verify the default face index once per synchronous program-read batch.

    Explicit discovery refreshes replace the index. Resets or unverifiable file
    stamps leave no current index. Both require a fresh discovery even in a batch.
    """
    batch = _ORACLE_BATCH.get()
    if batch is None:
        return discover()
    if current is None or current is not batch.spec_capabilities:
        batch.spec_capabilities = discover()
    return batch.spec_capabilities


def read_oracle_program_candidates(registry, oracle_id: str):
    """Read the scoped candidates, or the current registry rows when unscoped."""
    if type(oracle_id) is not str:
        return registry._programs.values()
    batch = _ORACLE_BATCH.get()
    groups = None
    if batch is not None and batch.registry is registry:
        cache = batch.oracle_programs
        identity = registry._oracle_lookup_identity
        if type(registry._programs) is dict:
            groups = batch.oracle_groups.get(identity, _UNPREPARED_ORACLE_GROUPS)
    else:
        frame = _FRAME.get()
        if frame is None or getattr(frame.host, "semantics", None) is not registry:
            return registry._programs.values()
        if frame.oracle_programs is None:
            frame.oracle_programs = {}
        cache = frame.oracle_programs
        identity = registry._oracle_lookup_identity

    if groups is None or groups is _UNPREPARED_ORACLE_GROUPS:
        key = (identity, oracle_id)
        candidates = cache.get(key)
        if candidates is not None:
            return candidates
        return _prepare_oracle_candidate_miss(
            registry, oracle_id, cache, key, batch if groups is _UNPREPARED_ORACLE_GROUPS else None,
        )

    candidates = groups.get(oracle_id, ())
    return candidates if candidates is not None else registry._programs.values()


def _prepare_oracle_candidate_miss(registry, oracle_id, cache, key, grouping_batch):
    if grouping_batch is not None:
        identity = key[0]
        misses = grouping_batch.oracle_group_misses.get(identity, 0) + 1
        grouping_batch.oracle_group_misses[identity] = misses
        # Small batches use individual scans. Larger ones group the snapshot once.
        if misses >= 8:
            groups = _quorune_rules_native.prepare_oracle_program_groups(registry._programs)
            if identity is not registry._oracle_lookup_identity:
                return registry._programs.values()
            grouping_batch.oracle_groups[identity] = groups
            if groups is not None:
                candidates = groups.get(oracle_id, ())
                return candidates if candidates is not None else registry._programs.values()
    prepare_bucket = getattr(_quorune_rules_native, "prepare_oracle_program_bucket", None)
    candidates = (
        prepare_bucket(registry._programs, oracle_id)
        if prepare_bucket is not None and type(registry._programs) is dict
        else tuple(program for program in registry._programs.values() if program.oracle_id == oracle_id)
    )
    cache[key] = candidates
    return candidates


_STOCK_NATIVE_ORACLE_SELECTOR = getattr(_quorune_rules_native, "select_oracle_programs", None)
_ORACLE_SCOPE_READERS = (_FRAME, _ORACLE_BATCH, _prepare_oracle_candidate_miss, _STOCK_NATIVE_ORACLE_SELECTOR)


def read_pinned_trigger_events(registry, build) -> frozenset[str] | None:
    batch = _ORACLE_BATCH.get()
    if batch is None or batch.registry is not registry:
        return None
    identity = registry._oracle_lookup_identity
    if identity not in batch.trigger_events:
        batch.trigger_events[identity] = build(registry)
    return batch.trigger_events[identity]


def read_pinned_state_interest(registry, build):
    batch = _ORACLE_BATCH.get()
    if batch is None or batch.registry is not registry:
        return build(registry)
    identity = registry._oracle_lookup_identity
    if identity not in batch.state_observer_interest:
        batch.state_observer_interest[identity] = build(registry)
    return batch.state_observer_interest[identity]


_MISSING_CATALOG_ATTRIBUTE = object()


def _stored_catalog_matches(host, database):
    kind = type(host)
    if (getattr_static(kind, "__getattribute__", None) is not object.__getattribute__
            or getattr_static(kind, "card_db", _MISSING_CATALOG_ATTRIBUTE) is not _MISSING_CATALOG_ATTRIBUTE):
        return False
    storage = getattr_static(kind, "__dict__", None)
    if (type(storage) not in (GetSetDescriptorType, MemberDescriptorType) or storage.__name__ != "__dict__"
            or not any(base is storage.__objclass__ for base in type.__getattribute__(kind, "__mro__"))):
        return False
    try:
        values = storage.__get__(host, kind)
    except AttributeError:
        return False
    # A custom dictionary key can invoke equality even under the builtin getter.
    return (type(values) is dict and all(type(key) is str for key in values)
            and values.get("card_db") is database)


def characteristic_card_row_cache(database, *, create=True):
    frame = _FRAME.get()
    if frame is None:
        return None
    if not create:
        # A speculative trust read can still fall back to the live getter.
        if frame.card_rows is not None and _stored_catalog_matches(frame.host, database):
            return frame.card_rows
        return None
    if getattr(frame.host, "card_db", None) is not database:
        return None
    if frame.card_rows is None:
        frame.card_rows = {}
    return frame.card_rows


def characteristic_source_rulings_cache(database):
    frame = _FRAME.get()
    if frame is None or getattr(frame.host, "card_db", None) is not database:
        return None
    batch = _ORACLE_BATCH.get()
    if batch is not None and getattr(frame.host, "semantics", None) is batch.registry:
        return batch.source_rulings_hashes
    if frame.source_rulings_hashes is None:
        frame.source_rulings_hashes = {}
    return frame.source_rulings_hashes


_REGISTRY_DESCRIPTORS = WeakKeyDictionary()


@cache
def _semantics_module():
    # Import lazily to avoid the registry / characteristic reader cycle.
    from . import semantics
    return semantics


def _compiled_descriptor_cache(frame):
    batch = _ORACLE_BATCH.get()
    if batch is not None and getattr(frame.host, "semantics", None) is batch.registry:
        if type(batch.registry) is _semantics_module().SemanticRegistry:
            # The native reader admits immutable descriptor shapes and keys by value.
            # Keep them outside registry snapshots and retire them on program changes.
            identity = batch.registry._oracle_lookup_identity
            current = _REGISTRY_DESCRIPTORS.get(batch.registry)
            if current is None or current[0] is not identity:
                current = identity, {}
                _REGISTRY_DESCRIPTORS[batch.registry] = current
            return current[1]
        return batch.compiled_descriptors
    if frame.compiled_descriptors is None:
        frame.compiled_descriptors = {}
    return frame.compiled_descriptors


_native_read_compiled_descriptor = getattr(_quorune_rules_native, "read_compiled_descriptor", None)


def read_compiled_descriptor(value, decode, *, can_reuse=None):
    """Read a closed immutable model, checking reuse only inside a native scope."""
    if _native_read_compiled_descriptor is not None:
        frame = _FRAME.get()
        if frame is not None and (can_reuse is None or can_reuse(value)):
            return _native_read_compiled_descriptor(
                value, decode, _compiled_descriptor_cache(frame),
            )
    return decode(value)


_STOCK_FRAGMENT_DESCRIPTOR_READER = read_compiled_descriptor
_STOCK_FRAGMENT_DESCRIPTOR_CODE = read_compiled_descriptor.__code__
_STOCK_NATIVE_DESCRIPTOR_READER = _native_read_compiled_descriptor
_STOCK_DESCRIPTOR_CACHE_SELECTOR = _compiled_descriptor_cache
_STOCK_DESCRIPTOR_CACHE_SELECTOR_CODE = _compiled_descriptor_cache.__code__


def _fragment_descriptor_memo_unobserved(read, decode) -> bool:
    if (read is not _STOCK_FRAGMENT_DESCRIPTOR_READER
            or read.__code__ is not _STOCK_FRAGMENT_DESCRIPTOR_CODE
            or _native_read_compiled_descriptor is not _STOCK_NATIVE_DESCRIPTOR_READER):
        return False
    frame = _FRAME.get()
    if frame is None or _native_read_compiled_descriptor is None:
        return True
    select_cache = _compiled_descriptor_cache
    if (select_cache is not _STOCK_DESCRIPTOR_CACHE_SELECTOR
            or select_cache.__code__ is not _STOCK_DESCRIPTOR_CACHE_SELECTOR_CODE):
        return False
    batch = _ORACLE_BATCH.get()
    if batch is None:
        cache = frame.compiled_descriptors
    elif (type(frame.host).__getattribute__ is object.__getattribute__
          and getattr_static(frame.host, "semantics", None) is batch.registry
          and getattr_static(type(batch.registry), "__get__", None) is None):
        if type(batch.registry) is _semantics_module().SemanticRegistry:
            retained = _REGISTRY_DESCRIPTORS.get(batch.registry)
            cache = retained[1] if retained is not None and retained[0] is batch.registry._oracle_lookup_identity else None
        else:
            cache = batch.compiled_descriptors
    else:
        # Choosing the live memo can invoke a semantics descriptor.
        return False
    return cache is None or decode not in cache


def read_native_object_table(rows, include_keywords, include_state, include_counters, prepare):
    """Reuse an exact detached row sequence within the current read frame."""
    frame = _FRAME.get()
    if frame is None or len(rows) > 512:
        return None
    current = frame.object_table
    if (current is None or current.original is not rows
            or (type(rows) is not tuple and not same_ordered_objects(rows, current.members))):
        frame.object_table = _ObjectTableRead(rows, tuple(rows))
        return None
    current.queries += 1
    if (current.table is not None and (current.has_keywords or not include_keywords)
            and (current.has_state or not include_state) and (current.has_counters or not include_counters)):
        return current.table
    # Packing a single view costs more than one Python query. Warm the native
    # index only after callers have reused the same observation.
    if current.queries < 3:
        return None
    shape = (current.has_keywords or include_keywords, current.has_state or include_state,
             current.has_counters or include_counters)
    if shape in current.failed_shapes:
        return None
    table = prepare(*shape)
    if table is None:
        current.failed_shapes.add(shape)
        return None
    current.table = table
    current.has_keywords, current.has_state, current.has_counters = shape
    return table


@contextmanager
def characteristic_read_frame(host):
    current = _FRAME.get()
    if current is not None and current.host is host:
        yield current
        return
    from .ability_fragments import compiled_fragment_read_scope
    from .declaration_fragments import declaration_descriptor_read_scope

    token = _FRAME.set(_CharacteristicReadFrame(host))
    try:
        with (
            compiled_fragment_read_scope(read_compiled_descriptor, memo_unobserved=_fragment_descriptor_memo_unobserved),
            declaration_descriptor_read_scope(read_compiled_descriptor),
        ):
            yield _FRAME.get()
    finally:
        _FRAME.reset(token)


def invalidate_characteristic_reads(host):
    frame = _FRAME.get()
    if frame is not None and frame.host is host:
        frame.values.clear()
        frame.object_table = None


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
        invalidate_characteristic_reads(host)


def _copy_root_read(value, *, deepcopy_compatible=False):
    if value is None or value is True or value is False or type(value) in (str, int, float, bytes) or (type(value) is tuple and not value):
        return value
    if (not deepcopy_compatible and (protocol := frozen_snapshot_protocol(deepcopy)) is not None
            and _quorune_rules_native.copy_characteristic_snapshot is _STOCK_NATIVE_ROOT_COPY):
        return _STOCK_NATIVE_ROOT_COPY(value, deepcopy, frozen_slots=protocol)
    return _quorune_rules_native.copy_characteristic_snapshot(
        value, deepcopy, deepcopy_compatible=deepcopy_compatible,
    )


_STOCK_ROOT_COPY = _copy_root_read
_STOCK_ROOT_COPY_CODE = _copy_root_read.__code__
_STOCK_NATIVE_ROOT_COPY = getattr(_quorune_rules_native, "copy_characteristic_snapshot", None)
_STOCK_ROOT_MAPPING = dict
_COPY_MAPPING_ROOT = getattr(_quorune_rules_native, "copy_characteristic_mapping_snapshot", None)
_COPY_LIBRARY_FIELDS = getattr(_quorune_rules_native, "copy_characteristic_read", None)
_PROJECT_LIBRARY_FIELDS = getattr(_quorune_rules_native, "project_cached_characteristic_fields", None)


def _uses_stock_root_copy(full_copy):
    return (full_copy is _STOCK_ROOT_COPY and _copy_root_read is _STOCK_ROOT_COPY
            and _copy_root_read.__code__ is _STOCK_ROOT_COPY_CODE
            and _STOCK_NATIVE_ROOT_COPY is not None
            and getattr(_quorune_rules_native, "copy_characteristic_snapshot", None) is _STOCK_NATIVE_ROOT_COPY)


def copy_characteristic_base(value, full_copy, construct):
    """Detach the evaluator's shallow snapshot in the existing copy owner."""
    if (_COPY_MAPPING_ROOT is not None and construct is _STOCK_ROOT_MAPPING
            and type(value) is _STOCK_ROOT_MAPPING and _uses_stock_root_copy(full_copy)):
        return _COPY_MAPPING_ROOT(value, deepcopy)
    return full_copy(construct(value), deepcopy_compatible=True)


def copy_detached_library_base(value, full_copy):
    if (_COPY_LIBRARY_FIELDS is not None and _PROJECT_LIBRARY_FIELDS is not None
            and _uses_stock_root_copy(full_copy)):
        return _COPY_LIBRARY_FIELDS(value, deepcopy_compatible=True)
    return None


CHARACTERISTIC_SELECTION_MISS = object()
# Inputs consumed by public object rows, rule names and quantity reducers.
_OBJECT_QUERY_FIELDS = (
    "type_line", "name", "additional_rules_names", "colors", "keywords", "mana_value",
    "power", "toughness", "mana_cost",
    "defense", "loyalty", "hand_modifier", "life_modifier",
    "oracle_text", "executable_oracle_text", "color_indicator",
    "ability_fragments", "activated_abilities",
)


def cached_characteristic_selection(host, key, selection, default):
    frame = _FRAME.get()
    if frame is None or frame.host is not host:
        return CHARACTERISTIC_SELECTION_MISS
    snapshot = frame.values.get(key, CHARACTERISTIC_SELECTION_MISS)
    if snapshot is CHARACTERISTIC_SELECTION_MISS:
        return snapshot
    if type(selection) is tuple:
        return _quorune_rules_native.project_cached_characteristic_fields(
            snapshot, selection, CHARACTERISTIC_SELECTION_MISS,
        )
    return _quorune_rules_native.lookup_cached_characteristic_scalar(
        snapshot, selection, default, CHARACTERISTIC_SELECTION_MISS,
    )


_PROJECT_OWNED_FIELDS = getattr(_quorune_rules_native, "project_owned_characteristic_fields", None)


def select_owned_characteristics(fields, selection, default):
    if type(selection) is not tuple:
        return fields.get(selection, default)
    if _PROJECT_OWNED_FIELDS is not None:
        projected = _PROJECT_OWNED_FIELDS(fields, selection, CHARACTERISTIC_SELECTION_MISS)
        if projected is not CHARACTERISTIC_SELECTION_MISS:
            return projected
    return fields


def read_characteristic_field(host, card, field, default=None, **options):
    frame = _FRAME.get()
    if frame is not None and frame.host is host and getattr(type(host), "_effective_card_selection", None) is not None:
        return host._effective_card_selection(card, field, default, **options)
    return host._effective_card_data(card, **options).get(field, default)


def read_compiled_characteristics(host, card, selection, default=None):
    frame = _FRAME.get()
    if frame is not None and frame.host is host and getattr(type(host), "_read_compiled_base_selection", None) is not None:
        return host._read_compiled_base_selection(card, selection, default)
    fields = host._read_compiled_base(card)
    return fields if type(selection) is tuple else fields.get(selection, default)


def read_characteristic_fields(host, card, fields, *, _retain_activated_models=False, **options):
    """Detach related fields together so aliases share the same copy memo."""
    frame = _FRAME.get()
    if frame is not None and frame.host is host:
        if _retain_activated_models:
            typed = getattr(host, "_typed_activation_characteristics", None)
            if typed is not None:
                return typed(card, fields, **options)
        select = getattr(host, "_effective_card_selection", None)
        if select is not None:
            return select(card, fields, **options)
    return host._effective_card_data(card, **options)


def read_object_query_characteristics(host, card, **options):
    return read_characteristic_fields(host, card, _OBJECT_QUERY_FIELDS, **options)


_CHARACTERISTIC_READ_MISS = object()


@dataclass(frozen=True, slots=True)
class DetachedLibraryEvaluation:
    fields: dict[str, Any]


_STOCK_DEEPCOPY = deepcopy
_STOCK_DEEPCOPY_CODE = deepcopy.__code__
_STOCK_FROZEN_SNAPSHOT_PROTOCOL = frozen_snapshot_protocol
_STOCK_FROZEN_SNAPSHOT_PROTOCOL_CODE = frozen_snapshot_protocol.__code__
_STOCK_FROZEN_PROTOCOL = frozen_snapshot_protocol(_STOCK_DEEPCOPY)
_NATIVE_READ_IN_FRAME = _quorune_rules_native.read_characteristic_in_frame
_NATIVE_READ_ACTIVE_FRAME = _quorune_rules_native.read_active_characteristic_frame


def _uses_stock_frame_copy():
    return (
        _copy_root_read is _STOCK_ROOT_COPY
        and _copy_root_read.__code__ is _STOCK_ROOT_COPY_CODE
        and _quorune_rules_native.copy_characteristic_snapshot is _STOCK_NATIVE_ROOT_COPY
        and deepcopy is _STOCK_DEEPCOPY
        and deepcopy.__code__ is _STOCK_DEEPCOPY_CODE
        and frozen_snapshot_protocol is _STOCK_FROZEN_SNAPSHOT_PROTOCOL
        and frozen_snapshot_protocol.__code__ is _STOCK_FROZEN_SNAPSHOT_PROTOCOL_CODE
    )


def memoized_characteristic_read(host, key, read, *, identity=None, library_fields=None, immutable=False):
    """Reuse reads in one frame. Only owners of immutable values may share their results."""
    if _uses_stock_frame_copy():
        result = _NATIVE_READ_ACTIVE_FRAME(
            _FRAME, host, key, read, identity, library_fields, immutable,
            DetachedLibraryEvaluation, _STOCK_DEEPCOPY, _STOCK_FROZEN_PROTOCOL,
            _CHARACTERISTIC_READ_MISS,
        )
        if result is not _CHARACTERISTIC_READ_MISS:
            return result
    frame = _FRAME.get()
    if frame is not None and frame.host is host:
        return _read_in_frame(frame, key, read, identity, retain=True,
                              library_fields=library_fields, immutable=immutable)
    with characteristic_read_frame(host) as frame:
        return _read_in_frame(frame, key, read, identity, retain=False,
                              library_fields=library_fields, immutable=immutable)


def seed_characteristic_snapshot(host, key, snapshot, *, identity=None, selection=None, default=None):
    """Install a caller-owned detached snapshot in the current frame and return a detached read."""
    frame = _FRAME.get()
    if frame is not None and frame.host is host:
        if identity is not None:
            frame.identities[id(identity)] = identity
        frame.values[key] = snapshot
    if selection is not None:
        if type(selection) is tuple:
            return _quorune_rules_native.project_cached_characteristic_fields(
                snapshot, selection, CHARACTERISTIC_SELECTION_MISS,
            )
        return _quorune_rules_native.lookup_cached_characteristic_scalar(
            snapshot, selection, default, CHARACTERISTIC_SELECTION_MISS,
        )
    return _copy_root_read(snapshot)


def read_frame_cached_snapshot(host, key):
    """Return the detached snapshot retained in the current frame, or CHARACTERISTIC_SELECTION_MISS."""
    frame = _FRAME.get()
    if frame is None or frame.host is not host:
        return CHARACTERISTIC_SELECTION_MISS
    return frame.values.get(key, CHARACTERISTIC_SELECTION_MISS)


def _read_in_frame(frame, key, read, identity, *, retain, library_fields=None, immutable=False):
    stock = _uses_stock_frame_copy()
    return _NATIVE_READ_IN_FRAME(
        frame, key, read, identity, retain, library_fields, immutable,
        DetachedLibraryEvaluation, _STOCK_DEEPCOPY,
        _STOCK_FROZEN_PROTOCOL if stock else None,
        None if stock else _copy_root_read,
    )


def characteristic_read_method(read):
    @wraps(read)
    def scoped(host, *args, **kwargs):
        with characteristic_read_frame(host):
            return read(host, *args, **kwargs)
    return scoped
