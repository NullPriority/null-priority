"""Detach transaction state with the shared native snapshot copier."""

from __future__ import annotations

from copy import deepcopy
from copyreg import dispatch_table
from dataclasses import _dataclass_getstate, _dataclass_setstate, fields
from types import GetSetDescriptorType, MemberDescriptorType
from enum import Enum, EnumType
from itertools import chain
from typing import Any, TypeVar

from .native_rules import native as _native


_TransactionState = TypeVar("_TransactionState")
_STANDARD_DEEPCOPY = deepcopy
_STANDARD_DEEPCOPY_CODE = deepcopy.__code__
_NATIVE_CARD_BORROW = getattr(_native, "borrow_checkpoint_card_fields", None)
_DISPATCH = deepcopy.__globals__.get("_deepcopy_dispatch", {})
_FLAT_CONTAINER_COPIERS = tuple(
    (owner, owner.__code__, owner.__defaults__) if owner is not None else None
    for owner in (deepcopy.__globals__.get("_deepcopy_list"), deepcopy.__globals__.get("_deepcopy_dict"),
                  deepcopy.__globals__.get("_deepcopy_atomic"),
                  deepcopy.__globals__.get("_keep_alive"))
)
_EMPTY_CONTAINER_COPIERS = (
    _DISPATCH.get(list), _DISPATCH.get(dict), deepcopy.__globals__.get("_keep_alive"), _FLAT_CONTAINER_COPIERS,
)


_FROZEN_STATE_HOOKS = (
    (_dataclass_getstate, _dataclass_getstate.__code__),
    (_dataclass_setstate, _dataclass_setstate.__code__),
)


_ENUM_DEEPCOPY = Enum.__deepcopy__
_ENUM_DEEPCOPY_CODE = _ENUM_DEEPCOPY.__code__


def _stock_frozen_copy_fields(model):
    kind = type(model)
    if kind is not type and kind is not EnumType:
        return None
    if (_STANDARD_DEEPCOPY.__globals__.get("_deepcopy_dispatch") is not _DISPATCH
            or _STANDARD_DEEPCOPY.__globals__.get("dispatch_table") is not dispatch_table
            or model in _DISPATCH or model in dispatch_table):
        return None
    if kind is EnumType:
        def inherited(name):
            return next((vars(base)[name] for base in model.__mro__ if name in vars(base)), None)

        attributes = inherited("__dict__")
        # Stock Enum deepcopy returns the member itself. The native copier
        # checks the member's dictionary for an instance-level override.
        if (inherited("__deepcopy__") is _ENUM_DEEPCOPY
                and _ENUM_DEEPCOPY.__code__ is _ENUM_DEEPCOPY_CODE
                and type(attributes) is GetSetDescriptorType and attributes.__name__ == "__dict__"
                and attributes.__objclass__ in model.__mro__
                and inherited("__getattribute__") in (object.__getattribute__, int.__getattribute__)
                and inherited("__getattr__") is None):
            return True
        return None
    if model.__bases__ != (object,):
        return None
    namespace = vars(model)
    if any(name in namespace for name in (
        "__getattribute__", "__getattr__", "__new__", "__reduce__", "__reduce_ex__",
        "__deepcopy__", "__getnewargs__", "__getnewargs_ex__", "__dict__",
    )):
        return None
    for name, (hook, code) in zip(("__getstate__", "__setstate__"), _FROZEN_STATE_HOOKS):
        if namespace.get(name) is not hook or hook.__code__ is not code:
            return None
    names = tuple(item.name for item in fields(model))
    for name in names:
        slot = namespace.get(name)
        if type(slot) is not MemberDescriptorType or slot.__objclass__ is not model or slot.__name__ != name:
            return None
    return names


_FROZEN_COPY_PROTOCOL = (_stock_frozen_copy_fields, object.__new__)
_FROZEN_COPY_AVAILABLE = getattr(_native, "FROZEN_SLOT_SNAPSHOT_ABI", None) == 1


def frozen_snapshot_protocol(copier):
    if (_FROZEN_COPY_AVAILABLE and copier is _STANDARD_DEEPCOPY
            and copier.__code__ is _STANDARD_DEEPCOPY_CODE):
        return _FROZEN_COPY_PROTOCOL
    return None


def borrow_checkpoint_card_fields(
    card: Any, fields: tuple[str, ...], serialized: frozenset[str],
) -> dict[str, Any] | None:
    """Borrow plain values only for synchronous checkpoint serialization."""
    borrow = getattr(_native, "borrow_checkpoint_card_fields", None)
    return None if borrow is None else borrow(card, fields, serialized)


def borrow_checkpoint_card_batch(cards, card_type, members, layout, *, identity_type=None):
    """Borrow a stock prefix while preserving the pending row and live iterator."""
    batch = getattr(_native, "borrow_checkpoint_card_batch", None)
    if batch is None or getattr(_native, "borrow_checkpoint_card_fields", None) is not _NATIVE_CARD_BORROW:
        return None
    if identity_type is None:
        return batch(cards, card_type, members, layout)
    return batch(cards, card_type, members, layout, identity_type=identity_type)


def finish_checkpoint_card_rows(cards, card_type, copy_payload, batch):
    if batch is None:
        rows, remaining = {}, cards.items()
    else:
        rows, pending, remaining = batch
        if pending is None:
            return rows
        # Resume the live iterator so later rows observe custom serializer mutations.
        remaining = chain((pending,), remaining)
    for object_id, card in remaining:
        rows[object_id] = card.to_dict(copy_payload=copy_payload) if type(card) is card_type else card.to_dict()
    return rows


def copy_transaction_state(
    state: _TransactionState, memo: dict[int, Any], state_type: type, card_type: type,
    journal_types: tuple[Any, ...] | None = None,
) -> _TransactionState:
    if _native is None:
        raise RuntimeError("Build the native rules extension to copy transaction snapshots")
    options = {}
    if (deepcopy is _STANDARD_DEEPCOPY and deepcopy.__code__ is _STANDARD_DEEPCOPY_CODE
            and getattr(_native, "EMPTY_TRANSACTION_CARD_FIELDS_ABI", None) == 1):
        options["empty_card_fields"] = _EMPTY_CONTAINER_COPIERS
    if (protocol := frozen_snapshot_protocol(deepcopy)) is not None:
        options["frozen_slots"] = protocol
    return _native.copy_transaction_snapshot(
        state, memo, state_type, card_type, deepcopy, object.__new__, journal_types, **options,
    )
