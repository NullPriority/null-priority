from __future__ import annotations

"""Pure Conspire trigger construction from the committed tap payments."""

from collections.abc import Mapping
from copy import deepcopy
from .conspire_model import FixedConspireSpec, CONSPIRE_FIELD, CONSPIRE_SEMANTIC_KEY, bind_conspire_payments
from .errors import StateInvariantError
from .model import StackItem
from .rules.casting.conspire_costs import effective_conspire_specs
from .storm import spell_copy_template


def conspire_trigger_items(host, *, spell, card, program):
    if CONSPIRE_FIELD not in spell.context:
        return ()
    try:
        payments = bind_conspire_payments(
            effective_conspire_specs(
                host,
                spell.controller,
                card,
                origin=spell.context.get('cast_origin'),
                cast_type_line=spell.context.get('cast_type_line'),
            ),
            spell.context[CONSPIRE_FIELD],
        )
    except ValueError as exc:
        raise StateInvariantError('Conspire trigger does not match its paid source instance') from exc
    items = []
    for spec, fact in payments:
        ref = host._next_ref('S')
        items.append(StackItem(stack_id=host._stable_runtime_id('stack', ref), ref=ref, kind='triggered_ability',
            controller=spell.controller, label=spell.label + ' — Conspire', source_object_id=card.object_id,
            semantic_key=CONSPIRE_SEMANTIC_KEY, visibility=list(host.seats),
            context={'copy_count': 1, 'copy_template': spell_copy_template(host, spell, program),
                CONSPIRE_FIELD: fact, 'conspire_spec': spec.to_dict()}))
    return tuple(items)


def validated_conspire_trigger(item):
    if item.semantic_key != CONSPIRE_SEMANTIC_KEY:
        raise StateInvariantError('Conspire owner received another trigger')
    try:
        spec = FixedConspireSpec.from_dict(item.context.get('conspire_spec'))
        bind_conspire_payments((spec,), item.context.get(CONSPIRE_FIELD))
    except (ValueError, TypeError) as exc:
        raise StateInvariantError('Conspire trigger payment contract is malformed') from exc
    count = item.context.get('copy_count')
    template = item.context.get('copy_template')
    if type(count) is not int or count != 1 or not isinstance(template, Mapping):
        raise StateInvariantError('Conspire trigger copy specification changed')
    return 1, deepcopy(dict(template))
