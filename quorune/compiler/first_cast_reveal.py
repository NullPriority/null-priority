"""First-spell reveal with immediate free cast or hand fallback."""
from _quorune_rules_native import native_first_cast_reveal
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.first_cast_reveal import DEPENDENCIES,TEMPLATE,condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def first_cast_reveal_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_first_cast_reveal(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=gate.blocked_residuals(residuals,text=line,span=span,
        reason='First-spell reveal needs its committed mana value, public reveal, free cast and exact hand fallback',)
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='spell.cast',event_condition=condition(),effects=(effect(),),lowerable=True,exact=not blocked,
        template_id=TEMPLATE,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities',),residual_ids=blocked,**gate.node_capabilities(),)
