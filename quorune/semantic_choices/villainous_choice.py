"""CR 701.55. Put every chosen action ahead of the next decision."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..compiler.villainous_choice import OPERATION, VillainousInstruction, VillainousProgram
from ..replacement.immutable import FrozenMap
from .context import round_checkpoint, require_private_checkpoint, round_answer, round_binding
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, requested_preparation


_INITIAL = {"op", "branches", "counts"}
_ROUND = _INITIAL | {"order", "player", "iteration", "_stack", "_controller", "_digest", "_source_bound", "_checkpoint_version"}


def _decode(effect, query):
    try:
        program = VillainousProgram.decode(effect)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError("Invalid villainous choice") from exc
    active = tuple(query.apnap_order)
    if (not set(effect["counts"]) <= set(query.seats) or len(active) != len(set(active))
            or len(query.active_seats) != len(active) or set(active) != set(query.active_seats)
            or not set(active) <= set(query.seats)):
        raise SemanticChoiceError("Missing villainous choice participant or APNAP order")
    if len(query.seats) != len(set(query.seats)):
        raise SemanticChoiceError("Ambiguous villainous choice seating")
    return program, tuple(p for p in active if p in effect["counts"])


def _round(effect, source):
    return round_checkpoint(effect, (source.semantic_program_id, source.semantic_program_version))


def _validate_round(effect, active, stack, controller, source):
    require_private_checkpoint(effect)
    order = effect.get("order")
    player = effect.get("player")
    iteration = effect.get("iteration")
    if (set(effect) != _ROUND or effect["_digest"] != _round(effect, source)["_digest"]
            or not isinstance(order, (list, tuple))
            or any(type(p) is not str for p in order)
            or len(order) != len(set(order)) or set(order) != set(effect["counts"])
            or tuple(p for p in order if p in active) != active
            or type(player) is not str or player not in order or type(iteration) is not int
            or not 1 <= iteration <= effect["counts"][player]
            or effect["_stack"] != stack or effect["_controller"] != controller):
        raise SemanticChoiceError("Stale villainous choice round")


def _advance(effect, active, source):
    player = effect["player"]
    if player in active and effect["iteration"] < effect["counts"][player]:
        return (_round({**effect, "iteration": effect["iteration"] + 1}, source),)
    order = effect["order"]
    for seat in order[order.index(player) + 1:]:
        if seat in active:
            return (_round({**effect, "player": seat, "iteration": 1}, source),)
    return ()


def _options(effect, program):
    # Scope otherwise identical scalar answers to one seat and repetition.
    return tuple(
        f"{letter}. {', then '.join(step.value for step in branch)} "
        f"({effect['_stack']}/{effect['player']}/{effect['iteration']})"
        for letter, branch in zip(("A", "B"), (program.first, program.second))
    )


@dataclass(frozen=True, slots=True)
class VillainousChoice:
    requires_round_responder = True
    operation: str = OPERATION
    handler_id: str = "choice.keyword-action.villainous.v1"
    schema_version: int = 1
    rule_references: tuple = ("CR 701.55a", "CR 701.55b", "CR 701.55c", "CR 701.55d")
    capability_dependencies: tuple = ("choice.affected_player.fixed_sacrifice",)
    continuation_fields: tuple = tuple(sorted(_ROUND - {"op"}))
    private_data: tuple = ("Resolving source binding",)
    projected_fields: tuple = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple = ("SemanticChoiceCompletion.prepend_effects", "choose_cards_apnap", "draw", "life")
    replay_fixture: str = "villainous-choice-round"
    test_modules: tuple = ("tests.test_villainous_choice",)

    def prepare(self, effect, context):
        if "scope" in effect:
            try:
                effect = VillainousInstruction.bind(
                    effect, controller=context.stack_controller, seats=context.query.seats,
                )
            except (KeyError, ValueError, TypeError) as exc:
                raise SemanticChoiceError("Invalid villainous instruction") from exc
        program, active = _decode(effect, context.query)
        _, bound = round_binding(context.query, context.stack_ref, context.stack_controller,
                             context.semantic_program_id)
        if set(effect) == _INITIAL:
            if context.actor != context.stack_controller:
                raise SemanticChoiceError("Only the resolving controller starts a villainous choice")
            # Drop departed players once, before taking the original ordered snapshot.
            start = (_round({
                **effect, "counts": {p: effect["counts"][p] for p in active},
                "order": active, "player": active[0], "iteration": 1,
                "_source_bound": bound, "_stack": context.stack_ref, "_controller": context.stack_controller,
            }, context),) if active else ()
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Order villainous choices",
                prepend_effects=start,
            )
        _validate_round(effect, active, context.stack_ref, context.stack_controller, context)
        if effect["_source_bound"] != bound:
            raise SemanticChoiceError("Villainous source binding changed")
        if context.actor != effect["player"]:
            raise SemanticChoiceError("Wrong villainous choice actor")
        if context.actor not in active:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Skip departed player",
                prepend_effects=_advance(effect, active, context),
            )
        # CR 701.55b deliberately does not preflight either option's feasibility.
        return requested_preparation(
            prompt="Face a villainous choice.",
            choice=ScalarChoice("choice", _options(effect, program)),
            public_context=FrozenMap({"player": context.actor, "stack": context.stack_ref}),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        if (continuation.handler_id != self.handler_id or type(continuation.handler_version) is not int
                or continuation.handler_version != self.schema_version
                or not isinstance(response, Mapping)):
            raise SemanticChoiceError("Mismatched villainous continuation or response")
        effect = continuation.effect
        program, active = _decode(effect, query)
        frame = continuation.semantic_frame
        _validate_round(effect, active, continuation.stack_ref, frame.controller, frame)
        _, bound = round_binding(query, continuation.stack_ref, frame.controller,
                             frame.semantic_program_id)
        if effect["_source_bound"] != bound:
            raise SemanticChoiceError("Villainous source binding changed")
        options = _options(effect, program)
        answer = round_answer(response, ScalarChoice("choice", options))
        if (frame.stack_object != continuation.stack_ref or effect["player"] not in active
                or type(answer) is not str or answer not in options):
            raise SemanticChoiceError("Invalid or stale villainous choice answer")
        selected = (program.first, program.second)[options.index(answer)]
        # The host suspends this tail behind nested choices, draw replacement
        # and ordinary effect execution. No early polling of the next seat.
        actions = tuple(step.bind(effect["player"], controller=frame.controller) for step in selected)
        return SemanticChoiceCompletion(prepend_effects=(*actions, *_advance(effect, active, frame)))


VILLAINOUS_CHOICE_HANDLERS = (VillainousChoice(),)
