"""Collect public APNAP choices without exposing private hand membership."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.optional_whole_hand_redraw import (
    ACCEPT, DECLINE, DEPENDENCIES, OPERATION, redraw_followups, redraw_player_order, redraw_stage,
)
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class OptionalWholeHandRedrawHandler:
    operation: str = OPERATION
    handler_id: str = "choice.hand.optional-apnap-whole-hand-redraw.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "101.4b", "121.2c", "404.3", "608.2c", "609.3", "701.9")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("actor", "count", "player", "ordered_players", "answers")
    projected_fields: tuple[str, ...] = ("operation", "stack", "previous_choices", "legal_actions")
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("discard_hands_then_draw", "draw_each_player")
    replay_fixture: str = "optional-apnap-whole-hand-redraw"
    test_modules: tuple[str, ...] = ("tests.test_commander_cast_both_modes",)

    def prepare(self, effect, context):
        try:
            order = redraw_player_order(effect, controller=context.stack_controller, apnap_order=context.query.apnap_order)
            count, answers = redraw_stage(effect, controller=context.stack_controller, order=order)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        continuation = FrozenMap(effect)
        if "player" not in effect:
            return SemanticChoicePreparation(request=None, continuation_effect=continuation,
                auto_continue=AutoContinue("Begin the players' optional hand redraw choices",
                    redraw_followups(effect, order=order, answers=answers, count=count)))
        if effect["player"] != context.actor:
            raise SemanticChoiceError("The current player chooses whether to redraw their hand")
        previous = tuple({"player": seat, "choice": answer} for seat, answer in zip(order, answers))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Discard your hand and draw {count} cards?" if count else "Discard your hand?",
                choice=ScalarChoice(field_name="choice", legal_values=(ACCEPT, DECLINE)),
                public_context=FrozenMap({"operation": OPERATION, "stack": context.stack_ref,
                                          "previous_choices": previous}),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        choice = response.get("choice")
        if (set(response) - {"action", "action_id", "choice", "choice_schema"} or type(choice) is not str
                or choice not in (ACCEPT, DECLINE) or "player" not in effect):
            raise SemanticChoiceError("Choose to discard and draw or decline")
        try:
            controller = continuation.semantic_frame.controller
            order = redraw_player_order(effect, controller=controller, apnap_order=query.apnap_order)
            count, answers = redraw_stage(effect, controller=controller, order=order)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(prepend_effects=redraw_followups(
            effect, order=order, answers=(*answers, choice), count=count,
        ))
