"""Compile two independent lookback triggers on death or exile."""
from ..native_rules import native
native_other_creature_death_or_exile = native.native_other_creature_death_or_exile
native_self_power_death_or_exile = native.native_self_power_death_or_exile
from ..rules.source_references import SourceReferenceSpec
from ..rules.death_or_exile import (OTHER_DEPENDENCIES,OTHER_TEMPLATE,SELF_DEPENDENCIES,SELF_TEMPLATE,
                                    other_condition,other_effects,self_condition,self_effects,self_target)
from .gated_node import build_gated_triggered_node


def death_or_exile_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    text=' '.join(material_line.split());other=native_other_creature_death_or_exile(text)
    own=native_self_power_death_or_exile(text) if other is None else None
    source=other if other is not None else own
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    cond,effects,target,deps,template=(other_condition(),other_effects(),None,OTHER_DEPENDENCIES,OTHER_TEMPLATE) if other is not None else (
        self_condition(),self_effects(),self_target(),SELF_DEPENDENCIES,SELF_TEMPLATE)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=deps, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='permanent.leave',
        reason='Death-or-exile needs original departure, source identity, and independent result owners',
        template_id=template, effects=effects, event_condition=cond, target_schema=target,
        mechanics=('cr-603-handling-triggered-abilities', 'other-creature-death-or-exile' if other is not None else 'source-power-death-or-exile'),
    )
