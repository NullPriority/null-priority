"""Tap first, then place stun counters on the surviving original damage sources."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..rules.monarch_combat_creatures import CAPABILITY,OPERATION
from ..semantic_runtime.intents import PlaceCountersIntent,SetPermanentsTappedIntent
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation
from .model import automatic_preparation


def _current(query,members):
    found=[];seen=set()
    if not isinstance(members,(tuple,list)) or not members:raise SemanticChoiceError('Monarch damage members are unavailable')
    for value in members:
        if (not isinstance(value,Mapping) or set(value)!={'object_id','logical_object_id','ref'}
                or any(type(v) is not str or not v for v in value.values()) or value['logical_object_id'] in seen):
            raise SemanticChoiceError('Monarch damage source identity is malformed')
        seen.add(value['logical_object_id']);row=query.object(value['ref'],zones=('battlefield',))
        if row is not None and not row.phased_out and row.object_id==value['object_id'] and row.logical_object_id==value['logical_object_id']:
            found.append(row.ref)
    return tuple(found)


@dataclass(frozen=True,slots=True)
class MonarchDamageTapStunHandler:
    operation:str=OPERATION
    handler_id:str='choice.combat.monarch-damage-tap-stun.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','603.2','608.2','701.21')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','members','stage')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('SetPermanentsTappedIntent','PlaceCountersIntent')
    replay_fixture:str='monarch-combat-damage-batch-tap-stun'
    test_modules:tuple[str,...]=('tests.test_monarch_combat_creatures',)
    def prepare(self,effect,context):
        fields={'op','schema_version','player','members'}
        if (set(effect) not in (fields,fields|{'stage'}) or effect.get('op')!=OPERATION
                or type(effect.get('schema_version')) is not int or effect['schema_version']!=1
                or effect.get('player')!=context.actor or context.actor!=context.stack_controller
                or effect.get('stage','tap') not in {'tap','counter'}):
            raise SemanticChoiceError('Monarch damage result lost its original frame')
        refs=_current(context.query,effect['members']);stage=effect.get('stage','tap')
        if stage=='tap':
            intents=(SetPermanentsTappedIntent(refs,context.actor,True,context.stack_label),) if refs else ()
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intents=intents,
                reason='Tap the original sources before placing stun counters.',
                prepend_effects=(FrozenMap({**effect,'stage':'counter'}),),
            )
        intents=(PlaceCountersIntent(context.actor,refs,'stun',1,context.stack_label,source_ref=context.source_ref),) if refs else ()
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intents,
            reason='Place stun counters on surviving original sources.',
        )
    def complete(self,continuation,response,query):
        raise SemanticChoiceError('Monarch damage result needs no player choice')
