"""Compile the exact targeted beginning-of-combat payment trigger."""
from _quorune_rules_native import native_hybrid_combat_payment_text
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.hybrid_combat_payment import DEPENDENCIES,MECHANIC,payment_effect,target_schema
from ..rules.temporary_attack_requirements import created_token_combat_attack_condition
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def hybrid_combat_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_hybrid_combat_payment_text(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Combat payment needs one target, the hybrid price and current-combat block requirement',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='step.begin',event_condition=created_token_combat_attack_condition(),effects=(payment_effect(),),
        target_schema=target_schema(),lowerable=True,exact=not gate.blockers,template_id='hybrid-combat-double-block-v1',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),mechanics=(MECHANIC,'fixed-optional-mana-payment',
            'cr-115-targets','cr-611-continuous-effects'),residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
