"""Bind the original cast spell as damage source for its turn-count trigger."""
from _quorune_rules_native import native_sorcerer_cast_damage
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.sorcerer_class_cast_damage import DEPENDENCIES,TEMPLATE,condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_sorcerer_cast_damage(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=gate.blocked_residuals(residuals,text=line,span=span,reason='Spell-count damage needs its actual cast spell source and current history',)
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',event='spell.cast',
        event_condition=condition(),effects=(effect(),),lowerable=True,exact=not gate.blockers,template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),mechanics=('cr-603-handling-triggered-abilities','cr-120-damage'),residual_ids=blocked,
        **gate.node_capabilities(),)
