"""Paid-source counter and Equipment facts for one exact self-sacrifice result.

The owner captures before the physical move; its consumer must use the sealed
incarnations and must never rescan the old source's current attachments.
"""
from collections.abc import Mapping
from _quorune_rules_native import (
    native_nonzero_mana_profile,
    native_sacrificed_equipment_result_source,
    native_sacrificed_source_facts_valid,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .source_references import SourceReferenceSpec

CAPABILITY = 'activation.sacrificed_source.counter_equipment_inheritance'
MECHANIC = 'sacrificed-source-counter-equipment-inheritance'
OPERATION = 'sacrificed_source_counter_equipment_inheritance'
CONTEXT = 'sacrificed_source_counter_equipment_v1'
DEPENDENCIES = (CAPABILITY, 'activation.source_zone_change.fixed', 'counter.producer.fixed_effect',
    'continuous.resolution.fixed_characteristics_until_end_of_turn', 'attachment.action.targeted_equipment',
    'target.revalidate_resolution')


def target_schema():
    from ..compiler.direct_target import direct_permanent_target_spec
    return direct_permanent_target_spec('target creature you control').to_target_schema()


def effect():
    return {'op':OPERATION, 'schema_version':1, 'card':'$target.0', 'source':'$source', 'facts':'$context.'+CONTEXT}


def valid_cost(value):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    if (not isinstance(value, Mapping) or not native_nonzero_mana_profile(value.get('mana'), (('GENERIC', 1),))
            or value.get('sacrifice_source') is not True or value.get('tap_source') is not False):
        return False
    return plain_tap_activation_price_is_closed({
        **thaw_value(value), 'text': '{T}', 'tap_source': True, 'sacrifice_source': False,
        'mana': {symbol: 0 for symbol in ('B', 'C', 'G', 'GENERIC', 'R', 'U', 'W')},
    })


def template(ability, text, *, source_name, public_timing):
    from ..compiler.activated_costs import activated_ability_cost
    subject=native_sacrificed_equipment_result_source(' '.join(text.split()))
    if (subject is None or not SourceReferenceSpec(source_name).matches(subject)
            or ability.zones!=('battlefield',) or ability.mana_ability or ability.sorcery_speed
            or not valid_cost(activated_ability_cost(ability,public_timing=public_timing))): return None
    return 'sacrificed-source-counter-equipment-inheritance-v1',(effect(),),target_schema(),(MECHANIC,'cr-115-targets')


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (active_zone=='battlefield' and MECHANIC in mechanics and valid_cost(cost_schema)
            and FrozenMap(target_schema or {})==FrozenMap(globals()['target_schema']())
            and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect())): return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(v.get('op')==OPERATION for v in program.effects): return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanics=program.coverage,
        active_zone=program.active_zone,cost_schema=program.cost_schema)
    if (not required or program.event!='activate' or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers)!=1 or program.provenance.get('granted_only')):
        raise ValueError('Counter and Equipment inheritance requires its exact self-sacrifice activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key!=program.key or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)
            or ability.mana_ability or ability.sorcery_speed):
        raise ValueError('The original sacrifice catalog no longer matches')
    return required


def capture(host, program, source):
    if program is None or not any(effect.get('op')==OPERATION for effect in program.effects): return {}
    if (not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Sacrificed-source facts require a trusted closed program')
    rows=[]
    for object_id in source.attachments:
        card=host.state.cards.get(object_id)
        if card is None or card.zone!='battlefield' or card.attached_to!=source.object_id: continue
        data=host._effective_card_data(card); _,subtypes,_=host._type_parts(str(data.get('type_line') or ''))
        if 'equipment' in subtypes:
            rows.append((card.ref,card.logical_object_id))
    counters=sorted((name,amount) for name,amount in source.counters.items() if amount)
    rows.sort()
    if not native_sacrificed_source_facts_valid(counters,rows): raise ValueError('Invalid original source facts')
    return {CONTEXT:{'version':1,'source':source.ref,'source_identity':source.logical_object_id,
        'semantic_key':program.key,'counters':counters,'equipment':rows}}


def bound_facts(item, program, value):
    if (not isinstance(value,Mapping) or set(value)!={'version','source','source_identity','semantic_key','counters','equipment'}
            or type(value['version']) is not int or value['version']!=1 or item.kind not in {'activated_ability','activated_ability_copy'}
            or item.semantic_key!=value['semantic_key'] or item.context.get('source_logical_object_id')!=value['source_identity']
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Counter and Equipment facts lost their original paid source')
    counters = _fact_rows(value['counters'])
    equipment = _fact_rows(value['equipment'])
    if not native_sacrificed_source_facts_valid(counters, equipment):
        raise ValueError('Malformed paid source facts')
    return counters,equipment


def _fact_rows(value):
    return tuple(tuple(row) for row in value)


def bind(host,item,raw):
    if FrozenMap(raw)!=FrozenMap(effect()) or item.context.get('currently_resolving') is not True:
        raise ValueError('Inheritance requires its original resolving activation')
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is None or not host.semantic_program_is_current_trusted(program) or len(item.targets)!=1:
        raise ValueError('Inheritance lost its trusted targeted activation')
    counters,equipment=bound_facts(item,program,item.context.get(CONTEXT))
    target=item.targets[0]
    if target is None:return None
    return {'op':OPERATION,'schema_version':1,'player':item.controller,'card':target,
        'source':item.context[CONTEXT]['source'],'counters':counters,'equipment':equipment,'stack':item.ref}


def candidates(host,item,effect):
    from .attachment_actions import equipment_attachment_is_legal
    if (item is None or item.ref!=effect.get('stack') or item.controller!=effect.get('player')
            or item.context.get('currently_resolving') is not True or tuple(item.targets)!=(effect.get('card'),)):
        raise ValueError('Inheritance attachment choice lost its resolving target')
    program=host.semantics.get(item.semantic_key)
    counters,equipment=bound_facts(item,program,item.context.get(CONTEXT))
    if counters != _fact_rows(effect.get('counters')) or equipment != _fact_rows(effect.get('equipment')):
        raise ValueError('Inheritance attachment facts differ from the original paid source')
    target=next((c for c in host.state.cards.values() if c.ref==effect['card'] and c.zone=='battlefield' and not c.phased_out),None)
    if target is None:return ()
    found=[]
    for ref,identity in equipment:
        card=next((c for c in host.state.cards.values() if c.ref==ref and c.zone=='battlefield'
                   and not c.phased_out and c.logical_object_id==identity),None)
        if card is not None and equipment_attachment_is_legal(host,card,target):found.append(ref)
    return tuple(found)
