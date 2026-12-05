"""Compile distinct direct-player attack occurrences into original roles."""
from _quorune_rules_native import native_karazikar_attack_clause
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
from ..rules.karazikar_attacks import FIRST_DEPS,SECOND_DEPS,FIRST_TEMPLATE,SECOND_TEMPLATE,first_condition,second_condition,first_effects,second_effects,first_target
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    kind=native_karazikar_attack_clause(' '.join(material_line.split()))
    if not kind:return None
    cond,effects,target,deps,template=(first_condition(),first_effects(),first_target(),FIRST_DEPS,FIRST_TEMPLATE) if kind==1 else (
        second_condition(),second_effects(),None,SECOND_DEPS,SECOND_TEMPLATE)
    gate=explicit_capabilities_gate(deps,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,reason='Direct attack needs original player-specific targeting and grouped results',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',event=DIRECT_PLAYER_ATTACK_EVENT,
        event_condition=cond,effects=effects,target_schema=target,lowerable=True,exact=not gate.blockers,template_id=template,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),mechanics=('cr-603-handling-triggered-abilities','cr-115-targets') if target else ('cr-603-handling-triggered-abilities',),
        residual_ids=blocked,capability_dependencies=gate.capabilities,capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,capability_fingerprint=closure.fingerprint if closure else None)
