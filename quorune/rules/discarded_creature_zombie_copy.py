"""Optional payment and copy of the exact committed discarded card incarnation."""
from ..native_rules import native
native_discard_copy_commit = native.native_discard_copy_commit
from .dependency_validators import require_native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..token_copy_recipes import TokenCopyExceptionSpec,TokenCopyRecipeSpec
from .rdup_5_common import is_closed_native_program
CAPABILITY='token.copy.paid_discarded_creature_zombie'
OPERATION='paid_discarded_creature_zombie_copy'
COPY_OPERATION='commit_discarded_creature_zombie_copy'
TEMPLATE='paid-discarded-creature-zombie-copy-v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_zone_change','effect.choice.optional_fixed_mana_payment',
              'token.creation.fixed_copy','zone.change.destination_replacement','trigger.placement.apnap')
PRICE={'GENERIC':2,'U':1}

def condition():return {'all':[{'field':'previous_controller','op':'eq','value':'$source.controller'},
    {'field':'types','op':'contains_any','value':['creature']}]}
def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}
def runtime_dependencies(program):
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    require_native_closed_turn_result(
        program, ('trigger:', 'card.discarded', 'battlefield'),
        ((effect(),), None, condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), TEMPLATE,
        'Discard copy needs its original controlled creature-card discard',
    )
    return DEPENDENCIES

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None;ctx=item.context
    if (FrozenMap(raw)!=FrozenMap(effect()) or item.kind not in {'triggered_ability','triggered_ability_copy'}
        or ctx.get('currently_resolving') is not True or ctx.get('event')!='card.discarded'
        or program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
        or ctx.get('previous_controller')!=item.controller or 'creature' not in ctx.get('types',())):
        raise ValueError('Discard copy lost its original committed occurrence')
    ref=ctx.get('card');counter=ctx.get('card_zone_change_counter');destination=ctx.get('to')
    if type(ref) is not str or not ref or type(counter) is not int or counter<0 or type(destination) is not str:
        raise ValueError('Discard copy needs the exact destination incarnation')
    card=next((c for c in host.state.cards.values() if c.ref==ref),None)
    identity={'object_id':card.object_id,'logical_object_id':f'{card.object_id}@{counter}','ref':ref,'zone':destination} if card is not None else None
    return {**raw,'player':item.controller,'discarded':identity,'cost':dict(PRICE)}

def copy_effect():
    exception=TokenCopyExceptionSpec(power=4,toughness=4,colors=('B',),creature_subtypes=('zombie',))
    recipe=TokenCopyRecipeSpec(origin='event_object',exception=exception)
    return {'op':'create_token','controller':'$controller','quantity':1,'tapped':True,'copy_spec':recipe.to_dict()}

def bind_copy(host,item,raw):
    from ..token_copy_references import COPY_REFERENCE_CONTEXT,_snapshot
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (not native_discard_copy_commit(raw, item.controller) or item.context.get('currently_resolving') is not True
        or program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise ValueError('Discarded creature copy lost its paid parent')
    identity=raw.get('discarded')
    if identity is None:return None
    card=host.state.cards.get(identity['object_id'])
    if (card is None or card.ref!=identity['ref'] or card.logical_object_id!=identity['logical_object_id']
        or card.zone!=identity['zone'] or card.zone not in {'graveyard','exile'} or card.face_down or not card.is_card_object):return None
    item.context[COPY_REFERENCE_CONTEXT]={**item.context.get(COPY_REFERENCE_CONTEXT,{}),'event_object':_snapshot(host,card)}
    return {**copy_effect(),'controller':item.controller}

def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
