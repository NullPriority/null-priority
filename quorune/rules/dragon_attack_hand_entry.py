"""Draw from the sealed declared subtype attackers, then optional private entry."""
from ..native_rules import native
native_attack_draw_permanent_body = native.native_attack_draw_permanent_body
native_attacking_subtype_count = native.native_attacking_subtype_count
from ..native_rules import native
native_port_c10_dragon_query = native.native_port_c10_dragon_query
native_port_c10_dragon_query_valid = native.native_port_c10_dragon_query_valid
native_port_c10_dragon_effects = native.native_port_c10_dragon_effects
native_port_c10_dragon_node = native.native_port_c10_dragon_node
native_port_c10_dragon_parent = native.native_port_c10_dragon_parent
native_port_c10_dragon_attack_facts = native.native_port_c10_dragon_attack_facts
native_port_c10_dragon_condition = native.native_port_c10_dragon_condition
native_port_c10_dragon_binding = native.native_port_c10_dragon_binding
native_port_c10_dragon_draw = native.native_port_c10_dragon_draw
native_port_c10_dragon_template = native.native_port_c10_dragon_template
from ..attack_batch_model import ATTACK_BATCH_CONDITION,QUALIFIED_ATTACK_BATCH_CAPABILITY,QualifiedAttackBatchSpec,attack_batch_conditions
from ..attack_transition_model import AttackTransitionEvent
from ..object_predicate import ObjectQuerySpec
from .rdup_5_common import is_closed_native_program

CAPABILITY='trigger.attack_batch.dragon_draw_and_permanent_hand_entry'
MECHANIC='dragon-attack-batch-draw-permanent-entry'
OPERATION='draw_declared_dragon_attack_count'
HAND_QUERY_KIND='dragon_attack_optional_hand_permanent_v1'
DEPENDENCIES=(CAPABILITY,QUALIFIED_ATTACK_BATCH_CAPABILITY,'trigger.event.normalized_public_action',
    'trigger.effect.fixed_event','trigger.placement.apnap','zone.draw.library_to_hand',
    'zone.move.fixed_private_hand_choice','zone.change.destination_replacement')


def attack_spec():return QualifiedAttackBatchSpec(ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),subtypes_all=('dragon',)))
def condition():return native_port_c10_dragon_condition(ATTACK_BATCH_CONDITION,attack_spec().to_dict())
def hand_query():return native_port_c10_dragon_query()
def effects():return native_port_c10_dragon_effects()


def decode_hand_query(value):
    from ..hand_entry_queries import PERMANENT_TYPES
    if not native_port_c10_dragon_query_valid(value):
        raise ValueError('Attack hand entry requires its exact private permanent query')
    return ObjectQuerySpec(zones=('hand',),types_any=PERMANENT_TYPES)


def template(text):
    if not native_attack_draw_permanent_body(' '.join(text.split())):return None
    return native_port_c10_dragon_template()


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return DEPENDENCIES if native_port_c10_dragon_node(effects,target_schema,mechanic_ids) else ()


def runtime_dependencies(program):
    state=native_port_c10_dragon_parent(program,condition())
    if state==0:return ()
    if state<0 or attack_batch_conditions(program.event_condition)!=(attack_spec(),):
        raise ValueError('Dragon attack draw requires one exact grouped declaration')
    return DEPENDENCIES


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    context=item.context
    if (not native_port_c10_dragon_binding(item,raw) or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise ValueError('Dragon draw lost its original sealed attack declaration')
    from .attack_batches import _sealed_rows
    from ..qualified_attack_model import ATTACK_FACT_PREFIX
    rows, _groups = _sealed_rows(context)
    event = AttackTransitionEvent.from_dict(context.get('attack_transition'))
    facts=native_port_c10_dragon_attack_facts(context,rows,event,ATTACK_FACT_PREFIX)
    if facts is None:
        raise ValueError('The attack count differs from its original declaration')
    count=native_attacking_subtype_count(event.active_player,'dragon',facts)
    if count is None or count<1:raise ValueError('A grouped Dragon attack requires its sealed positive count')
    return native_port_c10_dragon_draw(item.controller,count)
