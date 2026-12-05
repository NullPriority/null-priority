"""After Treasure creation, recheck and commit the original Saga sacrifice."""
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..rules.saga_treasure_sacrifice import CAPABILITY,OPERATION,SagaTreasureSacrificeIntent
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation

@dataclass(frozen=True,slots=True)
class SagaTreasureSacrificeChoice:
    operation:str=OPERATION
    handler_id:str='choice.saga.treasure-threshold-sacrifice.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('118.12','608.2c','701.17','714.3')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','source_object_id','source_identity','stack_ref')
    private_data:tuple[str,...]=()
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('FixedSourceSacrificeIntent','committed token result')
    replay_fixture:str='saga-treasure-sacrifice'
    test_modules:tuple[str,...]=('tests.test_misty_mountains_c10',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','schema_version','player','source_object_id','source_identity','stack_ref'}
                or effect.get('op')!=OPERATION or type(effect.get('schema_version')) is not int or effect['schema_version']!=1
                or effect['player']!=context.actor or context.actor!=context.stack_controller or effect['stack_ref']!=context.stack_ref):
            raise SemanticChoiceError('Saga threshold lost its original chapter source')
        intent=SagaTreasureSacrificeIntent(context.actor,context.stack_ref,effect['source_object_id'],effect['source_identity'])
        return SemanticChoicePreparation(None,FrozenMap(effect),preparation_intents=(intent,),
            auto_continue=AutoContinue('Finish the actual Saga sacrifice result.',committed_effects_from_result=0))
    def complete(self,continuation,response,query):raise SemanticChoiceError('The mandatory Saga result has no extra choice')
