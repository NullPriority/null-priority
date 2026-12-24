from __future__ import annotations

"""Immutable fixed mana Emerge declaration; no payment or state mutation."""

from dataclasses import dataclass
import hashlib
import re
from collections.abc import Mapping

from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap
from .util import stable_json


EMERGE_CAPABILITY = 'casting.alternative_cost.emerge_fixed_mana'
EMERGE_HANDLER = 'casting.cost.emerge.fixed-mana.v1'
EMERGE_FIELD = 'emerge'
EMERGE_TEMPLATE_PREFIX = 'fixed-mana-emerge-v'
EMERGE_ARTIFACT_CAPABILITY = 'casting.alternative_cost.emerge_from_artifact'
_MANA_KEYS = frozenset(('GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'))


@dataclass(frozen=True, slots=True)
class FixedManaEmergeSpec:
    instance_id: str
    requirements: FrozenMap
    schema_version: int = 1
    quality: str = 'creature'

    def __post_init__(self):
        if (type(self.schema_version) is not int or type(self.quality) is not str
                or (self.schema_version, self.quality) not in ((1, 'creature'), (2, 'artifact'))
                or type(self.instance_id) is not str
                or re.fullmatch(r'[A-Za-z0-9:_-]+', self.instance_id) is None
                or not isinstance(self.requirements, Mapping)
                or set(self.requirements) != _MANA_KEYS
                or any(type(n) is not int or n < 0 for n in self.requirements.values())):
            raise ValueError('Emerge requires one closed fixed ordinary mana declaration')
        if not isinstance(self.requirements, FrozenMap):
            object.__setattr__(self, 'requirements', FrozenMap(self.requirements))

    @property
    def template_id(self) -> str:
        return f'{EMERGE_TEMPLATE_PREFIX}{self.schema_version}'

    @property
    def capabilities(self):
        if self.schema_version == 1:
            return (EMERGE_CAPABILITY,)
        return (EMERGE_CAPABILITY, EMERGE_ARTIFACT_CAPABILITY)

    @property
    def sacrifice_query(self) -> ObjectQuerySpec:
        # Only the type varies. Never let a descriptor redirect the controller,
        # visibility or zone, even when the supplied query is otherwise valid.
        return ObjectQuerySpec(zones=('battlefield',), controller='$actor',
            types_all=(self.quality,), known_to_actor=True)

    def to_dict(self):
        result = {'schema_version': self.schema_version, 'instance_id': self.instance_id,
            'requirements': dict(self.requirements)}
        if self.schema_version == 2:
            result['quality'] = self.quality
        return result

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError('Emerge declaration must be a mapping')
        fields = {'schema_version', 'instance_id', 'requirements'}
        if value.get('schema_version') == 2:
            fields.add('quality')
        if set(value) != fields:
            raise ValueError('Emerge declaration fields are incomplete or unknown')
        return cls(**dict(value))

    @property
    def fingerprint(self):
        return hashlib.sha256(stable_json(self.to_dict()).encode('utf-8')).hexdigest()

    def reduce_total(self, requirements, sacrificed_mana_value):
        """Reduce the supplied total after increases; preserve every color."""
        if (type(sacrificed_mana_value) is not int or sacrificed_mana_value < 0
                or not isinstance(requirements, Mapping) or set(requirements) != _MANA_KEYS
                or any(type(n) is not int or n < 0 for n in requirements.values())):
            raise ValueError('Emerge reduction requires exact current mana value and total cost')
        result = dict(requirements)
        result['GENERIC'] = max(0, result['GENERIC'] - sacrificed_mana_value)
        return result


@dataclass(frozen=True, slots=True)
class EmergeSelection:
    """Announcement snapshot. The mana value stays locked after total calculation."""

    spec: FixedManaEmergeSpec
    object_id: str
    ref: str
    zone_change_counter: int
    mana_value: int

    def __post_init__(self):
        if (not isinstance(self.spec, FixedManaEmergeSpec)
                or type(self.object_id) is not str or not self.object_id
                or type(self.ref) is not str or not self.ref
                or type(self.zone_change_counter) is not int or self.zone_change_counter < 0
                or type(self.mana_value) is not int or self.mana_value < 0):
            raise ValueError('Emerge sacrifice selection is malformed')

    @property
    def option_id(self) -> str:
        return f'emerge:{self.spec.instance_id}:{self.ref}:{self.zone_change_counter}'

    def to_dict(self):
        return {'spec': self.spec.to_dict(), 'object_id': self.object_id, 'ref': self.ref,
            'zone_change_counter': self.zone_change_counter, 'mana_value': self.mana_value}

    @classmethod
    def from_dict(cls, value):
        fields = {'spec', 'object_id', 'ref', 'zone_change_counter', 'mana_value'}
        if type(value) is not dict or set(value) != fields:
            raise ValueError('Emerge sacrifice selection is malformed')
        return cls(FixedManaEmergeSpec.from_dict(value['spec']), value['object_id'], value['ref'],
            value['zone_change_counter'], value['mana_value'])
