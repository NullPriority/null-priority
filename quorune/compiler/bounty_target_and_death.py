"""Compile the exact bounty target-announcement trigger."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import bounty_target_and_death as bounty
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def bounty_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not bounty.native_opponent_target_bounty_text(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(bounty.TARGET_DEPS,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Bounty placement requires the original committed target occurrence',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event=bounty.TARGET_ANNOUNCEMENT_EVENT,event_condition=bounty.target_condition(),effects=(bounty.target_effect(),),
        target_schema=None,lowerable=True,exact=not gate.blockers,template_id='bounty-target-announcement-v1',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),mechanics=('cr-603-handling-triggered-abilities','cr-122-counters'),
        residual_ids=blocked,capability_dependencies=gate.capabilities,capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,capability_fingerprint=closure.fingerprint if closure else None)
