"""The actual cast spell, current or last known, deals a turn-counted damage batch."""
from collections.abc import Mapping
from ..native_rules import native
native_controller_instant_sorcery_cast_count = native.native_controller_instant_sorcery_cast_count
from .dependency_validators import require_native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..damage_source import DamageSourceSnapshot
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program
CAPABILITY='damage.source.cast_spell_turn_spell_count'
OPERATION='cast_spell_turn_count_damage_opponents'
TEMPLATE='cast-spell-turn-count-damage-opponents-v1'
SNAPSHOT='cast_spell_damage_source_snapshot_v1'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_spell_cast','trigger.placement.apnap',
              'condition.history.fixed_public_query','damage.source.stack_current_or_lki',
              'damage.amount.positive','damage.batch.fixed_set','damage.result.player_life')

def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
    {'field':'types','op':'contains_any','value':['instant','sorcery']}]}
def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}
def runtime_dependencies(program):
    if not any(e.get('op')==OPERATION for e in program.effects):return ()
    require_native_closed_turn_result(
        program, ('trigger:', 'spell.cast', 'battlefield'),
        ((effect(),), None, condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), TEMPLATE,
        'Spell-count damage requires its original instant/sorcery cast trigger',
    )
    return DEPENDENCIES

def capture(host,program,event,context):
    if CAPABILITY not in program.capability_dependencies:return {}
    if event!='spell.cast' or not runtime_dependencies(program):raise ValueError('Cast damage needs its original spell event')
    object_id=context.get('object_id');logical=context.get('logical_object_id');stack=context.get('stack')
    card=host.state.cards.get(object_id)
    if (card is None or card.logical_object_id!=logical or card.zone!='stack'
        or not any(item.ref==stack and item.card_object_id==object_id for item in host.state.stack)):
        raise ValueError('Cast damage needs the exact spell on the stack')
    from .stack_damage_sources import _public_source_snapshot
    return {SNAPSHOT:_public_source_snapshot(host,card).to_dict()}

def departure_updates(host,frames,departing):
    from .stack_damage_sources import _public_source_snapshot
    result={}
    for frame in frames:
        context=frame.get('context',{});raw=context.get(SNAPSHOT)
        if raw is None:continue
        if not isinstance(raw,Mapping):raise ValueError('Cast damage source snapshot is malformed')
        old=DamageSourceSnapshot.from_dict(dict(raw));card=departing.get((old.object_id,old.logical_object_id))
        if card is not None:result[frame['ref']]=_public_source_snapshot(host,card).to_dict()
    return result

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None;ctx=item.context
    if (FrozenMap(raw)!=FrozenMap(effect()) or item.kind not in {'triggered_ability','triggered_ability_copy'}
        or ctx.get('currently_resolving') is not True or ctx.get('event')!='spell.cast' or program is None
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise ValueError('Cast damage lost its original resolving trigger')
    raw_snapshot=ctx.get(SNAPSHOT)
    if not isinstance(raw_snapshot,Mapping):raise ValueError('Cast damage lacks its original spell source snapshot')
    snapshot=DamageSourceSnapshot.from_dict(dict(raw_snapshot))
    if snapshot.object_id!=ctx.get('object_id') or snapshot.logical_object_id!=ctx.get('logical_object_id'):
        raise ValueError('Cast damage source identity changed')
    card=host.state.cards.get(snapshot.object_id)
    if card is not None and card.logical_object_id==snapshot.logical_object_id and card.zone=='stack':
        from .stack_damage_sources import _public_source_snapshot
        snapshot=_public_source_snapshot(host,card)
    history=host.state.turn_history
    if history is None or history.schema_version!=1 or history.turn_sequence!=host.state.turn_sequence:
        raise ValueError('Cast damage requires the current committed spell history')
    rows=[(e.actor,list(e.types)) for e in history.events if e.kind=='spell_cast']
    amount=native_controller_instant_sorcery_cast_count(item.controller,rows)
    if not amount:return None
    return {'op':'damage_each_opponent','source':snapshot.ref,'source_snapshot':snapshot.to_dict(),'amount':amount}

def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
