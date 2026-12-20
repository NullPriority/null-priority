"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-320``
(``p2-b7-20``).

1. ``SerpentOfYawningDepthsChoiceHandler`` — Static blocking restriction
   (CR 509.1b, CR 604.1, CR 611.3a): Krakens, Leviathans, Octopuses, and
   Serpents you control can't be blocked except by Krakens, Leviathans,
   Octopuses, and Serpents.
2. ``AgonizingRemorseChoiceHandler`` — Target opponent reveals their hand;
   you choose a nonland card from their hand or any card from their graveyard,
   exile that card, and lose 1 life.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_20_runtime import (
    AGONIZING_REMORSE_CAPABILITY,
    AGONIZING_REMORSE_HANDLER_ID,
    AGONIZING_REMORSE_LIFE_LOSS,
    AGONIZING_REMORSE_NAME,
    AGONIZING_REMORSE_OP,
    SERPENT_CAPABILITY,
    SERPENT_HANDLER_ID,
    SERPENT_NAME,
    SERPENT_OP,
    AgonizingRemorseIntent,
    SerpentOfYawningDepthsStaticIntent,
    agonizing_remorse_candidates,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class SerpentOfYawningDepthsChoiceHandler:
    handler_id: str = SERPENT_HANDLER_ID
    operation: str = SERPENT_OP
    capability: str = SERPENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1b",
        "CR 604.1",
        "CR 611.3a",
    )
    capability_dependencies: tuple[str, ...] = (SERPENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        intent = SerpentOfYawningDepthsStaticIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="serpent_of_yawning_depths_static_blocking_restriction"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{SERPENT_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class AgonizingRemorseChoiceHandler:
    handler_id: str = AGONIZING_REMORSE_HANDLER_ID
    operation: str = AGONIZING_REMORSE_OP
    capability: str = AGONIZING_REMORSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 119.3",
        "CR 406.1",
        "CR 701.10",
        "CR 701.16",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (AGONIZING_REMORSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_opponent = str(effect.get("target_opponent") or "")
        if not target_opponent:
            raise SemanticChoiceError(
                f"{AGONIZING_REMORSE_NAME} requires a target_opponent"
            )

        revealed_hand_refs, hand_nonland_refs, graveyard_refs, legal_refs = (
            agonizing_remorse_candidates(host_or_query, target_opponent)
        )

        if not legal_refs:
            intent = AgonizingRemorseIntent(
                controller=controller,
                source_ref=source_ref,
                target_opponent=target_opponent,
                chosen_ref=None,
                chosen_zone=None,
                revealed_hand_refs=revealed_hand_refs,
                life_loss=AGONIZING_REMORSE_LIFE_LOSS,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="agonizing_remorse_no_legal_card"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_opponent"] = target_opponent
        continuation["_revealed_hand_refs"] = revealed_hand_refs
        continuation["_hand_nonland_refs"] = hand_nonland_refs
        continuation["_graveyard_refs"] = graveyard_refs

        # The opponent reveals their hand publicly (CR 701.16).
        request = SemanticChoiceRequest(
            prompt=(
                f"{AGONIZING_REMORSE_NAME}: {target_opponent} reveals their hand. "
                "Choose a nonland card from their hand or a card from their graveyard "
                "to exile. You lose 1 life."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("hand", "graveyard"),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AGONIZING_REMORSE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_opponent": target_opponent,
                    "revealed_hand_refs": revealed_hand_refs,
                    "hand_nonland_refs": hand_nonland_refs,
                    "graveyard_refs": graveyard_refs,
                    "life_loss": AGONIZING_REMORSE_LIFE_LOSS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_opponent = str(effect.get("target_opponent") or "")
        chosen_ref = _extract_single_ref(response, "chosen_ref")
        if chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {AGONIZING_REMORSE_NAME}: {chosen_ref!r}"
            )
        hand_nonland_refs = set(effect.get("_hand_nonland_refs") or ())
        graveyard_refs = set(effect.get("_graveyard_refs") or ())
        if chosen_ref in hand_nonland_refs:
            chosen_zone = "hand"
        elif chosen_ref in graveyard_refs:
            chosen_zone = "graveyard"
        else:
            chosen_zone = None
        revealed_hand_refs = tuple(effect.get("_revealed_hand_refs") or ())
        return SemanticChoiceCompletion(
            intents=(
                AgonizingRemorseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_opponent=target_opponent,
                    chosen_ref=chosen_ref,
                    chosen_zone=chosen_zone,
                    revealed_hand_refs=revealed_hand_refs,
                    life_loss=AGONIZING_REMORSE_LIFE_LOSS,
                ),
            ),
        )


P2_B7_20_CHOICE_HANDLERS = (
    SerpentOfYawningDepthsChoiceHandler(),
    AgonizingRemorseChoiceHandler(),
)
