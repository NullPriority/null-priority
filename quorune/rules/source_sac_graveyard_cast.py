"""Original sacrifice-price activation of the shared targeted graveyard-cast rider."""
from _quorune_rules_native import (
    native_fixed_activation_profile, native_nonzero_mana_profile, native_source_sac_graveyard_cast_text,
    native_turn_result_fields,
)
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,thaw_value
from .loyalty_graveyard_cast import (
    LOYALTY_GRAVEYARD_CAST_FIELD,loyalty_graveyard_cast_effect,loyalty_graveyard_targets,
)

CAPABILITY='casting.permission.targeted_graveyard_source_sacrifice'
MECHANIC='targeted-graveyard-source-sacrifice-cast-permission'
FIELD='source_sacrifice_graveyard_cast_version'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','casting.permission.source_graveyard_exile',
    'zone.impulse_access.fixed','zone.change.destination_replacement')
MANA_PRICE = (("GENERIC", 2),)


def effect():return {**loyalty_graveyard_cast_effect(),FIELD:1}


def valid_ability(ability):
    return native_source_sac_graveyard_cast_text(" ".join(ability.effect_text.split())) and native_fixed_activation_profile(
        ability, (), MANA_PRICE, ("sorcery_speed", "sacrifice_source"),
        ("mana_ability", "tap_source", "untap_source", "exile_source", "discard_source", "life_payment",
         "energy_payment", "uncompiled_costs", "complex_symbols", "activation_conditions", "mana_cost_options"),
        ("activation_limit", "loyalty_delta"),
    )


def valid_cost(cost):
    from collections.abc import Mapping
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    if not isinstance(cost,Mapping) or cost.get('sacrifice_source') is not True or cost.get('tap_source') is not False:
        return False
    mana=cost.get('mana')
    if not native_nonzero_mana_profile(mana, MANA_PRICE):
        return False
    normalized={**thaw_value(cost),'text':'{T}','tap_source':True,'sacrifice_source':False,
        'mana':{key:0 for key in ('B','C','G','GENERIC','R','U','W')}}
    return plain_tap_activation_price_is_closed(normalized)


def node_capabilities(effects,target_schema,active_zone,cost_schema,ability=None):
    from ..compiler.activated_costs import activated_ability_cost
    if (not native_turn_result_fields(effects, target_schema, (effect(),), loyalty_graveyard_targets())
            or active_zone!='battlefield' or not valid_cost(cost_schema)
            or ability is not None and (not valid_ability(ability) or thaw_value(cost_schema)!=activated_ability_cost(ability))):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(FIELD in e for e in program.effects):return ()
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    if ((program.event,program.active_zone)!=('activate','battlefield') or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get('granted_only')):
        raise ValueError('The source-sacrifice graveyard permission requires its original activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    required=node_capabilities(program.effects,program.target_schema,program.active_zone,program.cost_schema,ability)
    if (not required or ability.builtin_semantic_key!=program.key or program.ability_id!=f'ability:{ability.ability_id}'
            or thaw_value(ability.target_schema)!=loyalty_graveyard_targets()):
        raise ValueError('The source-sacrifice graveyard permission lost its exact price or target')
    return required


def template(ability,text,*,public_timing):
    if public_timing is not None or not native_source_sac_graveyard_cast_text(' '.join(text.split())) or not valid_ability(ability):return None
    from ..compiler.activated_costs import activated_ability_cost
    target=loyalty_graveyard_targets();effects=(effect(),)
    if not node_capabilities(effects,target,'battlefield',activated_ability_cost(ability),ability):return None
    return 'targeted-source-sacrifice-graveyard-cast-v1',effects,target,(MECHANIC,'cr-115-targets')


def grant(host,value,*,actor,reason):
    source=ResolutionEffectSource.from_effect(value)
    item=next((entry for entry in host.state.stack if entry.ref==source.stack_ref),None)
    if (item is None or item.kind not in {'activated_ability','activated_ability_copy'} or item.controller!=actor
            or item.context.get('currently_resolving') is not True or item.context.get('targets_revalidated') is not True
            or tuple(item.targets)!=(value.get('card'),) or source.object_id!=item.source_object_id):
        raise GameRuleError('The selected graveyard cast requires its original revalidated ability')
    program=host.semantics.get(item.semantic_key)
    expected={**effect(),'card':value['card'],'player':actor}
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or {key:entry for key,entry in thaw_value(value).items() if key not in {'reason','_runtime_source'}}!=expected):
        raise GameRuleError('The selected graveyard cast lost its source-sacrifice authority')
    card=host._resolve_object(actor,value['card'],zones={'graveyard'},owned_only=True)
    if not card.is_card_object or card.face_down:raise GameRuleError('The target must remain its original public card')
    card.annotations[LOYALTY_GRAVEYARD_CAST_FIELD]={
        'schema_version':1,'player':actor,'identity':card.logical_object_id,
        'turn_sequence':host.state.turn_sequence,'source':source.stack_ref}
    host._log(actor,'permission.cast','The selected card may be cast from its graveyard this turn.',
        {'object':card.ref,'player':actor,'reason':reason},importance=2,
        changed_objects=[card.object_id],changed_players=[actor])
    return card.ref


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
