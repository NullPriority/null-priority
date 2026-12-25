"""Compile the exact controlled-creature Connive optional token trigger."""
from ..rules.controlled_connive_trigger import CAPABILITY,DEPENDENCIES,TEMPLATE,condition,payment_template,native_controlled_creature_connive_payment
from .gated_node import build_gated_triggered_node


def controlled_connive_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_controlled_creature_connive_payment(' '.join(material_line.split())):return None
    _,effects,target,mechanics=payment_template()
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='permanent.connives',
        reason='Controlled Connive needs its committed creature fact, optional mana and fixed token',
        template_id=TEMPLATE, effects=effects, event_condition=condition(), target_schema=target,
        mechanics=('cr-603-handling-triggered-abilities', *mechanics),
    )
