"""Stage one target snapshot through damage, discard and sacrifice."""
from dataclasses import dataclass
from _quorune_rules_native import native_targeted_damage_choices
from ..replacement.immutable import FrozenMap
from ..rules.damage_discard_sacrifice import OPERATION,CAPABILITY,discard,sacrifice
from .model import AutoContinue,SemanticChoiceError,SemanticChoicePreparation
from .model import automatic_preparation

@dataclass(frozen=True,slots=True)
class DamageDiscardSacrificeHandler:
    operation:str=OPERATION
    handler_id:str='choice.damage-target.discard-sacrifice.v1'
    schema_version:int=1
    rule_references:tuple[str,...]=('608.2c','608.2h','701.8','701.14')
    capability_dependencies:tuple[str,...]=(CAPABILITY,)
    continuation_fields:tuple[str,...]=('schema_version','player','target','source','source_snapshot','recipient')
    private_data:tuple[str,...]=('discarded player hand',)
    projected_fields:tuple[str,...]=()
    mutation_path:tuple[str,...]=('damage','choose_cards_apnap')
    replay_fixture:str='damage-target-discard-sacrifice'
    test_modules:tuple[str,...]=('tests.test_nicol_bolas_planeswalker_c9',)
    def prepare(self,effect,context):
        selected = native_targeted_damage_choices(effect, context.actor, context.stack_controller)
        if selected is None:
            raise SemanticChoiceError('The ordered mixed-target sequence changed')
        target, recipient = selected
        damage=FrozenMap({'op':'damage','source':effect['source'],'source_snapshot':effect['source_snapshot'],'target':target,'amount':7})
        children=(damage,FrozenMap(discard(context.actor,recipient)),FrozenMap(sacrifice(context.actor,recipient)))
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason='Resolve the damage and affected player choices in order.', prepend_effects=children)
    def complete(self,continuation,response,query):
        raise SemanticChoiceError('The original result has no separate choice')
