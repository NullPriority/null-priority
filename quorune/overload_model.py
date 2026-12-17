from __future__ import annotations

"""A fixed Overload price bound to normal and overloaded typed spell bodies."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from .replacement.immutable import FrozenMap
from .spell_text_variants import SpellTextVariantKind, validated_variant_mana, spell_body_fingerprint


OVERLOAD_CAPABILITY = SpellTextVariantKind.OVERLOAD.capability
OVERLOAD_FIELD = SpellTextVariantKind.OVERLOAD.value
OVERLOAD_BOUNDARY = SpellTextVariantKind.OVERLOAD.boundary
OVERLOAD_NORMAL = SpellTextVariantKind.OVERLOAD.normal_role
OVERLOAD_PAID = SpellTextVariantKind.OVERLOAD.paid_role


def overloaded_rules_text(rules_text: str) -> str:
    """CR 702.96a,c / 612.1. Input is rules text without reminder text."""
    return re.sub(r'\btarget\b', 'each', rules_text, flags=re.IGNORECASE)


def overload_body_fingerprint(effects, target_schema):
    return spell_body_fingerprint(effects, target_schema)


@dataclass(frozen=True, slots=True)
class FixedManaOverloadSpec:
    instance_id: str
    requirements: FrozenMap
    normal_fingerprint: str
    overloaded_fingerprint: str
    schema_version: int = 1

    def __post_init__(self):
        object.__setattr__(self, 'requirements', validated_variant_mana(self.instance_id, self.requirements,
            self.normal_fingerprint, self.overloaded_fingerprint, self.schema_version))

    def to_dict(self):
        return {'schema_version': self.schema_version, 'instance_id': self.instance_id,
            'requirements': dict(self.requirements), 'normal_fingerprint': self.normal_fingerprint,
            'overloaded_fingerprint': self.overloaded_fingerprint}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {'schema_version', 'instance_id', 'requirements',
                'normal_fingerprint', 'overloaded_fingerprint'}):
            raise ValueError('Overload declaration fields are closed')
        return cls(**dict(value))
