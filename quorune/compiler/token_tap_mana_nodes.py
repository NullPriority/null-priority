"""Compile the printed token-tap mana ability with an explicit native owner."""
from dataclasses import replace
from _quorune_rules_native import native_hazel_mana_line
from ..fixed_mana_abilities import FixedManaMode
from ..public_quantity_mana_abilities import compile_mana_activation_costs
from ..rules.token_tap_mana import CAPABILITY,HANDLER,TokenTapManaSpec
from .activated_costs import activated_ability_cost
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual
from .descriptor_template_common import descriptor_envelope

def token_tap_mana_node(ability,node_id,line,span,capability_registry,capability_profile,residuals):
    if not native_hazel_mana_line(' '.join(line.split())):return None
    # The exact native match owns the previously uncompiled variable tap phrase.
    carrier=replace(ability,uncompiled_costs=(),effect_text='Add {G}.',mana_ability=True,fixed_mana_outputs=(FixedManaMode(green=1),))
    costs=compile_mana_activation_costs(carrier)
    if costs is None:return None
    costs=replace(costs,effect_text=ability.effect_text)
    spec=TokenTapManaSpec(costs)
    gate=explicit_capabilities_gate((CAPABILITY,),capability_registry=capability_registry,capability_profile=capability_profile)
    residual_ids=gate.blocked_residuals(residuals,text=line,span=span,
        reason='Variable token tap mana needs its exact cost, life payment and colored output authority',)
    node=OracleNode(node_id=node_id,kind='mana_ability',text=line,span=span,active_zone='battlefield',event='activate',
        lowerable=True,exact=not gate.blockers,template_id='token-tap-life-colored-mana-v1',cost=activated_ability_cost(carrier),
        handlers=(descriptor_envelope(HANDLER, 'activate', ability=spec.to_dict()),),mechanics=(),residual_ids=residual_ids,
        **gate.node_capabilities(),)
    return spec.to_activated_ability(),node
