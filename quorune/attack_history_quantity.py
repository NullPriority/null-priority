"""Immutable descriptor for declared opponent count queries."""

from dataclasses import dataclass

CAPABILITY = "quantity_expression.opponents_attacked_this_turn"


@dataclass(frozen=True, slots=True)
class OpponentsAttacked:
    def to_dict(self):
        return {"kind": "opponents_attacked_this_turn", "schema_version": 1}

    @classmethod
    def from_dict(cls, raw):
        if type(raw.get("schema_version")) is not int or raw != cls().to_dict():
            raise ValueError("Invalid opponents attacked quantity")
        return cls()
