"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-250``
(``p2-b6-10``).

1. ``InsatiableAppetiteTargetChoiceHandler`` — Selects target creature on the
   battlefield and prepends the optional Food sacrifice step.
2. ``InsatiableAppetiteFoodChoiceHandler`` — Optionally sacrifices a Food you
   control; emits ``InsatiableAppetiteIntent`` granting +5/+5 (if sacrificed)
   or +3/+3 (otherwise) until end of turn.
3. ``KillingGlareChoiceHandler`` — Selects target creature on the battlefield
   with effective power X or less and emits ``KillingGlareIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_insatiable_killing_runtime import (
    INSATIABLE_APPETITE_CAPABILITY,
    INSATIABLE_APPETITE_DECLINE,
    INSATIABLE_APPETITE_FOOD_HANDLER_ID,
    INSATIABLE_APPETITE_FOOD_OP,
    INSATIABLE_APPETITE_HANDLER_ID,
    INSATIABLE_APPETITE_NAME,
    INSATIABLE_APPETITE_OP,
    KILLING_GLARE_CAPABILITY,
    KILLING_GLARE_HANDLER_ID,
    KILLING_GLARE_NAME,
    KILLING_GLARE_OP,
    InsatiableAppetiteIntent,
    KillingGlareIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _is_legal_battlefield_creature,
    extract_x_value,
    legal_battlefield_creatures,
    legal_controlled_foods,
    legal_killing_glare_targets,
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
            "target_creature_ref",
            "food_ref",
            "target_ref",
            "object_ref",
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


@dataclass(frozen=True)
class InsatiableAppetiteTargetChoiceHandler:
    handler_id: str = INSATIABLE_APPETITE_HANDLER_ID
    operation: str = INSATIABLE_APPETITE_OP
    capability: str = INSATIABLE_APPETITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2", "CR 613.4c", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (INSATIABLE_APPETITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{INSATIABLE_APPETITE_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": INSATIABLE_APPETITE_NAME,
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
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Insatiable Appetite: {target_ref}")
        next_effect = FrozenMap(
            {
                "op": INSATIABLE_APPETITE_FOOD_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_creature_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class InsatiableAppetiteFoodChoiceHandler:
    handler_id: str = INSATIABLE_APPETITE_FOOD_HANDLER_ID
    operation: str = INSATIABLE_APPETITE_FOOD_OP
    capability: str = INSATIABLE_APPETITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2", "CR 613.4c", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (INSATIABLE_APPETITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_creature_ref") or "")
        target = _card_by_object_id_or_ref(host_or_query, target_ref)
        if not _is_legal_battlefield_creature(host_or_query, target):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_creature_no_longer_legal"),
                continuation_effect=None,
            )
        foods = legal_controlled_foods(host_or_query, controller)
        legal_values = (INSATIABLE_APPETITE_DECLINE, *foods)
        request = SemanticChoiceRequest(
            prompt=f"{INSATIABLE_APPETITE_NAME}: You may sacrifice a Food (+5/+5 instead of +3/+3).",
            choice=ScalarChoice(
                field_name="food_ref",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": INSATIABLE_APPETITE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_creature_ref": target_ref,
                    "has_food": bool(foods),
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
        target_ref = str(effect.get("target_creature_ref") or "")
        raw_choice = _extract_single_ref(response, "food_ref")
        turn_seq = _current_turn_sequence(host_or_query)
        if raw_choice == INSATIABLE_APPETITE_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    InsatiableAppetiteIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        food_ref="",
                        turn_sequence=turn_seq,
                    ),
                )
            )
        legal = set(legal_controlled_foods(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Food choice for Insatiable Appetite: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                InsatiableAppetiteIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    food_ref=raw_choice,
                    turn_sequence=turn_seq,
                ),
            )
        )


@dataclass(frozen=True)
class KillingGlareChoiceHandler:
    handler_id: str = KILLING_GLARE_HANDLER_ID
    operation: str = KILLING_GLARE_OP
    capability: str = KILLING_GLARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 608.2b", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (KILLING_GLARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = extract_x_value(item, effect)
        targets = legal_killing_glare_targets(host_or_query, x_value)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_with_power_le_x"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{KILLING_GLARE_NAME}: Choose target creature with power {x_value} or less.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": KILLING_GLARE_NAME,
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
        x_value = extract_x_value(item, effect)
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_killing_glare_targets(host_or_query, x_value))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for Killing Glare (X={x_value}): {target_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KillingGlareIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    x_value=x_value,
                ),
            )
        )


P2_B6_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    InsatiableAppetiteTargetChoiceHandler(),
    InsatiableAppetiteFoodChoiceHandler(),
    KillingGlareChoiceHandler(),
)
