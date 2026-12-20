"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-17`` (``p2-sb-77``).

1. ``SummonsOfSarumanCastChoiceHandler`` — optional choice for the controller to
   cast one instant or sorcery card with mana value X or less from among the cards
   milled by Summons of Saruman without paying its mana cost.
   Auto-continues when no eligible milled cards remain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_17_runtime import (
    SUMMONS_CAST_CHOICE_OP,
    SUMMONS_CAST_HANDLER_ID,
    SUMMONS_DEPS,
    SUMMONS_NAME,
    SummonsOfSarumanCastChoiceIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Mapping[str, Any], field_name: str = "selected_ref") -> str | None:
    raw = response.get(field_name)
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        if not raw:
            return None
        if len(raw) != 1 or not isinstance(raw[0], str) or not raw[0]:
            raise SemanticChoiceError(f"Expected 0 or 1 card ref for {field_name!r}, got {raw!r}")
        return raw[0]
    if isinstance(raw, str):
        return raw or None
    raise SemanticChoiceError(f"Expected string, list, or None for {field_name!r}, got {raw!r}")


@dataclass(frozen=True, slots=True)
class SummonsOfSarumanCastChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SUMMONS_CAST_CHOICE_OP
    handler_id: str = SUMMONS_CAST_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.47", "701.13", "118.9", "608.2")
    capability_dependencies: tuple[str, ...] = SUMMONS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_17_version",
        "controller",
        "stack_ref",
        "x_value",
        "eligible_cast_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SummonsOfSarumanCastChoiceIntent",)
    replay_fixture: str = "summons-of-saruman-free-cast-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_77",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller may choose a milled spell to cast")

        x_value = int(effect.get("x_value", 0))
        eligible = tuple(str(ref) for ref in (effect.get("eligible_cast_refs") or ()) if ref)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)

        cont = FrozenMap({
            "p2_b3_17_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "x_value": x_value,
            "eligible_cast_refs": eligible,
        })

        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{SUMMONS_NAME}: no eligible instant or sorcery with mana value {x_value} or less was milled.",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SUMMONS_NAME}: You may cast an instant or sorcery spell with mana value "
                f"{x_value} or less from among the milled cards without paying its mana cost."
            ),
            choice=ObjectChoice(
                field_name="selected_ref",
                legal_refs=eligible,
                zones=("graveyard", "exile"),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap({
                "source": SUMMONS_NAME,
                "stack_ref": stack_ref,
                "x_value": x_value,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation["controller"])
        stack_ref = str(continuation["stack_ref"])
        x_value = int(continuation["x_value"])
        eligible = tuple(str(ref) for ref in (continuation.get("eligible_cast_refs") or ()) if ref)
        selected_ref = _extract_optional_ref(response, "selected_ref")
        if selected_ref is not None and selected_ref not in eligible:
            raise SemanticChoiceError(
                f"{selected_ref!r} is not an eligible card milled by {SUMMONS_NAME}"
            )
        intent = SummonsOfSarumanCastChoiceIntent(
            actor=controller,
            stack_ref=stack_ref,
            selected_ref=selected_ref,
            x_value=x_value,
            candidate_refs=eligible,
            reason=SUMMONS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_17_CHOICE_HANDLERS: tuple[Any, ...] = (
    SummonsOfSarumanCastChoiceHandler(),
)
