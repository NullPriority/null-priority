from __future__ import annotations

"""Immutable additional-cost identity and the resulting paid-entry fact."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from .replacement.immutable import FrozenMap


PAID_ENTRY_COPY_CAPABILITY = 'casting.additional.paid_entry_copy'
PAID_ENTRY_COPY_HANDLER = 'casting.additional.paid-entry-copy.v1'
PAID_ENTRY_COPY_FIELD = 'paid_entry_copy'
PAID_ENTRY_COPY_MECHANIC = 'paid-entry-copy-offspring'
SQUAD_ENTRY_COPY_MECHANIC = 'paid-entry-copy-squad'
SQUAD_ENTRY_COPY_CAPABILITY = 'casting.additional.squad_fixed_mana'
SQUAD_ENTRY_COPY_QUANTITY = '$context.paid_entry_copy_count'
MANA_KEYS = frozenset({'GENERIC', 'W', 'U', 'B', 'R', 'G', 'C'})


def printed_paid_entry_instances(record):
    """Include malformed siblings when checking whether all printed fees are owned."""
    return tuple(keyword.casefold() for keyword in re.findall(
        r'^[ \t]*(Offspring|Squad)\b', record.oracle_text, re.M | re.I))


def printed_paid_entry_spec(record, instance_id, keyword, *, material_line=None):
    """Use the same closed price grammar for compilation and precompiled fees."""
    from .util import mana_cost_to_vector
    if keyword not in ('offspring', 'squad') or printed_paid_entry_instances(record) != (keyword,):
        raise ValueError('Expected a single printed paid entry instance')
    line = next(line.strip() for line in record.oracle_text.splitlines()
                if re.match(keyword + r'\b', line.strip(), re.I))
    match = re.fullmatch(keyword + r' (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\.?(?:\s+\([^()]*\)\.?)?', line, re.I)
    if not match:
        raise ValueError('Unsupported printed paid entry price')
    if material_line is not None and material_line.strip().casefold() not in (keyword + ' ' + match['cost'].casefold(), keyword + ' ' + match['cost'].casefold() + '.'):
        raise ValueError('Printed and material fee disagree')
    requirements, complex_symbols = mana_cost_to_vector(match['cost'].upper())
    if complex_symbols:
        raise ValueError('Unsupported paid entry mana symbol')
    return PaidEntryCopySpec(instance_id, requirements, keyword=keyword)


@dataclass(frozen=True, slots=True)
class EntryPayment:
    instance_id: str
    keyword: str
    count: int

    def __post_init__(self):
        if (type(self.instance_id) is not str or not re.fullmatch(r'[A-Za-z0-9:_-]+', self.instance_id)
                or type(self.keyword) is not str or self.keyword not in {'offspring', 'squad'}
                or type(self.count) is not int or self.count < 1
                or self.keyword == 'offspring' and self.count != 1):
            raise ValueError('Paid entry copy fact is malformed or unsupported')


def payment_context(payments: tuple[EntryPayment, ...]):
    """Preserve v1 for one paid instance. v2 projects through the same zone fields."""
    if len(payments) == 1:
        payment, = payments
        return {'schema_version': 1, 'keyword': payment.keyword,
            'instance_id': payment.instance_id, 'count': payment.count}
    ids = [p.instance_id for p in payments]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('Expected distinct paid entry copy instances')
    return {'schema_version': 2, 'instance_id': ids,
        'keyword': {p.instance_id: p.keyword for p in payments},
        'count': {p.instance_id: p.count for p in payments}}


def entry_payments(value):
    """Decode the ordered receipt once for commit, zone transfer and replay."""
    if (not isinstance(value, Mapping) or set(value) != {'schema_version', 'keyword', 'instance_id', 'count'}
            or type(value['schema_version']) is not int):
        raise ValueError('Malformed paid entry copy fields')
    ids, keywords, counts = value['instance_id'], value['keyword'], value['count']
    if value['schema_version'] == 1:
        return (EntryPayment(ids, keywords, counts),)
    if (value['schema_version'] != 2 or not isinstance(ids, (list, tuple)) or len(ids) < 2
            or not all(type(key) is str for key in ids)
            or not isinstance(keywords, Mapping) or not isinstance(counts, Mapping)
            or set(ids) != set(keywords) or set(ids) != set(counts)):
        raise ValueError('Malformed paid entry copy bundle')
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate paid entry copy instance")
    return tuple(EntryPayment(key, keywords[key], counts[key]) for key in ids)


def validate_paid_entry_copy_fact(value):
    return payment_context(entry_payments(value))


def paid_entry_trigger_context(condition, context):
    """Narrow one committed entry for this observer only, before condition evaluation."""
    if not isinstance(condition, Mapping) or condition.get('field') != 'paid_entry_copy_instance':
        return context
    if not isinstance(context.get('paid_entry_copy_instance'), (tuple, list)):
        return context
    key = condition.get('value')
    ids = context['paid_entry_copy_instance']
    counts = context.get('paid_entry_copy_count')
    if (not isinstance(counts, Mapping) or not all(type(k) is str for k in ids)
            or len(ids) != len(set(ids)) or set(ids) != set(counts)
            or any(type(n) is not int or n < 1 for n in counts.values())):
        raise ValueError('Invalid paid entry event counts')
    if key not in ids:
        return None
    return {**context, 'paid_entry_copy_instance': key,
        'paid_entry_copy_count': context['paid_entry_copy_count'][key]}


@dataclass(frozen=True, slots=True)
class PaidEntryCopySpec:
    instance_id: str
    requirements: FrozenMap
    keyword: str = 'offspring'
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('Unknown paid entry cost schema')
        self.payment()
        if (not isinstance(self.requirements, Mapping) or set(self.requirements) != MANA_KEYS
                or any(type(n) is not int or n < 0 for n in self.requirements.values())
                or not any(self.requirements.values())):
            raise ValueError('Paid entry copy needs a positive fixed ordinary mana cost')
        if not isinstance(self.requirements, FrozenMap):
            object.__setattr__(self, 'requirements', FrozenMap(self.requirements))

    def payment(self, count=1):
        return EntryPayment(self.instance_id, self.keyword, count)

    def payment_fact(self, count=1):
        return payment_context((self.payment(count),))

    def to_dict(self):
        return {'schema_version': self.schema_version, 'keyword': self.keyword,
            'instance_id': self.instance_id, 'requirements': dict(self.requirements)}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'keyword', 'instance_id', 'requirements'}:
            raise ValueError('Paid entry copy cost fields are malformed')
        return cls(**dict(value))
