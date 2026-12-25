"""First-spell reveal with immediate free cast or hand fallback."""
from ..native_rules import native
native_first_cast_reveal = native.native_first_cast_reveal
from ..rules.first_cast_reveal import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node


def first_cast_reveal_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_first_cast_reveal(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='First-spell reveal needs its committed mana value, public reveal, free cast and exact hand fallback',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
    )
