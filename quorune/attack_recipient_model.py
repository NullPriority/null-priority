"""Stable reference and incarnation identity for an attack recipient."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping


class AttackTransitionError(ValueError):
    """A declaration-time attack transition is malformed or stale."""


def _identity(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise AttackTransitionError(f"{field} must be a nonempty string")
    return value


def _exact_mapping(
    value: Any,
    expected: set[str],
    *,
    field: str,
) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != expected:
        raise AttackTransitionError(f"{field} has a closed field set")
    return value


class AttackRecipientKind(str, Enum):
    PLAYER = "player"
    PLANESWALKER = "planeswalker"
    BATTLE = "battle"


@dataclass(frozen=True, slots=True)
class AttackRecipient:
    kind: AttackRecipientKind
    reference: str
    defending_player: str
    logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, AttackRecipientKind):
            raise AttackTransitionError("Unsupported attack-recipient kind")
        _identity(self.reference, field="Attack recipient reference")
        _identity(
            self.defending_player,
            field="Attack recipient defending player",
        )
        if self.kind is AttackRecipientKind.PLAYER:
            if self.logical_object_id is not None:
                raise AttackTransitionError(
                    "Player attack recipients have no logical object identity"
                )
            if self.reference != self.defending_player:
                raise AttackTransitionError(
                    "A player recipient must identify the defending player"
                )
        elif type(self.logical_object_id) is not str or not self.logical_object_id:
            raise AttackTransitionError(
                "Permanent attack recipients require logical identity"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "reference": self.reference,
            "defending_player": self.defending_player,
            "logical_object_id": self.logical_object_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AttackRecipient":
        data = _exact_mapping(
            value,
            {
                "kind",
                "reference",
                "defending_player",
                "logical_object_id",
            },
            field="Attack recipient",
        )
        try:
            kind = AttackRecipientKind(data["kind"])
        except (TypeError, ValueError) as exc:
            raise AttackTransitionError(
                "Unsupported attack-recipient kind"
            ) from exc
        return cls(
            kind=kind,
            reference=data["reference"],
            defending_player=data["defending_player"],
            logical_object_id=data["logical_object_id"],
        )
