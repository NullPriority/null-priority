from __future__ import annotations

"""Printed Bloodthirst values and their conditional entry descriptors."""

from dataclasses import dataclass
import re
from typing import Any, Literal


BLOODTHIRST_MECHANIC = "bloodthirst"
BLOODTHIRST_LABEL = BLOODTHIRST_MECHANIC.title()
BLOODTHIRST_COUNTER = "+1/+1"
BLOODTHIRST_CONDITION = "opponent_was_dealt_damage_this_turn"
BLOODTHIRST_HANDLER_ID = (
    "replacement.zone.conditional-self-entry-counter.v1"
)
BLOODTHIRST_X_HANDLER_ID = "replacement.zone.bloodthirst-x.v1"


class BloodthirstError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class BloodthirstSpec:
    """One printed CR 702.54 instance, independent of the other instances."""

    amount: int | Literal["X"]

    def __post_init__(self) -> None:
        if type(self.amount) is str and self.amount == "X":
            return
        if type(self.amount) is not int or self.amount < 1:
            raise BloodthirstError(
                f"{BLOODTHIRST_LABEL} requires a positive integer or X"
            )

    @classmethod
    def parse(cls, line: str) -> BloodthirstSpec | None:
        match = re.fullmatch(
            rf"{BLOODTHIRST_MECHANIC}\s+([1-9][0-9]*|X)\.?",
            line.strip(),
            re.IGNORECASE | re.ASCII,
        )
        if match is None:
            return None
        value = match[1].upper()
        return cls("X" if value == "X" else int(value))

    @property
    def capabilities(self) -> tuple[str, ...]:
        base = ("counter.producer.bloodthirst",)
        # The fixed capability alone cannot authorize a variable quantity.
        if self.amount == "X":
            return (*base, "counter.producer.bloodthirst_x")
        return base

    def entry_amount(self, opponent_damage: int | None) -> int:
        if self.amount != "X":
            return self.amount
        if type(opponent_damage) is not int or opponent_damage < 0:
            raise BloodthirstError("Bloodthirst X requires a captured damage total")
        return opponent_damage

    @property
    def handler_id(self) -> str:
        return BLOODTHIRST_X_HANDLER_ID if self.amount == "X" else BLOODTHIRST_HANDLER_ID

    def handler_descriptor(self) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "schema_version": 1,
            "event": "zone.change",
            "condition": BLOODTHIRST_CONDITION,
            "counter_name": BLOODTHIRST_COUNTER,
            "amount": self.amount,
            "rule_id": "702.54b" if self.amount == "X" else "702.54a",
        }


__all__ = [
    "BLOODTHIRST_CONDITION",
    "BLOODTHIRST_COUNTER",
    "BLOODTHIRST_HANDLER_ID",
    "BLOODTHIRST_X_HANDLER_ID",
    "BLOODTHIRST_LABEL",
    "BLOODTHIRST_MECHANIC",
    "BloodthirstError",
    "BloodthirstSpec",
]
