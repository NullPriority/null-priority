"""Ordered life, draw, opposing discard, damage and counter target roles."""
from collections.abc import Mapping
from _quorune_rules_native import (
    native_fixed_activation_profile, native_mixed_target_pizza_result, native_nonzero_mana_profile,
    native_turn_result_fields,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap,thaw_value

CAPABILITY='activation.resolution.mixed_target_life_discard_damage_counters'
MECHANIC='mixed-target-life-discard-damage-counters'
OPERATION='mixed_target_life_discard_damage_counters'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','damage.source.stack_current_or_lki','life.change.effect','zone.draw.library_to_hand',
    'choice.affected_player.fixed_discard','damage.amount.positive','damage.result.multitype_permanent',
    'damage.result.player_life','counter.producer.fixed_effect','zone.change.destination_replacement')
MANA_PRICE = (("GENERIC", 2), ("W", 1), ("U", 1), ("B", 1), ("R", 1), ("G", 1))


def target_schema():return {'groups':[
    {'id':'target_1','zones':['player'],'categories':['player'],'count':1},
    {'id':'target_2','zones':['player','battlefield'],'categories':['player','permanent'],'predicate':'damageable','count':1},
    {'id':'target_3','zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'min':0,'max':1}]}


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller','source':'$source'}


def valid_ability(ability):
    return native_mixed_target_pizza_result(" ".join(ability.effect_text.split())) and native_fixed_activation_profile(
        ability, (), MANA_PRICE, ("tap_source", "sacrifice_source", "compiled_cost"),
        ("mana_ability", "sorcery_speed", "untap_source", "exile_source", "discard_source", "life_payment",
         "energy_payment", "activation_conditions", "mana_cost_options"),
        ("activation_limit", "loyalty_delta"),
    )


def valid_cost(cost):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    if not isinstance(cost,Mapping) or cost.get('sacrifice_source') is not True or cost.get('tap_source') is not True:return False
    if not native_nonzero_mana_profile(cost.get("mana"), MANA_PRICE):
        return False
    normalized={**thaw_value(cost),'text':'{T}','sacrifice_source':False,
        'mana':{key:0 for key in ('B','C','G','GENERIC','R','U','W')}}
    return plain_tap_activation_price_is_closed(normalized)


def node_capabilities(effects,schema,active_zone,cost):
    if (native_turn_result_fields(effects, schema, (effect(),), target_schema())
            and active_zone=='battlefield' and valid_cost(cost)):return DEPENDENCIES
    return ()


def template(ability):
    if not valid_ability(ability):return None
    return 'mixed-target-life-discard-damage-counters-v1',(effect(),),target_schema(),(MECHANIC,'cr-115-targets')


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    if ((program.event,program.active_zone)!=('activate','battlefield') or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None or program.provenance.get('granted_only')):
        raise ValueError('The ordered mixed target result requires its original activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    required=node_capabilities(program.effects,program.target_schema,program.active_zone,program.cost_schema)
    if (not required or not valid_ability(ability) or ability.builtin_semantic_key!=program.key
            or program.ability_id!=f'ability:{ability.ability_id}'
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)
            or FrozenMap(ability.target_schema or {})!=FrozenMap(target_schema())):
        raise ValueError('The ordered mixed target activation lost its exact cost or roles')
    return required


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    groups=item.context.get('target_groups_current')
    if (item.kind not in {'activated_ability','activated_ability_copy'} or item.context.get('currently_resolving') is not True
            or item.context.get('targets_revalidated') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies) or FrozenMap(raw)!=FrozenMap(effect())
            or not isinstance(groups,Mapping) or set(groups)!={'target_1','target_2','target_3'}):
        raise ValueError('The ordered mixed target result lost its original revalidated roles')
    roles=[]
    for name,minimum,maximum in (('target_1',1,1),('target_2',1,1),('target_3',0,1)):
        refs=groups[name]
        if not isinstance(refs,(tuple,list)) or not minimum<=len(refs)<=maximum or any(
                ref is not None and (type(ref) is not str or not ref) for ref in refs):
            raise ValueError('The selected target role changed cardinality')
        roles.append(refs[0] if refs else None)
    from .stack_damage_sources import bound_stack_damage_source
    source=bound_stack_damage_source(host,{'op':'damage','source':'$source'},item)
    if not source:raise ValueError('The original activation damage source is unavailable')
    return {**raw,**source,'player':item.controller,'roles':roles}


def opposing_discard(actor):return {'op':'choose_cards_apnap','actor':actor,'players':'opponents','zone':'hand',
    'predicate':ObjectQuerySpec(zones=('hand',)).to_dict(),'count':1,'then':'discard','hidden':True,
    'prompt':'Choose the required card to discard.'}


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
