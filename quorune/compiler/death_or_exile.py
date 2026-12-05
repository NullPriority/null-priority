"""Compile two independent lookback triggers on death or exile."""
from _quorune_rules_native import native_other_creature_death_or_exile,native_self_power_death_or_exile
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..rules.death_or_exile import (OTHER_DEPENDENCIES,OTHER_TEMPLATE,SELF_DEPENDENCIES,SELF_TEMPLATE,
                                    other_condition,other_effects,self_condition,self_effects,self_target)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def death_or_exile_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    text=' '.join(material_line.split());other=native_other_creature_death_or_exile(text)
    own=native_self_power_death_or_exile(text) if other is None else None
    source=other if other is not None else own
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    cond,effects,target,deps,template=(other_condition(),other_effects(),None,OTHER_DEPENDENCIES,OTHER_TEMPLATE) if other is not None else (
        self_condition(),self_effects(),self_target(),SELF_DEPENDENCIES,SELF_TEMPLATE)
    gate=explicit_capabilities_gate(deps,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Death-or-exile needs original departure, source identity, and independent result owners',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event='permanent.leave',event_condition=cond,effects=effects,target_schema=target,lowerable=True,exact=not blocked,
        template_id=template,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities', 'other-creature-death-or-exile' if other is not None else 'source-power-death-or-exile'),residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
