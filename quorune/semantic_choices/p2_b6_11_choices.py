"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-251``
(``p2-b6-11``).

1. ``WhirlwindDenialChoiceHandler`` — Steps through each spell and ability
   opponents control on the stack (APNAP order), letting its controller pay
   ``{4}`` or have it countered.
2. ``FlameSpillChoiceHandler`` — Selects target creature on the battlefield,
   deals 4 damage to it, and deals any excess damage to its controller instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_11_runtime import (
    FLAME_SPILL_CAPABILITY,
    FLAME_SPILL_DAMAGE,
    FLAME_SPILL_HANDLER_ID,
    FLAME_SPILL_NAME,
    FLAME_SPILL_OP,
    WHIRLWIND_DENIAL_CAPABILITY,
    WHIRLWIND_DENIAL_HANDLER_ID,
    WHIRLWIND_DENIAL_NAME,
    WHIRLWIND_DENIAL_OP,
    WHIRLWIND_DENIAL_TAX,
    WHIRLWIND_OPTION_DECLINE,
    WHIRLWIND_OPTION_PAY,
    FlameSpillIntent,
    WhirlwindDenialItemIntent,
    _stack_item_by_ref,
    can_pay_generic_mana,
    legal_battlefield_creatures,
    opponent_stack_item_refs,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "decision",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


def _remaining_stack_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any],
) -> tuple[str, ...]:
    raw = effect.get("remaining_refs")
    if isinstance(raw, (list, tuple)):
        return tuple(
            str(ref)
            for ref in raw
            if ref and _stack_item_by_ref(host_or_query, str(ref)) is not None
        )
    return opponent_stack_item_refs(host_or_query, controller, source_ref)


@dataclass(frozen=True)
class WhirlwindDenialChoiceHandler:
    handler_id: str = WHIRLWIND_DENIAL_HANDLER_ID
    operation: str = WHIRLWIND_DENIAL_OP
    capability: str = WHIRLWIND_DENIAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 608.2", "CR 701.5")
    capability_dependencies: tuple[str, ...] = (WHIRLWIND_DENIAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        remaining = _remaining_stack_refs(host_or_query, controller, source_ref, effect)
        if not remaining:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponent_stack_items"),
                continuation_effect=None,
            )
        target_ref = remaining[0]
        target_item = _stack_item_by_ref(host_or_query, target_ref)
        if target_item is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="stack_item_gone"),
                continuation_effect=None,
            )
        target_controller = str(getattr(target_item, "controller", "") or "")
        can_pay = can_pay_generic_mana(host_or_query, target_controller, WHIRLWIND_DENIAL_TAX)
        legal_values: tuple[str, ...] = (
            (WHIRLWIND_OPTION_PAY, WHIRLWIND_OPTION_DECLINE)
            if can_pay
            else (WHIRLWIND_OPTION_DECLINE,)
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WHIRLWIND_DENIAL_NAME}: {target_controller}, pay {{{WHIRLWIND_DENIAL_TAX}}} "
                f"or {target_ref} is countered."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WHIRLWIND_DENIAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_stack_ref": target_ref,
                    "target_controller": target_controller,
                    "cost_generic": WHIRLWIND_DENIAL_TAX,
                    "can_pay": can_pay,
                    "remaining_count": len(remaining),
                }
            ),
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["remaining_refs"] = remaining
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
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
        remaining = _remaining_stack_refs(host_or_query, controller, source_ref, effect)
        if not remaining:
            return SemanticChoiceCompletion(intents=())
        target_ref = remaining[0]
        target_item = _stack_item_by_ref(host_or_query, target_ref)
        target_controller = str(getattr(target_item, "controller", "") or "") if target_item is not None else ""
        decision = _extract_single_value(response, "decision")
        can_pay = can_pay_generic_mana(host_or_query, target_controller, WHIRLWIND_DENIAL_TAX)
        if decision == WHIRLWIND_OPTION_PAY and not can_pay:
            raise SemanticChoiceError(
                f"{target_controller} cannot pay {{{WHIRLWIND_DENIAL_TAX}}} for Whirlwind Denial"
            )
        if decision not in (WHIRLWIND_OPTION_PAY, WHIRLWIND_OPTION_DECLINE):
            raise SemanticChoiceError(f"Illegal Whirlwind Denial decision: {decision}")

        intent = WhirlwindDenialItemIntent(
            controller=controller,
            source_ref=source_ref,
            target_stack_ref=target_ref,
            target_controller=target_controller,
            paid=(decision == WHIRLWIND_OPTION_PAY),
            tax=WHIRLWIND_DENIAL_TAX,
        )
        tail = remaining[1:]
        prepend: tuple[Any, ...] = ()
        if tail:
            prepend = (
                FrozenMap(
                    {
                        "op": WHIRLWIND_DENIAL_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "remaining_refs": tail,
                    }
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


@dataclass(frozen=True)
class FlameSpillChoiceHandler:
    handler_id: str = FLAME_SPILL_HANDLER_ID
    operation: str = FLAME_SPILL_OP
    capability: str = FLAME_SPILL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.4a", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FLAME_SPILL_CAPABILITY,)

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
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{FLAME_SPILL_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLAME_SPILL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": FLAME_SPILL_DAMAGE,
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
        target_ref = _extract_single_value(response, "target_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Flame Spill: {target_ref}")
        intent = FlameSpillIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=FLAME_SPILL_DAMAGE,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    WhirlwindDenialChoiceHandler(),
    FlameSpillChoiceHandler(),
)
