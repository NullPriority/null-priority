"""Actual attacker source damage and ordered Cadet then haste activation."""
from _quorune_rules_native import native_attacker_each_opponent_damage,native_cadet_then_haste
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..event_damage_source_model import EventDamageSourceReference
from ..keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap

ATTACK_CAPABILITY='damage.result.attacker_each_opponent_fixed'
ACTIVATION_CAPABILITY='resolution.effect.cadet_then_controlled_haste'
ATTACK_TEMPLATE='attacking-creature-each-opponent-damage-v1'
ACTIVATION_TEMPLATE='create-cadet-then-controlled-haste-v1'
ACTIVATION_MECHANIC='cadet-then-controlled-creatures-haste'
ATTACK_DEPENDENCIES=(ATTACK_CAPABILITY,'damage.source.event_object_current_or_lki','damage.amount.positive',
    'damage.source.stack_current_or_lki',
    'damage.batch.fixed_set','damage.result.player_life','trigger.event.normalized_public_action',
    'trigger.effect.fixed_event','trigger.placement.apnap')
ACTIVATION_DEPENDENCIES=(ACTIVATION_CAPABILITY,'token.creation.fixed_definition',
    'continuous.resolution.fixed_characteristics_until_end_of_turn',*FIXED_KEYWORD_CAPABILITIES['Haste'])


def condition():return {'field':'controller','op':'eq','value':'$source.controller'}


def attack_effect():return {'op':'damage_each_opponent','source':EventDamageSourceReference('creature.attacks').to_dict(),'amount':1}


def activation_effects():
    from ..compiler.continuous_templates import controlled_characteristic_until_end_of_turn_effect
    from ..compiler.token_templates import fixed_token_creation_effect_template
    token=fixed_token_creation_effect_template('Create a 2/2 colorless Wizard Soldier creature token named Cadet.')
    haste=controlled_characteristic_until_end_of_turn_effect('Creatures you control gain haste until end of turn.')
    if token is None or haste is None:raise ValueError('Cadet or controlled haste ordinary effect owner is unavailable')
    _,token_effects,_,_=token.compiled();_,haste_effects,_=haste
    if len(token_effects)!=1 or len(haste_effects)!=1:raise ValueError('Cadet activation needs one token and one haste result')
    return (*token_effects,*haste_effects)


def activation_template(text):
    if not native_cadet_then_haste(' '.join(text.split())):return None
    return ACTIVATION_TEMPLATE,activation_effects(),None,(ACTIVATION_MECHANIC,'cr-111-tokens','cr-611-continuous-effects')


def matches_cadet_haste_effects(effects):
    return (len(effects) == 2 and effects[0].get("op") == "create_token"
            and effects[0].get("name") == "Cadet"
            and tuple(map(FrozenMap, effects)) == tuple(map(FrozenMap, activation_effects())))


def activation_node_capabilities(effects,target_schema,mechanics):
    if target_schema is not None or ACTIVATION_MECHANIC not in mechanics or not matches_cadet_haste_effects(effects):
        return ()
    return ACTIVATION_DEPENDENCIES


def runtime_dependencies(program):
    attack = (program.provenance.get("template_id") == ATTACK_TEMPLATE
              or ATTACK_CAPABILITY in program.capability_dependencies)
    activation=ACTIVATION_CAPABILITY in getattr(program,'capability_dependencies',()) or ACTIVATION_MECHANIC in program.coverage
    if not attack and not activation:return ()
    if attack:
        if ((program.event,program.active_zone)!=('creature.attacks','battlefield') or not program.ability_id.startswith('trigger:')
                or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
                or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(attack_effect()),)
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError('Attacker damage requires its exact original controller attack')
        return ATTACK_DEPENDENCIES
    if ((program.event,program.active_zone)!=('activate','battlefield') or not program.ability_id.startswith('ability:')
            or not activation_node_capabilities(program.effects,program.target_schema,program.coverage)
            or len(program.handlers)!=1 or program.cost_schema is None or program.event_condition is not None):
        raise ValueError('Cadet and haste require their complete original activation')
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..compiler.activated_costs import activated_ability_cost
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.cost_text!='{4}' or not native_cadet_then_haste(' '.join(ability.effect_text.split()))
            or ability.builtin_semantic_key!=program.key or not ability.compiled_cost
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Cadet activation changed its original fixed cost')
    return ACTIVATION_DEPENDENCIES


def is_closed_cadet_activation(program):
    if ACTIVATION_MECHANIC not in program.coverage:
        return False
    try:
        required = runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
