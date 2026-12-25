"""Compile the complete postcombat damaged-opponent life-draw trigger."""
from ..native_rules import native
native_tymna_postcombat = native.native_tymna_postcombat
from ..rules.postcombat_damage_life_draw import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_tymna_postcombat(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin', reason='The optional life price needs actual distinct combat-damaged opponents',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
    )
