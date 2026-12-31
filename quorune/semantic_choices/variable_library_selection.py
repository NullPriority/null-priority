from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..variable_library_selection_model import (
    VARIABLE_LIBRARY_SELECTION_OPERATION, VARIABLE_LIBRARY_SELECTION_CAPABILITY,
    fixed_selection_for_resolved_count, uses_combat_damage_reveal_artifact, uses_devotion_library_win,
)
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoicePreparation, SemanticChoiceError,
    automatic_preparation, requested_preparation,
)


def _devotion_steps(effect, context, selection):
    actor = context.actor
    size = len(context.query.library_refs(actor, top_first=True))
    devotion = effect["look_count"]
    if effect["stage"] == "compare":
        return (FrozenMap({"op": "win_game", "player": actor}),) if devotion >= size else ()
    comparison = FrozenMap({**dict(effect), "stage": "compare"})
    return (FrozenMap(selection), comparison) if selection is not None and size else (comparison,)


@dataclass(frozen=True,slots=True)
class VariableLibrarySelectionHandler:
    operation: str = VARIABLE_LIBRARY_SELECTION_OPERATION
    handler_id: str = 'choice.library.variable-selection.v1'
    schema_version: int = 1
    rule_references: tuple[str,...] = ('107.1b','400.2','401.4','608.2c','609.3','701.20')
    capability_dependencies: tuple[str,...] = (VARIABLE_LIBRARY_SELECTION_CAPABILITY,'library.select.fixed_controller')
    continuation_fields: tuple[str,...] = ('schema_version','player','look_count','public_reveal','selected_reveal',
        'selection_policy','minimum','maximum','predicate_groups','remainder_destination','remainder_order')
    private_data: tuple[str,...] = ()
    projected_fields: tuple[str,...] = ()
    mutation_path: tuple[str,...] = ('fixed_library_selection','LibrarySelectionIntent')
    replay_fixture: str = 'variable-library-inspection'
    test_modules: tuple[str,...] = ('tests.test_variable_library_selection',)

    def prepare(self,effect,context):
        if effect.get('player')!=context.actor or context.stack_controller!=context.actor:
            raise SemanticChoiceError('Variable inspection controller changed')
        try:fixed=fixed_selection_for_resolved_count(effect)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
        if uses_combat_damage_reveal_artifact(effect):
            if fixed is None:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason='No combat damage was dealt, so no cards are revealed.',
                )
            refs = context.query.library_refs(context.actor, top_first=True)[:fixed['look_count']]
            if not refs:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason='The library is empty, so no cards are revealed.',
                )
            return requested_preparation(
                prompt=f'Reveal the top {len(refs)} card(s) of your library?',
                choice=ScalarChoice('reveal', legal_values=('yes', 'no')),
                public_context=FrozenMap({
                    'stack': context.stack_ref,
                    'operation': self.operation,
                    'count': len(refs),
                }),
                continuation_effect=FrozenMap(effect),
            )
        steps = (_devotion_steps(effect, context, fixed) if uses_devotion_library_win(effect)
                 else (FrozenMap(fixed),) if fixed is not None else ())
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason='The resolved count determines the next library instruction.',
            prepend_effects=steps,
        )

    def complete(self,continuation,response,query):
        effect = continuation.effect
        if not uses_combat_damage_reveal_artifact(effect):
            raise SemanticChoiceError('The count bridge never accepts a player-selected count')
        actor = continuation.semantic_frame.controller
        if effect.get('player') != actor:
            raise SemanticChoiceError('Optional reveal controller changed')
        if set(response) - {'action', 'choice_schema', 'reveal'}:
            raise SemanticChoiceError('Optional reveal accepts only yes or no')
        decision = response.get('reveal')
        if decision not in ('yes', 'no'):
            raise SemanticChoiceError('Optional reveal requires yes or no')
        try:
            fixed = fixed_selection_for_resolved_count(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if decision == 'no' or fixed is None:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(fixed),))
