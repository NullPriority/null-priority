"""Semantic choice handlers for Vampire Lacerator (auto-continue upkeep
trigger checked only at resolution) and Gruul Ragebeast (non-optional target
selection for an opponent's creature to fight, or removed from stack if none
are legal).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.upkeep_life_threshold_loss_and_etb_creature_fight import (
    GRUUL_RAGEBEAST_CAPABILITY,
    GRUUL_RAGEBEAST_HANDLER_ID,
    GRUUL_RAGEBEAST_NAME,
    GRUUL_RAGEBEAST_OP,
    GruulRagebeastFightIntent,
    VAMPIRE_LACERATOR_CAPABILITY,
    VAMPIRE_LACERATOR_HANDLER_ID,
    VAMPIRE_LACERATOR_NAME,
    VAMPIRE_LACERATOR_OP,
    VampireLaceratorUpkeepIntent,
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


def _extract_turn_sequence(effect: Mapping[str, Any]) -> int | None:
    raw = effect.get("turn_sequence")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


@dataclass(frozen=True)
class VampireLaceratorChoiceHandler:
    handler_id: str = VAMPIRE_LACERATOR_HANDLER_ID
    operation: str = VAMPIRE_LACERATOR_OP
    capability: str = VAMPIRE_LACERATOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 503.1",
        "CR 603.2",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (VAMPIRE_LACERATOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{VAMPIRE_LACERATOR_NAME}: missing controller")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _extract_turn_sequence(effect)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="vampire_lacerator_upkeep_trigger"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                VampireLaceratorUpkeepIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(),
            repeat_effect=False,
        )


@dataclass(frozen=True)
class GruulRagebeastChoiceHandler:
    handler_id: str = GRUUL_RAGEBEAST_HANDLER_ID
    operation: str = GRUUL_RAGEBEAST_OP
    capability: str = GRUUL_RAGEBEAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1d",
        "CR 120.3",
        "CR 603.2",
        "CR 603.3b",
        "CR 603.3d",
        "CR 608.2b",
        "CR 701.14a",
        "CR 701.14b",
    )
    capability_dependencies: tuple[str, ...] = (GRUUL_RAGEBEAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{GRUUL_RAGEBEAST_NAME}: missing controller")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        entering_ref = str(
            effect.get("entering_creature_ref") or source_ref or ""
        )
        turn_seq = _extract_turn_sequence(effect)
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        removed_from_stack = bool(effect.get("removed_from_stack", False))

        if removed_from_stack or not had_target:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="gruul_ragebeast_removed_from_stack"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    GruulRagebeastFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        entering_creature_ref=entering_ref,
                        target_ref="",
                        had_target=False,
                        removed_from_stack=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="gruul_ragebeast_target_prebound"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    GruulRagebeastFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        entering_creature_ref=entering_ref,
                        target_ref=target_ref,
                        had_target=True,
                        removed_from_stack=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_refs = legal_opponent_creature_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="gruul_ragebeast_no_legal_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    GruulRagebeastFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        entering_creature_ref=entering_ref,
                        target_ref="",
                        had_target=False,
                        removed_from_stack=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = FrozenMap(
            {
                "op": GRUUL_RAGEBEAST_OP,
                "controller": controller,
                "source_ref": source_ref,
                "entering_creature_ref": entering_ref,
                "legal_refs": legal_refs,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GRUUL_RAGEBEAST_NAME}: Choose target creature an opponent "
                "controls to fight."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "entering_creature_ref": entering_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        entering_ref = str(continuation_effect.get("entering_creature_ref") or source_ref)
        legal_refs = tuple(str(r) for r in (continuation_effect.get("legal_refs") or ()))
        turn_seq = _extract_turn_sequence(continuation_effect)

        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{GRUUL_RAGEBEAST_NAME}: invalid target_ref {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                GruulRagebeastFightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    entering_creature_ref=entering_ref,
                    target_ref=chosen,
                    had_target=True,
                    removed_from_stack=False,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS: tuple[Any, ...] = (
    VampireLaceratorChoiceHandler(),
    GruulRagebeastChoiceHandler(),
)
