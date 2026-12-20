"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-03`` (``p2-sb-63``).

1. ``TwelfthDoctorDemonstrateChoiceHandler`` — two-stage demonstrate choice for
   ``The Twelfth Doctor`` (CR 702.144):
   * Stage 1 (``self_copy``): controller chooses ``"copy"`` or ``"decline"``.
     If ``"decline"``, emits ``TwelfthDoctorDemonstrateIntent(copy_spell=False)`` so no
     opponent gets to copy the spell (Scryfall 2023-10-13).
   * Stage 2 (``opponent_copy``): controller chooses an active opponent to also copy
     the original spell. If no active opponent remains, auto-continues and emits
     ``TwelfthDoctorDemonstrateIntent(copy_spell=True, opponent_seat=None)``.
2. ``ValeyardExtraVoteChoiceHandler`` — optional additional vote choice for
   ``The Valeyard`` (CR 701.38): controller chooses how many of their granted bonus
   votes (``0`` .. ``bonus_votes``) to exercise during the vote.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_03_runtime import (
    TWELFTH_DOCTOR_DEMONSTRATE_DEPS,
    TWELFTH_DOCTOR_DEMONSTRATE_HANDLER_ID,
    TWELFTH_DOCTOR_DEMONSTRATE_OP,
    TWELFTH_DOCTOR_NAME,
    TwelfthDoctorDemonstrateIntent,
    VALEYARD_NAME,
    VALEYARD_VOTE_DEPS,
    VALEYARD_VOTE_HANDLER_ID,
    VALEYARD_VOTE_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _active_opponents(query: Any, actor: str) -> tuple[str, ...]:
    seats = tuple(getattr(query, "active_seats", None) or getattr(query, "seats", ()) or ())
    return tuple(s for s in seats if s != actor)


@dataclass(frozen=True, slots=True)
class TwelfthDoctorDemonstrateChoiceHandler:
    requires_round_responder: bool = False
    operation: str = TWELFTH_DOCTOR_DEMONSTRATE_OP
    handler_id: str = TWELFTH_DOCTOR_DEMONSTRATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("702.144", "707.10", "603.2")
    capability_dependencies: tuple[str, ...] = TWELFTH_DOCTOR_DEMONSTRATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_03_version",
        "player",
        "trigger_stack_ref",
        "original_stack_ref",
        "stage",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "choice.legal_values")
    mutation_path: tuple[str, ...] = ("TwelfthDoctorDemonstrateIntent",)
    replay_fixture: str = "twelfth-doctor-demonstrate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_63",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        stage = str(effect.get("stage") or "self_copy")
        trigger_ref = str(effect.get("trigger_stack_ref") or context.stack_ref)
        original_ref = str(effect.get("original_stack_ref") or "")
        saved = FrozenMap(
            {
                **dict(effect),
                "player": actor,
                "trigger_stack_ref": trigger_ref,
                "original_stack_ref": original_ref,
                "stage": stage,
            }
        )
        if stage == "self_copy":
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{TWELFTH_DOCTOR_NAME}: Copy this spell with demonstrate?",
                    choice=ScalarChoice(field_name="choice", legal_values=("copy", "decline")),
                    public_context=FrozenMap(
                        {
                            "stack": trigger_ref,
                            "original_stack_ref": original_ref,
                            "operation": TWELFTH_DOCTOR_DEMONSTRATE_OP,
                            "stage": "self_copy",
                        }
                    ),
                ),
                continuation_effect=saved,
            )
        if stage == "opponent_copy":
            opponents = _active_opponents(context.query, actor)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=saved,
                    auto_continue=AutoContinue(
                        reason="No opponent remains to copy the spell with demonstrate.",
                        intents=(
                            TwelfthDoctorDemonstrateIntent(
                                actor=actor,
                                trigger_stack_ref=trigger_ref,
                                original_stack_ref=original_ref,
                                copy_spell=True,
                                opponent_seat=None,
                            ),
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{TWELFTH_DOCTOR_NAME}: Choose an opponent to also copy this spell.",
                    choice=ScalarChoice(field_name="choice", legal_values=opponents),
                    public_context=FrozenMap(
                        {
                            "stack": trigger_ref,
                            "original_stack_ref": original_ref,
                            "operation": TWELFTH_DOCTOR_DEMONSTRATE_OP,
                            "stage": "opponent_copy",
                        }
                    ),
                ),
                continuation_effect=saved,
            )
        raise SemanticChoiceError(f"Unknown demonstrate stage: {stage!r}")

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        eff = continuation.effect
        actor = str(eff.get("player") or "")
        stage = str(eff.get("stage") or "self_copy")
        trigger_ref = str(eff.get("trigger_stack_ref") or continuation.stack_ref)
        original_ref = str(eff.get("original_stack_ref") or "")
        choice = response.get("choice")

        if stage == "self_copy":
            if choice == "decline":
                return SemanticChoiceCompletion(
                    intents=(
                        TwelfthDoctorDemonstrateIntent(
                            actor=actor,
                            trigger_stack_ref=trigger_ref,
                            original_stack_ref=original_ref,
                            copy_spell=False,
                            opponent_seat=None,
                        ),
                    )
                )
            if choice != "copy":
                raise SemanticChoiceError("Demonstrate choice must be 'copy' or 'decline'")
            next_effect = FrozenMap({**dict(eff), "stage": "opponent_copy"})
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if stage == "opponent_copy":
            opponents = _active_opponents(query, actor)
            if choice not in opponents:
                raise SemanticChoiceError(f"Invalid demonstrate opponent seat: {choice!r}")
            return SemanticChoiceCompletion(
                intents=(
                    TwelfthDoctorDemonstrateIntent(
                        actor=actor,
                        trigger_stack_ref=trigger_ref,
                        original_stack_ref=original_ref,
                        copy_spell=True,
                        opponent_seat=str(choice),
                    ),
                )
            )

        raise SemanticChoiceError(f"Unknown demonstrate stage: {stage!r}")


@dataclass(frozen=True, slots=True)
class ValeyardExtraVoteChoiceHandler:
    requires_round_responder: bool = False
    operation: str = VALEYARD_VOTE_OP
    handler_id: str = VALEYARD_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.38",)
    capability_dependencies: tuple[str, ...] = VALEYARD_VOTE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_03_version",
        "player",
        "bonus_votes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "choice.legal_values")
    mutation_path: tuple[str, ...] = ("ValeyardVoteApplyIntent",)
    replay_fixture: str = "valeyard-extra-vote"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_63",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        bonus = max(0, int(effect.get("bonus_votes", 1)))
        saved = FrozenMap({**dict(effect), "player": actor, "bonus_votes": bonus})
        if bonus == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=saved,
                auto_continue=AutoContinue(reason="No active The Valeyard grants additional votes."),
            )
        legal = tuple(str(i) for i in range(0, bonus + 1))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{VALEYARD_NAME}: Choose how many additional votes to cast (0-{bonus}).",
                choice=ScalarChoice(field_name="choice", legal_values=legal),
                public_context=FrozenMap(
                    {
                        "operation": VALEYARD_VOTE_OP,
                        "bonus_votes": bonus,
                    }
                ),
            ),
            continuation_effect=saved,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        bonus = max(0, int(continuation.effect.get("bonus_votes", 1)))
        raw = response.get("choice")
        if str(raw) not in {str(i) for i in range(0, bonus + 1)}:
            raise SemanticChoiceError(f"Additional vote count must be in 0..{bonus}")
        return SemanticChoiceCompletion()


P2_B3_03_CHOICE_HANDLERS = (
    TwelfthDoctorDemonstrateChoiceHandler(),
    ValeyardExtraVoteChoiceHandler(),
)
