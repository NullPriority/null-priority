"""Collect each public type choice before the existing APNAP movement commit."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.keep_permanents_by_type import (
    KEEP_PERMANENTS_BY_TYPE_CAPABILITY, KEEP_PERMANENTS_BY_TYPE_OPERATION,
    KeepPermanentsByType, keep_by_type_choice_progress, keep_by_type_plan, unkept_type_choice_refs,
)
from .apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
from .model import (
    AutoContinue, ObjectChoice, ScalarChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)


_ROOT_FIELDS = {"op", "schema_version", "mode", "player"}
_STAGE_FIELDS = _ROOT_FIELDS | {"controller", "order", "plan", "chosen"}
_OPPONENT_STAGE_FIELDS = _STAGE_FIELDS | {"category"}


def _choice_state(effect, controller, query):
    try:
        scope = KeepPermanentsByType.from_effect({**{key: effect[key] for key in _ROOT_FIELDS},
                                                  "player": "$controller"})
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    stage_fields = _OPPONENT_STAGE_FIELDS if scope.opponents_only else _STAGE_FIELDS
    if set(effect) not in (_ROOT_FIELDS, stage_fields) or controller not in query.active_seats:
        raise SemanticChoiceError("The keep-by-type choice lost its original resolving controller")
    order = tuple(query.apnap_order)
    if "plan" in effect:
        if (effect["controller"] != controller or not isinstance(effect["order"], (list, tuple))
                or tuple(effect["order"]) != order):
            raise SemanticChoiceError("The keep-by-type continuation changed its controller or order")
    elif effect["player"] != controller:
        raise SemanticChoiceError("Keep-by-type choice must start with its resolving controller")
    try:
        plan = keep_by_type_plan(scope, query, order, controller=controller)
        if "plan" in effect and (not isinstance(effect["plan"], Mapping) or FrozenMap(effect["plan"]) != plan):
            raise ValueError("The public permanent domains changed during the type choices")
        chosen = effect.get("chosen", ())
        completed, remaining = keep_by_type_choice_progress(scope, plan, chosen)
        category = effect.get("category")
        if category is not None and (type(category) is not str or category not in _available_types(remaining)):
            raise ValueError("The pending type is unavailable to the next affected opponent")
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return scope, plan, tuple(chosen), order, completed, remaining


def _available_types(remaining):
    return tuple(slot["category"] for slot in remaining if slot["affected"] == remaining[0]["affected"])


def _object_slot(scope, remaining, category):
    if not scope.opponents_only:
        return remaining[0]
    types = _available_types(remaining)
    if category is None and len(types) != 1:
        return None
    return next(slot for slot in remaining if slot["category"] == (category or types[0]))


def _commit_effects(scope, plan, chosen, controller):
    try:
        refs = unkept_type_choice_refs(scope, plan, chosen)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if not refs:
        return ()
    return (FrozenMap({
        "op": APNAP_OBJECT_COMMIT_OPERATION, "actor": controller, "object_refs": refs,
        "expected_zones": ["battlefield"], "destination": "graveyard",
        "reason": "simultaneous keep-by-type sacrifice", "event_code": "choice.sacrifice",
        "message": "Sacrificed the unchosen eligible permanents.",
    }),)


def _stage(effect, scope, plan, chosen, controller, order, remaining, *, category=None):
    return FrozenMap({
        **effect, "plan": plan, "chosen": chosen, "controller": controller, "order": order,
        "player": scope.chooser(controller, remaining[0]["affected"]),
        **({"category": category} if scope.opponents_only else {}),
    })


def _choice_request(scope, completed, remaining, actor, category):
    affected = remaining[0]["affected"]
    slot = _object_slot(scope, remaining, category)
    previous = [{"affected": prior["affected"], "category": prior["category"], "permanent": ref}
                for prior, ref in completed]
    public = {"affected": affected, "category": slot["category"] if slot is not None else None,
              "prior_public_choices": previous}
    if slot is None:
        return SemanticChoiceRequest(
            prompt="Choose the next permanent type to keep.",
            choice=ScalarChoice("choice", _available_types(remaining)), public_context=FrozenMap(public),
        )
    return SemanticChoiceRequest(
        prompt=f"Choose one {slot['category']} controlled by {affected} to keep.",
        choice=ObjectChoice(
            field_name="cards", legal_refs=tuple(slot["options"]), zones=("battlefield",),
            minimum=1, maximum=1, visibility="public",
            controller_relation="actor" if affected == actor else "any",
        ),
        public_context=FrozenMap(public),
    )


@dataclass(frozen=True, slots=True)
class KeepPermanentsByTypeHandler:
    operation: str = KEEP_PERMANENTS_BY_TYPE_OPERATION
    handler_id: str = "choice.effect.keep_permanents_by_type.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "101.4b", "608.2c", "701.21a")
    capability_dependencies: tuple[str, ...] = (KEEP_PERMANENTS_BY_TYPE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = tuple(sorted(_OPPONENT_STAGE_FIELDS - {"op"}))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("affected", "category", "prior_public_choices")
    mutation_path: tuple[str, ...] = ("choice.apnap.object-commit.v1",)
    replay_fixture: str = "keep-by-permanent-type"
    test_modules: tuple[str, ...] = ("tests.test_keep_permanents_by_type",)

    def prepare(self, effect, context):
        scope, plan, chosen, order, completed, remaining = _choice_state(effect, context.stack_controller, context.query)
        if effect["player"] != context.actor:
            raise SemanticChoiceError("The keep-by-type chooser changed")
        if not remaining:
            followup = _commit_effects(scope, plan, chosen, context.stack_controller)
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("Finish the complete public choice.", prepend_effects=followup),
            )
        category = effect.get("category")
        stage = _stage(effect, scope, plan, chosen, context.stack_controller, order, remaining, category=category)
        if stage["player"] != context.actor:
            if "plan" in effect:
                raise SemanticChoiceError("The pending type choice changed its chooser")
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("Start with the first available type choice.", prepend_effects=(stage,)),
            )
        return SemanticChoicePreparation(
            request=_choice_request(scope, completed, remaining, context.actor, category),
            continuation_effect=stage,
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if "plan" not in effect:
            raise SemanticChoiceError("The pending type choice is incomplete")
        controller = continuation.semantic_frame.controller
        scope, plan, chosen, order, _, remaining = _choice_state(effect, controller, query)
        if not remaining:
            raise SemanticChoiceError("All printed type choices are already complete")
        if effect["player"] != scope.chooser(controller, remaining[0]["affected"]):
            raise SemanticChoiceError("This player cannot choose for the affected permanent")
        slot = _object_slot(scope, remaining, effect.get("category"))
        if slot is None:
            category = response.get("choice")
            if category not in _available_types(remaining):
                raise SemanticChoiceError("Choose one of your remaining permanent types")
            return SemanticChoiceCompletion(prepend_effects=(
                _stage(effect, scope, plan, chosen, controller, order, remaining, category=category),
            ))
        submitted = response.get("cards")
        if (not isinstance(submitted, (list, tuple)) or len(submitted) != 1
                or type(submitted[0]) is not str or submitted[0] not in slot["options"]):
            raise SemanticChoiceError("Choose the exact one legal permanent for this type")
        chosen = (*chosen, (slot["category"], submitted[0]) if scope.opponents_only else submitted[0])
        _, remaining = keep_by_type_choice_progress(scope, plan, chosen)
        followup = ((_stage(effect, scope, plan, chosen, controller, order, remaining),)
                    if remaining else _commit_effects(scope, plan, chosen, controller))
        return SemanticChoiceCompletion(prepend_effects=followup)
