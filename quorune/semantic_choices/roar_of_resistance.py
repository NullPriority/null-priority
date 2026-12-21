"""Semantic choice handler for Roar of Resistance (ONC):

    Whenever one or more creatures attack, you may pay {1}{R}. If you do,
    creatures attacking your opponents and/or planeswalkers they control
    get +2/+0 until end of turn.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.roar_of_resistance import (
    ROAR_OF_RESISTANCE_CAPABILITY,
    ROAR_OF_RESISTANCE_HANDLER_ID,
    ROAR_OF_RESISTANCE_MANA_COST,
    ROAR_OF_RESISTANCE_NAME,
    ROAR_OF_RESISTANCE_OP,
    RoarOfResistanceIntent,
    can_pay_roar_of_resistance_cost,
    roar_of_resistance_pump_target_refs,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


@dataclass(frozen=True)
class RoarOfResistanceChoiceHandler:
    handler_id: str = ROAR_OF_RESISTANCE_HANDLER_ID
    operation: str = ROAR_OF_RESISTANCE_OP
    capability: str = ROAR_OF_RESISTANCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 508.1",
        "CR 508.3d",
        "CR 514.2",
        "CR 603.2",
        "CR 603.5",
        "CR 608.2g",
        "CR 611.2c",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (ROAR_OF_RESISTANCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        turn_sequence = effect.get("turn_sequence")
        phase = str(effect.get("phase") or "")
        step = str(effect.get("step") or "")

        if not controller:
            raise SemanticChoiceError(
                f"{ROAR_OF_RESISTANCE_NAME}: missing controller"
            )

        # If caller already explicitly bound `pay` (e.g. direct replay/context),
        # auto-continue with that choice after validating mana affordability.
        if "pay" in effect and effect["pay"] is not None:
            explicit_pay = bool(effect["pay"])
            if explicit_pay and not can_pay_roar_of_resistance_cost(
                host_or_query, controller
            ):
                raise SemanticChoiceError(
                    f"{ROAR_OF_RESISTANCE_NAME}: {controller!r} cannot pay "
                    f"{ROAR_OF_RESISTANCE_MANA_COST}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "roar_of_resistance_paid"
                        if explicit_pay
                        else "roar_of_resistance_declined"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RoarOfResistanceIntent(
                        controller=controller,
                        source_ref=source_ref,
                        pay=explicit_pay,
                        turn_sequence=turn_sequence,
                        phase=phase,
                        step=step,
                    ),
                ),
            )

        if not can_pay_roar_of_resistance_cost(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="roar_of_resistance_insufficient_mana"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RoarOfResistanceIntent(
                        controller=controller,
                        source_ref=source_ref,
                        pay=False,
                        turn_sequence=turn_sequence,
                        phase=phase,
                        step=step,
                    ),
                ),
            )

        qualifying = roar_of_resistance_pump_target_refs(host_or_query, controller)
        continuation = {
            "op": ROAR_OF_RESISTANCE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "turn_sequence": turn_sequence,
            "phase": phase,
            "step": step,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{ROAR_OF_RESISTANCE_NAME}: Pay {ROAR_OF_RESISTANCE_MANA_COST} "
                "to give creatures attacking your opponents and/or planeswalkers "
                "they control +2/+0 until end of turn?"
            ),
            choice=ScalarChoice(
                field_name="pay_cost",
                legal_values=("pay", "decline"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "mana_cost": ROAR_OF_RESISTANCE_MANA_COST,
                    "qualifying_attackers": qualifying,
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
        item: Any,
        effect: Mapping[str, Any],
        submission: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        if not isinstance(submission, Mapping):
            raise SemanticChoiceError(
                f"{ROAR_OF_RESISTANCE_NAME}: submission must be a mapping"
            )
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        turn_sequence = effect.get("turn_sequence")
        phase = str(effect.get("phase") or "")
        step = str(effect.get("step") or "")

        if not controller:
            raise SemanticChoiceError(
                f"{ROAR_OF_RESISTANCE_NAME}: missing controller"
            )

        decision = _extract_str(submission, "pay_cost")
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(
                f"{ROAR_OF_RESISTANCE_NAME}: pay_cost must be 'pay' or 'decline', "
                f"got {decision!r}"
            )
        pay = decision == "pay"
        if pay and not can_pay_roar_of_resistance_cost(host_or_query, controller):
            raise SemanticChoiceError(
                f"{ROAR_OF_RESISTANCE_NAME}: {controller!r} lacks "
                f"{ROAR_OF_RESISTANCE_MANA_COST} to pay"
            )
        return SemanticChoiceCompletion(
            intents=(
                RoarOfResistanceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    pay=pay,
                    turn_sequence=turn_sequence,
                    phase=phase,
                    step=step,
                ),
            ),
        )


ROAR_OF_RESISTANCE_CHOICE_HANDLERS: tuple[RoarOfResistanceChoiceHandler, ...] = (
    RoarOfResistanceChoiceHandler(),
)


def register_roar_of_resistance_choices(registry: Any) -> None:
    for handler in ROAR_OF_RESISTANCE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = [
    "ROAR_OF_RESISTANCE_CHOICE_HANDLERS",
    "RoarOfResistanceChoiceHandler",
    "register_roar_of_resistance_choices",
]
