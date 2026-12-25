"""Compile the exact postcombat life-loss private selection."""
from ..native_rules import native
native_florian_look_trigger = native.native_florian_look_trigger
from ..rules.florian_top_selection import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node


def florian_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_florian_look_trigger(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin',
        reason='The life-loss window needs public history, private selection and the original exile permission',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'fixed-library-selection'),
    )
