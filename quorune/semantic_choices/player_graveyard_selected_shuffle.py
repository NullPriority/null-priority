"""Move surviving original cards and shuffle the targeted player's library."""
from dataclasses import dataclass
from _quorune_rules_native import native_selected_graveyard_shuffle
from ..replacement.immutable import FrozenMap
from ..rules.player_graveyard_selected_shuffle import CAPABILITY,OPERATION
from ..semantic_runtime.intents import ShuffleLibraryIntent
from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation
from .model import automatic_preparation

@dataclass(frozen=True,slots=True)
class PlayerGraveyardSelectedShuffleChoice:
    operation:str=OPERATION
    handler_id:str='choice.target-player.graveyard-selected-shuffle.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('115.1','400.7','608.2b','701.24')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','actor','player','cards')
    private_data:tuple[str,...]=('shuffled library order',)
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('MoveObjectsSimultaneouslyIntent','ShuffleLibraryIntent')
    replay_fixture:str='target-player-selected-graveyard-shuffle'
    test_modules:tuple[str,...]=('tests.test_quandrix_command_c9',)
    def prepare(self,effect,context):
        actor = context.stack_controller
        selected = native_selected_graveyard_shuffle(effect, context.actor, actor)
        if selected is None or selected[0] not in context.query.active_seats:
            raise SemanticChoiceError('The targeted shuffle lost its player or selected cards')
        player, refs = selected
        rows=tuple(context.query.object(ref,zones=('graveyard',)) for ref in refs)
        if any(row is None or row.owner!=player or not row.physical_card for row in rows):
            raise SemanticChoiceError('The selected graveyard cards lost their original player')
        moves=(MoveObjectsSimultaneouslyIntent(actor=actor,object_refs=tuple(refs),expected_zones=('graveyard',),
            destination='library',reason=context.stack_label),) if refs else ()
        shuffle=ShuffleLibraryIntent(actor=actor,player=player,reason=context.stack_label)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=(*moves,shuffle),
            reason='Shuffle the targeted player library.',
        )
    def complete(self,continuation,response,query):raise SemanticChoiceError('The targeted shuffle has no further choice')
