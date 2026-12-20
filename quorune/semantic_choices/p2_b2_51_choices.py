"""Stage B semantic choice handler for P2 Batch 2 ``p2-sb-59`` (``p2-b2-51``).

1. ``GhostOfRamirezChoiceHandler`` — choose up to one target card in a graveyard
   that was discarded or put there from a library this turn to return to its
   owner's hand (CR 400.7 / 603.2 / 608.2c; Scryfall 2020-11-10 #2474).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_51_runtime import (
    GhostOfRamirezReturnIntent,
    RAMIREZ_DEPS,
    RAMIREZ_HANDLER_ID,
    RAMIREZ_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)

DECLINE_CHOICE = "decline"


@dataclass(frozen=True, slots=True)
class GhostOfRamirezChoiceHandler:
    operation: str = RAMIREZ_OP
    handler_id: str = RAMIREZ_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "510.2", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = RAMIREZ_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_51_version",
        "player",
        "_stack_ref",
        "_eligible_cards",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("GhostOfRamirezReturnIntent",)
    replay_fixture: str = "ghost-of-ramirez-depietro"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_59",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Ghost of Ramirez DePietro choice effect is malformed")
        raw_eligible = tuple(effect.get("_eligible_cards") or ())
        if not raw_eligible:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No card in a graveyard was discarded or put there from a library this turn.",
                ),
            )
        legal_refs = tuple(entry["ref"] for entry in raw_eligible) + (DECLINE_CHOICE,)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose up to one target card in a graveyard that was discarded or put "
                    "there from a library this turn to put into its owner's hand, or decline."
                ),
                choice=ScalarChoice(
                    "card",
                    legal_values=legal_refs,
                ),
                public_context=FrozenMap({"eligible_count": len(raw_eligible)}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        raw_eligible = tuple(effect.get("_eligible_cards") or ())
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Ghost of Ramirez DePietro continuation is invalid")
        chosen = response.get("card")
        if chosen == DECLINE_CHOICE:
            return SemanticChoiceCompletion(intents=())
        match = next(
            (entry for entry in raw_eligible if entry.get("ref") == chosen),
            None,
        )
        if match is None:
            raise SemanticChoiceError(
                f"Invalid Ghost of Ramirez DePietro choice: {chosen!r}"
            )
        intent = GhostOfRamirezReturnIntent(
            actor=player,
            stack_ref=stack_ref,
            card_ref=match["ref"],
            expected_logical_object_id=match["logical_object_id"],
            expected_owner=match["owner"],
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_51_CHOICE_HANDLERS: tuple[Any, ...] = (
    GhostOfRamirezChoiceHandler(),
)

__all__ = [
    "DECLINE_CHOICE",
    "GhostOfRamirezChoiceHandler",
    "P2_B2_51_CHOICE_HANDLERS",
]
