"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-237``
(``p2-b5-57``).

1. ``VengefulVillagersChoiceHandler`` — Attack trigger choosing target creature
   an opponent controls; taps it and prepends the optional sacrifice step.
2. ``VengefulVillagersSacChoiceHandler`` — Optional sacrifice of an artifact or
   creature; if sacrificed, puts a stun counter on the chosen creature.
3. ``WaterbendersRestorationChoiceHandler`` — Chooses ``X`` target creatures you
   control to exile simultaneously, returning those cards to the battlefield
   under their owner's control at the beginning of the next end step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_57_runtime import (
    VENGEFUL_VILLAGERS_CAPABILITY,
    VENGEFUL_VILLAGERS_HANDLER_ID,
    VENGEFUL_VILLAGERS_NAME,
    VENGEFUL_VILLAGERS_OP,
    VENGEFUL_VILLAGERS_SAC_HANDLER_ID,
    VENGEFUL_VILLAGERS_SAC_OP,
    VILLAGERS_OPTION_DECLINE,
    WATERBENDERS_RESTORATION_CAPABILITY,
    WATERBENDERS_RESTORATION_HANDLER_ID,
    WATERBENDERS_RESTORATION_NAME,
    WATERBENDERS_RESTORATION_OP,
    VengefulVillagersSacStunIntent,
    VengefulVillagersTapIntent,
    WaterbendersRestorationExileIntent,
    _current_turn_sequence,
    legal_opponent_creatures,
    legal_own_creatures,
    legal_sac_artifacts_or_creatures,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "sacrifice_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Target list must contain only strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "creature_refs",
            "refs",
            "value",
            "choice",
            "targets",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class VengefulVillagersChoiceHandler:
    handler_id: str = VENGEFUL_VILLAGERS_HANDLER_ID
    operation: str = VENGEFUL_VILLAGERS_OP
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1m", "CR 603.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (VENGEFUL_VILLAGERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{VENGEFUL_VILLAGERS_NAME}: Choose target creature an opponent controls to tap.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_VILLAGERS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {VENGEFUL_VILLAGERS_NAME}: {target_ref}"
            )
        tap_intent = VengefulVillagersTapIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        sac_effect = FrozenMap(
            {
                "op": VENGEFUL_VILLAGERS_SAC_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(intents=(tap_intent,), prepend_effects=(sac_effect,))


@dataclass(frozen=True)
class VengefulVillagersSacChoiceHandler:
    handler_id: str = VENGEFUL_VILLAGERS_SAC_HANDLER_ID
    operation: str = VENGEFUL_VILLAGERS_SAC_OP
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2b", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (VENGEFUL_VILLAGERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        candidates = legal_sac_artifacts_or_creatures(host_or_query, controller)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_artifact_or_creature_to_sacrifice"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{VENGEFUL_VILLAGERS_NAME}: You may sacrifice an artifact or creature "
                "to put a stun counter on the chosen creature."
            ),
            choice=ScalarChoice(
                field_name="sacrifice_ref",
                legal_values=(VILLAGERS_OPTION_DECLINE, *candidates),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_VILLAGERS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        target_ref = str(effect.get("target_ref") or "")
        raw_choice = _extract_single_ref(response, "sacrifice_ref")
        if raw_choice == VILLAGERS_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    VengefulVillagersSacStunIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        sacrifice_ref="",
                    ),
                )
            )
        legal = set(legal_sac_artifacts_or_creatures(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {VENGEFUL_VILLAGERS_NAME}: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VengefulVillagersSacStunIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    sacrifice_ref=raw_choice,
                ),
            )
        )


@dataclass(frozen=True)
class WaterbendersRestorationChoiceHandler:
    handler_id: str = WATERBENDERS_RESTORATION_HANDLER_ID
    operation: str = WATERBENDERS_RESTORATION_OP
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.7", "CR 608.2b", "CR 701.10", "CR 701.67")
    capability_dependencies: tuple[str, ...] = (WATERBENDERS_RESTORATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        raw_x = effect.get("x_value")
        if isinstance(raw_x, int) and not isinstance(raw_x, bool):
            x_value = raw_x
            if x_value <= 0:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="waterbend_x_zero"),
                    continuation_effect=None,
                )
            if not own_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                    continuation_effect=None,
                )
            minimum = min(x_value, len(own_refs))
            maximum = min(x_value, len(own_refs))
        else:
            x_value = len(own_refs)
            if not own_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                    continuation_effect=None,
                )
            minimum = 0
            maximum = len(own_refs)

        request = SemanticChoiceRequest(
            prompt=f"{WATERBENDERS_RESTORATION_NAME}: Choose {maximum} target creature(s) you control to exile.",
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=minimum,
                maximum=maximum,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": WATERBENDERS_RESTORATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        selected = _extract_multi_refs(response, "target_refs")
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError(
                f"Duplicate targets are not allowed for {WATERBENDERS_RESTORATION_NAME}"
            )
        legal = set(legal_own_creatures(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {WATERBENDERS_RESTORATION_NAME}: {ref}"
                )
        raw_x = effect.get("x_value")
        if isinstance(raw_x, int) and not isinstance(raw_x, bool):
            expected = min(max(raw_x, 0), len(legal))
            if len(selected) != expected:
                raise SemanticChoiceError(
                    f"{WATERBENDERS_RESTORATION_NAME} requires {expected} target(s), got {len(selected)}"
                )
            x_value = raw_x
        else:
            x_value = len(selected)
        turn_seq = _current_turn_sequence(host_or_query)
        intent = WaterbendersRestorationExileIntent(
            controller=controller,
            source_ref=source_ref,
            target_refs=selected,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B5_57_CHOICE_HANDLERS: tuple[Any, ...] = (
    VengefulVillagersChoiceHandler(),
    VengefulVillagersSacChoiceHandler(),
    WaterbendersRestorationChoiceHandler(),
)
