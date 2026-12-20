"""Stage B semantic choice handlers for P2 Batch ``p2-b3-18`` (``p2-sb-78``).

1. ``TrapTheTrespassersVoteChoiceHandler`` — Secret council voting in APNAP
   order. Each player secretly votes for a creature the spell's controller
   doesn't control. Unrevealed ballots are stored exclusively in engine state
   annotations (never placed in ``public_context``, ``prompt``,
   ``continuation``, or ``events``) until the final voter submits, at which
   point all ballots are revealed simultaneously, each voted creature receives
   that many stun counters, and is then tapped.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_18_runtime import (
    TRAP_TRESPASSERS_DEPS,
    TRAP_TRESPASSERS_NAME,
    TRAP_TRESPASSERS_OP,
    TRAP_TRESPASSERS_VOTE_HANDLER_ID,
    TrapTrespassersRecordVoteIntent,
    TrapTrespassersRevealAndApplyIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_opponent_creatures(query: Any, controller: str) -> FrozenMap[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "phased_out", False):
            continue
        if getattr(row, "controller", None) == controller:
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(dict(sorted(rows.items())))


def _extract_voted_ref(response: Mapping[str, Any]) -> str:
    raw = response.get("creature")
    if isinstance(raw, (list, tuple)):
        if len(raw) != 1 or type(raw[0]) is not str or not raw[0]:
            raise SemanticChoiceError("Secret council vote must select exactly one creature ref")
        return raw[0]
    if type(raw) is str and raw:
        return raw
    raise SemanticChoiceError("Secret council vote must select a creature ref")


@dataclass(frozen=True, slots=True)
class TrapTheTrespassersVoteChoiceHandler:
    requires_round_responder: bool = True
    operation: str = TRAP_TRESPASSERS_OP
    handler_id: str = TRAP_TRESPASSERS_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2", "701.38", "122.1d")
    capability_dependencies: tuple[str, ...] = TRAP_TRESPASSERS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_18_version",
        "controller",
        "player",
        "_order",
        "_index",
        "_ballot_id",
        "_candidates",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ("unrevealed secret council ballots",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "TrapTrespassersRecordVoteIntent",
        "TrapTrespassersRevealAndApplyIntent",
    )
    replay_fixture: str = "trap-the-trespassers-secret-council"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_78",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_18_version") != 1:
            raise SemanticChoiceError("Trap the Trespassers secret council effect is malformed")

        controller = effect.get("controller")
        if type(controller) is not str or not controller:
            controller = context.stack_controller
        if controller != context.stack_controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Trap the Trespassers requires the active spell controller")

        raw_order = effect.get("_order")
        if raw_order is None:
            order = tuple(context.query.apnap_order)
            index = 0
            ballot_id = f"trap:{context.stack_ref}"
            candidates = _eligible_opponent_creatures(context.query, controller)
        else:
            if not isinstance(raw_order, (list, tuple)) or not raw_order:
                raise SemanticChoiceError("Invalid APNAP voter order in secret council continuation")
            order = tuple(str(seat) for seat in raw_order)
            raw_index = effect.get("_index", 0)
            if isinstance(raw_index, bool) or not isinstance(raw_index, int) or not (0 <= raw_index < len(order)):
                raise SemanticChoiceError("Invalid voter index in secret council continuation")
            index = raw_index
            raw_ballot_id = effect.get("_ballot_id")
            if type(raw_ballot_id) is not str or not raw_ballot_id:
                raise SemanticChoiceError("Missing ballot_id in secret council continuation")
            ballot_id = raw_ballot_id
            raw_candidates = effect.get("_candidates")
            if not isinstance(raw_candidates, Mapping):
                raise SemanticChoiceError("Missing candidate map in secret council continuation")
            candidates = FrozenMap(dict(sorted((str(k), str(v)) for k, v in raw_candidates.items())))

        if not order or set(order) != set(context.query.active_seats):
            raise SemanticChoiceError("Secret council requires current APNAP order")

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_18_version": 1,
            "controller": controller,
            "player": order[index],
            "_order": order,
            "_index": index,
            "_ballot_id": ballot_id,
            "_candidates": candidates,
            "_stack_ref": context.stack_ref,
        })

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason="No creatures controlled by opponents; no secret council votes cast."
                ),
            )

        voter = order[index]
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secretly vote for a creature the spell's controller doesn't control.",
                choice=ObjectChoice(
                    "creature",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "secret_council": True,
                    "voter": voter,
                    "votes_cast": index,
                    "total_voters": len(order),
                }),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = effect.get("controller")
        voter = effect.get("player")
        raw_order = effect.get("_order")
        index = effect.get("_index")
        ballot_id = effect.get("_ballot_id")
        candidates = effect.get("_candidates")
        stack_ref = effect.get("_stack_ref")

        if (
            effect.get("op") != self.operation
            or effect.get("p2_b3_18_version") != 1
            or type(controller) is not str
            or controller != continuation.semantic_frame.controller
            or type(voter) is not str
            or stack_ref != continuation.stack_ref
            or not isinstance(raw_order, (list, tuple))
            or not raw_order
            or isinstance(index, bool)
            or not isinstance(index, int)
            or not (0 <= index < len(raw_order))
            or raw_order[index] != voter
            or type(ballot_id) is not str
            or not ballot_id
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Trap the Trespassers secret council continuation is invalid")

        order = tuple(str(seat) for seat in raw_order)
        voted_ref = _extract_voted_ref(response)
        if voted_ref not in candidates:
            raise SemanticChoiceError(f"Voted creature {voted_ref!r} is not a legal candidate")
        expected_lid = str(candidates[voted_ref])

        record_intent = TrapTrespassersRecordVoteIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            ballot_id=ballot_id,
            voter=voter,
            voted_ref=voted_ref,
            expected_logical_id=expected_lid,
        )

        next_index = index + 1
        if next_index < len(order):
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_18_version": 1,
                "controller": controller,
                "player": order[next_index],
                "_order": order,
                "_index": next_index,
                "_ballot_id": ballot_id,
                "_candidates": FrozenMap(dict(sorted((str(k), str(v)) for k, v in candidates.items()))),
                "_stack_ref": stack_ref,
            })
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(next_effect,),
            )

        reason = getattr(continuation.semantic_frame, "label", None) or TRAP_TRESPASSERS_NAME
        reveal_intent = TrapTrespassersRevealAndApplyIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            ballot_id=ballot_id,
            order=order,
            candidates=tuple(sorted((str(k), str(v)) for k, v in candidates.items())),
            reason=str(reason),
        )
        return SemanticChoiceCompletion(
            intents=(record_intent, reveal_intent),
        )


P2_B3_18_CHOICE_HANDLERS = (TrapTheTrespassersVoteChoiceHandler(),)

__all__ = [
    "P2_B3_18_CHOICE_HANDLERS",
    "TrapTheTrespassersVoteChoiceHandler",
]
