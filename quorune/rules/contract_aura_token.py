"""Attached Contract token and its current-attacker or controller result."""
from collections.abc import Mapping
from ..native_rules import native
native_contract_attack_body = native.native_contract_attack_body
native_contract_attacks_opponent = native.native_contract_attacks_opponent
from ..ability_fragments import GrantedTriggeredAbilitySpec,ability_fragment_to_dict,canonical_ability_fragments
from ..enchant_spec import SimpleEnchantSpec
from ..replacement.immutable import FrozenMap
from ..target_controller_information import occurrence_controller_reference,resolve_occurrence_controller_information
from .rdup_5_common import is_closed_native_program

TOKEN_CAP='token.creation.attached_contract_aura'
ATTACK_CAP='trigger.attached_creature.attack_opponent_or_controller_loss'
OPERATION='attached_attacker_opponent_pump_or_controller_loss'
MECHANIC='attached-attacker-opponent-pump-or-controller-loss'
ATTACK_DEPS=(ATTACK_CAP,'trigger.event.normalized_public_action','trigger.placement.apnap',
    'attachment.reference.current_or_lki','resolution.target_controller_information',
    'continuous.resolution.fixed_characteristics_until_end_of_turn','life.change.effect')
TOKEN_DEPS=(TOKEN_CAP,'token.creation.fixed_definition','attachment.aura.simple_object',
    'target.revalidate_resolution',*ATTACK_DEPS)


def target():return {'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],
    'controller_relation':'opponent','count':1}


def token(fragment):return {'op':'create_token','controller':'$controller','name':'Contract','quantity':1,
    'aura_target_ref':'$target.0','characteristics':{'type_line':'Token Enchantment — Aura','colors':['W'],
        'literal_token_name_version':1,'ability_fragments':[ability_fragment_to_dict(SimpleEnchantSpec('creature')),fragment]}}


def attack_effect():return {'op':OPERATION,'schema_version':1,'player':'$controller',
    'attacker_controller':occurrence_controller_reference()}


def attack_template(text):
    if not native_contract_attack_body(' '.join(text.split())):return None
    return 'attached-attacker-opponent-pump-or-loss-v1',(attack_effect(),),None,(MECHANIC,)


def attack_node_capabilities(*,effects,target_schema,mechanic_ids):
    if (target_schema is None and MECHANIC in mechanic_ids and len(effects)==1
            and FrozenMap(effects[0])==FrozenMap(attack_effect())):return ATTACK_DEPS
    return ()


def token_dependencies(effect,schema):
    if (effect.get('op')!='create_token' or effect.get('name')!='Contract' or effect.get('aura_target_ref')!='$target.0'
            or FrozenMap(schema or {})!=FrozenMap(target())):return ()
    characteristics=effect.get('characteristics')
    if not isinstance(characteristics,Mapping):return ()
    try:fragments=canonical_ability_fragments(characteristics.get('ability_fragments',()))
    except (TypeError,ValueError):return ()
    grants=[fragment for fragment in fragments if isinstance(fragment,GrantedTriggeredAbilitySpec)]
    if (len(grants)!=1 or grants[0].event!='creature.attacks' or not grants[0].semantic_key
            or SimpleEnchantSpec('creature') not in fragments or len(fragments)!=2
            or FrozenMap(effect)!=FrozenMap(token(ability_fragment_to_dict(grants[0])))):
        return ()
    return TOKEN_DEPS


def runtime_dependencies(program):
    token_marked=TOKEN_CAP in program.capability_dependencies or any(e.get('op')=='create_token' and e.get('name')=='Contract' for e in program.effects)
    attack_marked=any(e.get('op')==OPERATION for e in program.effects) or (ATTACK_CAP in program.capability_dependencies and not token_marked)
    if not token_marked and not attack_marked:return ()
    if token_marked and not attack_marked:
        from .event_subscriptions import FixedEventSubscriptionSet
        subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
        source={'field':'card','op':'eq','value':'$source.ref'}
        if (len(program.effects)!=1 or not program.ability_id.startswith('trigger:')
                or program.active_zone!='battlefield' or program.event!='permanent.enter'
                or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or subscriptions is None or tuple((e.event,FrozenMap(e.condition or {})) for e in subscriptions.subscriptions)
                    != (('permanent.enter',FrozenMap(source)),('creature.attacks',FrozenMap(source)))):
            raise ValueError('The Contract token requires its original entry-or-attack trigger')
        required=token_dependencies(program.effects[0],program.target_schema)
        fragments=canonical_ability_fragments(program.effects[0]['characteristics']['ability_fragments'])
        grant=next(fragment for fragment in fragments if isinstance(fragment,GrantedTriggeredAbilitySpec))
        if not grant.semantic_key.startswith(program.oracle_id+':'):
            raise ValueError('The Contract child belongs to a different original program')
    elif attack_marked and not token_marked:
        required=attack_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
        expected={'field':'source_attachment_target_ref','op':'eq','value':'$context.card'}
        if (program.event!='creature.attacks' or program.active_zone!='battlefield' or program.handlers
                or program.cost_schema is not None or program.trigger_limit is not None
                or FrozenMap(program.event_condition or {})!=FrozenMap(expected)):
            raise ValueError('The Contract result requires its original attached attacker occurrence')
    else:raise ValueError('Contract token creation and child trigger are distinct programs')
    if not required:raise ValueError('The Contract instruction changed its original target or token definition')
    return required


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'triggered_ability','triggered_ability_copy'} or item.context.get('event')!='creature.attacks'
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(ATTACK_DEPS)<=set(program.capability_dependencies) or FrozenMap(raw)!=FrozenMap(attack_effect())):
        raise ValueError('The Contract result lost its trusted attached attacker')
    identity=item.context.get('card_object_identity');object_id=item.context.get('card_object_id')
    if type(identity) is not str or type(object_id) is not str:raise ValueError('The attacking incarnation is unavailable')
    controller=resolve_occurrence_controller_information(host,raw['attacker_controller'],item)
    card=host.state.cards.get(object_id)
    current=(card is not None and card.zone=='battlefield' and not card.phased_out and card.logical_object_id==identity)
    recipient=host.state.combat.attackers.get(object_id) if current and host.state.phase=='combat' else None
    if (current and recipient is not None and card.attacking==recipient
            and native_contract_attacks_opponent(item.controller,recipient,list(host.active_seats))):
        return {'op':'modify_stats_until_end_of_turn','card':card.ref,'power':2,'toughness':0}
    if controller not in host.active_seats:return None
    return {'op':'life','player':controller,'delta':-2}


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if len(effects)!=1:return ()
    if effects[0].get('op')=='create_token':return token_dependencies(effects[0],target_schema)
    return attack_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
