"""Semantic choice handlers for Blood Scrivener (empty-hand draw replacement)
and Rescue from the Underworld (target creature card in graveyard for delayed
upkeep reanimation with additional-cost sacrifice and self-exile).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.empty_hand_draw_replace_and_delayed_reanimate import (
    BLOOD_SCRIVENER_CAPABILITY,
    BLOOD_SCRIVENER_HANDLER_ID,
    BLOOD_SCRIVENER_NAME,
    BLOOD_SCRIVENER_OP,
    RESCUE_UNDERWORLD_CAPABILITY,
    RESCUE_UNDERWORLD_HANDLER_ID,
    RESCUE_UNDERWORLD_NAME,
    RESCUE_UNDERWORLD_OP,
    BloodScrivenerDrawIntent,
    RescueFromTheUnderworldIntent,
    active_blood_scrivener_refs,
    legal_graveyard_creature_targets,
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
# Blood Scrivener
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BloodScrivenerChoiceHandler:
    handler_id: str = BLOOD_SCRIVENER_HANDLER_ID
    operation: str = BLOOD_SCRIVENER_OP
    capability: str = BLOOD_SCRIVENER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.3",
        "CR 121.1",
        "CR 121.2",
        "CR 614.1a",
        "CR 614.5",
        "CR 616.1",
    )
    capability_dependencies: tuple[str, ...] = (BLOOD_SCRIVENER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        draw_count = int(effect.get("draw_count", 1) or 1)
        order_raw = effect.get("replacement_order") or ()
        replacement_order = tuple(str(x) for x in order_raw if x)

        active_refs = active_blood_scrivener_refs(
            host_or_query,
            controller,
            replacement_order=replacement_order,
        )
        continuation = FrozenMap(
            {
                "controller": controller,
                "source_ref": source_ref,
                "draw_count": draw_count,
                "replacement_order": replacement_order,
                "active_refs": active_refs,
            }
        )

        # If more than one Blood Scrivener applies and no explicit replacement
        # order was supplied, expose the first-to-apply choice per CR 616.1.
        if len(active_refs) > 1 and not replacement_order:
            request = SemanticChoiceRequest(
                prompt=f"{BLOOD_SCRIVENER_NAME}: choose which Blood Scrivener replacement applies first.",
                choice=ScalarChoice(
                    field_name="first_scrivener",
                    legal_values=active_refs,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "active_scriveners": active_refs,
                    }
                ),
                simultaneous_actors=(controller,) if controller else (),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=continuation,
                preparation_intents=(),
                auto_continue=None,
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(),
            auto_continue=AutoContinue(reason="blood_scrivener_draw_ready"),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any] | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        draw_count = int(continuation.get("draw_count", 1) or 1)
        active_refs = tuple(str(x) for x in (continuation.get("active_refs") or ()))
        order = tuple(str(x) for x in (continuation.get("replacement_order") or ()))

        if response and "first_scrivener" in response:
            first = _extract_str(response, "first_scrivener")
            if active_refs and first not in active_refs:
                raise SemanticChoiceError(
                    f"Illegal Blood Scrivener replacement choice: {first!r}"
                )
            order = (first,) + tuple(r for r in active_refs if r != first)

        intent = BloodScrivenerDrawIntent(
            controller=controller,
            source_ref=source_ref,
            draw_count=draw_count,
            replacement_order=order,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
            repeat_effect=None,
        )


# ---------------------------------------------------------------------------
# Rescue from the Underworld
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RescueFromTheUnderworldChoiceHandler:
    handler_id: str = RESCUE_UNDERWORLD_HANDLER_ID
    operation: str = RESCUE_UNDERWORLD_OP
    capability: str = RESCUE_UNDERWORLD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 400.7",
        "CR 503.1",
        "CR 601.2h",
        "CR 603.7",
        "CR 603.7c",
        "CR 608.2b",
        "CR 608.2c",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (RESCUE_UNDERWORLD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        sacrificed_ref = str(effect.get("sacrificed_ref") or "")
        sacrificed_zone = str(effect.get("sacrificed_zone") or "graveyard")
        sacrificed_is_token = bool(effect.get("sacrificed_is_token", False))
        sacrificed_logical_id = str(effect.get("sacrificed_logical_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_logical_id = str(effect.get("target_logical_id") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_seq_raw = effect.get("cast_turn_sequence")
        cast_turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        legal_targets = legal_graveyard_creature_targets(host_or_query, controller)

        if target_ref or target_illegal or not had_target:
            continuation = FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sacrificed_ref,
                    "sacrificed_zone": sacrificed_zone,
                    "sacrificed_is_token": sacrificed_is_token,
                    "sacrificed_logical_id": sacrificed_logical_id,
                    "target_ref": target_ref,
                    "target_logical_id": target_logical_id,
                    "had_target": had_target,
                    "target_illegal": target_illegal,
                    "cast_turn_sequence": cast_turn_seq,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(),
                auto_continue=AutoContinue(reason="rescue_underworld_target_preset"),
            )

        if not legal_targets:
            continuation = FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sacrificed_ref,
                    "sacrificed_zone": sacrificed_zone,
                    "sacrificed_is_token": sacrificed_is_token,
                    "sacrificed_logical_id": sacrificed_logical_id,
                    "target_ref": "",
                    "target_logical_id": "",
                    "had_target": False,
                    "target_illegal": False,
                    "cast_turn_sequence": cast_turn_seq,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(),
                auto_continue=AutoContinue(reason="rescue_underworld_no_legal_target"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{RESCUE_UNDERWORLD_NAME}: choose target creature card in your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sacrificed_ref,
                    "sacrificed_zone": sacrificed_zone,
                }
            ),
            simultaneous_actors=(controller,) if controller else (),
        )
        continuation = FrozenMap(
            {
                "controller": controller,
                "source_ref": source_ref,
                "sacrificed_ref": sacrificed_ref,
                "sacrificed_zone": sacrificed_zone,
                "sacrificed_is_token": sacrificed_is_token,
                "sacrificed_logical_id": sacrificed_logical_id,
                "legal_targets": legal_targets,
                "had_target": True,
                "target_illegal": False,
                "cast_turn_sequence": cast_turn_seq,
            }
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
        continuation: Mapping[str, Any],
        response: Mapping[str, Any] | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        sacrificed_ref = str(continuation.get("sacrificed_ref") or "")
        sacrificed_zone = str(continuation.get("sacrificed_zone") or "graveyard")
        sacrificed_is_token = bool(continuation.get("sacrificed_is_token", False))
        sacrificed_logical_id = str(continuation.get("sacrificed_logical_id") or "")
        had_target = bool(continuation.get("had_target", True))
        target_illegal = bool(continuation.get("target_illegal", False))
        target_ref = str(continuation.get("target_ref") or "")
        target_logical_id = str(continuation.get("target_logical_id") or "")
        cast_turn_raw = continuation.get("cast_turn_sequence")
        cast_turn_seq = (
            int(cast_turn_raw)
            if isinstance(cast_turn_raw, int) and not isinstance(cast_turn_raw, bool)
            else None
        )

        if response and not target_ref:
            legal_targets = tuple(str(x) for x in (continuation.get("legal_targets") or ()))
            chosen = _extract_single_ref(response, "target_ref")
            if legal_targets and chosen not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal Rescue from the Underworld target choice: {chosen!r}"
                )
            target_ref = chosen

        intent = RescueFromTheUnderworldIntent(
            controller=controller,
            source_ref=source_ref,
            sacrificed_ref=sacrificed_ref,
            sacrificed_zone=sacrificed_zone,
            sacrificed_is_token=sacrificed_is_token,
            sacrificed_logical_id=sacrificed_logical_id,
            target_ref=target_ref,
            target_logical_id=target_logical_id,
            had_target=had_target,
            target_illegal=target_illegal,
            cast_turn_sequence=cast_turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
            repeat_effect=None,
        )


def register_empty_hand_draw_replace_and_delayed_reanimate_choices(registry: Any) -> None:
    """Register both choice handlers on the given SemanticChoiceRegistry."""
    registry.register(BloodScrivenerChoiceHandler())
    registry.register(RescueFromTheUnderworldChoiceHandler())
