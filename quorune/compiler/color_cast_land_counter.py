"""Source-spanned admission of one shared counter outcome over two events."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.color_cast_land_counter import DEPENDENCIES,MECHANIC,condition,effect,parse,target_schema
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def color_cast_land_counter_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    pair=parse(material_line)
    if pair is None:return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=gate.blocked_residuals(residuals,text=line,span=span,
        reason='Both original occurrences require the fixed targeted counter and typed subscriptions',)
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='spell.cast',event_condition=condition(*pair),effects=(effect(),),target_schema=target_schema(),
        lowerable=True,exact=not gate.blockers,template_id='color-cast-land-entry-target-counter-v1',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'fixed_multi_event_subscription'),
        mechanics=('cr-603-handling-triggered-abilities','cr-115-targets',MECHANIC),residual_ids=blocked,
        **gate.node_capabilities(),)
