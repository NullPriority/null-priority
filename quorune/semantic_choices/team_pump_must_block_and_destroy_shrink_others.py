"""Semantic choice handlers for Predatory Rampage (no choice required; team
+3/+3 and opponents must block if able) and Public Execution (target creature
an opponent controls; destroy it and shrink that player's other creatures -2/-0).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.team_pump_must_block_and_destroy_shrink_others import (
    PREDATORY_RAMPAGE_CAPABILITY,
    PREDATORY_RAMPAGE_HANDLER_ID,
    PREDATORY_RAMPAGE_OP,
    PUBLIC_EXECUTION_CAPABILITY,
    PUBLIC_EXECUTION_HANDLER_ID,
    PUBLIC_EXECUTION_NAME,
    PUBLIC_EXECUTION_OP,
    PredatoryRampageIntent,
    PublicExecutionIntent,
    is_legal_public_execution_target,
    legal_opponent_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _optional_turn_sequence(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


# ---------------------------------------------------------------------------
# Predatory Rampage
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PredatoryRampageChoiceHandler:
    handler_id: str = PREDATORY_RAMPAGE_HANDLER_ID
    operation: str = PREDATORY_RAMPAGE_OP
    capability: str = PREDATORY_RAMPAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1a",
        "CR 509.1b",
        "CR 509.1c",
        "CR 509.1d",
        "CR 514.2",
        "CR 611.2c",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (PREDATORY_RAMPAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        del host_or_query
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _optional_turn_sequence(effect.get("turn_sequence"))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="predatory_rampage_no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                PredatoryRampageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, request, response
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq = _optional_turn_sequence(continuation_effect.get("turn_sequence"))
        return SemanticChoiceCompletion(
            intents=(
                PredatoryRampageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Public Execution
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PublicExecutionChoiceHandler:
    handler_id: str = PUBLIC_EXECUTION_HANDLER_ID
    operation: str = PUBLIC_EXECUTION_OP
    capability: str = PUBLIC_EXECUTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 514.2",
        "CR 608.2b",
        "CR 611.2c",
        "CR 613.4c",
        "CR 701.7a",
        "CR 701.7b",
        "CR 702.12b",
    )
    capability_dependencies: tuple[str, ...] = (PUBLIC_EXECUTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_seq = _optional_turn_sequence(effect.get("turn_sequence"))

        # No target bound yet: prompt controller for target creature an opponent controls.
        if not target_ref:
            legal_refs = legal_opponent_creature_refs(host_or_query, controller)
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="public_execution_no_legal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        PublicExecutionIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            had_target=False,
                            target_illegal=True,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            continuation = {
                "op": PUBLIC_EXECUTION_OP,
                "controller": controller,
                "source_ref": source_ref,
                "legal_refs": legal_refs,
                "turn_sequence": turn_seq,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{PUBLIC_EXECUTION_NAME}: Choose target creature an opponent "
                    "controls to destroy."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_target_creature",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Target bound: re-check legality at resolution (Ruling 2012-07-01, CR 608.2b).
        if target_illegal or not is_legal_public_execution_target(
            host_or_query, controller, target_ref
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="public_execution_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    PublicExecutionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        had_target=had_target,
                        target_illegal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="public_execution_target_bound"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                PublicExecutionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    had_target=had_target,
                    target_illegal=False,
                    turn_sequence=turn_seq,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, request
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_seq = _optional_turn_sequence(continuation_effect.get("turn_sequence"))
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        chosen_ref = _extract_single_ref(response, "target_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{PUBLIC_EXECUTION_NAME}: illegal target creature ref {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PublicExecutionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen_ref,
                    had_target=True,
                    target_illegal=False,
                    turn_sequence=turn_seq,
                ),
            ),
        )


TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS: tuple[Any, ...] = (
    PredatoryRampageChoiceHandler(),
    PublicExecutionChoiceHandler(),
)


def register_team_pump_must_block_and_destroy_shrink_others_choices(
    registry: Any,
) -> None:
    """Register Predatory Rampage and Public Execution choice handlers."""
    for handler in TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "PredatoryRampageChoiceHandler",
    "PublicExecutionChoiceHandler",
    "TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS",
    "register_team_pump_must_block_and_destroy_shrink_others_choices",
)
