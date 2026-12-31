"""Source-spanned admission of one shared counter outcome over two events."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.color_cast_land_counter import DEPENDENCIES,MECHANIC,condition,effect,parse,target_schema
from .gated_node import build_gated_triggered_node


def color_cast_land_counter_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    pair=parse(material_line)
    if pair is None:return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Both original occurrences require the fixed targeted counter and typed subscriptions',
        template_id='color-cast-land-entry-target-counter-v1', effects=(effect(),),
        event_condition=condition(*pair), target_schema=target_schema(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-115-targets', MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'fixed_multi_event_subscription'),
    )
