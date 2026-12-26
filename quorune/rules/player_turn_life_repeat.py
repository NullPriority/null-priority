"""One chosen player's actual current-turn life change, repeated at resolution."""
from ..native_rules import native
native_turn_life_repeat_mode = native.native_turn_life_repeat_mode
native_player_turn_life_sum = native.native_player_turn_life_sum
native_port_c10_life_target = native.native_port_c10_life_target
native_port_c10_life_effect = native.native_port_c10_life_effect
native_port_c10_life_node = native.native_port_c10_life_node
native_port_c10_life_parent = native.native_port_c10_life_parent
native_port_c10_life_rows = native.native_port_c10_life_rows
native_port_c10_life_selection = native.native_port_c10_life_selection
native_port_c10_life_history_current = native.native_port_c10_life_history_current
native_port_c10_life_resolved = native.native_port_c10_life_resolved
native_port_c10_life_template = native.native_port_c10_life_template
from ..turn_history import current_turn_history_events
from .rdup_5_common import is_closed_typed_program

CAPABILITY='life.result.target_or_controller_actual_turn_change'
MECHANIC='target-or-controller-turn-life-repeat'
OPERATION='repeat_player_turn_life_change'
DEPENDENCIES=(CAPABILITY,'condition.history.fixed_public_query','life.change.effect','trigger.placement.apnap')


def target():return native_port_c10_life_target()
def effect(mode):return native_port_c10_life_effect(mode)
def template(text):
    index=native_turn_life_repeat_mode(' '.join(text.split()))
    return native_port_c10_life_template(index)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    mode=native_port_c10_life_node(effects,target_schema,mechanic_ids)
    if not mode:return ()
    return (*DEPENDENCIES,*(('target.revalidate_resolution',) if mode==1 else ()))


def runtime_dependencies(program):
    state=native_port_c10_life_parent(program)
    if state==0:return ()
    if state<0:raise ValueError('Turn-life modes require the original controlled end-step trigger and targets')
    return tuple(sorted((*DEPENDENCIES,'target.revalidate_resolution')))


def is_closed(program):
    return is_closed_typed_program(
        runtime_dependencies,
        program,
        exceptions=(AttributeError, KeyError, TypeError, ValueError),
    )


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    selected=native_port_c10_life_selection(item,raw,host.active_seats)
    if (selected is None or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Turn-life result lost its original selected end-step mode and legal target')
    mode,player=selected
    history=host.state.turn_history;turn=host.state.turn_sequence
    if not native_port_c10_life_history_current(history,turn):
        raise ValueError('Current-turn life history is unavailable')
    kind='player_lost_life' if mode=='lost' else 'player_gained_life'
    events=current_turn_history_events(history,turn_sequence=turn,kind=kind)
    rows=native_port_c10_life_rows(events)
    if rows is None:raise ValueError('Turn-life history requires committed player and amount facts')
    amount=native_player_turn_life_sum(player,rows)
    if amount is None:raise ValueError('Turn-life history cannot be reduced')
    return native_port_c10_life_resolved(mode,player,amount)
