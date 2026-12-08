"""Exact Sphinx declaration and its linked simultaneous Mill result."""
from _quorune_rules_native import native_sphinx_attack_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.sphinx_attack_mill_cast import DEPENDENCIES,MECHANIC,batch_condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def sphinx_attack_mill_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_sphinx_attack_trigger(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Sphinx attack Mill requires a sealed declaration, simultaneous results and resolving free casts',
        blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='creature.attacks',event_condition=batch_condition(),effects=(effect(),),lowerable=True,exact=not blocked,
        template_id='sphinx-declared-attacks-mill-each-free-cast-v1',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'one_or_more_event_batch',MECHANIC),
        mechanics=('cr-603-handling-triggered-abilities','mill',MECHANIC),
        residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
