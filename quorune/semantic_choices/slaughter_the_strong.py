"""Semantic choice handler for Slaughter the Strong (APNAP keep-total-power, then sacrifice rest)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.slaughter_the_strong import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    validate_keep_selection,
)
from .apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation


def _plan(query):
    order = tuple(query.apnap_order)
    if len(order) != len(set(order)) or set(order) != set(query.active_seats):
        raise SemanticChoiceError("The creature choice requires the current APNAP order")
    groups = []
    for seat in order:
        rows = sorted(query.objects(zones=("battlefield",), controller=seat), key=lambda row: row.ref)
        creatures = {}
        for row in rows:
            if "creature" not in row.types or row.phased_out:
                continue
            if not row.logical_object_id or type(row.effective_power) is not int or row.controller != seat:
                raise SemanticChoiceError("The creature choice requires current identities and powers")
            creatures[row.ref] = (row.logical_object_id, row.effective_power, row.sacrifice_prohibited)
        if creatures:
            groups.append(FrozenMap({"seat": seat, "creatures": creatures}))
    return tuple(groups)


def _powers(group):
    return {ref: values[1] for ref, values in group["creatures"].items()}


def _stage(limit, plan, chosen):
    return FrozenMap({
        "op": OPERATION, "schema_version": 1, "power_limit": limit,
        "player": plan[len(chosen)]["seat"], "plan": plan, "chosen": chosen,
    })


def _progress(effect, query):
    limit = effect.get("power_limit")
    if (effect.get("op") != OPERATION or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1 or type(limit) is not int or limit < 0):
        raise SemanticChoiceError("A keep choice requires its original version and power limit")
    plan = _plan(query)
    chosen = effect.get("chosen", ())
    if "plan" in effect:
        if (not isinstance(chosen, (tuple, list)) or len(chosen) >= len(plan)
                or FrozenMap(effect) != _stage(limit, plan, chosen)):
            raise SemanticChoiceError("The APNAP chooser or original creatures changed")
        for group, kept in zip(plan, chosen):
            try:
                validate_keep_selection(kept, creature_powers=_powers(group), power_limit=limit)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
    elif set(effect) != {"op", "player", "schema_version", "power_limit"}:
        raise SemanticChoiceError("Unexpected initial keep choice fields")
    return limit, plan, tuple(chosen)


def _commit(plan, chosen, controller):
    refs = tuple(ref for group, kept in zip(plan, chosen, strict=True)
                 for ref, facts in group["creatures"].items() if ref not in kept and not facts[2])
    if not refs:
        return ()
    return (FrozenMap({
        "op": APNAP_OBJECT_COMMIT_OPERATION, "actor": controller, "object_refs": refs,
        "expected_zones": ["battlefield"], "destination": "graveyard",
        "reason": "simultaneous creature sacrifice", "event_code": "choice.sacrifice",
        "message": "Sacrificed the unchosen creatures.",
    }),)


@dataclass(frozen=True, slots=True)
class SlaughterTheStrongChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.14a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "power_limit", "player", "plan", "chosen",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("power_limit", "creature_powers", "prior_public_choices")
    mutation_path: tuple[str, ...] = ("choice.apnap.object-commit.v1",)
    replay_fixture: str = "slaughter-the-strong"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave12_heavyweights",)

    def prepare(self, effect, context):
        limit, plan, chosen = _progress(effect, context.query)
        if effect["player"] != context.actor or ("plan" not in effect and context.actor != context.stack_controller):
            raise SemanticChoiceError("The creature chooser changed")
        if not plan:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="No player controls a creature.",
            )
        stage = _stage(limit, plan, chosen)
        if stage["player"] != context.actor:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="Begin APNAP creature choices.",
                prepend_effects=(stage,),
            )
        request = SemanticChoiceRequest(
            prompt=f"Choose any number of creatures you control with total power {limit} or less to keep.",
            choice=ScalarChoice(field_name="keep", value_type="list", optional=True),
            public_context=FrozenMap({
                "power_limit": limit,
                "creature_powers": _powers(plan[len(chosen)]),
                "prior_public_choices": [{"player": group["seat"], "keep": refs}
                                         for group, refs in zip(plan, chosen)],
            }),
        )
        return SemanticChoicePreparation(request, stage)

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if "plan" not in effect:
            raise SemanticChoiceError("A keep choice requires the original creature identities")
        limit, plan, chosen = _progress(effect, query)
        try:
            kept = validate_keep_selection(response.get("keep", ()), creature_powers=_powers(plan[len(chosen)]),
                                           power_limit=limit)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        chosen = (*chosen, kept)
        followup = ((_stage(limit, plan, chosen),) if len(chosen) < len(plan)
                    else _commit(plan, chosen, continuation.semantic_frame.controller))
        return SemanticChoiceCompletion(prepend_effects=followup)
