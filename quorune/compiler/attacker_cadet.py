"""Compile the exact source-per-attacker opponent damage trigger."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.attacker_cadet import (ATTACK_DEPENDENCIES,ATTACK_TEMPLATE,attack_effect,condition,
                                    native_attacker_each_opponent_damage)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def attacker_damage_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_attacker_each_opponent_damage(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(ATTACK_DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Attacker damage requires its exact occurrence dealer and each-opponent damage owner',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='creature.attacks',event_condition=condition(),effects=(attack_effect(),),lowerable=True,exact=not blocked,
        template_id=ATTACK_TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities','cr-120-damage'),residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
