"""Compile the exact printed source-entry-or-attack Assimilate ability."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from _quorune_rules_native import native_borg_assimilation_line
from ..rules.borg_assimilation import CAPABILITY,DEPENDENCIES,TEMPLATE,pair,condition,effect,target_schema
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual

def node(*,node_id,line,material_line,span,oracle_id,face_id,capability_registry,capability_profile,residuals):
    if not native_borg_assimilation_line(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    residual=(append_residual(residuals,kind='dependency_contract',text=line,span=span,reason='Assimilation needs its exact linked exile and entry form',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure;binding=pair(oracle_id,face_id,span.line)
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',event='permanent.enter',
        event_condition=condition(),effects=(effect(binding),),target_schema=target_schema(),lowerable=True,exact=not gate.blockers,
        template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'fixed_multi_event_subscription'),
        mechanics=('cr-603-handling-triggered-abilities','cr-115-targets'),residual_ids=residual,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
