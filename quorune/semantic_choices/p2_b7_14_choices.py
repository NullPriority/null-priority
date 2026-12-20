"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-314``
(``p2-b7-14``).

1. ``PrismariApprenticeChoiceHandler`` — Mandatory Magecraft trigger: whenever
   you cast or copy an instant or sorcery spell, this creature can't be blocked
   this turn; if that spell has mana value 5 or greater, put a +1/+1 counter on
   this creature.
2. ``ResoluteStrikeChoiceHandler`` — Instant spell: target creature gets +2/+2
   until end of turn. If it's a Warrior, you may attach an Equipment you
   control to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_14_runtime import (
    PRISMARI_APPRENTICE_CAPABILITY,
    PRISMARI_APPRENTICE_HANDLER_ID,
    PRISMARI_APPRENTICE_NAME,
    PRISMARI_APPRENTICE_OP,
    RESOLUTE_STRIKE_CAPABILITY,
    RESOLUTE_STRIKE_HANDLER_ID,
    RESOLUTE_STRIKE_NAME,
    RESOLUTE_STRIKE_OP,
    PrismariApprenticeMagecraftIntent,
    ResoluteStrikeIntent,
    _card_by_ref,
    _find_card_for_item,
    controlled_equipment_refs,
    is_warrior_creature,
    resolve_spell_mana_value,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 1 and response[0] is None:
            return None
        raise SemanticChoiceError(
            f"Expected 0 or 1 object ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if not response:
            return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


def _extract_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    direct = effect.get("target_ref")
    if isinstance(direct, str) and direct:
        return direct
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets and isinstance(targets[0], str):
        return targets[0]
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        ctx_direct = item_ctx.get("target_ref")
        if isinstance(ctx_direct, str) and ctx_direct:
            return ctx_direct
        ctx_targets = item_ctx.get("targets")
        if (
            isinstance(ctx_targets, (list, tuple))
            and ctx_targets
            and isinstance(ctx_targets[0], str)
        ):
            return ctx_targets[0]
    return ""


@dataclass(frozen=True)
class PrismariApprenticeChoiceHandler:
    handler_id: str = PRISMARI_APPRENTICE_HANDLER_ID
    operation: str = PRISMARI_APPRENTICE_OP
    capability: str = PRISMARI_APPRENTICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 202.3",
        "CR 509.1b",
        "CR 603.2",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (PRISMARI_APPRENTICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_card = _find_card_for_item(host_or_query, source_ref, item)
        if source_card is not None and getattr(source_card, "ref", None):
            source_ref = str(source_card.ref)

        spell_ref = str(effect.get("spell_ref") or "")
        is_copy = bool(effect.get("is_copy", False))
        spell_mv = resolve_spell_mana_value(host_or_query, effect, spell_ref=spell_ref)

        intent = PrismariApprenticeMagecraftIntent(
            controller=controller,
            source_ref=source_ref,
            spell_ref=spell_ref,
            spell_mana_value=spell_mv,
            is_copy=is_copy,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "prismari_apprentice_unblockable_and_counter"
                    if spell_mv >= 5
                    else "prismari_apprentice_unblockable_only"
                )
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
            f"{PRISMARI_APPRENTICE_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ResoluteStrikeChoiceHandler:
    handler_id: str = RESOLUTE_STRIKE_HANDLER_ID
    operation: str = RESOLUTE_STRIKE_OP
    capability: str = RESOLUTE_STRIKE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 301.5",
        "CR 608.2",
        "CR 613.4c",
        "CR 701.3a",
    )
    capability_dependencies: tuple[str, ...] = (RESOLUTE_STRIKE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_target_ref(effect, item)
        target_card = _card_by_ref(host_or_query, target_ref) if target_ref else None

        if target_card is None or getattr(target_card, "zone", None) != "battlefield":
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_not_on_battlefield"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        if not is_warrior_creature(host_or_query, target_card):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_not_warrior"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        equipment_refs = controlled_equipment_refs(host_or_query, controller)
        if not equipment_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_equipment_controlled"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ResoluteStrikeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        equipment_ref=None,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref

        request = SemanticChoiceRequest(
            prompt=(
                f"{RESOLUTE_STRIKE_NAME}: Target Warrior gets +2/+2 until end of turn. "
                "You may choose an Equipment you control to attach to it."
            ),
            choice=ObjectChoice(
                field_name="equipment_ref",
                zones=("battlefield",),
                legal_refs=equipment_refs,
                minimum=0,
                maximum=min(1, len(equipment_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RESOLUTE_STRIKE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "equipment_count": len(equipment_refs),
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
        target_ref = _extract_target_ref(effect, item)
        equipment_ref = _extract_optional_ref(response, "equipment_ref")
        if equipment_ref is not None and equipment_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal Equipment choice for {RESOLUTE_STRIKE_NAME}: {equipment_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ResoluteStrikeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    equipment_ref=equipment_ref,
                ),
            ),
        )


P2_B7_14_CHOICE_HANDLERS = (
    PrismariApprenticeChoiceHandler(),
    ResoluteStrikeChoiceHandler(),
)
