"""Choose a linked exiled creature, else use the announced exile target."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_borg_choice_route
from ..continuous_effect_model import ContinuousObjectIdentity
from ..entry_counter_model import EffectEntryCounter
from ..linked_exile_return_model import LINKED_EXILE_RETURN_OPERATION,LINKED_ABILITY_TIMING,LinkedExileReturnSpec,ExiledObjectIdentity
from ..replacement.immutable import FrozenMap,thaw_value
from ..rules.borg_assimilation import CAPABILITY,OPERATION
from ..semantic_runtime.borg_return_intent import BorgReturnIntent
from .model import AutoContinue,ObjectChoice,SemanticChoiceRequest,SemanticChoicePreparation,SemanticChoiceCompletion,SemanticChoiceError

def _row(query,identity):
    row=query.object(identity.ref,zones=('exile',))
    return row if row is not None and row.object_id==identity.object_id and row.logical_object_id==identity.logical_object_id and row.physical_card and not row.token and 'creature' in row.types else None

def _intent(actor,row,source,pair,reason,source_ref):
    prefix=row.object_id+'@';suffix=row.logical_object_id.removeprefix(prefix)
    if not row.logical_object_id.startswith(prefix) or not suffix.isdecimal():raise SemanticChoiceError('Assimilation needs an exile incarnation')
    counter=EffectEntryCounter('+1/+1',1,actor,source_ref,'assimilation')
    return BorgReturnIntent(actor=actor,object_ref=row.ref,expected_zones=('exile',),destination='battlefield',reason=reason,
        required_types=('creature',),new_controller=actor,tapped_policy='preserve',semantic_events=True,optional_if_missing=True,
        expected_zone_change_counter=int(suffix),effect_entry_counters=(counter,),linked_source=source,linked_pair=pair,entry_source_ref=source_ref)

def _parse(effect,actor):
    fields={'op','schema_version','binding_id','cards','player','_source','_eligible','_parent'}
    if set(effect)!=fields or effect.get('op')!=OPERATION or effect.get('schema_version')!=1 or effect.get('player')!=actor:
        raise SemanticChoiceError('Assimilation lost its bound resolving context')
    source=ContinuousObjectIdentity.from_dict(thaw_value(effect['_source']))
    try:identities=tuple(ExiledObjectIdentity.from_dict(thaw_value(v)) for v in effect['_eligible'])
    except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError('Assimilation linked cards are malformed') from exc
    if len({v.logical_object_id for v in identities})!=len(identities):raise SemanticChoiceError('Assimilation linked cards must be distinct')
    return source,identities

@dataclass(frozen=True,slots=True)
class BorgAssimilationChoiceHandler:
    operation:str=OPERATION
    handler_id:str='choice.exile.linked-borg-assimilation.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','603.2','607.2','608.2','614.12')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','binding_id','cards','player','_source','_eligible','_parent')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=('prompt','objects','legal_actions.choice_schema.legal_refs')
    mutation_path:tuple[str,...]=('BorgReturnIntent','linked exile move')
    replay_fixture:str='linked-borg-assimilation'
    test_modules:tuple[str,...]=('tests.test_borg_cube',)
    def prepare(self,effect,context):
        source,identities=_parse(effect,context.actor)
        if context.actor!=context.stack_controller or effect['_parent']!=context.stack_ref:raise SemanticChoiceError('Assimilation controller or stack changed')
        rows=tuple(row for ident in identities if (row:=_row(context.query,ident)) is not None)
        targets=effect['cards']
        if not isinstance(targets,(tuple,list)):raise SemanticChoiceError('Assimilation target set changed')
        route=native_borg_choice_route(len(rows),len(targets))
        if route is None:raise SemanticChoiceError('Assimilation target set changed')
        if route==0:
            fallback={'op':LINKED_EXILE_RETURN_OPERATION,'phase':'exile','binding_id':effect['binding_id'],
                'cards':list(targets),'spec':LinkedExileReturnSpec(schema_version=3,timing=LINKED_ABILITY_TIMING).to_dict()}
            return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('No linked creature card can be assimilated.',prepend_effects=(FrozenMap(fallback),)))
        if route==1:
            intent=_intent(context.actor,rows[0],source,effect['binding_id'],'Assimilation',context.stack_ref)
            return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=(intent,),auto_continue=AutoContinue('Assimilate the linked creature card.'))
        refs=tuple(row.ref for row in rows)
        return SemanticChoicePreparation(request=SemanticChoiceRequest(prompt='Choose a creature card exiled with this ability to assimilate.',
            choice=ObjectChoice('card',refs,('exile',),minimum=1,maximum=1,optional=False,visibility='public'),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':OPERATION,'objects':[{'id':r.ref,'name':r.printed_name} for r in rows]})),continuation_effect=FrozenMap(effect))
    def complete(self,continuation,response,query):
        effect=continuation.effect;actor=continuation.semantic_frame.controller;source,identities=_parse(effect,actor)
        ref=response.get('card');identity=next((v for v in identities if v.ref==ref),None)
        row=_row(query,identity) if identity is not None else None
        if row is None:raise SemanticChoiceError('Choose one current original linked creature card')
        source_ref=continuation.stack_ref
        return SemanticChoiceCompletion(intents=(_intent(actor,row,source,effect['binding_id'],'Assimilation',source_ref),))
