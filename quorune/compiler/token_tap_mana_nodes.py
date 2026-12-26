"""Compile the printed token-tap mana ability with an explicit native owner."""
from dataclasses import replace
from ..native_rules import native
native_hazel_mana_line = native.native_hazel_mana_line
from ..fixed_mana_abilities import FixedManaMode
from ..public_quantity_mana_abilities import compile_mana_activation_costs
from ..rules.token_tap_mana import CAPABILITY,HANDLER,TokenTapManaSpec
from .activated_costs import activated_ability_cost
from .gated_node import build_gated_mana_node
from .descriptor_template_common import descriptor_envelope

def token_tap_mana_node(ability,node_id,line,span,capability_registry,capability_profile,residuals):
    if not native_hazel_mana_line(' '.join(line.split())):return None
    # The exact native match owns the previously uncompiled variable tap phrase.
    carrier=replace(ability,uncompiled_costs=(),effect_text='Add {G}.',mana_ability=True,fixed_mana_outputs=(FixedManaMode(green=1),))
    costs=compile_mana_activation_costs(carrier)
    if costs is None:return None
    costs=replace(costs,effect_text=ability.effect_text)
    spec=TokenTapManaSpec(costs)
    node=build_gated_mana_node(
        node_id=node_id,line=line,span=span,dependencies=(CAPABILITY,),
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals,
        reason='Variable token tap mana needs its exact cost, life payment and colored output authority',
        template_id='token-tap-life-colored-mana-v1',cost=activated_ability_cost(carrier),
        handlers=(descriptor_envelope(HANDLER, 'activate', ability=spec.to_dict()),),
        exact_uses_blockers=True,
    )
    return spec.to_activated_ability(),node
