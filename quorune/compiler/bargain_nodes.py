"""Source-pinned optional Bargain and linked self-entry results."""
from . import regex_working_set as re
from ..bargain_model import BARGAIN_CAPABILITY, BARGAIN_HANDLER, FixedBargainSpec
from ..declared_cast_cost_model import DECLARED_CAST_COST_CAPABILITY, DECLARED_CAST_COST_MECHANIC
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..characteristic_evaluation import type_parts
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .ir_model import OracleNode, append_residual
from .static_runtime_nodes import runtime_handler_node
from .dependency_gate import dependency_gate


def printed_bargain_spec(record):
    types, _, _ = type_parts(record.type_line)
    rows = [row.strip() for row in record.oracle_text.splitlines() if re.match(r'^Bargain\b', row.strip(), re.I)]
    if (record.layout != 'normal' or record.faces or 'land' in types or len(rows) != 1
            or re.fullmatch(r'Bargain(?:\s+\([^()]*\))?\.?', rows[0], re.I) is None
            or re.search(r'^(?:Casualty|Conspire|Convoke|Improvise|Delve|Emerge|Kicker|Multikicker|Replicate|As an additional cost)\b', record.oracle_text, re.I | re.M)):
        return None
    return FixedBargainSpec()


def bargain_static_node(*, record, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    spec = printed_bargain_spec(record)
    if spec is None:
        rid = append_residual(residuals, kind='keyword_grammar', text=line, span=span,
            reason='Bargain requires one complete printed instance with independently represented prices and linked results',
            blockers=('multiple/granted instances, unrepresented layouts and mixed consuming costs',))
        return OracleNode(node_id=node_id, kind='keyword_ability', text=line, span=span, active_zone='all', event='unresolved', lowerable=False, exact=False, residual_ids=(rid,))
    descriptor = {'handler_id': BARGAIN_HANDLER, 'schema_version': 1, 'event': 'cast.cost',
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, 'bargain': spec.to_dict()}
    return runtime_handler_node(node_id=node_id, line=line, span=span,
        compiled=('printed-bargain-declaration-v1', descriptor, (BARGAIN_CAPABILITY,)), kind='keyword_ability', event='cast.cost', active_zone='all',
        dependency_reason='Bargain requires its sacrifice union and linked declaration facts', capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)


def bargain_reduction_node(*, record, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..declared_cast_cost_model import DeclaredCastCostKind
    from ..declared_cost_conditions import DeclaredCastCostCondition
    from ..declared_cost_reductions import DECLARED_COST_REDUCTION_HANDLER, DECLARED_COST_REDUCTION_EVENT, DeclaredCostReductionSpec
    match=re.fullmatch(r"This spell costs \{(?P<amount>[1-9][0-9]*)\} less to cast if it's bargained\.",material_line.strip(),re.I)
    if match is None:return None
    spec=printed_bargain_spec(record)
    if spec is None:return None
    reduction=DeclaredCostReductionSpec(DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN,spec.instance_id),int(match['amount']))
    descriptor={'handler_id':DECLARED_COST_REDUCTION_HANDLER,'schema_version':1,
        'event':DECLARED_COST_REDUCTION_EVENT,REQUIRES_COMPLETE_CARD_PROGRAM_FIELD:True,'reduction':reduction.to_dict()}
    return runtime_handler_node(node_id=node_id,line=line,span=span,
        compiled=('linked-declared-cost-generic-reduction-v1',descriptor,
            ('casting.cost.self_public_reduction',DECLARED_CAST_COST_CAPABILITY,BARGAIN_CAPABILITY)),
        kind='static_ability',event=DECLARED_COST_REDUCTION_EVENT,active_zone='all',
        runtime_coverage=('self_cast_cost_reduction','source_linked_declared_cost_reduction'),
        dependency_reason='Announced linked optional costs qualify generic reductions before payment',
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)


def bargain_entry_trigger_node(*, bargain_spec, node_id, line, material_line, span, card_name, effect_template,
        trusted_mechanics, capability_registry, capability_profile, residuals):
    if bargain_spec is None:return None
    match = re.fullmatch(r'When (?P<source>.+?) enters, if it was bargained, (?P<body>.+)', material_line.strip(), re.I)
    if match is None or not (source_self_permanent_type(match['source']) is not None or SourceReferenceSpec(card_name).matches(match['source'])):return None
    body = match['body']
    if re.match(r'it (?:deals|gets|gains|fights) ', body, re.I):body = card_name + body[2:]
    template, effects, schema, result_ids = effect_template(body, card_name=card_name)
    if template is None:return None
    mechanics = ('cr-603-handling-triggered-abilities', 'fixed-typed-event-effect-trigger', DECLARED_CAST_COST_MECHANIC, *result_ids)
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=schema, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
        explicit_capabilities=(BARGAIN_CAPABILITY, DECLARED_CAST_COST_CAPABILITY))
    ids = ()
    if gate.blockers:ids = (append_residual(residuals, kind='dependency_contract', text=line, span=span,
        reason='Bargained entry needs linked declaration facts and independently complete results', blockers=gate.blockers),)
    closure = gate.closure
    return OracleNode(node_id=node_id, kind='triggered_ability', text=line, span=span, active_zone='battlefield', event='permanent.enter.self',
        event_condition={'field': 'declared_cast_cost_instances', 'op': 'contains_any', 'value': [bargain_spec.instance_id]},
        effects=effects, target_schema=schema, mechanics=mechanics, template_id='linked-declared-cast-cost-entry-v1', lowerable=True, exact=not ids,
        residual_ids=ids, capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)


def bargain_target_binding(spec, conditional_schema, *, prefix_schema=None, distinct=False):
    """Compile one fixed additional role. This alone grants no result admission."""
    from copy import deepcopy
    from ..declared_cast_cost_model import DeclaredCastCostKind
    from ..declared_cost_conditions import DeclaredCastCostCondition, bargain_target_schema

    if not isinstance(spec, FixedBargainSpec) or type(distinct) is not bool:
        raise ValueError('Expected a printed Bargain instance and fixed target relation')
    groups = []
    if prefix_schema is not None:
        groups.append({'id': 'target_0', 'schema': deepcopy(prefix_schema), 'different_from_groups': []})
    groups.append({'id': 'target_1', 'schema': deepcopy(conditional_schema),
                   'different_from_groups': ['target_0'] if distinct else []})
    binding = {'schema_version': 1, 'groups': groups, 'conditional_group': 'target_1'}
    # Parse all roles even for declines so no hidden-zone schema bypasses validation.
    bargain_target_schema(binding, True)
    return DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, spec.instance_id), binding
