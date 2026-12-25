"""Resumable per-opponent top scan using committed public exile incarnations."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..discover_model import discover_zone_counter
from ..mana_value_exile_model import ManaValueExileProgress
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.opponent_total_free_cast import (
    EXILE_CAPABILITY, EXILE_OPERATION, GRANT_FIELD, SCOPE, STEP_VERSION, VERSION, validate_scan_effect,
)
from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
from .mana_value_exile import _append_actual_exile
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
from .model import automatic_preparation
from .semantic_choice_helpers_02 import shared_automatic_preparation


def _auto(effect, follow=None, intents=()):
    return shared_automatic_preparation(
        effect,
        'Continue opponent total-mana exile.',
        intents=tuple(intents),
        prepend_effects=(follow,) if follow is not None else (),
        freeze_prepend=True,
    )


def _identity(value):
    return LibrarySelectionObjectIdentity.from_dict(value)


def _owners(context):
    return tuple(seat for seat in context.query.apnap_order if seat != context.actor)


def _step(effect,context):
    owners=_owners(context)
    validate_scan_effect(effect, actor=context.actor)
    if effect.get('schema_version')==VERSION:
        return owners,0,ManaValueExileProgress(effect['minimum_total']),(),None,effect
    if tuple(effect['owners'])!=owners:
        raise SemanticChoiceError('Opponent scan lost its original owner order or cursor')
    progress=ManaValueExileProgress.from_dict(effect['progress'])
    pending=_identity(effect['pending'])
    results=tuple(effect['results'])
    return owners,effect['index'],progress,results,pending,effect['instruction']


def prepare_opponent_total_scan(effect,context):
    if context.actor!=context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError('Opponent scan requires its original active spell controller')
    owners,index,progress,results,pending,original=_step(effect,context)
    threshold=original['minimum_total']
    grants_access=original['scope']==SCOPE
    if pending is not None:
        owner=owners[index]
        previous = progress
        progress = _append_actual_exile(progress, pending, context.query, owner)
        if grants_access and progress is not previous:
            results = (*results, {"owner": owner, **progress.cards[-1].to_dict()})
    while index<len(owners):
        if progress.complete:
            index+=1;progress=ManaValueExileProgress(threshold);continue
        refs=context.query.library_refs(owners[index],top_first=True)
        if not refs:
            index+=1;progress=ManaValueExileProgress(threshold);continue
        row=context.query.object(refs[0],zones=('library',))
        if row is None or row.owner!=owners[index] or row.token:
            raise SemanticChoiceError('Opponent scan requires its next owned physical library top')
        pending=LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref)
        move=ZoneMoveIntent(context.actor,pending.ref,('library',),'exile','Exile through opponent total mana value',
            owned_only=False,expected_zone_change_counter=discover_zone_counter(pending))
        next_step={'op':original['op'],'schema_version':STEP_VERSION,'player':context.actor,
            'scope':original['scope'],'instruction':original,'owners':list(owners),'index':index,
            'progress':progress.to_dict(),'results':list(results),'pending':pending.to_dict()}
        return _auto(effect,next_step,(move,))
    if not grants_access:
        return _auto(effect)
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


@dataclass(frozen=True, slots=True)
class OpponentTotalExileOnlyHandler(OpponentTotalFreeCastHandler):
    operation: str = EXILE_OPERATION
    handler_id: str = "choice.library.opponent-total-mana-exile-only.v1"
    capability_dependencies: tuple[str, ...] = (EXILE_CAPABILITY,)
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent",)
