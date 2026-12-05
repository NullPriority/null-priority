"""Private life-loss-scaled top window and its one public end-of-turn play."""
from collections.abc import Mapping
from _quorune_rules_native import native_opponent_life_lost_total
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

CAPABILITY='library.select.opponent_life_loss_top_exile_play'
OPERATION='opponent_life_loss_top_exile_choice'
DESTINATION='opponent_life_loss_exile_play'
TEMPLATE='postcombat-opponent-life-loss-top-exile-play-v1'
COUNT_CONTEXT='opponent_life_loss_top_count_v1'
DEPENDENCIES=(CAPABILITY,'library.select.fixed_controller','zone.change.destination_replacement',
              'zone.impulse_access.chosen_top_exile','zone.impulse_access.fixed','trigger.placement.apnap')


def condition():return {'all':[{'field':'player','op':'eq','value':'$source.controller'},
    {'field':'step','op':'eq','value':'main'},{'field':'phase','op':'eq','value':'postcombat_main'}]}


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}


def runtime_dependencies(program):
    marked=(CAPABILITY in getattr(program,'capability_dependencies',()) or any(e.get('op')==OPERATION for e in program.effects))
    if not marked:return ()
    if ((program.event,program.active_zone)!=('step.begin','battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=(FrozenMap(effect()),)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Life-loss top selection requires its original postcombat trigger')
    return DEPENDENCIES


def bind_count(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key)
    if (item.kind!='triggered_ability' or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Life-loss top selection needs its original resolving source')
    history=host._current_turn_history('player_lost_life')
    rows=[(event.target!=item.controller,event.amount) for event in history]
    count=native_opponent_life_lost_total(rows)
    if count is None:raise ValueError('Opponent life-loss history is malformed or overflows')
    existing=item.context.get(COUNT_CONTEXT)
    if existing is not None and existing!=count:raise ValueError('Life-loss selection count changed during continuation')
    item.context[COUNT_CONTEXT]=count
    return {**raw,'count':count}


def commit(host,*,actor,player,arrangement,cards,reason,source_stack_ref,looked_are_public,selected_are_public,replacement_selections):
    from ..impulse_access import apply_chosen_impulse_access
    from ..impulse_access_model import ImpulseAccessDuration
    from ..fixed_top_exile import CHOSEN_IMPULSE_GRANT_FIELD
    from ..zone_transitions import ZoneTransitionOwner
    from .library_partition import commit_ordered_library_partition
    from .library_selection import LibrarySelectionError,LibrarySelectionObjectIdentity,_shuffle_bottom_selection
    item=next((row for row in host.state.stack if row.ref==source_stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (actor!=player or looked_are_public or not selected_are_public or item is None or item.controller!=actor
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or arrangement.selected_destination!=DESTINATION or arrangement.remainder_destination!='library_bottom'
            or arrangement.remainder_order!='random' or len(arrangement.selected_refs)!=1
            or type(item.context.get(COUNT_CONTEXT)) is not int
            or len(arrangement.looked)!=min(item.context[COUNT_CONTEXT],len(host.state.players[player].zones['library']))):
        raise LibrarySelectionError('Life-loss selection requires its original private window and one public exile')
    selected,=arrangement.selected_refs;card=cards[selected];old_identity=card.logical_object_id
    moved=ZoneTransitionOwner(host).move_card(card.object_id,'exile',reason=reason,semantic_events=True,
                                             replacement_selections=replacement_selections)
    bottom=[cards[ref].object_id for ref in arrangement.remainder_refs]
    _shuffle_bottom_selection(host,player,source_stack_ref,bottom)
    commit_ordered_library_partition(host.state.players[player].zones['library'],top_top_first=(),bottom_bottom_first=bottom)
    current=host.state.cards[card.object_id]
    if current.zone=='exile' and current.logical_object_id!=old_identity and not current.face_down:
        identity=LibrarySelectionObjectIdentity(current.object_id,current.logical_object_id,current.ref)
        apply_chosen_impulse_access(host,{'op':'grant_cast_permission','schema_version':1,'player':actor,
            CHOSEN_IMPULSE_GRANT_FIELD:{'identity':identity.to_dict(),'duration':ImpulseAccessDuration.END_OF_TURN.value}},
            actor=actor,reason=reason)
    host._log(actor,'library.selection',f'{actor} exiled one card and put the rest on the library bottom.',
        {'player':actor,'looked_count':len(arrangement.looked),'objects':[selected],
         'remainder_count':len(bottom),'remainder_destination':'library_bottom','reason':reason},
        changed_objects=[v.object_id for v in arrangement.looked],changed_players=[actor])
    return tuple(value.ref for value in arrangement.looked)


def node_capabilities(effects,target_schema,mechanics):
    if target_schema is not None or len(effects)!=1 or FrozenMap(effects[0])!=FrozenMap(effect()):return ()
    return DEPENDENCIES
