"""Source-spanned fixed Casualty declaration, independently of the spell body."""
from . import regex_working_set as re
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..characteristic_evaluation import type_parts
from ..casualty_model import FixedCasualtySpec, CASUALTY_CAPABILITY, CASUALTY_HANDLER
from .ir_model import OracleNode, append_residual
from .static_runtime_nodes import runtime_handler_node


def printed_casualty_specs(record):
    """Parse the complete family before lowering any one source line."""
    types, _, _ = type_parts(record.type_line)
    lines = [(i, row.strip()) for i, row in enumerate(record.oracle_text.splitlines()) if re.match(r'^Casualty\b', row.strip(), re.I)]
    if (record.layout != 'normal' or record.faces or not {'instant', 'sorcery'} & types or not lines
            or re.search(r'^\s*(?:Convoke|Improvise|Delve|Emerge|Bargain|Conspire|Kicker|Multikicker|Replicate|As an additional cost)\b', record.oracle_text, re.I | re.M)):
        return {}
    declarations = {}
    for index, row in lines:
        match = re.fullmatch(r'Casualty (?P<n>[0-9]+)(?:\s+\([^()]*\))?\.?', row, re.I)
        if not match:
            return {}
        try:
            declarations[index + 1] = FixedCasualtySpec(f'front:casualty:line:{index + 1}', int(match['n']))
        except ValueError:
            return {}
    return declarations


def casualty_static_node(*, record, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    declarations = printed_casualty_specs(record)
    spec = declarations.get(span.line)
    if spec is None:
        rid = append_residual(residuals, kind='keyword_grammar', text=line, span=span,
            reason='Casualty requires a printed fixed threshold per line on an independently complete instant or sorcery',
            blockers=('granted instances, permanent/variable-copy exceptions and mixed consuming costs',))
        return OracleNode(node_id=node_id, kind='keyword_ability', text=line, span=span, active_zone='all', event='unresolved', lowerable=False, exact=False, residual_ids=(rid,))
    descriptor = {'handler_id': CASUALTY_HANDLER, 'schema_version': 1, 'event': 'cast.cost',
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, 'casualty': spec.to_dict()}
    required = (CASUALTY_CAPABILITY,)
    if len(declarations) > 1:
        # Singleton evidence cannot authorize a grouped transaction.
        required += ('casting.additional_cost.casualty_repeated_fixed',)
    return runtime_handler_node(node_id=node_id, line=line, span=span,
        compiled=('ordinary-fixed-casualty-v1', descriptor, required), kind='keyword_ability',
        event='cast.cost', active_zone='all', dependency_reason='Casualty needs power-qualified sacrifice and one independent cast-copy trigger',
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
