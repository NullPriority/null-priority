from __future__ import annotations

"""Typed fixed named-counter removal costs for activated abilities."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..counter_names import CounterStateError, normalized_counter_name


SOURCE_COUNTER_REMOVAL_COST_SCHEMA_VERSION = 1
ANNOUNCED_NAMED_COUNTER_COST_VERSION = 3
ANNOUNCED_NAMED_COUNTER_CAPABILITY = "activation.source_counter_removal.announced_named"


class SourceCounterRemovalCostError(ValueError):
    """A source-local counter-removal cost is malformed."""


@dataclass(frozen=True, slots=True)
class SourceCounterRemovalCost:
    counter_name: str | None
    amount: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, ANNOUNCED_NAMED_COUNTER_COST_VERSION}:
            raise SourceCounterRemovalCostError('Unsupported source counter-removal cost schema version')
        if self.schema_version == 2:
            if self.counter_name is not None or type(self.amount) is not int or self.amount not in {1, 2}:
                raise SourceCounterRemovalCostError('Any-kind source costs require one or two unspecified counters')
            return
        try:
            name = normalized_counter_name(self.counter_name)
        except CounterStateError as exc:
            raise SourceCounterRemovalCostError(str(exc)) from exc
        object.__setattr__(self, "counter_name", name)
        if self.schema_version == ANNOUNCED_NAMED_COUNTER_COST_VERSION:
            if type(self.amount) is not int or self.amount != 0:
                raise SourceCounterRemovalCostError("Announced named-counter costs require the zero descriptor value")
            return
        if type(self.amount) is not int or self.amount <= 0:
            raise SourceCounterRemovalCostError(
                "Source counter-removal cost amount must be positive"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "counter_name": self.counter_name,
            "amount": self.amount,
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "SourceCounterRemovalCost":
        if not isinstance(value, Mapping) or set(value) != {
            "schema_version",
            "counter_name",
            "amount",
        }:
            raise SourceCounterRemovalCostError(
                "Source counter-removal costs use a closed schema"
            )
        return cls(
            counter_name=value["counter_name"],
            amount=value["amount"],
            schema_version=value['schema_version'],
        )


def announced_named_counter_cost(ability):
    cost = ability.source_counter_removal_cost
    return cost if cost is not None and cost.schema_version == ANNOUNCED_NAMED_COUNTER_COST_VERSION else None


def named_counter_x(source, cost, requested=None):
    available = source.counters.get(cost.counter_name, 0)
    if (type(available) is not int or available < 0
            or requested is not None and (type(requested) is not int or requested < 0)):
        raise SourceCounterRemovalCostError("Announced named-counter facts require nonnegative integers")
    from _quorune_rules_native import named_counter_activation_x

    try:
        result = named_counter_activation_x(available, requested)
    except OverflowError as exc:
        raise SourceCounterRemovalCostError("Announced named-counter facts are outside the supported range") from exc
    if result is None:
        raise SourceCounterRemovalCostError("The source has fewer named counters than the announced cost")
    return result


def committed_counter_cost_log(ability, announced_x):
    cost = ability.source_counter_removal_cost
    if cost is None:
        return None
    details = cost.to_dict()
    if cost.schema_version == ANNOUNCED_NAMED_COUNTER_COST_VERSION:
        if type(announced_x) is not int or announced_x < 0:
            raise SourceCounterRemovalCostError("Committed named counters require their original announced cost")
        details["amount"] = announced_x
    return details


__all__ = [
    "SOURCE_COUNTER_REMOVAL_COST_SCHEMA_VERSION",
    "SourceCounterRemovalCost",
    "SourceCounterRemovalCostError",
]
