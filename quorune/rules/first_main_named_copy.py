"""Optional first-main copy with its printed name/type exception and next-turn expiry."""
from collections.abc import Mapping
from ..native_rules import native
native_first_main_copy_shape = native.native_first_main_copy_shape
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json

CAPABILITY='continuous.resolution.first_main_named_public_creature_copy'
MECHANIC='first-main-named-public-creature-copy'
FIELD='first_main_named_copy_version'
TEMPLATE='first-main-public-creature-named-next-turn-copy-v1'
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','trigger.placement.apnap')
_MARKER='_named_next_turn_copy_snapshot'


def condition():
    return {'all':[{'field':'player','op':'eq','value':'$source.controller'},
                   {'field':'step','op':'eq','value':'main'},
                   {'field':'phase','op':'eq','value':'precombat_main'}]}


def target_schema():
    return {'zones':['battlefield','graveyard'],'categories':['permanent','card'],
            'types_any':['creature'],'up_to':1}


def effect(name):
    return {'op':'copy_until_end_of_turn',FIELD:1,'source':'$source.zone_object','target':'$target.0','name':name}


def node_capabilities(effects,schema,mechanics):
    if len(effects)!=1 or not isinstance(effects[0],Mapping):return ()
    name=effects[0].get('name')
    if type(name) is not str or not name or name!=name.strip() or not name.isprintable():return ()
    if not native_first_main_copy_shape(stable_json(thaw_value(effects)),stable_json([effect(name)]),
            stable_json(thaw_value(schema)),stable_json(target_schema()),list(mechanics)):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked=any(FIELD in value for value in program.effects)
    if not marked and CAPABILITY not in getattr(program,'capability_dependencies',()):return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    required=node_capabilities(program.effects,program.target_schema,program.coverage)
    if (not required or (program.event,program.active_zone)!=('step.begin','battlefield')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition()) or not program.ability_id.startswith('trigger:')
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Named next-turn copy requires the original first-main-phase trigger and optional target')
    return required


def bind_effect(item, raw):
    if FIELD not in raw:return raw
    if type(raw[FIELD]) is not int or raw[FIELD]!=1:raise ValueError('Named copy version is malformed')
    if len(item.targets)>1:raise ValueError('Named copy has too many targets')
    if not item.targets or item.targets[0] is None:return None
    return raw


def is_instruction(value):return isinstance(value,Mapping) and FIELD in value


def apply_named_next_turn_copy(host,effect,*,actor,reason):
    from ..characteristic_evaluation import _build_copy_effect
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import create_resolution_continuous_effect, resolution_effect_source
    from ..effect_runtime.persistent_copy import resolving_persistent_copy_source
    from ..errors import GameRuleError
    from .persistent_public_copy import persistent_public_copy_values

    source_value=effect.get('source'); target_value=effect.get('target'); name=effect.get('name')
    if (set(effect)-{'reason','_runtime_source'}!={'op',FIELD,'source','target','name'}
            or effect.get('op')!='copy_until_end_of_turn' or type(effect.get(FIELD)) is not int or effect[FIELD]!=1
            or source_value is not None and (type(source_value) is not str or not source_value)
            or type(target_value) is not str or not target_value or type(name) is not str or not name):
        raise GameRuleError('Named next-turn copy lost its closed resolving instruction')
    resolved=resolving_persistent_copy_source(host,effect,actor=actor,kind='triggered_ability')
    if resolved is None:return None
    item,source=resolved
    program=host.semantics.get(item.semantic_key)
    try:required=runtime_dependencies(program) if program is not None else ()
    except (TypeError,ValueError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    if (not required or not host.semantic_program_is_current_trusted(program)
            or not set(required)<=set(program.capability_dependencies) or item.context.get('targets_revalidated') is not True
            or tuple(item.targets)!=(target_value,) or thaw_value(program.effects)[0]['name']!=name):
        raise GameRuleError('Named next-turn copy lost its original revalidated trigger')
    target=host._resolve_object(actor,target_value,zones={'battlefield','graveyard'})
    snap=item.context.get('target_snapshots',{}).get(target_value)
    if (not isinstance(snap,Mapping) or snap.get('object_id')!=target.object_id
            or snap.get('zone_change_counter')!=target.zone_change_counter):
        raise GameRuleError('Named next-turn copy lost its announced target incarnation')
    values=persistent_public_copy_values(host,target,recipient=source)
    values['name']=name
    values['type_line']='Legendary Creature — Human Mercenary Villain'
    values['keywords']=[key for key in values.get('keywords',()) if str(key).casefold()!='changeling']
    values['ability_fragments']=[entry for entry in values.get('ability_fragments',())
        if entry.get('kind')!='all_creature_types_characteristic_definition']
    base=_build_copy_effect(source.object_id,values)
    if base is None:raise GameRuleError('Named next-turn copy has no copiable values')
    copied=thaw_value(base.operations[0].value)
    copied['copiable_values']={_MARKER:1,'values':values}
    result=create_resolution_continuous_effect(host,source=resolution_effect_source(host,effect,fallback_card=source),
        targets=(source,),layer=Layer.COPY,sublayer='1a',operations=(ContinuousOperation('copy_values',copied),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,expires_on_next_turn_of=actor)
    if result is None:raise GameRuleError('Named next-turn copy requires its continuous-effect journal')
    return source.ref


def latest_named_copy_values(host,card):
    """Return an owned winning copy-layer snapshot for downstream copy readers."""
    from ..continuous_effect_model import Layer
    from ..continuous_effect_state import active_resolution_effects
    from ..characteristic_evaluation import _copy_layer_effects
    from ..rules.copied_flip_faces import current_flip_copy_values
    effects=list(active_resolution_effects(host.state,card,copy_only=True))
    overrides=current_flip_copy_values(card,card.annotations.get('copy_overrides') or {})
    effects.extend(_copy_layer_effects(card,overrides))
    copies=[(entry.sublayer,entry.timestamp,entry.effect_id,op) for entry in effects for op in entry.operations
            if entry.layer is Layer.COPY and op.op in {'copy_values','face_down'}]
    if not copies:return None
    _,_,_,last=max(copies,key=lambda value:value[:3])
    raw=last.value.get('copiable_values') if last.op=='copy_values' else None
    if (not isinstance(raw,Mapping) or set(raw)!={_MARKER,'values'} or type(raw[_MARKER]) is not int
            or raw[_MARKER]!=1 or not isinstance(raw['values'],Mapping)):
        return None
    return thaw_value(raw['values'])
