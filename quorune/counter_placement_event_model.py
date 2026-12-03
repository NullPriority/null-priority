from __future__ import annotations

"""Closed identities and immutable committed counter occurrence facts."""

from collections.abc import Mapping
from dataclasses import dataclass
from .replacement.immutable import FrozenMap

COUNTER_PLACEMENT_EVENT='counter.put'
SINGLE_COUNTER_EVENT='counter.single_put'
COUNTER_EVENT_CAPABILITY='trigger.event.normalized_counter_placement'
COUNTER_EVENT_MECHANIC='trigger-event-normalized-counter-placement'
FIRST_COUNTER_RECEIPT_EVENT = "counter.first_receipt"
FIRST_COUNTER_RECEIPT_CAPABILITY = "trigger.event.first_counter_receipt_this_turn"
FIRST_COUNTER_RECEIPT_VARIANT = "first_counter_receipt_this_turn"


@dataclass(frozen=True, slots=True)
class FirstCounterReceipt:
    placement_event_id: str
    recipient_incarnation: str


def first_counter_receipt_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
        {"field": "amount", "op": "gte", "value": 1},
    ]}


PROLIFERATE_ORDER_VERSION_FIELD = "proliferate_order_version"


def has_canonical_proliferate_choice_order(effect):
    if PROLIFERATE_ORDER_VERSION_FIELD not in effect:
        return False
    version = effect[PROLIFERATE_ORDER_VERSION_FIELD]
    if (
        type(version) is not int or version != 1
        or set(effect) != {"op", PROLIFERATE_ORDER_VERSION_FIELD}
        or effect["op"] != "proliferate"
    ):
        raise ValueError("Canonical proliferate requires its closed version-one ordering field")
    return True


def counter_placement_condition_names_kind(condition):
    if not isinstance(condition, Mapping):
        return False
    if set(condition) == {"field", "op", "value"}:
        return (condition["field"] == "counter" and condition["op"] == "eq"
                and type(condition["value"]) is str and bool(condition["value"]))
    clauses = condition.get("all")
    return isinstance(clauses, (list, tuple)) and any(map(counter_placement_condition_names_kind, clauses))


def counter_quantity_provenance_version(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported counter quantity provenance version")
    return value


@dataclass(frozen=True,slots=True)
class CounterPlacementOccurrence:
    context: FrozenMap

    def __post_init__(self):
        object.__setattr__(self,'context',FrozenMap(self.context))
        value=self.context
        if type(value.get('amount')) is not int or value['amount']<=0 or type(value.get('counter')) is not str or not value['counter']:
            raise ValueError('Counter placement occurrence requires a positive actual quantity')
        if any(type(value.get(field)) is not str or not value[field] for field in ('card','card_object_identity','event_id','placing_player','controller','owner')):
            raise ValueError('Counter placement occurrence identity is unavailable')
