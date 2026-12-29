from __future__ import annotations

"""Source-spanned paired cost/cast-trigger authority for fixed Replicate."""

from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..characteristic_evaluation import type_parts
from ..replicate_model import (
    ARTIFACT_REPLICATE_CAPABILITY, ARTIFACT_REPLICATE_HANDLER, ARTIFACT_REPLICATE_TEMPLATE, ArtifactReplicateGrant,
    FixedManaReplicateSpec, REPLICATE_CAPABILITY, REPLICATE_HANDLER,
)
from ..util import mana_cost_to_vector
from .ir_model import OracleNode, append_residual
from .static_runtime_nodes import runtime_handler_node


_COST = re.compile(r'^Replicate (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)(?:\s+\([^()]*\))?\.?$', re.I)


def printed_replicate_specs(record):
    """Decode all lines atomically, preserving physical order across line 9."""
    types, subtypes, _ = type_parts(record.type_line)
    if (record.layout != 'normal' or record.faces
            or not ({'instant', 'sorcery'} & types or ('enchantment' in types and 'aura' in subtypes))):
        return ()
    specs = []
    for index, raw in enumerate(record.oracle_text.splitlines(), 1):
        line = raw.strip()
        if not re.match(r'^Replicate\b', line, re.I):
            continue
        match = _COST.fullmatch(line)
        if match is None:
            return ()
        requirements, complex_symbols = mana_cost_to_vector(match['cost'].upper())
        if complex_symbols:
            return ()
        try:
            specs.append(FixedManaReplicateSpec(
                f'front:replicate:line:{index}', requirements,
                aura_spell='enchantment' in types and 'aura' in subtypes,
            ))
        except ValueError:
            return ()
    return tuple(specs)


def printed_replicate_spec(record):
    # Keep the current compiler admission boundary until multi-line review.
    specs = printed_replicate_specs(record)
    return specs[0] if len(specs) == 1 else None


def replicate_static_node(*, record, node_id, line, material_line, span,
        capability_registry, capability_profile, residuals):
    if (material_line.strip().casefold().removesuffix('.') == 'artifact spells you cast have replicate {2}{u}'
            and record.layout == 'normal' and not record.faces
            and type_parts(record.type_line)[0].intersection({'artifact', 'creature', 'enchantment'})
            and 1 <= span.line <= len(record.oracle_text.splitlines())
            and record.oracle_text.splitlines()[span.line - 1].strip() == line.strip()):
        descriptor = {'handler_id': ARTIFACT_REPLICATE_HANDLER, 'schema_version': 1, 'event': 'cast.cost',
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, 'grant': ArtifactReplicateGrant().to_dict()}
        return runtime_handler_node(node_id=node_id, line=line, span=span,
            compiled=(ARTIFACT_REPLICATE_TEMPLATE, descriptor, (REPLICATE_CAPABILITY, ARTIFACT_REPLICATE_CAPABILITY)),
            kind='static_ability', event='cast.cost', active_zone='battlefield',
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            dependency_reason='A live artifact spell grant requires paid Replicate and its copy trigger',
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if re.match(r'^Replicate\b', material_line, re.I) is None:
        return None
    spec = printed_replicate_spec(record)
    if (spec is None or spec.instance_id != f"front:replicate:line:{span.line}"
            or not 1 <= span.line <= len(record.oracle_text.splitlines())
            or record.oracle_text.splitlines()[span.line - 1].strip() != line.strip()):
        rid = append_residual(residuals, kind='keyword_grammar', text=line, span=span,
            reason='Replicate requires one positive fixed ordinary-mana instance on a normal instant, sorcery, or Aura enchantment',
            blockers=('variable/nonmana/repeated/granted instances and non-Aura permanent spells',))
        return OracleNode(node_id=node_id, kind='keyword_ability', text=line, span=span, active_zone='all',
            event='unresolved', lowerable=False, exact=False, residual_ids=(rid,))
    descriptor = {'handler_id': REPLICATE_HANDLER, 'schema_version': 1, 'event': 'cast.cost',
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, 'replicate': spec.to_dict()}
    return runtime_handler_node(node_id=node_id, line=line, span=span,
        compiled=('fixed-mana-replicate-v1', descriptor, spec.required_capabilities), kind='keyword_ability',
        event='cast.cost', active_zone='all', dependency_reason='Replicate requires complete paired cost and copy-trigger authority',
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
