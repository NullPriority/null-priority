"""Command-zone cast trigger grants haste to the original spell and draws two."""
from collections.abc import Mapping
from _quorune_rules_native import native_tyvar_elf_emblem
from ..replacement.immutable import FrozenMap
CAPABILITY='emblem.elf_spell_haste_and_draw'
OPERATION = "grant_keyword_until_end_of_turn"
FIELD = "resolving_elf_spell_haste"
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_spell_cast','trigger.placement.apnap',
              'continuous.resolution.fixed_characteristics_until_end_of_turn','zone.draw.library_to_hand')

def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
    {'field':'subtypes','op':'contains_any','value':['elf']}]}
def effects():return ({'op':OPERATION,FIELD:1},{'op':'draw','player':'$controller','count':2,'private':True})

def runtime_dependencies(program):
    if not any(FIELD in row for row in program.effects):return ()
    from ..emblem_program_model import EMBLEM_CHILD_COVERAGE
    if ((program.event,program.active_zone)!=('spell.cast','command') or EMBLEM_CHILD_COVERAGE not in program.coverage
        or program.provenance.get('granted_only') is not True or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
        or tuple(map(FrozenMap,program.effects))!=tuple(map(FrozenMap,effects())) or program.target_schema is not None
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError('Elf emblem requires its original command-zone cast trigger')
    return DEPENDENCIES

def bind(host,item,effect):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    context=item.context
    if (FrozenMap(effect)!=FrozenMap(effects()[0]) or item.kind!='triggered_ability' or context.get('event')!='spell.cast'
        or context.get('currently_resolving') is not True or program is None or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program) or context.get('controller')!=item.controller
        or 'elf' not in context.get('subtypes',())):raise ValueError('Elf emblem cast occurrence changed')
    object_id=context.get('object_id');logical=context.get('logical_object_id');stack=context.get('stack')
    if any(type(v) is not str or not v for v in (object_id,logical,stack)):raise ValueError('Elf cast identity is incomplete')
    spell=next((s for s in host.state.stack if s.ref==stack and s.kind=='spell' and s.card_object_id==object_id),None)
    card=host.state.cards.get(object_id)
    if spell is None or card is None or card.zone!='stack' or card.logical_object_id!=logical:return None
    return {'op':OPERATION,FIELD:1,'object_id':object_id,'logical_object_id':logical,'spell_stack':stack}

def apply(host,effect,*,actor,operation,reason):
    from ..continuous_effect_model import Layer,ContinuousEffectDuration,ContinuousOperation
    from ..continuous_effect_state import ResolutionEffectSource,create_resolution_continuous_effect
    from ..errors import GameRuleError
    if (operation != OPERATION or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or set(effect) - {'op', FIELD, 'object_id', 'logical_object_id', 'spell_stack', '_runtime_source', 'reason'}):
        raise GameRuleError('Elf spell haste has an invalid bound instruction')
    card=host.state.cards.get(effect['object_id'])
    if card is None or card.zone!='stack' or card.logical_object_id!=effect['logical_object_id']:
        return None
    spell=next((s for s in host.state.stack if s.ref==effect['spell_stack'] and s.card_object_id==card.object_id),None)
    if spell is None:return None
    source=ResolutionEffectSource(effect['spell_stack'],card.object_id,card.logical_object_id,card.ref)
    created=create_resolution_continuous_effect(host,source=source,targets=(card,),layer=Layer.ABILITY,sublayer='6',
        operations=(ContinuousOperation('add_ability','Haste'),),duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,zones=('battlefield','stack'))
    if created is None:raise GameRuleError('Elf spell haste needs a continuous-effect journal')
    return card.ref


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
