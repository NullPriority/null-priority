"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-274``
(``p2-b6-34``).

1. ``LayDownArmsChoiceHandler`` — Targets a creature with mana value less than
   or equal to the number of Plains the controller controls; exiles it and its
   controller gains 3 life.
2. ``VolcanicSpiteChoiceHandler`` — Targets a creature, planeswalker, or
   battle, deals 3 damage to it, and prepends the optional tuck-and-draw step.
3. ``VolcanicSpiteTuckChoiceHandler`` — Optionally chooses a card from the
   controller's hand to put on the bottom of their library; if a card is put
   there, draws a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_34_runtime import (
    LAY_DOWN_ARMS_CAPABILITY,
    LAY_DOWN_ARMS_HANDLER_ID,
    LAY_DOWN_ARMS_NAME,
    LAY_DOWN_ARMS_OP,
    VOLCANIC_SPITE_CAPABILITY,
    VOLCANIC_SPITE_DAMAGE_AMOUNT,
    VOLCANIC_SPITE_HANDLER_ID,
    VOLCANIC_SPITE_NAME,
    VOLCANIC_SPITE_OP,
    VOLCANIC_SPITE_OPTION_DECLINE,
    VOLCANIC_SPITE_TUCK_HANDLER_ID,
    VOLCANIC_SPITE_TUCK_OP,
    LayDownArmsIntent,
    VolcanicSpiteDamageIntent,
    VolcanicSpiteTuckIntent,
    count_plains_controlled,
    legal_hand_card_refs,
    legal_lay_down_arms_targets,
    legal_volcanic_spite_targets,
    volcanic_spite_did_fizzle,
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
            "card_ref",
            "object_ref",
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
class LayDownArmsChoiceHandler:
    handler_id: str = LAY_DOWN_ARMS_HANDLER_ID
    operation: str = LAY_DOWN_ARMS_OP
    capability: str = LAY_DOWN_ARMS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 119.1", "CR 202.3", "CR 406.1", "CR 608.2b", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (LAY_DOWN_ARMS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_lay_down_arms_targets(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        plains_count = count_plains_controlled(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{LAY_DOWN_ARMS_NAME}: Choose target creature with mana value {plains_count} or less.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LAY_DOWN_ARMS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "plains_count": plains_count,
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
        legal = set(legal_lay_down_arms_targets(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Lay Down Arms target: {target_ref}")
        intent = LayDownArmsIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class VolcanicSpiteChoiceHandler:
    handler_id: str = VOLCANIC_SPITE_HANDLER_ID
    operation: str = VOLCANIC_SPITE_OP
    capability: str = VOLCANIC_SPITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (VOLCANIC_SPITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_volcanic_spite_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLCANIC_SPITE_NAME}: Choose target creature, planeswalker, or battle.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLCANIC_SPITE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": VOLCANIC_SPITE_DAMAGE_AMOUNT,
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
        legal = set(legal_volcanic_spite_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Volcanic Spite target: {target_ref}")
        intent = VolcanicSpiteDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=VOLCANIC_SPITE_DAMAGE_AMOUNT,
        )
        next_effect = FrozenMap(
            {
                "op": VOLCANIC_SPITE_TUCK_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(next_effect,))


@dataclass(frozen=True)
class VolcanicSpiteTuckChoiceHandler:
    handler_id: str = VOLCANIC_SPITE_TUCK_HANDLER_ID
    operation: str = VOLCANIC_SPITE_TUCK_OP
    capability: str = VOLCANIC_SPITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2", "CR 701.1")
    capability_dependencies: tuple[str, ...] = (VOLCANIC_SPITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if volcanic_spite_did_fizzle(host_or_query, controller, source_ref):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="spell_fizzled"),
                continuation_effect=FrozenMap({}),
            )
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLCANIC_SPITE_NAME}: You may put a card from your hand on the bottom of your library. If you do, draw a card.",
            choice=ScalarChoice(
                field_name="card_ref",
                legal_values=(VOLCANIC_SPITE_OPTION_DECLINE, *hand_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLCANIC_SPITE_NAME,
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
        raw_choice = _extract_single_ref(response, "card_ref")
        if raw_choice == VOLCANIC_SPITE_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    VolcanicSpiteTuckIntent(
                        controller=controller,
                        source_ref=source_ref,
                        card_ref="",
                    ),
                )
            )
        hand_refs = set(legal_hand_card_refs(host_or_query, controller))
        if raw_choice not in hand_refs:
            raise SemanticChoiceError(f"Illegal hand card for Volcanic Spite: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                VolcanicSpiteTuckIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=raw_choice,
                ),
            )
        )


P2_B6_34_CHOICE_HANDLERS: tuple[Any, ...] = (
    LayDownArmsChoiceHandler(),
    VolcanicSpiteChoiceHandler(),
    VolcanicSpiteTuckChoiceHandler(),
)
