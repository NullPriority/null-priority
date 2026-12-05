"""Detach transaction state with the shared native snapshot copier."""

from __future__ import annotations

from copy import deepcopy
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


def borrow_checkpoint_card_fields(
    card: Any, fields: tuple[str, ...], serialized: frozenset[str],
) -> dict[str, Any] | None:
    """Borrow plain values only for synchronous checkpoint serialization."""
    borrow = getattr(_native, "borrow_checkpoint_card_fields", None)
    return None if borrow is None else borrow(card, fields, serialized)


def borrow_checkpoint_card_batch(cards, card_type, members, layout):
    """Borrow a stock prefix while preserving the pending row and live iterator."""
    batch = getattr(_native, "borrow_checkpoint_card_batch", None)
    if batch is None or getattr(_native, "borrow_checkpoint_card_fields", None) is not _NATIVE_CARD_BORROW:
        return None
    return batch(cards, card_type, members, layout)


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
    return _native.copy_transaction_snapshot(
        state, memo, state_type, card_type, deepcopy, object.__new__, journal_types, **options,
    )
