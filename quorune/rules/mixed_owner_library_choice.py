"""One revalidated spell, nonland permanent, or graveyard card moves by its owner's choice."""
from collections.abc import Mapping
from _quorune_rules_native import (
    native_closed_turn_result, native_owner_library_mixed_text, native_owner_library_mixed_target,
    native_turn_result_fields,
)
from ..replacement.immutable import FrozenMap
CAPABILITY='zone.move.mixed_public_owner_library_position'
MECHANIC='mixed-owner-library-position'
PREDICATE='spell_nonland_permanent_or_graveyard_card'
OPERATION='mixed_target_owner_library_position'
MOVE_FIELD='mixed_owner_library_position_version'
TEMPLATE='mixed-target-owner-library-edge-v1'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','zone.change.destination_replacement','zone.single_owner_move.fixed_destination')

def target_schema():return {'zones':['stack','battlefield','graveyard'],'categories':['spell','permanent','card'],
    'predicate':PREDICATE,'source_exclusion':True,'count':1}
def effect():return {'op':OPERATION,'schema_version':1,'target':'$target.0'}
def template(text):
    if not native_owner_library_mixed_text(' '.join(text.split())):return None
    return TEMPLATE,(effect(),),target_schema(),(MECHANIC,'cr-115-targets')
def node_dependencies(effects,schema,mechanics):
    if MECHANIC not in mechanics or not native_turn_result_fields(effects, schema, (effect(),), target_schema()):
        return ()
    return DEPENDENCIES

def runtime_dependencies(program):
    if not any(e.get('op')==OPERATION for e in program.effects):return ()
    if not native_closed_turn_result(program, ('spell:', 'resolve', 'stack'),
            ((effect(),), target_schema(), None), (MECHANIC,), None):
        raise ValueError('Mixed owner choice requires its exact resolving target')
    return DEPENDENCIES

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (FrozenMap(raw)!=FrozenMap(effect()) or item.kind not in {'spell','spell_copy'} or item.context.get('currently_resolving') is not True
        or item.context.get('targets_revalidated') is not True or len(item.targets)!=1 or program is None
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise ValueError('Owner choice lost its original revalidated spell')
    ref=item.targets[0]
    if ref is None:return None
    stack=next((entry for entry in host.state.stack if entry.ref==ref and entry.kind in {'spell','spell_copy'}),None)
    card=host.state.cards.get(stack.card_object_id or '') if stack is not None else next((c for c in host.state.cards.values() if c.ref==ref),None)
    if card is None or card.owner not in host.active_seats:return None
    zone=card.zone;types,_,_=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
    category='spell' if stack is not None else 'permanent' if zone=='battlefield' else 'card'
    if not native_owner_library_mixed_target(zone,category,'land' in types) or card.phased_out:
        raise ValueError('The original target no longer meets its mixed public role')
    return {'op':OPERATION,'schema_version':1,'player':card.owner,'target':ref,'card':card.ref,'object_id':card.object_id,
        'logical_object_id':card.logical_object_id,'zone':zone,'stack_ref':stack.ref if stack is not None else None,'controller':item.controller}

def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
