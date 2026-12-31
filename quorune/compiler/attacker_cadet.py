"""Compile the exact source-per-attacker opponent damage trigger."""
from ..rules.attacker_cadet import (ATTACK_DEPENDENCIES,ATTACK_TEMPLATE,attack_effect,condition,
                                    native_attacker_each_opponent_damage)
from .gated_node import build_gated_triggered_node


def attacker_damage_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_attacker_each_opponent_damage(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=ATTACK_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.attacks',
        reason='Attacker damage requires its exact occurrence dealer and each-opponent damage owner',
        template_id=ATTACK_TEMPLATE, effects=(attack_effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-120-damage'),
    )
