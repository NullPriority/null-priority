"""Stage B semantic choice handlers for P2 spoke ``p2-sb-74`` (``p2-b3-14``).

1. ``GaladrielWillOfTheCouncilChoiceHandler`` — non-secret Will of the council
   vote (``dominion`` or ``guidance``) starting with Galadriel's controller,
   followed by Ring temptation + ``+1/+1`` counter on Ring-bearer if dominion
   gets strictly more votes, or drawing a card if guidance wins or ties.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..ring_model import RingBearerChoicePlan, RingStateError
from ..semantic_runtime.p2_b3_14_runtime import (
    GALADRIEL_DEPS,
    GALADRIEL_HANDLER_ID,
    GALADRIEL_NAME,
    GALADRIEL_OP,
    GALADRIEL_VOTE_OPTIONS,
    GaladrielDominionCompleteIntent,
    GaladrielDrawIntent,
    GaladrielVoteNoopIntent,
    apnap_order,
    galadriel_outcome,
    tally_galadriel_votes,
)
from ..semantic_runtime.ring_intent import BeginRingTemptationIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_vote_value(response: Any) -> str:
    if isinstance(response, Mapping):
        raw = response.get("vote")
    else:
        raw = getattr(response, "value", None)
        if raw is None and hasattr(response, "values"):
            vals = getattr(response, "values")
            if isinstance(vals, Mapping):
                raw = vals.get("vote")
    if not isinstance(raw, str):
        raise SemanticChoiceError("Vote response must be 'dominion' or 'guidance'")
    val = raw.strip().casefold()
    if val not in GALADRIEL_VOTE_OPTIONS:
        raise SemanticChoiceError(f"Illegal Galadriel vote choice: {raw!r}")
    return val


def _extract_selected_refs(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("objects") or response.get("selected_refs") or ()
    else:
        raw = getattr(response, "selected_refs", ()) or ()
    return tuple(str(r) for r in raw)


@dataclass(frozen=True, slots=True)
class GaladrielWillOfTheCouncilChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GALADRIEL_OP
    handler_id: str = GALADRIEL_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("507.1", "603.2", "603.4", "608.2c", "701.38", "701.54")
    capability_dependencies: tuple[str, ...] = GALADRIEL_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_14_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "_stage",
        "_order",
        "_ballots",
        "_ring_plan",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "ballots", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "GaladrielVoteNoopIntent",
        "GaladrielDrawIntent",
        "BeginRingTemptationIntent",
        "GaladrielDominionCompleteIntent",
    )
    replay_fixture: str = "galadriel-elven-queen-will-of-the-council"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_74",)

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        stage = str(effect.get("_stage") or "vote")

        if stage == "ring_choose":
            if context.actor != controller:
                raise SemanticChoiceError("Only Galadriel's controller chooses their Ring-bearer")
            current = context.query.ring_choice_plan(controller)
            ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))
            counts = tally_galadriel_votes(ballots)
            continuation = FrozenMap({
                "op": self.operation,
                "p2_b3_14_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "_stage": "ring_commit",
                "_order": tuple(str(s) for s in (effect.get("_order") or ())),
                "_ballots": ballots,
                "_ring_plan": current.to_dict(),
            })
            if not current.needs_choice:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=continuation,
                    preparation_intents=(
                        GaladrielDominionCompleteIntent(
                            actor=controller,
                            stack_ref=stack_ref,
                            plan=current,
                            selected_ref=None,
                            dominion_votes=counts["dominion"],
                            guidance_votes=counts["guidance"],
                            reason=GALADRIEL_NAME,
                        ),
                    ),
                    auto_continue=AutoContinue(reason="Ring temptation completes without an available creature"),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose a creature you control as your Ring-bearer (then put a +1/+1 counter on it).",
                    choice=ObjectChoice(
                        field_name="objects",
                        legal_refs=tuple(row.identity.object_ref for row in current.candidates),
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                        visibility="public",
                        owner_relation="any",
                        controller_relation="actor",
                    ),
                    public_context=FrozenMap({"stack": stack_ref, "operation": self.operation, "stage": "ring_choose"}),
                ),
                continuation_effect=continuation,
            )

        # Default stage: "vote"
        active_seats = tuple(str(s) for s in context.query.active_seats)
        raw_order = effect.get("_order")
        order = tuple(str(s) for s in raw_order) if raw_order else apnap_order(active_seats, controller)
        ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))

        if not order or controller not in active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    "p2_b3_14_version": 1,
                    "controller": controller,
                    "stack_ref": stack_ref,
                    "source_object_id": str(effect.get("source_object_id") or ""),
                    "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                    "_stage": "vote",
                    "_order": order,
                    "_ballots": ballots,
                }),
                preparation_intents=(GaladrielVoteNoopIntent(actor=controller, stack_ref=stack_ref),),
                auto_continue=AutoContinue(reason="No active voters available"),
            )

        if len(ballots) >= len(order):
            raise SemanticChoiceError("All players have already voted for Galadriel")

        next_voter = order[len(ballots)]
        if context.actor != next_voter:
            raise SemanticChoiceError(f"Expected voter {next_voter!r}, got {context.actor!r}")

        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_14_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "_stage": "vote",
            "_order": order,
            "_ballots": ballots,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Will of the council — vote for dominion or guidance.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=GALADRIEL_VOTE_OPTIONS,
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": self.operation,
                    "voter": next_voter,
                    "ballots": ballots,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        stage = str(effect.get("_stage") or "vote")

        if stage == "ring_commit":
            selected = _extract_selected_refs(response)
            if len(selected) != 1:
                raise SemanticChoiceError("Choose exactly one creature as your Ring-bearer")
            try:
                plan = RingBearerChoicePlan.from_dict(thaw_value(effect["_ring_plan"]))
            except (KeyError, RingStateError) as exc:
                raise SemanticChoiceError("Galadriel Ring-bearer continuation is malformed") from exc
            ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))
            counts = tally_galadriel_votes(ballots)
            return SemanticChoiceCompletion(
                intents=(
                    GaladrielDominionCompleteIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        plan=plan,
                        selected_ref=selected[0],
                        dominion_votes=counts["dominion"],
                        guidance_votes=counts["guidance"],
                        reason=GALADRIEL_NAME,
                    ),
                ),
            )

        # Stage == "vote"
        order = tuple(str(s) for s in effect["_order"])
        ballots = tuple((str(s), str(v)) for s, v in effect["_ballots"])
        voter = order[len(ballots)]
        choice_val = _extract_vote_value(response)
        updated_ballots = (*ballots, (voter, choice_val))

        if len(updated_ballots) < len(order):
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_14_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "_stage": "vote",
                "_order": order,
                "_ballots": updated_ballots,
            })
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        counts = tally_galadriel_votes(updated_ballots)
        if galadriel_outcome(updated_ballots) == "dominion":
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_14_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "_stage": "ring_choose",
                "_order": order,
                "_ballots": updated_ballots,
            })
            return SemanticChoiceCompletion(
                intents=(BeginRingTemptationIntent(controller, GALADRIEL_NAME),),
                prepend_effects=(next_effect,),
            )

        return SemanticChoiceCompletion(
            intents=(
                GaladrielDrawIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    dominion_votes=counts["dominion"],
                    guidance_votes=counts["guidance"],
                    reason=GALADRIEL_NAME,
                ),
            ),
        )


P2_B3_14_CHOICE_HANDLERS = (
    GaladrielWillOfTheCouncilChoiceHandler(),
)

__all__ = [
    "GaladrielWillOfTheCouncilChoiceHandler",
    "P2_B3_14_CHOICE_HANDLERS",
]
