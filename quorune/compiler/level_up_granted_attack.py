"""Lower the exact Aura-granted attack result through the attached ability owner."""
from _quorune_rules_native import native_level_up_granted_attack
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.level_up_granted_attack import DEPENDENCIES,MECHANIC,TEMPLATE,condition,effects
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def level_up_granted_attack_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    if card_name!='Granted creature' or not native_level_up_granted_attack(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='The granted attack needs its original doubled counters and current-or-last-known power result',
        blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='creature.attacks',event_condition=condition(),effects=effects(),lowerable=True,exact=not blocked,
        template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,MECHANIC),
        mechanics=('cr-603-handling-triggered-abilities','named-counter-doubling','cr-122-counters',MECHANIC),
        residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
