"""Versioned layer-six removal of the selected defensive ability families."""
from collections.abc import Mapping
from _quorune_rules_native import native_remove_defensive_opponents_text,native_defensive_keyword_survivors,native_nonzero_mana_profile
from ..ability_fragments import ProtectionSpec
from ..trigger_participation import WardSpec
from ..replacement.immutable import FrozenMap,thaw_value
from .temporary_keyword_removal import OPERATION, opponent_permanent_keyword_removal_query

CAPABILITY='continuous.resolution.opponent_defensive_ability_removal'
MECHANIC='opponent-defensive-ability-removal'
LAYER_OPERATION='remove_defensive_keyword_families'
KEYWORDS=('Hexproof', 'Indestructible', 'Protection', 'Shroud', 'Ward')
DEPENDENCIES=(CAPABILITY,'continuous.resolution.opponent_permanent_keyword_removal',
    'continuous.resolution.fixed_characteristics_until_end_of_turn','protection.typed.debt',
    'trigger.keyword.ward.fixed_generic','target.protection.hexproof_qualified')


def effect(actor='$controller'):
    return {'op':OPERATION, 'schema_version':11,
            'predicate':opponent_permanent_keyword_removal_query(actor=actor).to_dict(),
            'power':0, 'toughness':0, 'remove_keywords':list(KEYWORDS), 'keywords':[]}


def uses_defensive_removal(value):
    names = value.get('remove_keywords')
    return value.get('op') == OPERATION and isinstance(names, (tuple, list)) and tuple(names) == KEYWORDS


def matches_effect(value, *, actor='$controller'):
    return (all(type(value.get(key)) is int for key in ('schema_version', 'power', 'toughness'))
            and FrozenMap(value) == FrozenMap(effect(actor)))


def valid_cost(cost):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    if not isinstance(cost,Mapping) or not native_nonzero_mana_profile(cost.get('mana'), (('GENERIC', 1),)):return False
    if cost.get('tap_source') is not False:return False
    normalized={**thaw_value(cost),'text':'{T}','tap_source':True,
        'mana':{key:0 for key in ('B','C','G','GENERIC','R','U','W')}}
    return plain_tap_activation_price_is_closed(normalized)


def template(ability):
    from ..compiler.activated_costs import activated_ability_cost
    if (not native_remove_defensive_opponents_text(' '.join(ability.effect_text.split()))
            or not ability.compiled_cost or not valid_cost(activated_ability_cost(ability))
            or ability.zones!=('battlefield',) or ability.mana_ability or ability.sorcery_speed):return None
    return 'opponent-defensive-ability-removal-v1',(effect(),),None,(MECHANIC,'cr-611-continuous-effects')


def node_capabilities(effects,target_schema,active_zone,cost):
    if target_schema is None and active_zone=='battlefield' and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect()) and valid_cost(cost):
        return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(uses_defensive_removal(e) for e in program.effects):return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    if ((program.event,program.active_zone)!=('activate','battlefield') or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None or program.provenance.get('granted_only')):
        raise ValueError('Defensive removal needs its original fixed-price activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    required=node_capabilities(program.effects,program.target_schema,program.active_zone,program.cost_schema)
    if (not required or template(ability) is None or ability.builtin_semantic_key!=program.key
            or program.ability_id!=f'ability:{ability.ability_id}'
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Defensive removal lost its exact activation or current opponent set')
    return required


def apply_layer(state):
    labels=list(state.abilities);fragments=list(state.ability_fragments)
    label_indices,fragment_indices=native_defensive_keyword_survivors(labels,
        [isinstance(fragment,(ProtectionSpec,WardSpec)) for fragment in fragments])
    state.abilities=[labels[index] for index in label_indices]
    state.ability_fragments=[fragments[index] for index in fragment_indices]


def removes_any(labels):
    kept, _ = native_defensive_keyword_survivors(sorted(labels), [])
    return len(kept) != len(labels)


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
