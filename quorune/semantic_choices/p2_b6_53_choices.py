"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-293``
(``p2-b6-53``).

1. ``SparkOfCreativityChoiceHandler`` — Chooses target creature on the
   battlefield, emits ``SparkOfCreativityExileIntent`` to exile the top card
   of controller's library, and prepends ``p2_b6_53_spark_of_creativity_choice``.
2. ``SparkOfCreativityDecisionChoiceHandler`` — Lets controller either have
   Spark of Creativity deal damage equal to the exiled card's mana value to
   that creature, or play that card until end of turn.
3. ``TragicLessonDrawChoiceHandler`` — Auto-continues and emits
   ``TragicLessonDrawIntent(count=2)``.
4. ``TragicLessonChooseHandler`` — Lets controller either return a land they
   control to its owner's hand or discard a card (directly picks a card to
   discard if controller controls no lands).
5. ``TragicLessonReturnLandChoiceHandler`` — Picks a controlled land to return
   to its owner's hand.
6. ``TragicLessonDiscardChoiceHandler`` — Picks a card in hand to discard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_53_runtime import (
    SPARK_CAPABILITY,
    SPARK_DECISION_HANDLER_ID,
    SPARK_DECISION_OP,
    SPARK_HANDLER_ID,
    SPARK_MODE_DEAL_DAMAGE,
    SPARK_MODE_PLAY_UNTIL_EOT,
    SPARK_NAME,
    SPARK_OP,
    TRAGIC_ACTION_DISCARD,
    TRAGIC_ACTION_RETURN_LAND,
    TRAGIC_CAPABILITY,
    TRAGIC_CHOOSE_HANDLER_ID,
    TRAGIC_CHOOSE_OP,
    TRAGIC_DISCARD_HANDLER_ID,
    TRAGIC_DISCARD_OP,
    TRAGIC_DRAW_HANDLER_ID,
    TRAGIC_DRAW_OP,
    TRAGIC_NAME,
    TRAGIC_RETURN_LAND_HANDLER_ID,
    TRAGIC_RETURN_LAND_OP,
    SparkOfCreativityExileIntent,
    SparkOfCreativityResolveIntent,
    TragicLessonDiscardIntent,
    TragicLessonDrawIntent,
    TragicLessonReturnLandIntent,
    _current_turn_sequence,
    latest_spark_exile_record,
    legal_battlefield_creatures,
    legal_controlled_lands,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class SparkOfCreativityChoiceHandler:
    handler_id: str = SPARK_HANDLER_ID
    operation: str = SPARK_OP
    capability: str = SPARK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 202.3",
        "CR 400.7",
        "CR 406.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SPARK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SPARK_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPARK_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target creature for {SPARK_NAME}: {target_ref!r}"
            )
        decision_effect = FrozenMap(
            {
                "op": SPARK_DECISION_OP,
                "p2_b6_53_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                SparkOfCreativityExileIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(decision_effect,),
        )


@dataclass(frozen=True)
class SparkOfCreativityDecisionChoiceHandler:
    handler_id: str = SPARK_DECISION_HANDLER_ID
    operation: str = SPARK_DECISION_OP
    capability: str = SPARK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 202.3",
        "CR 400.7",
        "CR 406.1",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SPARK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        exiled_ref = str(effect.get("exiled_ref") or "")
        mana_value = effect.get("mana_value")

        if not exiled_ref:
            record = latest_spark_exile_record(
                host_or_query, controller, source_ref, target_ref
            )
            if record is None or record.get("fizzled") or record.get("library_empty"):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_exiled_card"),
                    continuation_effect=FrozenMap({}),
                )
            exiled_ref = str(record.get("exiled_ref") or "")
            mana_value = int(record.get("mana_value", 0) or 0)
            if not exiled_ref:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_exiled_card"),
                    continuation_effect=FrozenMap({}),
                )
        else:
            mana_value = int(mana_value or 0)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["target_ref"] = target_ref
        cont["exiled_ref"] = exiled_ref
        cont["mana_value"] = max(0, int(mana_value))

        request = SemanticChoiceRequest(
            prompt=(
                f"{SPARK_NAME}: Choose whether to deal {cont['mana_value']} damage "
                f"to {target_ref} or play {exiled_ref} until end of turn."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=(SPARK_MODE_DEAL_DAMAGE, SPARK_MODE_PLAY_UNTIL_EOT),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPARK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "exiled_ref": exiled_ref,
                    "mana_value": cont["mana_value"],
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
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        exiled_ref = str(effect.get("exiled_ref") or "")
        mana_value = max(0, int(effect.get("mana_value", 0) or 0))
        decision = _extract_single_value(response, "decision")
        if decision not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal decision for {SPARK_NAME}: {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SparkOfCreativityResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    exiled_ref=exiled_ref,
                    mana_value=mana_value,
                    mode=decision,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonDrawChoiceHandler:
    handler_id: str = TRAGIC_DRAW_HANDLER_ID
    operation: str = TRAGIC_DRAW_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="draw_two_cards"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                TragicLessonDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    count=2,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(f"{TRAGIC_DRAW_OP} auto-continues and takes no response")


@dataclass(frozen=True)
class TragicLessonChooseHandler:
    handler_id: str = TRAGIC_CHOOSE_HANDLER_ID
    operation: str = TRAGIC_CHOOSE_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        lands = legal_controlled_lands(host_or_query, controller)
        hand = legal_hand_cards(host_or_query, controller)
        if not lands:
            if not hand:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_land_and_empty_hand"),
                    continuation_effect=FrozenMap({}),
                )
            request = SemanticChoiceRequest(
                prompt=f"{TRAGIC_NAME}: Choose a card in hand to discard.",
                choice=ObjectChoice(
                    field_name="card_ref",
                    zones=("hand",),
                    legal_refs=hand,
                    minimum=1,
                    maximum=min(1, len(hand)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": TRAGIC_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "forced_discard": True,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{TRAGIC_NAME}: Return a land you control to its owner's hand, "
                "or discard a card."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=(TRAGIC_ACTION_RETURN_LAND, TRAGIC_ACTION_DISCARD),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_land_count": len(lands),
                    "hand_count": len(hand),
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
        if isinstance(request.choice, ObjectChoice):
            card_ref = _extract_single_value(response, "card_ref")
            if card_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal discard card for {TRAGIC_NAME}: {card_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    TragicLessonDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        card_ref=card_ref,
                    ),
                ),
            )
        action = _extract_single_value(response, "action")
        if action not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal action for {TRAGIC_NAME}: {action!r}"
            )
        follow_op = (
            TRAGIC_RETURN_LAND_OP
            if action == TRAGIC_ACTION_RETURN_LAND
            else TRAGIC_DISCARD_OP
        )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": follow_op,
                        "p2_b6_53_version": 1,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonReturnLandChoiceHandler:
    handler_id: str = TRAGIC_RETURN_LAND_HANDLER_ID
    operation: str = TRAGIC_RETURN_LAND_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        lands = legal_controlled_lands(host_or_query, controller)
        if not lands:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_lands"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TRAGIC_NAME}: Choose a land you control to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="land_ref",
                zones=("battlefield",),
                legal_refs=lands,
                minimum=1,
                maximum=min(1, len(lands)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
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
        land_ref = _extract_single_value(response, "land_ref")
        if land_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal land to return for {TRAGIC_NAME}: {land_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TragicLessonReturnLandIntent(
                    controller=controller,
                    source_ref=source_ref,
                    land_ref=land_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class TragicLessonDiscardChoiceHandler:
    handler_id: str = TRAGIC_DISCARD_HANDLER_ID
    operation: str = TRAGIC_DISCARD_OP
    capability: str = TRAGIC_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (TRAGIC_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand = legal_hand_cards(host_or_query, controller)
        if not hand:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TRAGIC_NAME}: Choose a card in hand to discard.",
            choice=ObjectChoice(
                field_name="card_ref",
                zones=("hand",),
                legal_refs=hand,
                minimum=1,
                maximum=min(1, len(hand)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TRAGIC_NAME,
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
        card_ref = _extract_single_value(response, "card_ref")
        if card_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard card for {TRAGIC_NAME}: {card_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                TragicLessonDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_ref=card_ref,
                ),
            ),
        )


P2_B6_53_CHOICE_HANDLERS = (
    SparkOfCreativityChoiceHandler(),
    SparkOfCreativityDecisionChoiceHandler(),
    TragicLessonDrawChoiceHandler(),
    TragicLessonChooseHandler(),
    TragicLessonReturnLandChoiceHandler(),
    TragicLessonDiscardChoiceHandler(),
)
