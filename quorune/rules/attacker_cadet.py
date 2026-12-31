"""Actual attacker source damage and ordered Cadet then haste activation."""
from ..native_rules import native
native_attacker_each_opponent_damage = native.native_attacker_each_opponent_damage
native_cadet_then_haste = native.native_cadet_then_haste
from ..event_damage_source_model import EventDamageSourceReference
from ..keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap
from .dependency_validators import (
    activation_matches_program,
    has_prefixed_battlefield_activation,
    require_exact_trigger_effects,
    require_original_battlefield_activation,
)
from .rdup_5_common import is_closed_native_program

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
        require_exact_trigger_effects(
            program,
            'creature.attacks',
            condition(),
            (attack_effect(),),
            'Attacker damage requires its exact original controller attack',
        )
        return ATTACK_DEPENDENCIES
    if (not has_prefixed_battlefield_activation(program)
            or not activation_node_capabilities(program.effects,program.target_schema,program.coverage)):
        raise ValueError('Cadet and haste require their complete original activation')
    ability=require_original_battlefield_activation(program,'Cadet and haste require their complete original activation')
    if (ability.cost_text!='{4}' or not native_cadet_then_haste(' '.join(ability.effect_text.split()))
            or not ability.compiled_cost or not activation_matches_program(program,ability)):
        raise ValueError('Cadet activation changed its original fixed cost')
    return ACTIVATION_DEPENDENCIES


def is_closed_cadet_activation(program):
    if ACTIVATION_MECHANIC not in program.coverage:
        return False
    return is_closed_native_program(runtime_dependencies, program)
