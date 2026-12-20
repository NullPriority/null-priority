"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-255``
(``p2-b6-15``).

1. ``CaparoctiTapCostChoiceHandler`` — When Caparocti Sunborn attacks,
   optionally taps two untapped artifacts and/or creatures you control; if you
   do, prepends ``CAPAROCTI_DISCOVER_OP`` to discover 3.
2. ``CaparoctiDiscoverChoiceHandler`` — Resolves discover 3: chooses whether
   to cast the hit nonland card (MV <= 3) without paying its mana cost or put
   it into hand, putting the rest on the bottom in a random order.
3. ``CaseCrimsonPulseEtbChoiceHandler`` — Discards a card (if hand non-empty),
   then draws two cards.
4. ``CaseCrimsonPulseSolveChoiceHandler`` — Checks empty-hand solve condition
   at the beginning of the controller's end step.
5. ``CaseCrimsonPulseUpkeepChoiceHandler`` — When solved, discards hand and
   draws two cards at the beginning of the controller's upkeep.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_15_runtime import (
    CAPAROCTI_CAPABILITY,
    CAPAROCTI_DISCOVER_HANDLER_ID,
    CAPAROCTI_DISCOVER_OP,
    CAPAROCTI_DISCOVER_VALUE,
    CAPAROCTI_NAME,
    CAPAROCTI_OPTION_CAST,
    CAPAROCTI_OPTION_DECLINE,
    CAPAROCTI_OPTION_HAND,
    CAPAROCTI_TAP_COST_HANDLER_ID,
    CAPAROCTI_TAP_COST_OP,
    CASE_CRIMSON_PULSE_ETB_CAPABILITY,
    CASE_CRIMSON_PULSE_ETB_HANDLER_ID,
    CASE_CRIMSON_PULSE_ETB_OP,
    CASE_CRIMSON_PULSE_NAME,
    CASE_CRIMSON_PULSE_SOLVE_CAPABILITY,
    CASE_CRIMSON_PULSE_SOLVE_HANDLER_ID,
    CASE_CRIMSON_PULSE_SOLVE_OP,
    CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY,
    CASE_CRIMSON_PULSE_UPKEEP_HANDLER_ID,
    CASE_CRIMSON_PULSE_UPKEEP_OP,
    CaparoctiDiscoverIntent,
    CaparoctiTapCostIntent,
    CaseCrimsonPulseEtbIntent,
    CaseCrimsonPulseSolveIntent,
    CaseCrimsonPulseUpkeepIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    is_case_solved,
    legal_caparocti_tap_targets,
    legal_hand_card_refs,
    preview_discover_scan,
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


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response == CAPAROCTI_OPTION_DECLINE:
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for elem in response:
            if not isinstance(elem, str):
                raise SemanticChoiceError(f"Expected string ref in list, got {type(elem).__name__}")
            if elem != CAPAROCTI_OPTION_DECLINE:
                out.append(elem)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "tap_refs",
            "discard_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported ref selection response: {type(response).__name__}")


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "discover_action", "action", "value", "choice"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported scalar response: {type(response).__name__}")


@dataclass(frozen=True)
class CaparoctiTapCostChoiceHandler:
    handler_id: str = CAPAROCTI_TAP_COST_HANDLER_ID
    operation: str = CAPAROCTI_TAP_COST_OP
    capability: str = CAPAROCTI_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1m", "CR 603.5", "CR 701.21", "CR 701.55")
    capability_dependencies: tuple[str, ...] = (CAPAROCTI_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        candidates = legal_caparocti_tap_targets(host_or_query, controller)
        if len(candidates) < 2:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="fewer_than_two_untapped_artifacts_or_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CAPAROCTI_NAME}: You may tap two untapped artifacts and/or creatures you control to discover {CAPAROCTI_DISCOVER_VALUE}.",
            choice=ObjectChoice(
                field_name="tap_refs",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=0,
                maximum=2,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CAPAROCTI_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": CAPAROCTI_DISCOVER_VALUE,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query)),
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        refs = _extract_refs(response, "tap_refs")
        if len(refs) == 0:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        if len(refs) != 2 or len(set(refs)) != 2:
            raise SemanticChoiceError(f"{CAPAROCTI_NAME}: must tap either 0 (decline) or 2 distinct permanents.")
        legal = set(legal_caparocti_tap_targets(host_or_query, controller))
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(f"{CAPAROCTI_NAME}: illegal tap target {ref!r}.")
        discover_effect = FrozenMap(
            {
                "op": CAPAROCTI_DISCOVER_OP,
                "controller": controller,
                "source_ref": source_ref,
                "discover_value": CAPAROCTI_DISCOVER_VALUE,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                CaparoctiTapCostIntent(
                    actor=controller,
                    source_ref=source_ref,
                    tap_refs=refs,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(discover_effect,),
        )


@dataclass(frozen=True)
class CaparoctiDiscoverChoiceHandler:
    handler_id: str = CAPAROCTI_DISCOVER_HANDLER_ID
    operation: str = CAPAROCTI_DISCOVER_OP
    capability: str = CAPAROCTI_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.55",)
    capability_dependencies: tuple[str, ...] = (CAPAROCTI_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        discover_value = int(effect.get("discover_value") or CAPAROCTI_DISCOVER_VALUE)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hit_ref, missed_refs = preview_discover_scan(host_or_query, controller, discover_value)
        if hit_ref is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_discover_hit"),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "discover_value": discover_value,
                        "hit_ref": "",
                        "missed_refs": list(missed_refs),
                        "turn_sequence": turn_seq,
                    }
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CAPAROCTI_NAME}: Cast discovered card without paying its mana cost or put it into your hand?",
            choice=ScalarChoice(
                field_name="discover_action",
                legal_values=(CAPAROCTI_OPTION_CAST, CAPAROCTI_OPTION_HAND),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CAPAROCTI_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "missed_count": len(missed_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "missed_refs": list(missed_refs),
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        discover_value = int(effect.get("discover_value") or CAPAROCTI_DISCOVER_VALUE)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hit_ref = str(effect.get("hit_ref") or "") or None
        missed_raw = effect.get("missed_refs") or ()
        if isinstance(missed_raw, (list, tuple)):
            missed_refs = tuple(str(r) for r in missed_raw)
        else:
            missed_refs = ()
        if hit_ref is None:
            return SemanticChoiceCompletion(
                intents=(
                    CaparoctiDiscoverIntent(
                        actor=controller,
                        source_ref=source_ref,
                        hit_ref=None,
                        missed_refs=missed_refs,
                        action="none",
                        discover_value=discover_value,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        action = _extract_scalar(response, "discover_action")
        if action not in (CAPAROCTI_OPTION_CAST, CAPAROCTI_OPTION_HAND):
            raise SemanticChoiceError(f"{CAPAROCTI_NAME}: invalid discover action {action!r}.")
        return SemanticChoiceCompletion(
            intents=(
                CaparoctiDiscoverIntent(
                    actor=controller,
                    source_ref=source_ref,
                    hit_ref=hit_ref,
                    missed_refs=missed_refs,
                    action=action,
                    discover_value=discover_value,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseEtbChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_ETB_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_ETB_OP
    capability: str = CASE_CRIMSON_PULSE_ETB_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 603.6a", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_ETB_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_skip_discard"),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "turn_sequence": turn_seq,
                    }
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CASE_CRIMSON_PULSE_NAME}: Discard a card, then draw two cards.",
            choice=ObjectChoice(
                field_name="discard_ref",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CASE_CRIMSON_PULSE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoiceCompletion(
                intents=(
                    CaseCrimsonPulseEtbIntent(
                        actor=controller,
                        source_ref=source_ref,
                        discard_ref=None,
                        draw_count=2,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        refs = _extract_refs(response, "discard_ref")
        if len(refs) != 1 or refs[0] not in hand_refs:
            raise SemanticChoiceError(f"{CASE_CRIMSON_PULSE_NAME}: must discard one legal card from hand.")
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseEtbIntent(
                    actor=controller,
                    source_ref=source_ref,
                    discard_ref=refs[0],
                    draw_count=2,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseSolveChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_SOLVE_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_SOLVE_OP
    capability: str = CASE_CRIMSON_PULSE_SOLVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.4", "CR 719.3a", "CR 719.3b")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_SOLVE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="case_solve_no_choice"),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseSolveIntent(
                    actor=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseUpkeepChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_UPKEEP_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_UPKEEP_OP
    capability: str = CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 701.8", "CR 719.3c")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        case_card = _card_by_object_id_or_ref(host_or_query, source_ref)
        reason = "case_upkeep_no_choice" if is_case_solved(host_or_query, case_card) else "case_not_solved"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseUpkeepIntent(
                    actor=controller,
                    source_ref=source_ref,
                    draw_count=2,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_15_CHOICE_HANDLERS: tuple[Any, ...] = (
    CaparoctiTapCostChoiceHandler(),
    CaparoctiDiscoverChoiceHandler(),
    CaseCrimsonPulseEtbChoiceHandler(),
    CaseCrimsonPulseSolveChoiceHandler(),
    CaseCrimsonPulseUpkeepChoiceHandler(),
)
