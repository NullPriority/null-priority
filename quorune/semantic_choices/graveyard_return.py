"""Stable handler registration and host bindings for native graveyard choices."""

from dataclasses import dataclass

from ..native_rules import native
from ..rules.graveyard_return_choices import CAPABILITY, OPERATION


_runtime = native.GraveyardChoiceRuntime


@dataclass(frozen=True, slots=True)
class GraveyardReturnChoiceHandler:
    operation: str = OPERATION
    handler_id: str = 'choice.graveyard.own-return.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('109.5', '115.10a', '400.3', '400.7', '608.2c', '608.2d')
    capability_dependencies: tuple[str, ...] = (CAPABILITY, 'card.return.own_graveyard_to_owner_hand')
    continuation_fields: tuple[str, ...] = ('player', 'selection', '_choice_actor', '_legal_refs',
        '_legal_logical_ids', '_stack_label', "graveyard_owner", "defender", "defender_chosen",
        "opponent_hand_return", "_pair_prompt", "_pair_options")
    private_data: tuple[str, ...] = ('drawn card',)
    projected_fields: tuple[str, ...] = ('prompt', 'objects', 'legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str, ...] = ('ReturnGraveyardCardToOwnerHandIntent', 'return_to_hand',
                                      'DrawCardsIntent', 'drawing.begin_draw_sequence')
    replay_fixture: str = 'optional-own-graveyard-return'
    test_modules: tuple[str, ...] = ('tests.test_graveyard_return_choices',)

    def prepare(self, effect, context):
        return _runtime.prepare_owned(effect, context, self.operation)

    def complete(self, continuation, response, query):
        return _runtime.complete_owned(continuation, response, query)


def prepare_paired_graveyard_return(effect, context):
    return _runtime.prepare_paired(effect, context)


def complete_paired_graveyard_return(continuation, response, query):
    return _runtime.complete_paired(continuation, response, query)


def prepare_each_graveyard_return(effect, context):
    return _runtime.prepare_each(effect, context)


def complete_each_graveyard_return(continuation, response, query):
    return _runtime.complete_each(continuation, response, query)
