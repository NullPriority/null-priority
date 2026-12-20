"""Semantic choice handlers for Unexpected Results (shuffle library, reveal
top card, cast nonland without paying mana cost or put land onto battlefield
and return Unexpected Results to owner's hand) and Destroy the Evidence
(destroy target land, its controller mills until revealing a land card).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from ..semantic_runtime.shuffle_top_free_cast_and_land_destroy_mill import (
    DESTROY_THE_EVIDENCE_CAPABILITY,
    DESTROY_THE_EVIDENCE_HANDLER_ID,
    DESTROY_THE_EVIDENCE_NAME,
    DESTROY_THE_EVIDENCE_OP,
    DestroyTheEvidenceIntent,
    UNEXPECTED_RESULTS_CAPABILITY,
    UNEXPECTED_RESULTS_HANDLER_ID,
    UNEXPECTED_RESULTS_NAME,
    UNEXPECTED_RESULTS_OP,
    UnexpectedResultsIntent,
    card_has_x_in_mana_cost,
    is_land_card,
    is_legal_target_land,
    legal_target_land_refs,
    top_library_card_for,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


# ---------------------------------------------------------------------------
# Unexpected Results
# ---------------------------------------------------------------------------


def _parse_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    return int(value)


def _parse_additional_costs(value: Any) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(v) for v in value if str(v))


@dataclass(frozen=True)
class UnexpectedResultsChoiceHandler:
    handler_id: str = UNEXPECTED_RESULTS_HANDLER_ID
    operation: str = UNEXPECTED_RESULTS_OP
    capability: str = UNEXPECTED_RESULTS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3b",
        "CR 118.9",
        "CR 118.9a",
        "CR 118.9d",
        "CR 305.4",
        "CR 401.2",
        "CR 608.2g",
        "CR 608.2n",
        "CR 701.16",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (UNEXPECTED_RESULTS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        already_shuffled = bool(effect.get("already_shuffled", False))
        shuffle_seed = str(effect.get("shuffle_seed") or "")
        timing_ok = bool(effect.get("timing_ok", True))
        has_legal_targets = bool(effect.get("has_legal_targets", True))
        mandatory_additional_costs_paid = bool(
            effect.get("mandatory_additional_costs_paid", True)
        )
        additional_costs = _parse_additional_costs(effect.get("additional_costs"))
        alternative_cost = str(effect.get("alternative_cost") or "")
        chosen_x = _parse_optional_int(effect.get("chosen_x"))
        turn_seq = _parse_optional_int(effect.get("turn_sequence"))

        if alternative_cost:
            raise SemanticChoiceError(
                f"{UNEXPECTED_RESULTS_NAME}: alternative costs such as "
                f"{alternative_cost!r} cannot be paid when casting without paying mana cost"
            )

        revealed_ref = str(effect.get("revealed_card_ref") or "")
        revealed_card = _card_by_ref(host_or_query, revealed_ref) if revealed_ref else None
        if revealed_card is None:
            revealed_card = top_library_card_for(host_or_query, controller)
            if revealed_card is not None:
                revealed_ref = str(getattr(revealed_card, "ref", "") or "")

        if revealed_card is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="unexpected_results_empty_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    UnexpectedResultsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        revealed_card_ref="",
                        decision="empty_library",
                        already_shuffled=already_shuffled,
                        shuffle_seed=shuffle_seed,
                        timing_ok=timing_ok,
                        has_legal_targets=has_legal_targets,
                        mandatory_additional_costs_paid=mandatory_additional_costs_paid,
                        additional_costs=additional_costs,
                        chosen_x=chosen_x,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        revealed_is_land = is_land_card(host_or_query, revealed_card)
        has_x = (not revealed_is_land) and card_has_x_in_mana_cost(
            host_or_query, revealed_card
        )
        if has_x and chosen_x is not None and chosen_x != 0:
            raise SemanticChoiceError(
                f"{UNEXPECTED_RESULTS_NAME}: must choose 0 for {{X}} when casting "
                "without paying its mana cost"
            )

        castable = (
            (not revealed_is_land)
            and timing_ok
            and has_legal_targets
            and mandatory_additional_costs_paid
        )

        # Explicit decision supplied.
        if "decision" in effect and effect.get("decision") is not None:
            decision = str(effect.get("decision") or "")
            if revealed_is_land:
                legal_values = ("put_onto_battlefield", "decline")
            else:
                legal_values = ("cast", "leave_on_top") if castable else ("leave_on_top",)
            if decision not in legal_values:
                raise SemanticChoiceError(
                    f"{UNEXPECTED_RESULTS_NAME}: illegal decision {decision!r} "
                    f"(expected one of {legal_values})"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="unexpected_results_explicit_decision"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    UnexpectedResultsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        revealed_card_ref=revealed_ref,
                        decision=decision,
                        already_shuffled=already_shuffled,
                        shuffle_seed=shuffle_seed,
                        timing_ok=timing_ok,
                        has_legal_targets=has_legal_targets,
                        mandatory_additional_costs_paid=mandatory_additional_costs_paid,
                        additional_costs=additional_costs,
                        chosen_x=0 if has_x else chosen_x,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        # Nonland that cannot be cast (no legal targets, timing restriction, or
        # unpaid mandatory additional cost) remains on top of library.
        if not revealed_is_land and not castable:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="unexpected_results_cannot_cast_revealed_card"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    UnexpectedResultsIntent(
                        controller=controller,
                        source_ref=source_ref,
                        revealed_card_ref=revealed_ref,
                        decision="leave_on_top",
                        already_shuffled=already_shuffled,
                        shuffle_seed=shuffle_seed,
                        timing_ok=timing_ok,
                        has_legal_targets=has_legal_targets,
                        mandatory_additional_costs_paid=mandatory_additional_costs_paid,
                        additional_costs=additional_costs,
                        chosen_x=0 if has_x else chosen_x,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if revealed_is_land:
            legal_values = ("put_onto_battlefield", "decline")
            phase = "land_decision"
            prompt = (
                f"{UNEXPECTED_RESULTS_NAME}: Revealed land {revealed_ref}. "
                "Put it onto the battlefield and return Unexpected Results to your hand?"
            )
        else:
            legal_values = ("cast", "leave_on_top")
            phase = "nonland_decision"
            prompt = (
                f"{UNEXPECTED_RESULTS_NAME}: Revealed nonland {revealed_ref}. "
                "Cast it without paying its mana cost?"
            )

        continuation = {
            "op": UNEXPECTED_RESULTS_OP,
            "phase": phase,
            "controller": controller,
            "source_ref": source_ref,
            "revealed_card_ref": revealed_ref,
            "revealed_is_land": revealed_is_land,
            "legal_values": legal_values,
            "already_shuffled": already_shuffled,
            "shuffle_seed": shuffle_seed,
            "timing_ok": timing_ok,
            "has_legal_targets": has_legal_targets,
            "mandatory_additional_costs_paid": mandatory_additional_costs_paid,
            "additional_costs": additional_costs,
            "has_x": has_x,
            "chosen_x": 0 if has_x else chosen_x,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ScalarChoice(
                field_name="decision",
                legal_values=legal_values,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "revealed_card_ref": revealed_ref,
                    "revealed_is_land": revealed_is_land,
                    "phase": phase,
                    "ignores_type_timing": not revealed_is_land,
                    "forced_x_value": 0 if has_x else None,
                    "alternative_costs_allowed": False,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        legal_values = tuple(
            str(v) for v in (continuation_effect.get("legal_values") or ()) if str(v)
        )
        decision = _extract_str(response, "decision", "value", "choice")
        if decision not in legal_values:
            raise SemanticChoiceError(
                f"{UNEXPECTED_RESULTS_NAME}: illegal decision {decision!r} "
                f"(expected one of {legal_values})"
            )
        has_x = bool(continuation_effect.get("has_x", False))
        chosen_x = _parse_optional_int(continuation_effect.get("chosen_x"))
        if has_x:
            chosen_x = 0
        return SemanticChoiceCompletion(
            intents=(
                UnexpectedResultsIntent(
                    controller=str(continuation_effect.get("controller") or ""),
                    source_ref=str(continuation_effect.get("source_ref") or ""),
                    revealed_card_ref=str(
                        continuation_effect.get("revealed_card_ref") or ""
                    ),
                    decision=decision,
                    already_shuffled=bool(
                        continuation_effect.get("already_shuffled", False)
                    ),
                    shuffle_seed=str(continuation_effect.get("shuffle_seed") or ""),
                    timing_ok=bool(continuation_effect.get("timing_ok", True)),
                    has_legal_targets=bool(
                        continuation_effect.get("has_legal_targets", True)
                    ),
                    mandatory_additional_costs_paid=bool(
                        continuation_effect.get("mandatory_additional_costs_paid", True)
                    ),
                    additional_costs=_parse_additional_costs(
                        continuation_effect.get("additional_costs")
                    ),
                    chosen_x=chosen_x,
                    turn_sequence=_parse_optional_int(
                        continuation_effect.get("turn_sequence")
                    ),
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Destroy the Evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DestroyTheEvidenceChoiceHandler:
    handler_id: str = DESTROY_THE_EVIDENCE_HANDLER_ID
    operation: str = DESTROY_THE_EVIDENCE_OP
    capability: str = DESTROY_THE_EVIDENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
        "CR 608.2h",
        "CR 701.7",
        "CR 701.13",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DESTROY_THE_EVIDENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_land_ref = str(effect.get("target_land_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        if not target_land_ref:
            legal_lands = legal_target_land_refs(host_or_query, controller)
            if not legal_lands:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="destroy_the_evidence_no_legal_land"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        DestroyTheEvidenceIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_land_ref="",
                            had_target=False,
                            target_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": DESTROY_THE_EVIDENCE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "legal_refs": legal_lands,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{DESTROY_THE_EVIDENCE_NAME}: Choose target land to destroy."
                ),
                choice=ObjectChoice(
                    field_name="target_land_ref",
                    legal_refs=legal_lands,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_target_land",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        target_card = _card_by_ref(host_or_query, target_land_ref)
        if target_illegal or not is_legal_target_land(
            host_or_query, controller, target_card
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="destroy_the_evidence_target_illegal"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DestroyTheEvidenceIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_land_ref=target_land_ref,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="destroy_the_evidence_target_bound"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                DestroyTheEvidenceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_land_ref=target_land_ref,
                    had_target=had_target,
                    target_illegal=False,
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
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        chosen_ref = _extract_single_ref(response, "target_land_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{DESTROY_THE_EVIDENCE_NAME}: illegal target land {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DestroyTheEvidenceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_land_ref=chosen_ref,
                    had_target=True,
                    target_illegal=False,
                ),
            ),
        )


SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS: tuple[Any, ...] = (
    UnexpectedResultsChoiceHandler(),
    DestroyTheEvidenceChoiceHandler(),
)


def register_shuffle_top_free_cast_and_land_destroy_mill_choices(
    registry: Any,
) -> None:
    """Register Unexpected Results and Destroy the Evidence choice handlers."""
    for handler in SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "DestroyTheEvidenceChoiceHandler",
    "SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS",
    "UnexpectedResultsChoiceHandler",
    "register_shuffle_top_free_cast_and_land_destroy_mill_choices",
)
