"""Draw from the sealed declared subtype attackers, then optional private entry."""
from collections.abc import Mapping
from _quorune_rules_native import native_attack_draw_permanent_body,native_attacking_subtype_count
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACK_BATCH_CONDITION,ATTACK_BATCH_CONTEXT,QUALIFIED_ATTACK_BATCH_CAPABILITY,QualifiedAttackBatchSpec,attack_batch_conditions
from ..attack_transition_model import AttackTransitionEvent
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap

CAPABILITY='trigger.attack_batch.dragon_draw_and_permanent_hand_entry'
MECHANIC='dragon-attack-batch-draw-permanent-entry'
OPERATION='draw_declared_dragon_attack_count'
HAND_QUERY_KIND='dragon_attack_optional_hand_permanent_v1'
DEPENDENCIES=(CAPABILITY,QUALIFIED_ATTACK_BATCH_CAPABILITY,'trigger.event.normalized_public_action',
    'trigger.effect.fixed_event','trigger.placement.apnap','zone.draw.library_to_hand',
    'zone.move.fixed_private_hand_choice','zone.change.destination_replacement')


def attack_spec():return QualifiedAttackBatchSpec(ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),subtypes_all=('dragon',)))
def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
    {'field':ATTACK_BATCH_CONDITION,'op':'gte','value':1,'attack_batch':attack_spec().to_dict()}]}
def hand_query():return {'kind':HAND_QUERY_KIND,'schema_version':1}
def effects():return ({'op':OPERATION,'schema_version':1,'player':'$controller'},
    {'op':'put_card_from_hand','player':'$controller','query':hand_query(),'tapped':False})


def decode_hand_query(value):
    from ..hand_entry_queries import PERMANENT_TYPES
    if not isinstance(value,Mapping) or type(value.get('schema_version')) is not int or FrozenMap(value)!=FrozenMap(hand_query()):
        raise ValueError('Attack hand entry requires its exact private permanent query')
    return ObjectQuerySpec(zones=('hand',),types_any=PERMANENT_TYPES)


def template(text):
    if not native_attack_draw_permanent_body(' '.join(text.split())):return None
    return 'dragon-declared-attack-draw-private-permanent-v1',effects(),None,(MECHANIC,'cr-121-drawing-a-card','fixed-private-hand-entry','fixed-public-zone-move')


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if (target_schema is None and MECHANIC in mechanic_ids and len(effects)==2
            and tuple(map(FrozenMap,effects))==tuple(map(FrozenMap,globals()['effects']()))):return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    def marked_value(value):
        if isinstance(value,Mapping):
            return value.get('op')==OPERATION or value.get('kind')==HAND_QUERY_KIND or any(marked_value(v) for v in value.values())
        return isinstance(value,(tuple,list)) and any(marked_value(v) for v in value)
    marked=CAPABILITY in program.capability_dependencies or marked_value((program.effects,program.handlers,program.target_schema))
    if not marked:return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if (not required or (program.event,program.active_zone)!=('creature.attacks','battlefield')
            or not program.ability_id.startswith('trigger:') or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or 'one_or_more_event_batch' not in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or attack_batch_conditions(program.event_condition)!=(attack_spec(),)):
        raise ValueError('Dragon attack draw requires one exact grouped declaration')
    return required


def is_closed(program):
    try:
        required = runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    context=item.context
    if (item.kind not in {'triggered_ability','triggered_ability_copy'} or context.get('currently_resolving') is not True
            or context.get('event')!='creature.attacks' or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES)<=set(program.capability_dependencies)
            or FrozenMap(raw)!=FrozenMap(effects()[0])):
        raise ValueError('Dragon draw lost its original sealed attack declaration')
    from .attack_batches import _sealed_rows
    from ..qualified_attack_model import ATTACK_FACT_PREFIX
    rows=_sealed_rows(context);event=AttackTransitionEvent.from_dict(context.get('attack_transition'))
    participants={p.object_id:p for p in event.participants}
    declared={(participants[a.attacker_object_id].reference,participants[a.attacker_object_id].logical_object_id)
              for a in event.assignments}
    if (event.transition_id!=context.get('event_id') or event.active_player!=context.get('controller')
            or {(row['reference'],row['logical_object_id']) for row in rows}!=declared):
        raise ValueError('The attack count differs from its original declaration')
    facts=[(row['controller'],row['logical_object_id'],list(row['characteristics'][ATTACK_FACT_PREFIX+'subtypes'])) for row in rows]
    count=native_attacking_subtype_count(event.active_player,'dragon',facts)
    if count is None or count<1:raise ValueError('A grouped Dragon attack requires its sealed positive count')
    return {'op':'draw','player':item.controller,'count':count,'private':True}
