"""Command-card ability availability for trusted catalog records (CR 313–315).

This does not create programs, authorize a variant, or replace a program's
active-zone check. Emblems, commanders and planar cards retain their owners.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from .variant_setup import Kind

if TYPE_CHECKING:
    from .model import CardInstance


class Ability(Enum):
    STATIC = "static"
    TRIGGERED = "triggered"
    ACTIVATED = "activated"


_PRINTED_ROLES = {
    "Vanguard": Kind.VANGUARD,
    "Scheme": Kind.SCHEME,
    "Ongoing Scheme": Kind.SCHEME,
    "Conspiracy": Kind.CONSPIRACY,
}


@dataclass(frozen=True, slots=True, repr=False)
class CommandSource:
    role: Kind
    logical_object_id: str
    zone: str
    face_down: bool

    @classmethod
    def capture(cls, host, card: CardInstance, *, zone: str | None = None) -> CommandSource | None:
        if card.object_kind != "card":
            return None
        record = host.card_record(card)
        if record is None:
            return None
        role = _PRINTED_ROLES.get(record.type_line)
        if role is None:
            return None
        return cls(role, card.logical_object_id, card.zone if zone is None else zone, card.face_down)

    def permits(self, ability: Ability) -> bool:
        if (self.zone != "command" or not isinstance(ability, Ability)
                or type(self.face_down) is not bool or type(self.logical_object_id) is not str
                or not self.logical_object_id.strip()):
            return False
        if self.role is Kind.VANGUARD:
            return True
        if self.face_down is not False:
            return False
        if self.role is Kind.CONSPIRACY:
            return ability in (Ability.STATIC, Ability.TRIGGERED)
        return self.role is Kind.SCHEME


def may_observe(host, card: CardInstance, zone: str, *, include_static: bool = False) -> bool:
    """Filter concealed supplements before either LKI or live ability reads.

    The batch departure roster also supplies replacement sources. Face-up
    cards still need their existing active-zone, trust and ability checks.
    """
    if zone != "command" or not card.face_down:
        return True
    source = CommandSource.capture(host, card, zone=zone)
    return source is None or source.permits(Ability.TRIGGERED) or (
        include_static and source.permits(Ability.STATIC)
    )
