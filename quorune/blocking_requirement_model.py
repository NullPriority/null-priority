from __future__ import annotations

"""A resolved requirement for one attacker in the current combat."""

from dataclasses import dataclass

from .continuous_effect_values import ContinuousObjectIdentity


BLOCKING_REQUIREMENT_CAPABILITY='combat.block.requirement_this_combat'
BLOCKING_REQUIREMENT_OPERATION='require_blocking_this_combat'


@dataclass(frozen=True,slots=True)
class ResolvedBlockingRequirement:
    requirement_id:str
    attacker:ContinuousObjectIdentity
    blocker:ContinuousObjectIdentity | None

    def __post_init__(self):
        if type(self.requirement_id) is not str or not self.requirement_id:
            raise ValueError('Blocking requirements need a stable identity')
        if (not isinstance(self.attacker, ContinuousObjectIdentity)
                or self.blocker is not None
                and (not isinstance(self.blocker, ContinuousObjectIdentity)
                     or self.attacker.object_id == self.blocker.object_id)):
            raise ValueError('Blocking requirements need an exact attacker and any specified blocker')

    def to_dict(self):
        return {'schema_version': 1 if self.blocker is not None else 2, 'requirement_id': self.requirement_id,
                'attacker': self.attacker.to_dict(), 'blocker': self.blocker.to_dict() if self.blocker is not None else None}

    @classmethod
    def from_dict(cls,value):
        from .native_rules import native
        native_blocking_requirement_wire = native.native_blocking_requirement_wire

        if not native_blocking_requirement_wire(value):
            raise ValueError('Blocking requirements require an exact version and incarnation scope')
        blocker = value['blocker']
        return cls(value['requirement_id'], ContinuousObjectIdentity.from_dict(value['attacker']),
                   ContinuousObjectIdentity.from_dict(blocker) if blocker is not None else None)


def normalize_blocking_requirements(values):
    if not isinstance(values,(tuple,list)):raise ValueError('Combat blocking requirements must be an array')
    result=tuple(v if isinstance(v,ResolvedBlockingRequirement) else ResolvedBlockingRequirement.from_dict(v) for v in values)
    if len({v.requirement_id for v in result})!=len(result):raise ValueError('Blocking requirement identities must be unique')
    return result
