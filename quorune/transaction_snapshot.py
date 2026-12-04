"""Copy the native transaction state graph while preserving its shared references."""

from __future__ import annotations

import copy
from typing import Any, TypeVar


SNAPSHOT_ATOMIC_TYPES = frozenset((str, int, float, bool, type(None)))
_TransactionState = TypeVar("_TransactionState")


def _copy_card_map(cards: dict[str, Any], memo: dict[int, Any], card_type: type) -> dict[str, Any]:
    result: dict[str, Any] = {}
    memo[id(cards)] = result
    for key, card in cards.items():
        if type(card) is card_type and id(card) not in memo:
            detached = _copy_native_slots(card, memo)
        else:
            detached = copy.deepcopy(card, memo)
        result[key if type(key) is str else copy.deepcopy(key, memo)] = detached
    return result


def _copy_native_slots(
    record: _TransactionState, memo: dict[int, Any], *, card_type: type | None = None,
) -> _TransactionState:
    kind = type(record)
    result = object.__new__(kind)
    memo[id(record)] = result
    for field_name in kind.__slots__:
        try:
            value = getattr(record, field_name)
        except AttributeError:
            # Standard deepcopy also omits an unset slot.
            continue
        if card_type is not None and field_name == "cards" and type(value) is dict and id(value) not in memo:
            value = _copy_card_map(value, memo, card_type)
        elif type(value) not in SNAPSHOT_ATOMIC_TYPES:
            value = copy.deepcopy(value, memo)
        setattr(result, field_name, value)
    return result


def copy_transaction_state(
    state: _TransactionState, memo: dict[int, Any], state_type: type, card_type: type,
) -> _TransactionState:
    """Use the fast slot path only for the exact supplied native types."""
    if type(state) is state_type and id(state) not in memo:
        return _copy_native_slots(state, memo, card_type=card_type)
    return copy.deepcopy(state, memo)
