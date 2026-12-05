"""The chapter targets an opponent's artifact, enchantment, or tapped creature."""
from _quorune_rules_native import native_yojimbo_exile_text, native_opponent_artifact_enchantment_or_tapped_creature
from ..replacement.immutable import FrozenMap
PREDICATE='opponent_artifact_enchantment_or_tapped_creature'
MECHANIC='opponent-artifact-enchantment-or-tapped-creature-exile'
CAPABILITY='target.permanent.opponent_artifact_enchantment_tapped_creature'

def target_schema():
    return {'zones':['battlefield'],'categories':['permanent'],'count':1,'controller_relation':'opponent','predicate':PREDICATE}

def effects():return ({'op':'exile_permanent','card':'$target.0'},)

def template(text):
    if not native_yojimbo_exile_text(' '.join(text.split())):return None
    return 'opponent-mixed-tapped-exile-v1',effects(),target_schema(),(MECHANIC,)

def node_dependencies(effects_,target_schema_,mechanics):
    if MECHANIC not in mechanics or FrozenMap(target_schema_ or {})!=FrozenMap(target_schema()) or tuple(map(FrozenMap,effects_))!=tuple(map(FrozenMap,effects())):return ()
    return (CAPABILITY,'permanent.exile.effect','target.revalidate_resolution','trigger.placement.apnap')

def runtime_dependencies(program):
    if program.target_schema is None or program.target_schema.get('predicate')!=PREDICATE:return ()
    required=node_dependencies(program.effects,program.target_schema,set(program.coverage))
    if not required or program.event!='saga.chapter.1' or program.active_zone!='battlefield' or program.event_condition is not None or program.cost_schema is not None or program.handlers:
        raise ValueError('Mixed tapped target requires its exact first Saga chapter')
    return required

def matches(types,tapped):return native_opponent_artifact_enchantment_or_tapped_creature(sorted(types),bool(tapped))
