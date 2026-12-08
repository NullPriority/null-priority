"""Compile the exact controlled-creature Connive optional token trigger."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.controlled_connive_trigger import CAPABILITY,DEPENDENCIES,TEMPLATE,condition,payment_template,native_controlled_creature_connive_payment
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def controlled_connive_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_controlled_creature_connive_payment(' '.join(material_line.split())):return None
    _,effects,target,mechanics=payment_template()
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Controlled Connive needs its committed creature fact, optional mana and fixed token',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='permanent.connives',event_condition=condition(),effects=effects,target_schema=target,
        lowerable=True,exact=not blocked,template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities',*mechanics),residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
