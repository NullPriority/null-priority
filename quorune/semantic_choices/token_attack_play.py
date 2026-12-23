"""Exile one current owned library top and grant its conditional play."""
from dataclasses import dataclass
from ..discover_model import discover_zone_counter
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.token_attack_play import CAPABILITY,GRANT,OPERATION
from ..semantic_runtime.intents import ZoneMoveIntent
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation
from .model import automatic_preparation


@dataclass(frozen=True,slots=True)
class TokenAttackExileHandler:
    operation:str=OPERATION
    handler_id:str='choice.exile.token-attack-conditional-play.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('400.7','508.2','608.2','701.16')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('player','schema_version')
    private_data:tuple[str,...]=('unexiled library tops',)
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('ZoneMoveIntent','grant_cast_permission')
    replay_fixture:str='token-attack-exile-conditional-play'
    test_modules:tuple[str,...]=('tests.test_token_attack_play',)
    def prepare(self,effect,context):
        if (set(effect)!={'op','schema_version','player'} or effect['op']!=OPERATION
                or type(effect['schema_version']) is not int or effect['schema_version']!=1
                or effect['player']!=context.actor or context.actor!=context.stack_controller):
            raise SemanticChoiceError('Token attack exile lost its resolving controller')
        refs=context.query.library_refs(context.actor,top_first=True)
        if not refs:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='No library top to exile.')
        row=context.query.object(refs[0],zones=('library',))
        if row is None or row.owner!=context.actor or not row.physical_card:
            raise SemanticChoiceError('Token attack exile lost its exact owned library top')
        identity=LibrarySelectionObjectIdentity(row.object_id,row.logical_object_id,row.ref)
        move=ZoneMoveIntent(context.actor,row.ref,('library',),'exile',context.stack_label,owned_only=True,
            expected_zone_change_counter=discover_zone_counter(identity))
        follow=FrozenMap({'op':'grant_cast_permission','player':context.actor,GRANT:{'stack':context.stack_ref,
                           'identity':identity.to_dict()}})
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=move,
            reason='Grant the original exiled card its conditional play.',
            prepend_effects=(follow,),
        )
    def complete(self,continuation,response,query):
        raise SemanticChoiceError('Token attack exile requires no choice')
