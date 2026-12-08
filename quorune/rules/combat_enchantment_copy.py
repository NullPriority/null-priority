"""Closed combat observer and untargeted controlled enchantment model."""
from collections.abc import Mapping
from _quorune_rules_native import native_combat_enchantment_copy_matches, native_combat_enchantment_copy_model
from ..replacement.immutable import FrozenMap, thaw_value
from .trigger_limits import COMBAT_ENCHANTMENT_COPY_LIMIT_VERSION as LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND

CAPABILITY='trigger.combat.source_or_enchanted_controlled_copy'
EVENT='damage.dealt'
CONDITION='source_or_controlled_enchanted_combat_player'
CHOICE='combat_enchantment_copy_v1'
TEMPLATE='combat-controlled-enchantment-copy-once-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_damage','trigger.placement.apnap',
              'trigger.usage.once_per_turn_optional_result','token.creation.fixed_copy')


def condition():return {'field':CONDITION,'op':'eq','value':True}


def effect():
    return {'op':'offer_optional_effect','player':'$controller','effects':[
        {'op':'choose_option','player':'$controller',CHOICE:1}]}


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    marked=(CAPABILITY in getattr(program,'capability_dependencies',())
            or contains_nested_key((program.effects,program.target_schema,program.handlers),CHOICE)
            or getattr(program,'provenance',{}).get('template_id')==TEMPLATE
            or isinstance(program.event_condition,Mapping) and program.event_condition.get('field')==CONDITION)
    if not marked:return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    if ((program.event,program.active_zone)!=(EVENT,'battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or len(program.effects)!=1 or FrozenMap(program.effects[0])!=FrozenMap(effect())
            or thaw_value(program.trigger_limit)!={"schema_version": LIMIT_VERSION, "kind": OPTIONAL_RESULT_LIMIT_KIND}
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Combat copy requires the exact original untargeted and optional triggered result')
    return DEPENDENCIES


def condition_actual(host,raw,observer,context):
    """Read the committed damage event against the original observer and present Aura attachments."""
    if thaw_value(raw)!=condition():raise ValueError('Combat copy requires its closed event condition')
    identity=context.get('source_logical_object_id')
    if type(identity) is not str:return False
    object_id,sep,incarnation=identity.rpartition('@')
    dealer=host.state.cards.get(object_id) if sep and incarnation.isdecimal() else None
    if dealer is None or dealer.logical_object_id!=identity or dealer.ref!=context.get('source'):
        return False
    if dealer.zone!='battlefield' or dealer.phased_out:return False
    types,_,_=host._type_parts(str(host._effective_card_data(dealer).get('type_line') or ''))
    enchanted=False
    for aura in host.state.cards.values():
        if aura.zone!='battlefield' or aura.phased_out or aura.attached_to!=dealer.object_id:continue
        _,subtypes,_=host._type_parts(str(host._effective_card_data(aura).get('type_line') or ''))
        if 'aura' in subtypes:
            enchanted=True;break
    return native_combat_enchantment_copy_matches(identity==observer.logical_object_id,
        context.get('source_controller')==observer.controller,'creature' in types,enchanted,
        context.get('combat') is True,context.get('target_kind')=='player',context.get('source_zone')=='battlefield')


def current_models(host,actor):
    if actor not in host.active_seats:return ()
    found=[]
    for object_id in host.state.players[actor].zones['battlefield']:
        card=host.state.cards[object_id]
        types,_,supers=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
        if native_combat_enchantment_copy_model(card.controller==actor,card.zone=='battlefield',card.phased_out,
                'enchantment' in types,'legendary' in supers):found.append(card)
    return tuple(found)


def trusted_item(host,item,actor):
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'triggered_ability','triggered_ability_copy'} or item.controller!=actor
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError('Combat copy requires its trusted original resolving ability')
    required=runtime_dependencies(program)
    if not required or not set(required)<=set(program.capability_dependencies):
        raise ValueError('Combat copy lost its complete independent authority')


def bind_choice(host,item,raw):
    if CHOICE not in raw:return raw
    actor=item.controller;trusted_item(host,item,actor)
    if type(raw.get(CHOICE)) is not int or raw[CHOICE]!=1 or raw.get('op')!='choose_option' or raw.get('player')!=actor:
        raise ValueError('Combat copy model choice lost its original controller and version')
    from ..token_copy_recipes import TokenCopyRecipeSpec
    rows=current_models(host,actor)
    options=[];branches={}
    for card in rows:
        options.append({'id':card.ref,'label':str(host._effective_card_data(card).get('name') or card.printed_name)})
        branches[card.ref]=[{'op':'create_token','controller':actor,'quantity':1,
            'copy_spec':TokenCopyRecipeSpec('event_object').to_dict(),
            'combat_enchantment_model':{'ref':card.ref,'identity':card.logical_object_id}}]
    return {'op':'choose_option','player':actor,'prompt':'Choose a nonlegendary enchantment you control to copy.',
            'options':options,'then_by_choice':branches}


def selected_reference(host,item,raw,actor):
    from ..token_copy_references import _snapshot
    trusted_item(host,item,actor)
    value=raw.get('combat_enchantment_model')
    if (not isinstance(value,Mapping) or set(value)!={'ref','identity'}
            or any(type(v) is not str or not v for v in value.values())):
        raise ValueError('Combat copy must retain its chosen model incarnation')
    candidates=[card for card in current_models(host,actor)
                if card.ref==value['ref'] and card.logical_object_id==value['identity']]
    if len(candidates)!=1:raise ValueError('The chosen current enchantment model is unavailable')
    return _snapshot(host,candidates[0])
