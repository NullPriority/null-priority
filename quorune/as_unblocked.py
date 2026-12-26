from __future__ import annotations

"""Typed CR609.4 combat assignment permission with unchanged blocked status."""

from dataclasses import dataclass
from typing import Any, Mapping

from .native_rules import native as _native_codecs


AS_UNBLOCKED_CAPABILITY = 'combat.damage.assignment.as_unblocked'
AS_UNBLOCKED_HANDLER = 'ability.static.as-unblocked-assignment.v1'
CONDITIONAL_AS_UNBLOCKED_HANDLER = 'continuous.as-unblocked-assignment.public-state.v1'
TEMPORARY_AS_UNBLOCKED_MECHANIC = 'temporary-as-unblocked-assignment'


@dataclass(frozen=True, slots=True)
class AsUnblockedAssignmentPermission:
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('Unsupported as-unblocked assignment permission version')

    def to_dict(self):
        return _native_codecs.wire_as_unblocked_assignment_permission(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]):
        fields = _native_codecs.decode_as_unblocked_assignment_permission(value)
        if fields is None:
            raise ValueError('As-unblocked assignment permissions have a closed schema')
        return cls(**fields)


def can_assign_as_unblocked(fragments):
    return any(isinstance(fragment,AsUnblockedAssignmentPermission) for fragment in fragments)
