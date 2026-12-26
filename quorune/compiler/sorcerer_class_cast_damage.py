"""Bind the original cast spell as damage source for its turn-count trigger."""
from ..native_rules import native
native_sorcerer_cast_damage = native.native_sorcerer_cast_damage
from ..rules.sorcerer_class_cast_damage import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_sorcerer_cast_damage(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast', reason='Spell-count damage needs its actual cast spell source and current history',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-120-damage'),
    )
