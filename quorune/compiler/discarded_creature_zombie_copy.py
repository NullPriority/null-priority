"""Compile exact discard/paid copy event without conflating its parent card."""
from ..native_rules import native
native_discard_creature_paid_zombie = native.native_discard_creature_paid_zombie
from ..rules.discarded_creature_zombie_copy import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_discard_creature_paid_zombie(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='card.discarded', reason='Discard copy requires its actual card incarnation and optional payment',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
    )
