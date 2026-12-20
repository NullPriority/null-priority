"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-306``
(``p2-b7-06``).

1. ``AegarTheFreezingFlameChoiceHandler`` — Mandatory excess-damage draw
   trigger (CR 603.4 intervening-if check on Giant, Wizard, or spell controlled
   by you having dealt damage to that permanent this turn).
2. ``ArcaneInvestigatorChoiceHandler`` — ``Search the Room`` activated ability:
   roll a d20; on 1–9 draw a card (auto-continue), on 10–20 look at the top
   three cards of your library, choose one to put into your hand, and put the
   rest on the bottom of your library in any order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_06_runtime import (
    AEGAR_CAPABILITY,
    AEGAR_HANDLER_ID,
    AEGAR_NAME,
    AEGAR_OP,
    ARCANE_INVESTIGATOR_BRANCH_DRAW,
    ARCANE_INVESTIGATOR_CAPABILITY,
    ARCANE_INVESTIGATOR_HANDLER_ID,
    ARCANE_INVESTIGATOR_NAME,
    ARCANE_INVESTIGATOR_OP,
    AegarExcessDamageDrawIntent,
    ArcaneInvestigatorIntent,
    aegar_should_trigger,
    arcane_investigator_branch,
    arcane_investigator_roll,
    arcane_investigator_top_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_bottom_order(response: Any, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("bottom_order")
        if isinstance(raw, (list, tuple)) and all(isinstance(r, str) for r in raw):
            return tuple(raw)
    return fallback


@dataclass(frozen=True)
class AegarTheFreezingFlameChoiceHandler:
    handler_id: str = AEGAR_HANDLER_ID
    operation: str = AEGAR_OP
    capability: str = AEGAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 120.4a",
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
    )
    capability_dependencies: tuple[str, ...] = (AEGAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        victim_ref = str(effect.get("victim_ref") or "")
        excess_amount = int(effect.get("excess_amount", 0) or 0)

        if "qualifying_damage" in effect:
            qualifying = bool(effect["qualifying_damage"])
        elif victim_ref:
            qualifying = aegar_should_trigger(
                host_or_query,
                controller,
                victim_ref,
                victim_controller=effect.get("victim_controller"),
                victim_types=tuple(effect.get("victim_types") or ()),
                excess_amount=excess_amount,
                damage_source_ref=str(effect.get("damage_source_ref") or ""),
                damage_source_controller=str(effect.get("damage_source_controller") or ""),
                damage_source_is_spell=bool(effect.get("damage_source_is_spell", False)),
                damage_source_subtypes=tuple(effect.get("damage_source_subtypes") or ()),
            )
        else:
            qualifying = True

        intent = AegarExcessDamageDrawIntent(
            controller=controller,
            source_ref=source_ref,
            victim_ref=victim_ref,
            excess_amount=excess_amount,
            qualifying_damage=qualifying,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="aegar_draw_card" if qualifying else "aegar_intervening_if_not_met"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{AEGAR_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ArcaneInvestigatorChoiceHandler:
    handler_id: str = ARCANE_INVESTIGATOR_HANDLER_ID
    operation: str = ARCANE_INVESTIGATOR_OP
    capability: str = ARCANE_INVESTIGATOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 401.4",
        "CR 602.2",
        "CR 701.16",
        "CR 706.1",
        "CR 706.2",
    )
    capability_dependencies: tuple[str, ...] = (ARCANE_INVESTIGATOR_CAPABILITY,)

    def _resolve_roll(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
    ) -> int:
        override = effect.get("d20_roll_override")
        if override is None:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                override = item_ctx.get("d20_roll_override")
        if override is not None:
            if type(override) is not int or not (1 <= override <= 20):
                raise SemanticChoiceError(
                    f"{ARCANE_INVESTIGATOR_NAME} d20_roll_override must be int in 1..20, got {override!r}"
                )
            return override
        stack_ref = str(getattr(item, "ref", "") or "")
        occ = arcane_investigator_roll(
            host_or_query,
            actor=controller,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        return int(occ.results[0])

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        roll = self._resolve_roll(host_or_query, item, effect, controller, source_ref)
        branch = arcane_investigator_branch(roll)

        if branch == ARCANE_INVESTIGATOR_BRANCH_DRAW:
            intent = ArcaneInvestigatorIntent(
                controller=controller,
                source_ref=source_ref,
                d20_roll=roll,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rolled_1_9_draw_card"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        top_refs = arcane_investigator_top_refs(host_or_query, controller, count=3)
        if not top_refs:
            intent = ArcaneInvestigatorIntent(
                controller=controller,
                source_ref=source_ref,
                d20_roll=roll,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rolled_10_20_library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_d20_roll"] = roll
        continuation["_looked_refs"] = top_refs

        # Hidden information: public_context omits looked-at card identities/refs (CR 401.4).
        request = SemanticChoiceRequest(
            prompt=(
                f"{ARCANE_INVESTIGATOR_NAME}: Rolled {roll} (10–20). "
                "Look at the top three cards of your library and choose one to put into your hand; "
                "the rest go on the bottom of your library in any order."
            ),
            choice=ObjectChoice(
                field_name="chosen_hand_ref",
                zones=("library",),
                legal_refs=top_refs,
                minimum=1,
                maximum=min(1, len(top_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARCANE_INVESTIGATOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "d20_roll": roll,
                    "looked_count": len(top_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        roll = int(effect.get("_d20_roll", 10))
        chosen_hand_ref = _extract_single_ref(response, "chosen_hand_ref")
        if chosen_hand_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {ARCANE_INVESTIGATOR_NAME}: {chosen_hand_ref!r}"
            )
        remaining = tuple(r for r in request.choice.legal_refs if r != chosen_hand_ref)
        bottom_order = _extract_bottom_order(response, remaining)
        return SemanticChoiceCompletion(
            intents=(
                ArcaneInvestigatorIntent(
                    controller=controller,
                    source_ref=source_ref,
                    d20_roll=roll,
                    chosen_hand_ref=chosen_hand_ref,
                    bottom_order=bottom_order,
                ),
            ),
        )


P2_B7_06_CHOICE_HANDLERS = (
    AegarTheFreezingFlameChoiceHandler(),
    ArcaneInvestigatorChoiceHandler(),
)
