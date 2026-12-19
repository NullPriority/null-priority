from __future__ import annotations

"""Derive ordinary and bracket-removed Cleave bodies at the compiler boundary."""

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from ..continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from ..model import CardInstance, StackItem
from . import regex_working_set as re
from .ir_model import OracleNode, append_residual
from .paired_spell_faces import paired_spell_face
from ..cleave_model import FixedManaCleaveSpec
from ..spell_text_variants import SpellTextVariantKind, spell_body_fingerprint
from ..util import mana_cost_to_vector


_COST = re.compile(r'^Cleave (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\.?$', re.I)


def residual_cleave_keyword_node(*, node_id, line, span, residuals, **unused):
    rid = append_residual(residuals, kind='keyword_grammar', text=line, span=span,
        reason='Cleave requires one fixed price and two independently closed bracket-derived spell bodies',
        blockers=('unsupported brackets, prices, source forms or incomplete paired bodies',))
    return OracleNode(node_id=node_id, kind='keyword_ability', text=line, span=span,
        active_zone='all', event='unresolved', lowerable=False, exact=False, residual_ids=(rid,))


class CleaveTextChange(NamedTuple):
    """One CR 702.148 derivation, in ordinary/paid compiler order."""

    ordinary: str
    paid: str


def cleave_bodies(body: str) -> CleaveTextChange | None:
    """Reject malformed or nested brackets instead of guessing their extent."""
    if not re.search(r'\[[^\[\]]+\]', body):
        return None
    removed = re.sub(r'\[[^\[\]]+\]', '', body)
    if '[' in removed or ']' in removed:
        return None
    normal = body.replace('[', '').replace(']', '')
    paid = re.sub(r' +', ' ', removed)
    paid = re.sub(r'\s+([,.])', r'\1', paid)
    paid = re.sub(r',\s*,', ',', paid)
    paid = re.sub(r' *\n *', '\n', paid)
    return CleaveTextChange(normal.strip(), paid.strip())


def cleave_stack_effects(
    stack: Sequence[StackItem], card: CardInstance, base: Mapping[str, object],
) -> tuple[ContinuousEffect, ...]:
    """Materialize the selected static ability, never a payment or cast permission.

    Copies carry the original's selected semantic key but have no mana-spent
    record. Match the exact stack object, not its source or an ability on it.
    Do not change copy-layer values or the stored printed card.
    """
    if card.zone != 'stack' or card.face_down:
        return ()
    selected = f'{card.oracle_id}:spell:front:{SpellTextVariantKind.CLEAVE.value}'
    kind = 'spell_copy' if card.is_spell_copy else 'spell'
    matches = [item for item in stack if item.card_object_id == card.object_id
               and item.kind in ('spell', 'spell_copy')]
    if len(matches) != 1 or matches[0].kind != kind or matches[0].semantic_key != selected:
        return ()

    # Both surfaces receive every replace_text operation. Match the longer
    # surface first so an executable body embedded in display text cannot
    # prevent the full display replacement. Preserve reminder and line breaks.
    if card.annotations.get('copy_overrides'):
        from ..characteristic_evaluation import evaluate_card_characteristics

        base = evaluate_card_characteristics(card, base, maximum_layer=Layer.COPY)
    display = base.get('oracle_text')
    executable = base.get('executable_oracle_text', display)
    if not isinstance(display, str) or not isinstance(executable, str):
        raise ValueError('Cleave requires textual spell characteristics')
    operations = []
    for source in sorted(dict.fromkeys((display, executable)), key=len, reverse=True):
        if '[' not in source and ']' not in source:
            continue
        change = cleave_bodies(source)
        if change is None:
            raise ValueError('Malformed brackets on the selected Cleave spell')
        operations.append(ContinuousOperation('replace_text', {'from': source, 'to': change.paid}))
    if not operations:
        return ()
    return (ContinuousEffect(
        effect_id=f'cleave:{card.object_id}', source_id=card.object_id,
        layer=Layer.TEXT, sublayer='3', timestamp=card.zone_timestamp,
        operations=tuple(operations),
    ),)


def compile_fixed_cleave_face(*, record, face_id, face_name, oracle_text, material_rows,
        effect_template, trusted_mechanics, capability_registry, capability_profile, residuals):
    if record.layout != 'normal' or record.faces or len(material_rows) < 2:
        return None
    costs = [row for row in material_rows if _COST.fullmatch(row[1]) is not None]
    if len(costs) != 1 or re.search(r'\{[XYZ]\}', record.mana_cost or '', re.I):
        return None
    price, complex_symbols = mana_cost_to_vector(_COST.fullmatch(costs[0][1])['cost'].upper())
    if complex_symbols:
        return None
    bodies = cleave_bodies(' '.join(row[1] for row in material_rows if row is not costs[0]))
    if bodies is None:
        return None
    variants = [effect_template(body, card_name=face_name or record.name) for body in bodies]
    if any(not template or not effects or not mechanics for template, effects, schema, mechanics in variants):
        return None
    try:
        spec = FixedManaCleaveSpec(f'{face_id}:cleave:line:{costs[0][2].line}', price,
            spell_body_fingerprint(variants[0][1], variants[0][2]), spell_body_fingerprint(variants[1][1], variants[1][2]))
    except ValueError:
        return None
    return paired_spell_face(kind=SpellTextVariantKind.CLEAVE, face_id=face_id, face_name=face_name,
        oracle_text=oracle_text, material_rows=material_rows, variants=variants, spec=spec,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
