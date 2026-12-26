"""Compile distinct direct-player attack occurrences into original roles."""
from ..native_rules import native
native_karazikar_attack_clause = native.native_karazikar_attack_clause
from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
from ..rules.karazikar_attacks import FIRST_DEPS,SECOND_DEPS,FIRST_TEMPLATE,SECOND_TEMPLATE,first_condition,second_condition,first_effects,second_effects,first_target
from .gated_node import build_gated_triggered_node

def node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    kind=native_karazikar_attack_clause(' '.join(material_line.split()))
    if not kind:return None
    cond,effects,target,deps,template=(first_condition(),first_effects(),first_target(),FIRST_DEPS,FIRST_TEMPLATE) if kind==1 else (
        second_condition(),second_effects(),None,SECOND_DEPS,SECOND_TEMPLATE)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=deps, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event=DIRECT_PLAYER_ATTACK_EVENT,
        reason='Direct attack needs original player-specific targeting and grouped results',
        template_id=template, effects=effects, event_condition=cond, target_schema=target,
        mechanics=('cr-603-handling-triggered-abilities', 'cr-115-targets') if target else ('cr-603-handling-triggered-abilities',),
    )
