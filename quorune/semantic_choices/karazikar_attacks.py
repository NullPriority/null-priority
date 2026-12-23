"""Draw for the original pair, then apply simultaneous life loss."""
from dataclasses import dataclass
from _quorune_rules_native import native_attack_pair_choice
from ..replacement.immutable import FrozenMap
from ..rules.karazikar_attacks import OPERATION,SECOND
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from .model import AutoContinue,SemanticChoicePreparation,SemanticChoiceError
from .model import automatic_preparation

@dataclass(frozen=True,slots=True)
class AttackerControllerDrawLoseHandler:
    operation:str=OPERATION
    handler_id:str='choice.attack.opponents-draw-and-lose.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('101.4','119.3','121.2','608.2c')
    capability_dependencies:tuple[str,...]=(SECOND,)
    continuation_fields:tuple[str,...]=('schema_version','player','attacker','recipients','stage')
    private_data:tuple[str,...]=('drawn cards',)
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('draw_each_player','LifeLossBatchIntent')
    replay_fixture:str='opponent-attacks-opponent-draw-lose'
    test_modules:tuple[str,...]=('tests.test_karazikar_attacks',)
    def prepare(self,effect,context):
        stage = native_attack_pair_choice(effect, context.actor, context.stack_controller, list(context.query.active_seats))
        if stage is None:
            raise SemanticChoiceError('Attack draw/loss recipients changed')
        draw_stage, seats = stage
        current = tuple(seats)
        if draw_stage:
            draw=(FrozenMap({'op':'draw_each_player','players':seats,'count':1,'private':True}),) if current else ()
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason='Draw for the original players before life loss.', prepend_effects=(*draw,FrozenMap({**effect,'stage':'loss'})))
        intents=(LifeLossBatchIntent(context.actor,current,1,context.stack_label,context.source_ref),) if current else ()
        return automatic_preparation(continuation_effect=FrozenMap(effect), intents=intents, reason='The same players lose life simultaneously.')
    def complete(self,continuation,response,query):raise SemanticChoiceError('Attack draw/loss has no extra choice')
