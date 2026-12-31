"""Target a current nonland controller using sealed distinct Pirate damage sources."""
from ..native_rules import native
native_pirate_damage_control_text = native.native_pirate_damage_control_text
native_distinct_pirates_damaged_player = native.native_distinct_pirates_damaged_player
native_port_c10_pirate_schema = native.native_port_c10_pirate_schema
native_port_c10_pirate_effect = native.native_port_c10_pirate_effect
native_port_c10_pirate_node = native.native_port_c10_pirate_node
native_port_c10_pirate_parent = native.native_port_c10_pirate_parent
native_port_c10_pirate_target = native.native_port_c10_pirate_target
native_port_c10_pirate_rows = native.native_port_c10_pirate_rows
native_port_c10_pirate_template = native.native_port_c10_pirate_template
native_port_c10_pirate_qualifies = native.native_port_c10_pirate_qualifies
from ..damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from ..turn_history import current_turn_history_events

CAPABILITY='target.controller.distinct_pirate_combat_damage_three'
MECHANIC='target-controller-three-distinct-pirate-damage'
PREDICATE='controller_three_pirate_damage_v1'
DEPENDENCIES=(CAPABILITY,'condition.history.fixed_public_query','target.revalidate_resolution',
    'continuous.control.fixed_resolution','trigger.placement.apnap')


def schema():return native_port_c10_pirate_schema()
def effect():return native_port_c10_pirate_effect()
def template(text):
    if not native_pirate_damage_control_text(' '.join(text.split())):return None
    return native_port_c10_pirate_template()


def target_matches(host,row):
    history=host.state.turn_history;turn=host.state.turn_sequence
    player=native_port_c10_pirate_target(row,history,turn,host.active_seats)
    if player is None:return False
    events=current_turn_history_events(history,turn_sequence=turn,kind='player_damaged')
    rows=native_port_c10_pirate_rows(events,COMBAT_DAMAGE_HISTORY_MARKER)
    if rows is None:raise ValueError('Pirate damage history requires actual player and amount facts')
    count=native_distinct_pirates_damaged_player(player,rows)
    if count is None:raise ValueError('Pirate damage source history is malformed')
    return native_port_c10_pirate_qualifies(count)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return DEPENDENCIES if native_port_c10_pirate_node(effects,target_schema,mechanic_ids) else ()


def runtime_dependencies(program):
    state=native_port_c10_pirate_parent(program)
    if state==0:return ()
    if state<0:
        raise ValueError('Pirate damage control requires its original end-step target and indefinite result')
    return DEPENDENCIES
