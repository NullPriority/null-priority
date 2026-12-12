from __future__ import annotations

"""Strict whole-hand discard capability and program composition shapes."""

from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_CAPABILITY,WHOLE_HAND_DISCARD_OPERATION,WHOLE_HAND_DISCARD_MECHANIC
from ..discard_result_model import (
    DISCARD_RESULT_CAPABILITY, DISCARD_RESULT_MECHANIC,
    FIXED_SUBSET_DISCARD_DRAW_CAPABILITY, FIXED_SUBSET_DISCARD_DRAW_MECHANIC,
    VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY, VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC,
)

DISCARD_FAMILY_CAPABILITIES = {
    WHOLE_HAND_DISCARD_MECHANIC: (WHOLE_HAND_DISCARD_CAPABILITY,),
    DISCARD_RESULT_MECHANIC: (DISCARD_RESULT_CAPABILITY,),
    FIXED_SUBSET_DISCARD_DRAW_MECHANIC: (FIXED_SUBSET_DISCARD_DRAW_CAPABILITY,),
    VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC: (VARIABLE_SUBSET_DISCARD_DRAW_CAPABILITY,),
}
DISCARD_FAMILY_SHAPE_GATED_MECHANICS = frozenset({
    DISCARD_RESULT_MECHANIC, FIXED_SUBSET_DISCARD_DRAW_MECHANIC, VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC,
})


def unchosen_hand_discard_node_capabilities(**kwargs):
    """Route whole-hand and random-subset instructions to their separate owners."""
    from ..random_discard import random_discard_node_capabilities
    from .discard_result_shapes import discard_result_node_capabilities
    from .optional_whole_hand_redraw import (
        is_table_damage_redraw, is_target_damage_redraw, optional_whole_hand_redraw_node_capabilities,
    )

    if any(is_target_damage_redraw(effect) or is_table_damage_redraw(effect) for effect in kwargs["effects"]):
        return optional_whole_hand_redraw_node_capabilities(**kwargs)
    return whole_hand_discard_node_capabilities(**kwargs) or random_discard_node_capabilities(**kwargs) or discard_result_node_capabilities(**kwargs)


def whole_hand_discard_node_capabilities(*,effects,target_schema,mechanic_ids,**kwargs):
    del kwargs
    if len(effects)!=1 or WHOLE_HAND_DISCARD_MECHANIC not in mechanic_ids:
        return ()
    effect=effects[0]
    if set(effect)!={'op','actor','players'} or effect['op']!=WHOLE_HAND_DISCARD_OPERATION or effect['actor']!='$controller':
        return ()
    raw=effect['players'];deps={WHOLE_HAND_DISCARD_CAPABILITY}
    if raw == ["$context.target"] and target_schema is None and "trigger-event-normalized-damage" in mechanic_ids:
        return (WHOLE_HAND_DISCARD_CAPABILITY, "trigger.event.normalized_damage", "trigger.placement.apnap")
    if raw==['$target.0']:
        if target_schema not in ({'zones':['player'],'categories':['player'],'player_relation':'any','count':1},
            {'zones':['player'],'categories':['player'],'player_relation':'opponent','count':1}):return ()
        deps.add('target.revalidate_resolution')
    elif target_schema is not None or raw not in ('all','opponents',['$controller']):return ()
    return tuple(sorted(deps))


def is_closed_whole_hand_discard_program(program):
    from .discard_result_shapes import is_closed_discard_result_program
    from .optional_whole_hand_redraw import (
        CAPABILITY as OPTIONAL_REDRAW_CAPABILITY, MECHANIC as OPTIONAL_WHOLE_HAND_REDRAW,
        optional_whole_hand_redraw_node_capabilities, target_damage_redraw_program_dependencies,
    )

    try:
        targeted_redraw = target_damage_redraw_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    if targeted_redraw:
        return set(targeted_redraw) <= set(program.capability_dependencies)

    if is_closed_discard_result_program(program):return True
    if OPTIONAL_WHOLE_HAND_REDRAW in program.coverage:
        required = optional_whole_hand_redraw_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if required and (program.event, program.active_zone) == ("resolve", "stack"):
            closure = program.capability_closure or {}
            return (not program.handlers and program.event_condition is None
                    and OPTIONAL_REDRAW_CAPABILITY in program.capability_dependencies
                    and closure.get("trusted") is True
                    and set(required).issubset(closure.get("reachable", ())))
    deps=whole_hand_discard_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if not deps and program.provenance.get('template_id')=='whole-hand-discard-public-draw-sequence-v1':
        from ..query_effect_amount_model import PublicQueryAmountSpec,PUBLIC_QUERY_AMOUNT_KIND
        from ..scalar_effect_amount_model import ScalarEffectAmountSpec,SCALAR_AMOUNT_KIND
        from .closed_effect_program_shapes import closed_effect_program_node_capabilities
        from copy import deepcopy
        if len(program.effects)!=2 or program.effects[0].get('op')!=WHOLE_HAND_DISCARD_OPERATION or program.effects[1].get('op')!='draw':return False
        value=program.effects[1].get('count')
        if not isinstance(value,dict):return False
        try:
            if value.get('kind')==PUBLIC_QUERY_AMOUNT_KIND:
                spec=PublicQueryAmountSpec.from_dict(value)
                producer='quantity_expression.public_query_effect_amount';marker='public-query-effect-amount'
            elif value.get('kind')==SCALAR_AMOUNT_KIND:
                spec=ScalarEffectAmountSpec.from_dict(value)
                producer='quantity_expression.scalar_effect_amount';marker='scalar-effect-amount'
            else:return False
        except (TypeError,ValueError):return False
        if spec.coefficient!=1 or marker not in program.coverage or producer not in program.capability_dependencies:return False
        effects=deepcopy(program.effects);effects[1]['count']=2
        mechanics=set(program.coverage)-{'public-query-effect-amount','scalar-effect-amount','declared-effect-amount'}
        deps=closed_effect_program_node_capabilities(effects=effects,target_schema=program.target_schema,mechanic_ids=mechanics)
    return bool(deps) and set(deps)<=set(program.capability_dependencies)
