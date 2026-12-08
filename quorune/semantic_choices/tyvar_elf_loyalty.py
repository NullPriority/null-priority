"""Stage same-incarnation counter, untap, then temporary deathtouch."""
from dataclasses import dataclass
from _quorune_rules_native import native_optional_elf_stage
from ..replacement.immutable import FrozenMap
from ..rules.tyvar_elf_loyalty import CAPABILITY,OPERATION
from ..semantic_runtime.intents import PlaceCountersIntent,SetPermanentsTappedIntent
from .model import AutoContinue,SemanticChoicePreparation,SemanticChoiceError

@dataclass(frozen=True,slots=True)
class OptionalElfCounterUntapHandler:
    operation:str=OPERATION
    handler_id:str='choice.elf.counter-untap-deathtouch.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','608.2c','608.2h','701.21')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','cards','stage','identity')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('PlaceCountersIntent','SetPermanentsTappedIntent','grant_keyword_until_end_of_turn')
    replay_fixture:str='optional-elf-counter-untap-deathtouch'
    test_modules:tuple[str,...]=('tests.test_tyvar_kell',)
    def prepare(self,effect,context):
        base={'op','schema_version','player','cards'};extra=set(effect)-base
        if not base<=set(effect) or not extra<= {'stage','identity'} or effect['schema_version']!=1 or effect['player']!=context.actor or context.actor!=context.stack_controller:
            raise SemanticChoiceError('Elf activation lost its resolution frame')
        cards=effect['cards'];stage=effect.get('stage','counter')
        schedule=native_optional_elf_stage(stage) if type(stage) is str else None
        if not isinstance(cards,(tuple,list)) or len(cards)>1 or schedule is None:
            raise SemanticChoiceError('Elf activation needs at most one revalidated target')
        row=context.query.object(cards[0],zones=('battlefield',)) if cards else None
        identity=effect.get('identity')
        if stage=='counter' and row is not None:identity=row.logical_object_id
        current=row is not None and not row.phased_out and row.logical_object_id==identity
        index,next_stage=schedule
        follow=FrozenMap({**effect,'identity':identity,'stage':next_stage})
        if index==0:
            intents=(PlaceCountersIntent(context.actor,(row.ref,),'+1/+1',1,context.stack_label,source_ref=context.source_ref),) if current else ()
            return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=intents,auto_continue=AutoContinue('Place the counter before untapping.',prepend_effects=(follow,)))
        if index==1:
            intents=(SetPermanentsTappedIntent((row.ref,),context.actor,False,context.stack_label),) if current else ()
            return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=intents,auto_continue=AutoContinue('Untap before granting deathtouch.',prepend_effects=(follow,)))
        effects=(FrozenMap({'op':'grant_keyword_until_end_of_turn','card':row.ref,'keyword':'Deathtouch'}),) if current else ()
        return SemanticChoicePreparation(None,FrozenMap(effect),auto_continue=AutoContinue('Grant deathtouch to the original target.',prepend_effects=effects))
    def complete(self,continuation,response,query):raise SemanticChoiceError('The Elf result has no second choice')
