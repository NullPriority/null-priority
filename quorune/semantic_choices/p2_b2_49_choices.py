"""Stage B semantic choice handlers for P2 spoke ``p2-sb-58`` (``p2-b2-49``).

1. ``VeronicaAttackLootChoiceHandler`` — optional discard a card from controller's
   hand on Veronica's attack trigger ("you may discard a card. If you do, draw a card.").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_49_runtime import (
    VERONICA_ATTACK_DEPS,
    VERONICA_ATTACK_HANDLER_ID,
    VERONICA_ATTACK_OP,
    VERONICA_NAME,
    VeronicaAttackLootIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_hand_rows(query: Any, controller: str) -> list[Any]:
    rows = query.objects(zones=("hand",), controller=controller)
    return sorted(rows, key=lambda r: r.ref)


def _build_intent(effect: Mapping[str, Any], card_ref: str | None) -> VeronicaAttackLootIntent:
    return VeronicaAttackLootIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        card_ref=card_ref,
        reason=VERONICA_NAME,
    )


@dataclass(frozen=True, slots=True)
class VeronicaAttackLootChoiceHandler:
    requires_round_responder: bool = False
    operation: str = VERONICA_ATTACK_OP
    handler_id: str = VERONICA_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1a", "508.2a", "603.2", "608.2c", "701.8a", "701.9a")
    capability_dependencies: tuple[str, ...] = VERONICA_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_49_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("VeronicaAttackLootIntent",)
    replay_fixture: str = "veronica-dissident-scribe-attack-loot"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_58",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Veronica's controller chooses whether to discard a card")

        continuation = FrozenMap({
            "p2_b2_49_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
        })

        hand_rows = _legal_hand_rows(context.query, controller)
        if not hand_rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_intent(effect, None),),
                auto_continue=AutoContinue(reason="No cards in hand to discard"),
            )

        legal_refs = tuple(row.ref for row in hand_rows)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may discard a card. If you do, draw a card.",
                choice=ObjectChoice(
                    field_name="card",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, response: Any, continuation: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        controller = str(continuation["controller"])
        if context.actor != controller:
            raise SemanticChoiceError("Only Veronica's controller may respond to this discard choice")
        selected = tuple(str(r) for r in (getattr(response, "selected_refs", ()) or ()))
        if not selected:
            return SemanticChoiceCompletion(intents=(_build_intent(continuation, None),))
        if len(selected) != 1:
            raise SemanticChoiceError("Veronica allows discarding at most one card")
        legal_refs = {row.ref for row in _legal_hand_rows(context.query, controller)}
        chosen = selected[0]
        if chosen not in legal_refs:
            raise SemanticChoiceError(f"Card {chosen!r} is not in {controller}'s hand")
        return SemanticChoiceCompletion(intents=(_build_intent(continuation, chosen),))


P2_B2_49_CHOICE_HANDLERS = (
    VeronicaAttackLootChoiceHandler(),
)
