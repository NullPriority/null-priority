"""Exact original grouped fighting or becoming-blocked trigger."""
from _quorune_rules_native import native_fight_or_block_draw_text
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.fight_block_group_draw import EVENT,DEPENDENCIES,condition,effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def fight_block_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_fight_or_block_draw_text(' '.join(material_line.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Draw needs the committed fight or newly blocked group',blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event=EVENT,event_condition=condition(),effects=(effect(),),target_schema=None,lowerable=True,exact=not gate.blockers,
        template_id='controlled-fight-or-block-group-draw-v1',runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=('cr-603-handling-triggered-abilities','cr-121-drawing-a-card'),residual_ids=blocked,
        capability_dependencies=gate.capabilities,capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,capability_fingerprint=closure.fingerprint if closure else None)
