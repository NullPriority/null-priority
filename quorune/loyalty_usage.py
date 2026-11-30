"""Committed per-incarnation loyalty usage with the historical first-use shape."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


LOYALTY_TURN_MARKER_FIELD = "loyalty_activated_turn_sequence"
LOYALTY_USAGE_FIELD = "loyalty_activation_usage"
LOYALTY_USAGE_CAPABILITY = "activation.loyalty.committed_usage"


@dataclass(frozen=True, slots=True)
class CountedLoyaltyUsage:
    logical_object_id: str
    turn_sequence: int
    count: int

    def __post_init__(self):
        if (type(self.logical_object_id) is not str or not self.logical_object_id
                or type(self.turn_sequence) is not int or self.turn_sequence < 0
                or type(self.count) is not int or self.count < 2):
            raise ValueError("Counted loyalty usage requires its exact incarnation, turn and repeated count")

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "logical_object_id": self.logical_object_id,
                "turn_sequence": self.turn_sequence, "count": self.count}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "logical_object_id", "turn_sequence", "count"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Counted loyalty usage has a closed version-one shape")
        return cls(value["logical_object_id"], value["turn_sequence"], value["count"])


def committed_loyalty_uses(
    annotations: Mapping[str, Any], *, logical_object_id: str, turn_sequence: int,
) -> int:
    """Read current usage and interpret the existing marker as one paid use."""
    marker = annotations.get(LOYALTY_TURN_MARKER_FIELD)
    if marker != turn_sequence:
        return 0
    if type(marker) is not int:
        raise ValueError("The loyalty turn marker must be an integer")
    if LOYALTY_USAGE_FIELD not in annotations:
        return 1
    usage = CountedLoyaltyUsage.from_dict(annotations[LOYALTY_USAGE_FIELD])
    if (usage.logical_object_id, usage.turn_sequence) != (logical_object_id, turn_sequence):
        raise ValueError("Repeated loyalty usage changed its original incarnation or turn")
    return usage.count


def loyalty_usage_after_payment(
    annotations: Mapping[str, Any], *, logical_object_id: str, turn_sequence: int,
) -> dict[str, Any] | None:
    """Prepare an optional count after a successful payment without mutating state."""
    count = 1 + committed_loyalty_uses(annotations,logical_object_id=logical_object_id,turn_sequence=turn_sequence)
    if count == 1:
        return None
    return CountedLoyaltyUsage(logical_object_id,turn_sequence,count).to_dict()
