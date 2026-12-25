"""Wire identity for a triggered creature-token movement prohibition."""

from collections.abc import Mapping
from dataclasses import dataclass

from .native_rules import native
native_triggered_token_protection_fragment = native.native_triggered_token_protection_fragment
native_validate_triggered_token_protection_fragment = native.native_validate_triggered_token_protection_fragment

CAPABILITY = "zone.permission.triggered_creature_token_move_prohibition"
HANDLER = "ability.static.triggered-token-movement-prohibition.v1"
FRAGMENT_KIND = "triggered_token_move_prohibition"


@dataclass(frozen=True, slots=True)
class TriggeredTokenMoveProhibitionSpec:
    def to_dict(self):
        return native_triggered_token_protection_fragment()

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Triggered token protection requires one static fragment")
        native_validate_triggered_token_protection_fragment(value)
        return cls()


@dataclass(frozen=True, slots=True)
class TriggeredTokenMovementCause:
    """An explicit move request's live resolving occurrence, never a client input."""

    stack_ref: str
    stack_id: str
    controller: str
    actor: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.stack_ref, self.stack_id, self.controller, self.actor)):
            raise ValueError("Triggered token move cause requires an exact authoritative source and actor")
