from __future__ import annotations

"""Pure cast-trigger construction from the admitted Replicate payment fact."""

from collections.abc import Mapping
from copy import deepcopy
from .errors import StateInvariantError
from .model import StackItem
from .replicate_model import (
    FixedManaReplicateSpec, REPLICATE_FIELD, REPLICATE_SEMANTIC_KEY, validate_replicate_fact,
)
from .rules.casting.replicate_costs import validate_replicate_commit
from .storm import spell_copy_template


def replicate_trigger_items(host, *, spell, card, program):
    try:
        payments = validate_replicate_commit(host, card, spell.context, seat=spell.controller)
    except (ValueError, TypeError) as exc:
        raise StateInvariantError("Replicate trigger does not match its paid source instance") from exc
    # Validate the full ordered batch before reserving any stack references.
    return tuple(_trigger(host, spell, card, program, spec, fact) for spec, fact in payments)


def _trigger(host, spell, card, program, spec, fact):
    ref = host._next_ref('S')
    template = spell_copy_template(host, spell, program)
    if card is not None and not template.get('copy_permanent_spell'):
        from .rules.casting.spell_text import CAST_TEXT_COPY_CHARACTERISTICS
        data = host._spell_copy_characteristics(card)
        types, _, _ = host._type_parts(str(data.get('type_line') or ''))
        if types and not types.intersection({'instant', 'sorcery'}):
            template['copy_permanent_spell'] = True
            template[CAST_TEXT_COPY_CHARACTERISTICS] = data
            if spell.context.get('aura_spell') and isinstance(spell.context.get('aura_enchant_spec'), Mapping):
                template['aura_spell'] = True
                template['aura_enchant_spec'] = deepcopy(dict(spell.context['aura_enchant_spec']))
                if isinstance(spell.context.get('target_schema_override'), Mapping):
                    template['target_schema_override'] = deepcopy(dict(spell.context['target_schema_override']))
    return StackItem(stack_id=host._stable_runtime_id('stack', ref), ref=ref, kind='triggered_ability',
        controller=spell.controller, label=spell.label + ' — Replicate', source_object_id=card.object_id,
        semantic_key=REPLICATE_SEMANTIC_KEY, visibility=list(host.seats),
        context={'copy_count': fact['count'], 'copy_template': template,
            REPLICATE_FIELD: fact, 'replicate_spec': spec.to_dict()})


def validated_replicate_trigger(item):
    if item.semantic_key != REPLICATE_SEMANTIC_KEY:
        raise StateInvariantError('Replicate owner received another trigger')
    try:
        fact = validate_replicate_fact(item.context.get(REPLICATE_FIELD))
        spec = FixedManaReplicateSpec.from_dict(item.context.get('replicate_spec'))
    except (ValueError, TypeError) as exc:
        raise StateInvariantError('Replicate trigger payment contract is malformed') from exc
    count = item.context.get('copy_count')
    template = item.context.get('copy_template')
    if (type(count) is not int or count != fact['count'] or spec.payment_fact(count) != fact
            or not isinstance(template, Mapping)):
        raise StateInvariantError('Replicate trigger copy specification changed')
    return count, deepcopy(dict(template))
