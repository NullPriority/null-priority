"""Resumable per-opponent top scan using committed public exile incarnations."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..discover_model import discover_zone_counter
from ..mana_value_exile_model import ManaValueExileProgress
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.opponent_total_free_cast import SCOPE, VERSION, STEP_VERSION, GRANT_FIELD, instruction, validate_instruction
from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
from .mana_value_exile import _append_actual_exile
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation


def _auto(effect, follow=None, intents=()):
    return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=tuple(intents),
        auto_continue=AutoContinue('Continue opponent total-mana exile.',
            prepend_effects=(FrozenMap(follow),) if follow is not None else ()))


def _identity(value):
    return LibrarySelectionObjectIdentity.from_dict(value)


def _owners(context):
    return tuple(seat for seat in context.query.apnap_order if seat != context.actor)


def _step(effect,context):
    owners=_owners(context)
    if effect.get('schema_version')==VERSION:
        validate_instruction(effect,actor=context.actor)
        return owners,0,ManaValueExileProgress(5),(),None
    expected={'op','schema_version','player','scope','instruction','owners','index','progress','results','pending'}
    if (set(effect)!=expected or type(effect['schema_version']) is not int or effect['schema_version']!=STEP_VERSION
            or effect['op']!='opponent_total_mana_exile_scan' or effect['scope']!=SCOPE
            or effect['player']!=context.actor or tuple(effect['owners'])!=owners
            or type(effect['index']) is not int or not 0<=effect['index']<len(owners)
            or not isinstance(effect['results'],(tuple,list))):
        raise SemanticChoiceError('Opponent scan lost its original owner order or cursor')
    validate_instruction(effect['instruction'],actor=context.actor)
    progress=ManaValueExileProgress.from_dict(effect['progress'])
    if progress.minimum_total!=5:raise SemanticChoiceError('Opponent scan threshold changed')
    pending=_identity(effect['pending'])
    results=tuple(effect['results'])
    return owners,effect['index'],progress,results,pending


def prepare_opponent_total_scan(effect,context):
    if context.actor!=context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError('Opponent scan requires its original active spell controller')
    owners,index,progress,results,pending=_step(effect,context)
    if pending is not None:
        owner=owners[index]
        previous = progress
        progress = _append_actual_exile(progress, pending, context.query, owner)
        if progress is not previous:
            results = (*results, {"owner": owner, **progress.cards[-1].to_dict()})
    while index<len(owners):
        if progress.complete:
            index+=1;progress=ManaValueExileProgress(5);continue
        refs=context.query.library_refs(owners[index],top_first=True)
        if not refs:
            index+=1;progress=ManaValueExileProgress(5);continue
        row=context.query.object(refs[0],zones=('library',))
        if row is None or row.owner!=owners[index] or row.token:
            raise SemanticChoiceError('Opponent scan requires its next owned physical library top')
        pending=LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref)
        move=ZoneMoveIntent(context.actor,pending.ref,('library',),'exile','Exile through opponent total mana value',
            owned_only=False,expected_zone_change_counter=discover_zone_counter(pending))
        next_step={'op':'opponent_total_mana_exile_scan','schema_version':STEP_VERSION,'player':context.actor,
            'scope':SCOPE,'instruction':instruction(context.actor),'owners':list(owners),'index':index,
            'progress':progress.to_dict(),'results':list(results),'pending':pending.to_dict()}
        return _auto(effect,next_step,(move,))
    return _auto(effect,{'op':'grant_cast_permission','player':context.actor,GRANT_FIELD:{
        'schema_version':1,'results':list(results)}})


@dataclass(frozen=True,slots=True)
class OpponentTotalFreeCastHandler:
    operation: str = 'opponent_total_mana_exile_scan'
    handler_id: str = 'choice.library.opponent-total-mana-exile.v1'
    schema_version: int = 1
    rule_references: tuple[str,...] = ('101.4','400.7','608.2','701.16')
    capability_dependencies: tuple[str,...] = ('library.exile.opponents_total_mana_value_turn_free_cast',)
    continuation_fields: tuple[str,...] = ('instruction','owners','index','progress','results','pending','player')
    private_data: tuple[str,...] = ('unexiled opponent library tops',)
    projected_fields: tuple[str,...] = ()
    mutation_path: tuple[str,...] = ('ZoneMoveIntent','grant_cast_permission')
    replay_fixture: str = 'opponent-total-mana-value-exile'
    test_modules: tuple[str,...] = ('tests.test_opponent_total_free_cast',)

    def prepare(self,effect,context):
        if effect.get('op')!=self.operation:raise SemanticChoiceError('Opponent scan operation changed')
        try:return prepare_opponent_total_scan(effect,context)
        except (ValueError,TypeError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc

    def complete(self,continuation,response,query):
        raise SemanticChoiceError('Opponent total-mana scan accepts no direct choice')