"""Ordinary one-copy cast triggers constructed from committed Casualty facts."""
from collections.abc import Mapping
from copy import deepcopy
from .casualty_model import FixedCasualtySpec, CASUALTY_FIELD, CASUALTY_SEMANTIC_KEY, CasualtyPaymentSet
from .errors import StateInvariantError
from .model import StackItem
from .rules.casting import casualty_costs
from .storm import spell_copy_template


def casualty_trigger_items(host, *, spell, card, program):
    if CASUALTY_FIELD not in spell.context:
        return ()
    try:
        paid = CasualtyPaymentSet.from_wire(spell.context[CASUALTY_FIELD], casualty_costs.compiled_casualty_specs(host, card))
    except (TypeError, ValueError) as exc:
        raise StateInvariantError('Casualty trigger differs from its paid source instance') from exc
    committed = spell.context.get('fixed_cast_lifecycle_cost_objects', ())
    if (not isinstance(committed, (list, tuple)) or len(committed) != len(paid.entries)
            or any(not isinstance(row, Mapping) or row.get('card_ref') != ref
                   or row.get('logical_object_id') != incarnation
                   for row, (_, ref, incarnation) in zip(committed, paid.entries))):
        raise StateInvariantError('Casualty sacrifice differs from its committed cost incarnation')
    template = spell_copy_template(host, spell, program)
    triggers = []
    for spec, victim, incarnation in paid.entries:
        fact = spec.payment_fact({'ref': victim, 'logical_object_id': incarnation})
        ref = host._next_ref('S')
        triggers.append(StackItem(
            stack_id=host._stable_runtime_id('stack', ref), ref=ref, kind='triggered_ability',
            controller=spell.controller, label=spell.label + ' — Casualty', source_object_id=card.object_id,
            semantic_key=CASUALTY_SEMANTIC_KEY, visibility=list(host.seats), context={
                'copy_count': 1, 'copy_template': deepcopy(template), CASUALTY_FIELD: fact,
                'casualty_spec': spec.to_dict()}))
    return tuple(triggers)


def validated_casualty_trigger(item):
    if item.semantic_key != CASUALTY_SEMANTIC_KEY:raise StateInvariantError('Casualty owner received another trigger')
    try:
        spec = FixedCasualtySpec.from_dict(item.context.get('casualty_spec'))
        CasualtyPaymentSet.from_wire(item.context.get(CASUALTY_FIELD), (spec,), exact=True)
    except (ValueError, TypeError) as exc:raise StateInvariantError('Casualty trigger lost its paid declaration') from exc
    count = item.context.get('copy_count');template = item.context.get('copy_template')
    if type(count) is not int or count != 1 or not isinstance(template, Mapping):
        raise StateInvariantError('Casualty copy specification changed')
    return 1, deepcopy(dict(template))
