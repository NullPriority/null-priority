"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-330``
(``p2-b7-30``).

1. ``ThassasInterventionChoiceHandler`` — Modal instant:
   - Mode ``look_x_take_two``: Look at top X cards of controller's library,
     choose up to two to put into hand; the rest go to the bottom in a random
     order.
   - Mode ``counter_unless_pay_2x``: Offer target spell's controller the choice
     to pay ``{2*X}`` generic mana; if they don't (or can't), counter the spell.
2. ``GrowthCycleChoiceHandler`` — Auto-continues Growth Cycle's resolution
   for its targeted creature, applying +3/+3 plus +2/+2 for each card named
   Growth Cycle in the controller's graveyard until end of turn.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_30_runtime import (
    GROWTH_CYCLE_CAPABILITY,
    GROWTH_CYCLE_HANDLER_ID,
    GROWTH_CYCLE_NAME,
    GROWTH_CYCLE_OP,
    THASSAS_INTERVENTION_CAPABILITY,
    THASSAS_INTERVENTION_HANDLER_ID,
    THASSAS_INTERVENTION_MAX_TO_HAND,
    THASSAS_INTERVENTION_MODE_COUNTER,
    THASSAS_INTERVENTION_MODE_LOOK,
    THASSAS_INTERVENTION_NAME,
    THASSAS_INTERVENTION_OP,
    GrowthCyclePumpIntent,
    ThassasInterventionCounterIntent,
    ThassasInterventionLookIntent,
    _can_pay_generic_mana,
    _find_stack_item,
    _is_spell_stack_item,
    _resolve_mode,
    _resolve_target_ref,
    _resolve_x_value,
    _top_library_refs,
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


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in ("pay", "yes", "true", "1"):
            return True
        if norm in ("decline", "no", "false", "0"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_bool(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected pay/decline choice for '{field_name}', got {response!r}"
    )


class ThassasInterventionChoiceHandler:
    handler_id: str = THASSAS_INTERVENTION_HANDLER_ID
    operation: str = THASSAS_INTERVENTION_OP
    capability: str = THASSAS_INTERVENTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 118.12",
        "CR 401.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.6a",
    )
    capability_dependencies: tuple[str, ...] = (THASSAS_INTERVENTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["x_value"] = x_value
        cont["mode"] = mode

        if mode == THASSAS_INTERVENTION_MODE_COUNTER:
            target_ref = _resolve_target_ref(effect, item)
            cont["target_ref"] = target_ref
            _idx, target_item = _find_stack_item(host_or_query, target_ref)
            if target_item is None or not _is_spell_stack_item(target_item):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="target_spell_missing"),
                    continuation_effect=FrozenMap(cont),
                )
            tax = max(0, 2 * x_value)
            target_controller = str(getattr(target_item, "controller", "") or "")
            cont["tax"] = tax
            cont["target_controller"] = target_controller
            if tax == 0:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="tax_is_zero"),
                    continuation_effect=FrozenMap(cont),
                )
            if not _can_pay_generic_mana(host_or_query, target_controller, tax):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="cannot_pay_tax"),
                    continuation_effect=FrozenMap(cont),
                )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{THASSAS_INTERVENTION_NAME}: {target_controller} may pay "
                    f"{{{tax}}} to keep target spell from being countered."
                ),
                choice=ScalarChoice(
                    field_name="pay_tax",
                    legal_values=("pay", "decline"),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": THASSAS_INTERVENTION_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "target_controller": target_controller,
                        "target_ref": target_ref,
                        "source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "tax": tax,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        # Look mode: top X cards of controller's library.
        looked_refs = _top_library_refs(host_or_query, controller, x_value)
        cont["looked_refs"] = looked_refs
        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_look_at"),
                continuation_effect=FrozenMap(cont),
            )
        max_take = min(THASSAS_INTERVENTION_MAX_TO_HAND, len(looked_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{THASSAS_INTERVENTION_NAME}: look at the top {len(looked_refs)} "
                f"card(s) and choose up to {max_take} to put into your hand."
            ),
            choice=ObjectChoice(
                field_name="hand_refs",
                zones=("library",),
                legal_refs=looked_refs,
                minimum=0,
                maximum=max_take,
            ),
            public_context=FrozenMap(
                {
                    "card_name": THASSAS_INTERVENTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
                    "max_to_hand": max_take,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_mode(effect, item)

        if mode == THASSAS_INTERVENTION_MODE_COUNTER:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            if response is None:
                tax = max(0, 2 * x_value)
                pay_tax = tax == 0
            else:
                pay_tax = _extract_bool(response, "pay_tax")
            intent = ThassasInterventionCounterIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                x_value=x_value,
                pay_tax=pay_tax,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        looked_refs = tuple(effect.get("looked_refs") or _top_library_refs(host_or_query, controller, x_value))
        hand_refs = _extract_ref_tuple(response, "hand_refs")
        if len(hand_refs) > THASSAS_INTERVENTION_MAX_TO_HAND:
            raise SemanticChoiceError(
                f"{THASSAS_INTERVENTION_NAME} allows putting at most "
                f"{THASSAS_INTERVENTION_MAX_TO_HAND} cards into hand, got {len(hand_refs)}"
            )
        looked_set = set(looked_refs)
        for ref in hand_refs:
            if ref not in looked_set:
                raise SemanticChoiceError(
                    f"Card ref '{ref}' is not among the looked cards for {THASSAS_INTERVENTION_NAME}"
                )
        intent_look = ThassasInterventionLookIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            x_value=x_value,
            looked_refs=looked_refs,
            hand_refs=hand_refs,
        )
        return SemanticChoiceCompletion(intents=(intent_look,))


class GrowthCycleChoiceHandler:
    handler_id: str = GROWTH_CYCLE_HANDLER_ID
    operation: str = GROWTH_CYCLE_OP
    capability: str = GROWTH_CYCLE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 611.2", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (GROWTH_CYCLE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_growth_cycle_pump"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        intent = GrowthCyclePumpIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_30_CHOICE_HANDLERS: tuple[Any, ...] = (
    ThassasInterventionChoiceHandler(),
    GrowthCycleChoiceHandler(),
)
