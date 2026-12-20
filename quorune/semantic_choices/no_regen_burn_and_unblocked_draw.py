"""Semantic choice handlers for Incinerate (any target, 3 damage, no
regeneration this turn) and Ophidian (optional draw on unblocked attack;
if drawn, assigns no combat damage this turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.no_regen_burn_and_unblocked_draw import (
    INCINERATE_CAPABILITY,
    INCINERATE_HANDLER_ID,
    INCINERATE_NAME,
    INCINERATE_OP,
    OPHIDIAN_CAPABILITY,
    OPHIDIAN_HANDLER_ID,
    OPHIDIAN_NAME,
    OPHIDIAN_OP,
    IncinerateIntent,
    OphidianIntent,
    classify_any_target,
    legal_any_target_refs,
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
# Incinerate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IncinerateChoiceHandler:
    handler_id: str = INCINERATE_HANDLER_ID
    operation: str = INCINERATE_OP
    capability: str = INCINERATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3",
        "CR 608.2b",
        "CR 701.15",
    )
    capability_dependencies: tuple[str, ...] = (INCINERATE_CAPABILITY,)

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
        prevented = int(effect.get("prevented_damage", 0) or 0)
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if target_ref or target_illegal or not had_target:
            target_kind = classify_any_target(host_or_query, target_ref) if target_ref else ""
            if target_ref and not target_kind:
                target_illegal = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="incinerate_target_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IncinerateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        had_target=had_target,
                        target_illegal=target_illegal,
                        prevented_damage=prevented,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_refs = legal_any_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="incinerate_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    IncinerateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        target_kind="",
                        had_target=False,
                        target_illegal=True,
                        prevented_damage=prevented,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "op": INCINERATE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "prevented_damage": prevented,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=f"{INCINERATE_NAME}: Choose any target to deal 3 damage to.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield", "players"),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "choose_target",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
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
        legal_refs = tuple(continuation_effect.get("legal_refs") or ())
        prevented = int(continuation_effect.get("prevented_damage", 0) or 0)
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{INCINERATE_NAME}: illegal target_ref {chosen!r}"
            )
        target_kind = classify_any_target(host_or_query, chosen)
        target_illegal = not bool(target_kind)
        return SemanticChoiceCompletion(
            intents=(
                IncinerateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen,
                    target_kind=target_kind,
                    had_target=True,
                    target_illegal=target_illegal,
                    prevented_damage=prevented,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Ophidian
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OphidianChoiceHandler:
    handler_id: str = OPHIDIAN_HANDLER_ID
    operation: str = OPHIDIAN_OP
    capability: str = OPHIDIAN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 509.1h",
        "CR 510.1a",
        "CR 603.2",
        "CR 603.12",
    )
    capability_dependencies: tuple[str, ...] = (OPHIDIAN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or "")
        step = str(effect.get("step") or "")
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if "draw_card" in effect and isinstance(effect.get("draw_card"), bool):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="ophidian_choice_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    OphidianIntent(
                        controller=controller,
                        source_ref=source_ref,
                        draw_card=bool(effect["draw_card"]),
                        turn_sequence=turn_seq,
                        phase=phase,
                        step=step,
                    ),
                ),
            )

        continuation = {
            "op": OPHIDIAN_OP,
            "controller": controller,
            "source_ref": source_ref,
            "turn_sequence": turn_seq,
            "phase": phase,
            "step": step,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{OPHIDIAN_NAME}: You may draw a card. If you do, this creature "
                "assigns no combat damage this turn."
            ),
            choice=ScalarChoice(
                field_name="draw_card",
                legal_values=("yes", "no"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "optional_draw",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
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
        phase = str(continuation_effect.get("phase") or "")
        step = str(continuation_effect.get("step") or "")
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        if isinstance(response, Mapping) and isinstance(response.get("draw_card"), bool):
            draw_card = response["draw_card"]
        else:
            raw = _extract_str(response, "draw_card").lower()
            if raw not in {"yes", "no"}:
                raise SemanticChoiceError(
                    f"{OPHIDIAN_NAME}: expected 'yes' or 'no' for draw_card, got {raw!r}"
                )
            draw_card = raw == "yes"
        return SemanticChoiceCompletion(
            intents=(
                OphidianIntent(
                    controller=controller,
                    source_ref=source_ref,
                    draw_card=draw_card,
                    turn_sequence=turn_seq,
                    phase=phase,
                    step=step,
                ),
            ),
        )


NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS: tuple[Any, ...] = (
    IncinerateChoiceHandler(),
    OphidianChoiceHandler(),
)


def register_no_regen_burn_and_unblocked_draw_choices(registry: Any) -> None:
    """Register Incinerate and Ophidian choice handlers."""
    for handler in NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "IncinerateChoiceHandler",
    "NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS",
    "OphidianChoiceHandler",
    "register_no_regen_burn_and_unblocked_draw_choices",
)
