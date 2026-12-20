"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-243``
(``p2-b6-03``).

1. ``FireProphecyChoiceHandler`` — Selects target creature on the battlefield,
   emits ``FireProphecyDamageIntent`` (3 damage), and prepends the optional
   hand-to-library-bottom rummage effect.
2. ``FireProphecyRummageChoiceHandler`` — Optional choice: put a card from your
   hand on the bottom of your library. If you do, draw a card.
3. ``NecroticWoundChoiceHandler`` — Selects target creature on the battlefield
   and emits ``NecroticWoundIntent`` (-X/-X until end of turn where X is the
   number of creature cards in your graveyard, plus exile-if-would-die rider).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_fire_necrotic_runtime import (
    FIRE_PROPHECY_CAPABILITY,
    FIRE_PROPHECY_DAMAGE_AMOUNT,
    FIRE_PROPHECY_HANDLER_ID,
    FIRE_PROPHECY_NAME,
    FIRE_PROPHECY_OP,
    FIRE_PROPHECY_OPTION_DECLINE,
    FIRE_PROPHECY_RUMMAGE_HANDLER_ID,
    FIRE_PROPHECY_RUMMAGE_OP,
    NECROTIC_WOUND_CAPABILITY,
    NECROTIC_WOUND_HANDLER_ID,
    NECROTIC_WOUND_NAME,
    NECROTIC_WOUND_OP,
    FireProphecyDamageIntent,
    FireProphecyRummageIntent,
    NecroticWoundIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_hand_cards,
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
            "hand_card_ref",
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
class FireProphecyChoiceHandler:
    handler_id: str = FIRE_PROPHECY_HANDLER_ID
    operation: str = FIRE_PROPHECY_OP
    capability: str = FIRE_PROPHECY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (FIRE_PROPHECY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creature_refs = legal_battlefield_creatures(host_or_query)
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{FIRE_PROPHECY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creature_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIRE_PROPHECY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": FIRE_PROPHECY_DAMAGE_AMOUNT,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal creature target for Fire Prophecy: {target_ref}")
        damage_intent = FireProphecyDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=FIRE_PROPHECY_DAMAGE_AMOUNT,
        )
        rummage_effect = FrozenMap(
            {
                "op": FIRE_PROPHECY_RUMMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(damage_intent,),
            prepend_effects=(rummage_effect,),
        )


@dataclass(frozen=True)
class FireProphecyRummageChoiceHandler:
    handler_id: str = FIRE_PROPHECY_RUMMAGE_HANDLER_ID
    operation: str = FIRE_PROPHECY_RUMMAGE_OP
    capability: str = FIRE_PROPHECY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 121.1", "CR 400.7")
    capability_dependencies: tuple[str, ...] = (FIRE_PROPHECY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_cards(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{FIRE_PROPHECY_NAME}: You may put a card from your hand on the bottom of your library. If you do, draw a card.",
            choice=ScalarChoice(
                field_name="hand_card_ref",
                legal_values=(FIRE_PROPHECY_OPTION_DECLINE, *hand_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIRE_PROPHECY_NAME,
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
        raw_choice = _extract_single_ref(response, "hand_card_ref")
        if raw_choice == FIRE_PROPHECY_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    FireProphecyRummageIntent(
                        controller=controller,
                        source_ref=source_ref,
                        card_ref="",
                    ),
                )
            )
        legal = set(legal_hand_cards(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal hand card for Fire Prophecy: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                FireProphecyRummageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=raw_choice,
                ),
            )
        )


@dataclass(frozen=True)
class NecroticWoundChoiceHandler:
    handler_id: str = NECROTIC_WOUND_HANDLER_ID
    operation: str = NECROTIC_WOUND_OP
    capability: str = NECROTIC_WOUND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2b", "CR 608.2h", "CR 613.4c", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = (NECROTIC_WOUND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creature_refs = legal_battlefield_creatures(host_or_query)
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{NECROTIC_WOUND_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creature_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": NECROTIC_WOUND_NAME,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal creature target for Necrotic Wound: {target_ref}")
        turn_seq = _current_turn_sequence(host_or_query)
        intent = NecroticWoundIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_03_CHOICE_HANDLERS: tuple[Any, ...] = (
    FireProphecyChoiceHandler(),
    FireProphecyRummageChoiceHandler(),
    NecroticWoundChoiceHandler(),
)
