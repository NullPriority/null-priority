from __future__ import annotations

"""Conspire declarations and disjoint payments in declaration order."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from quorune.native_rules import translated_wire as _generated_decode



CONSPIRE_CAPABILITY = 'casting.additional_cost.conspire_fixed_tap'
CONSPIRE_HANDLER = 'casting.conspire.fixed-tap.v1'
CONSPIRE_FIELD = 'conspire_paid'
CONSPIRE_SEMANTIC_KEY = 'builtin:conspire'
_INSTANCE = re.compile(r'[A-Za-z0-9:_-]+')


def validate_conspire_fact(value):
    if (not isinstance(value, Mapping) or set(value) != {'schema_version', 'instance_id', 'objects'}
            or type(value['schema_version']) is not int or value['schema_version'] != 1
            or type(value['instance_id']) is not str or _INSTANCE.fullmatch(value['instance_id']) is None
            or not isinstance(value['objects'], (list, tuple)) or len(value['objects']) != 2):
        raise ValueError('Conspire needs one paid instance and two object incarnations')
    rows = []
    for row in value['objects']:
        if (not isinstance(row, Mapping) or set(row) != {'ref', 'logical_object_id'}
                or any(type(row[key]) is not str or not row[key] for key in row)):
            raise ValueError('Conspire paid object identity is malformed')
        rows.append(dict(row))
    if len({row['ref'] for row in rows}) != 2 or len({row['logical_object_id'] for row in rows}) != 2:
        raise ValueError('Conspire requires two distinct object incarnations')
    return {'schema_version': 1, 'instance_id': value['instance_id'], 'objects': rows}


@dataclass(frozen=True, slots=True)
class FixedConspireSpec:
    instance_id: str
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or type(self.instance_id) is not str or _INSTANCE.fullmatch(self.instance_id) is None):
            raise ValueError('Conspire declaration identity is malformed')

    def to_dict(self):
        return {'schema_version': self.schema_version, 'instance_id': self.instance_id}

    @classmethod
    def from_dict(cls, value):
        if cls is FixedConspireSpec:
            native = _generated_decode("decode_fixed_conspire_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'instance_id'}:
            raise ValueError('Conspire declaration fields are closed')
        return cls(**dict(value))

    def payment_fact(self, objects):
        return validate_conspire_fact({**self.to_dict(), 'objects': list(objects)})


@dataclass(frozen=True, slots=True)
class _PaidPair:
    """Detached identities used by the ledger. Mutable wire rows never back its indexes."""
    instance_id: str
    objects: tuple[tuple[str, str], ...]

    @classmethod
    def from_wire(cls, raw) -> _PaidPair:
        fact = validate_conspire_fact(raw)
        return cls(fact['instance_id'], tuple(
            (row['ref'], row['logical_object_id']) for row in fact['objects']))

    def to_wire(self) -> dict:
        return {'schema_version': 1, 'instance_id': self.instance_id,
            'objects': [{'ref': ref, 'logical_object_id': identity} for ref, identity in self.objects]}


@dataclass(frozen=True, slots=True)
class ConspireLedger:
    """Shared accumulation for option generation, commitment and trigger verification."""
    _pairs: tuple[_PaidPair, ...] = ()

    @property
    def facts(self) -> tuple[dict, ...]:
        return tuple(pair.to_wire() for pair in self._pairs)

    @property
    def refs(self) -> frozenset[str]:
        return frozenset(ref for pair in self._pairs for ref, _ in pair.objects)

    def extend(self, fact: dict) -> ConspireLedger | None:
        """Validate on every ingress, including option assembly outside wire decoding."""
        pair = _PaidPair.from_wire(fact)
        if any(previous.instance_id == pair.instance_id for previous in self._pairs):
            raise ValueError('Duplicate Conspire payment')
        identities = {identity for previous in self._pairs for _, identity in previous.objects}
        refs = self.refs
        if any(ref in refs or identity in identities for ref, identity in pair.objects):
            return None
        return ConspireLedger((*self._pairs, pair))

    @classmethod
    def from_wire(cls, raw) -> ConspireLedger:
        if isinstance(raw, Mapping):
            raw = (raw,)
        elif not isinstance(raw, (list, tuple)) or len(raw) < 2:
            raise ValueError('Malformed Conspire payments')
        ledger = cls()
        for row in raw:
            updated = ledger.extend(row)
            if updated is None:
                raise ValueError('Conspire cannot reuse a creature')
            ledger = updated
        return ledger

    def to_wire(self):
        # Preserve the original singleton wire shape for saved casts.
        if not self._pairs:
            raise ValueError('An unpaid spell must omit the Conspire field')
        return self._pairs[0].to_wire() if len(self._pairs) == 1 else list(self.facts)


def bind_conspire_payments(specs: tuple[FixedConspireSpec, ...], raw) -> tuple[tuple[FixedConspireSpec, dict], ...]:
    facts = ConspireLedger.from_wire(raw).facts
    selected = {fact['instance_id'] for fact in facts}
    paid = tuple(spec for spec in specs if spec.instance_id in selected)
    if (len({spec.instance_id for spec in specs}) != len(specs)
            or [spec.instance_id for spec in paid] != [fact['instance_id'] for fact in facts]):
        raise ValueError('Conspire source contract changed')
    return tuple(zip(paid, facts, strict=True))
