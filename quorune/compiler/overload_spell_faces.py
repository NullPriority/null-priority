from __future__ import annotations

"""Compile both source-bound Overload bodies before admitting either one."""

from . import regex_working_set as re
from ..overload_model import (
    FixedManaOverloadSpec,
    overload_body_fingerprint,
    overloaded_rules_text,
)
from ..util import mana_cost_to_vector
from .paired_spell_faces import paired_spell_face
from ..spell_text_variants import SpellTextVariantKind
from .gated_node import build_residual_keyword_node


_COST = re.compile(r'^Overload (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\.?$', re.I)


def missing_overload_variant_residuals(ir, programs):
    from .paired_spell_faces import missing_paired_variant_residuals
    return missing_paired_variant_residuals(ir, programs, SpellTextVariantKind.OVERLOAD)


def residual_overload_keyword_node(*, node_id, line, span, residuals, **unused):
    """A declined whole-face pair must not become an inert trusted keyword."""
    return build_residual_keyword_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        reason='Overload requires one fixed price and two independently closed correlated spell bodies',
        blockers=('unknown variants, incomplete bodies or missing cost/effect closure',),
    )


def compile_fixed_overload_face(*, record, face_id, face_name, oracle_text, material_rows,
        effect_template, trusted_mechanics, capability_registry, capability_profile, residuals):
    if record.layout != 'normal' or record.faces:
        return None
    from .counter_templates import is_intrinsically_uncounterable_spell
    uncounterable_rows = [row for row in material_rows if is_intrinsically_uncounterable_spell(row[1])]
    if len(uncounterable_rows) > 1:
        return None
    if uncounterable_rows:
        if uncounterable_rows[0] is not material_rows[0]:
            return None
        pair_rows = material_rows[1:]
    else:
        pair_rows = material_rows
    if len(pair_rows) != 2:
        return None
    costs = [row for row in pair_rows if _COST.fullmatch(row[1]) is not None]
    if len(costs) != 1:
        return None
    match = _COST.fullmatch(costs[0][1])
    if match is None or re.search(r'\{[XYZ]\}', record.mana_cost or '', re.I):
        return None
    price, complex_symbols = mana_cost_to_vector(match['cost'].upper())
    if complex_symbols:
        return None
    body = next(row[1] for row in pair_rows if row is not costs[0])
    each_body = overloaded_rules_text(body)
    if each_body == body:
        return None
    from .spell_self_exile import terminal_spell_move_effect_compiler

    source_name = face_name or record.name
    compile_body = terminal_spell_move_effect_compiler(
        effect_template, source_name=source_name, oracle_text=body, ordinary_spell=True,
    )
    variants = [compile_body(body, card_name=source_name), compile_body(each_body, card_name=source_name)]
    if any(not template or not effects or not mechanics for template, effects, targets, mechanics in variants):
        return None
    if variants[0][2] is None or variants[1][2] is not None:
        return None
    if any('modes' in schema for _, _, schema, _ in variants if schema is not None):
        return None
    spec = FixedManaOverloadSpec(f'{face_id}:overload:line:{costs[0][2].line}', price,
        overload_body_fingerprint(variants[0][1], variants[0][2]),
        overload_body_fingerprint(variants[1][1], variants[1][2]))
    face = paired_spell_face(kind=SpellTextVariantKind.OVERLOAD, face_id=face_id, face_name=face_name,
        oracle_text=oracle_text, material_rows=pair_rows, variants=variants, spec=spec,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if face is None or not uncounterable_rows:
        return face
    from dataclasses import replace
    from .intrinsic_counter_nodes import intrinsic_counter_prohibition_node
    raw_line, mat_line, u_span = uncounterable_rows[0]
    u_node = intrinsic_counter_prohibition_node(
        node_id=f'{face_id}:n{u_span.line}', line=raw_line, material_line=mat_line, span=u_span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if u_node is None:
        return None
    return replace(face, nodes=(u_node, *face.nodes))
