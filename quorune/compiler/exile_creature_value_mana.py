"""Compile a selected-creature mana activation against its typed cost owner."""
from dataclasses import replace
from _quorune_rules_native import native_exile_creature_mana_line
from ..replacement.immutable import FrozenMap
from ..rules.exile_creature_value_mana import CAPABILITY,HANDLER,OUTPUT,RESTRICTION,cost_choice,validate_ability,ExileCreatureValueManaSpec
from .activated_costs import activated_ability_cost
from .dependency_gate import explicit_capabilities_gate
from .descriptor_template_common import descriptor_envelope
from .ir_model import OracleNode,append_residual


def selected_exile_mana_node(ability,node_id,line,span,capability_registry,capability_profile,residuals):
    if not native_exile_creature_mana_line(' '.join(line.split())):return None
    lowered=replace(ability,choices=(cost_choice(),),uncompiled_costs=(),mana_ability=True,
        fixed_mana_outputs=(),color_set_mana_output=None,dynamic_mana_output=OUTPUT,mana_spend_restriction=RESTRICTION)
    validate_ability(lowered)
    gate=explicit_capabilities_gate((CAPABILITY,),capability_registry=capability_registry,capability_profile=capability_profile)
    blocked=gate.blocked_residuals(residuals,text=line,span=span,
        reason='Selected creature exile requires its exact paid object, mana value and spending restriction',)
    node=OracleNode(node_id=node_id,kind='mana_ability',text=line,span=span,active_zone='battlefield',event='activate',
        lowerable=True,exact=not gate.blockers,template_id='exile-creature-value-plus-one-mana-v1',
        cost=activated_ability_cost(lowered),handlers=(descriptor_envelope(
            HANDLER,
            'activate',
            ability=ExileCreatureValueManaSpec(lowered).to_dict(),
        ),),mechanics=(),residual_ids=blocked,**gate.node_capabilities(),)
    return lowered,node
