"""One printed Casualty declaration and its sealed sacrifice payment fact."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from .power_sacrifice_model import power_sacrifice_predicate

CASUALTY_CAPABILITY = 'casting.additional_cost.casualty_fixed'
CASUALTY_HANDLER = 'casting.casualty.fixed-sacrifice.v1'
CASUALTY_FIELD = 'casualty_paid'
CASUALTY_SEMANTIC_KEY = 'builtin:casualty'


@dataclass(frozen=True, slots=True)
class FixedCasualtySpec:
    instance_id: str
    minimum_power: int
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1 or type(self.instance_id) is not str
                or re.fullmatch(r'[A-Za-z0-9:_-]+', self.instance_id) is None):
            raise ValueError('Casualty declaration identity is malformed')
        power_sacrifice_predicate(self.minimum_power)

    def to_dict(self):
        return {'schema_version': self.schema_version, 'instance_id': self.instance_id, 'minimum_power': self.minimum_power}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'instance_id', 'minimum_power'}:
            raise ValueError('Casualty declaration has a closed schema')
        return cls(**dict(value))

    def payment_fact(self, card):
        return validate_casualty_fact({**self.to_dict(), 'object': dict(card)})


def validate_casualty_fact(value):
    if not isinstance(value, Mapping) or set(value) != {'schema_version', 'instance_id', 'minimum_power', 'object'}:
        raise ValueError('Casualty payment fact has a closed schema')
    spec = FixedCasualtySpec.from_dict({key: value[key] for key in ('schema_version', 'instance_id', 'minimum_power')})
    card = value['object']
    if not isinstance(card, Mapping) or set(card) != {'ref', 'logical_object_id'} or any(type(v) is not str or not v for v in card.values()):
        raise ValueError('Casualty payment requires one retained creature incarnation')
    return {**spec.to_dict(), 'object': dict(card)}


@dataclass(frozen=True, slots=True)
class CasualtyPaymentSet:
    """Paid instances in payment order, with one distinct incarnation per instance."""

    entries: tuple[tuple[FixedCasualtySpec, str, str], ...]

    def __post_init__(self):
        if not isinstance(self.entries, tuple) or not self.entries:
            raise ValueError('Expected at least one paid Casualty declaration')
        for entry in self.entries:
            if (not isinstance(entry, tuple) or len(entry) != 3
                    or not isinstance(entry[0], FixedCasualtySpec)
                    or any(type(value) is not str or not value for value in entry[1:])):
                raise ValueError('Malformed Casualty payment')
        self.require_distinct(tuple(spec for spec, _, _ in self.entries))
        if any(len({entry[i] for entry in self.entries}) != len(self.entries) for i in (1, 2)):
            raise ValueError('Casualty costs cannot share a creature')

    @staticmethod
    def require_distinct(specs):
        if len({spec.instance_id for spec in specs}) != len(specs):
            raise ValueError('Duplicate Casualty declaration')

    @classmethod
    def from_wire(cls, raw, declarations, *, exact=False):
        # v1 singleton records retain their original spelling on replay.
        if isinstance(raw, list):
            if len(raw) < 2:
                raise ValueError('A grouped Casualty payment needs multiple entries')
            rows = raw
        else:
            rows = [raw]
        cls.require_distinct(declarations)
        allowed = {spec.instance_id: spec for spec in declarations}
        entries = []
        for row in rows:
            fact = validate_casualty_fact(row)
            spec = allowed.get(fact['instance_id'])
            if spec is None or spec.minimum_power != fact['minimum_power']:
                raise ValueError('Payment does not match a Casualty declaration')
            entries.append((spec, fact['object']['ref'], fact['object']['logical_object_id']))
        if exact and tuple(entry[0] for entry in entries) != declarations:
            raise ValueError('Casualty payment order or count changed')
        return cls(tuple(entries))

    def to_wire(self):
        rows = [spec.payment_fact({'ref': ref, 'logical_object_id': incarnation})
                for spec, ref, incarnation in self.entries]
        return rows[0] if len(rows) == 1 else rows
