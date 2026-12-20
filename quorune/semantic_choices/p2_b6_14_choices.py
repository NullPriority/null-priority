"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-254``
(``p2-b6-14``).

1. ``TenaciousUnderdogBlitzChoiceHandler`` — Casts Tenacious Underdog from hand
   for its blitz cost ``{2}{B}{B}, Pay 2 life``.
2. ``TenaciousUnderdogGraveyardBlitzChoiceHandler`` — Casts Tenacious Underdog
   from its owner's graveyard using its blitz ability.
3. ``TenaciousUnderdogBlitzDieChoiceHandler`` — Resolves the blitz death
   trigger to draw a card.
4. ``TenaciousUnderdogBlitzSacChoiceHandler`` — Resolves the delayed end-step
   blitz sacrifice trigger.
5. ``BrazenBlademasterAttackChoiceHandler`` — Resolves the intervening-if attack
   trigger (two or more artifacts) granting ``+2/+1`` until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_14_runtime import (
    BRAZEN_BLADEMASTER_CAPABILITY,
    BRAZEN_BLADEMASTER_CHOICE_RESOLVE,
    BRAZEN_BLADEMASTER_HANDLER_ID,
    BRAZEN_BLADEMASTER_NAME,
    BRAZEN_BLADEMASTER_OP,
    TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,
    TENACIOUS_UNDERDOG_BLITZ_DIE_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_DIE_OP,
    TENACIOUS_UNDERDOG_BLITZ_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_LIFE_COST,
    TENACIOUS_UNDERDOG_BLITZ_MANA_COST,
    TENACIOUS_UNDERDOG_BLITZ_OP,
    TENACIOUS_UNDERDOG_BLITZ_SAC_HANDLER_ID,
    TENACIOUS_UNDERDOG_BLITZ_SAC_OP,
    TENACIOUS_UNDERDOG_CHOICE_CAST,
    TENACIOUS_UNDERDOG_CHOICE_DECLINE,
    TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY,
    TENACIOUS_UNDERDOG_GY_BLITZ_HANDLER_ID,
    TENACIOUS_UNDERDOG_GY_BLITZ_OP,
    TENACIOUS_UNDERDOG_NAME,
    BrazenBlademasterAttackIntent,
    TenaciousUnderdogBlitzCastIntent,
    TenaciousUnderdogBlitzDieIntent,
    TenaciousUnderdogBlitzSacIntent,
    _card_by_object_id_or_ref,
    brazen_blademaster_condition_met,
    can_cast_tenacious_underdog_with_blitz,
    count_controlled_artifacts,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "action", "choice", "value", "decision"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported scalar response for {field_name}: {type(response).__name__}")


def _prepare_blitz_choice(
    *,
    handler: Any,
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    from_graveyard: bool,
) -> SemanticChoicePreparation:
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
    card = _card_by_object_id_or_ref(host_or_query, source_ref)
    check_mana = bool(effect.get("pay_mana", False))
    if not can_cast_tenacious_underdog_with_blitz(
        host_or_query,
        card,
        controller,
        from_graveyard=from_graveyard,
        check_mana=check_mana,
    ):
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="cannot_cast_tenacious_underdog_blitz_from_graveyard"
                if from_graveyard
                else "cannot_cast_tenacious_underdog_blitz"
            ),
            continuation_effect=FrozenMap({}),
        )
    zone_label = "graveyard" if from_graveyard else "hand"
    request = SemanticChoiceRequest(
        prompt=(
            f"{TENACIOUS_UNDERDOG_NAME}: Cast from {zone_label} using blitz "
            f"({TENACIOUS_UNDERDOG_BLITZ_MANA_COST}, Pay {TENACIOUS_UNDERDOG_BLITZ_LIFE_COST} life)?"
        ),
        choice=ScalarChoice(
            field_name="decision",
            legal_values=(TENACIOUS_UNDERDOG_CHOICE_CAST, TENACIOUS_UNDERDOG_CHOICE_DECLINE),
        ),
        public_context=FrozenMap(
            {
                "card_name": TENACIOUS_UNDERDOG_NAME,
                "capability": handler.capability,
                "controller": controller,
                "source_ref": source_ref,
                "from_graveyard": from_graveyard,
                "mana_cost": TENACIOUS_UNDERDOG_BLITZ_MANA_COST,
                "life_cost": TENACIOUS_UNDERDOG_BLITZ_LIFE_COST,
            }
        ),
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=FrozenMap(dict(effect)),
    )


def _complete_blitz_choice(
    *,
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    response: Any,
    from_graveyard: bool,
) -> SemanticChoiceCompletion:
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
    decision = _extract_scalar(response, "decision")
    if decision not in (TENACIOUS_UNDERDOG_CHOICE_CAST, TENACIOUS_UNDERDOG_CHOICE_DECLINE):
        raise SemanticChoiceError(f"Illegal blitz decision for {TENACIOUS_UNDERDOG_NAME}: {decision}")
    if decision == TENACIOUS_UNDERDOG_CHOICE_DECLINE:
        return SemanticChoiceCompletion(intents=())
    return SemanticChoiceCompletion(
        intents=(
            TenaciousUnderdogBlitzCastIntent(
                controller=controller,
                source_ref=source_ref,
                from_graveyard=from_graveyard,
                life_cost=int(effect.get("life_cost", TENACIOUS_UNDERDOG_BLITZ_LIFE_COST)),
                pay_mana=bool(effect.get("pay_mana", False)),
            ),
        )
    )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 119.4", "CR 400.7", "CR 603.7", "CR 702.152")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        return _prepare_blitz_choice(
            handler=self,
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            from_graveyard=bool(effect.get("from_graveyard", False)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return _complete_blitz_choice(
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            response=response,
            from_graveyard=bool(effect.get("from_graveyard", False)),
        )


@dataclass(frozen=True)
class TenaciousUnderdogGraveyardBlitzChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_GY_BLITZ_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_GY_BLITZ_OP
    capability: str = TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 601.2", "CR 702.152")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_GY_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        return _prepare_blitz_choice(
            handler=self,
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            from_graveyard=True,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return _complete_blitz_choice(
            host_or_query=host_or_query,
            item=item,
            effect=effect,
            response=response,
            from_graveyard=True,
        )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzDieChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_DIE_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_DIE_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 702.152a",)
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{TENACIOUS_UNDERDOG_NAME}: Resolve blitz death trigger (draw a card).",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": TENACIOUS_UNDERDOG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=FrozenMap(dict(effect)))

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for blitz death trigger: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                TenaciousUnderdogBlitzDieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    blitz_turn_sequence=int(effect.get("blitz_turn_sequence", 0) or 0),
                ),
            )
        )


@dataclass(frozen=True)
class TenaciousUnderdogBlitzSacChoiceHandler:
    handler_id: str = TENACIOUS_UNDERDOG_BLITZ_SAC_HANDLER_ID
    operation: str = TENACIOUS_UNDERDOG_BLITZ_SAC_OP
    capability: str = TENACIOUS_UNDERDOG_BLITZ_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.7", "CR 702.152a")
    capability_dependencies: tuple[str, ...] = (TENACIOUS_UNDERDOG_BLITZ_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{TENACIOUS_UNDERDOG_NAME}: Resolve blitz end-step sacrifice trigger.",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": TENACIOUS_UNDERDOG_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=FrozenMap(dict(effect)))

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for blitz sacrifice trigger: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                TenaciousUnderdogBlitzSacIntent(
                    controller=controller,
                    source_ref=source_ref,
                    blitz_turn_sequence=int(effect.get("blitz_turn_sequence", 0) or 0),
                ),
            )
        )


@dataclass(frozen=True)
class BrazenBlademasterAttackChoiceHandler:
    handler_id: str = BRAZEN_BLADEMASTER_HANDLER_ID
    operation: str = BRAZEN_BLADEMASTER_OP
    capability: str = BRAZEN_BLADEMASTER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1", "CR 603.4", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (BRAZEN_BLADEMASTER_CAPABILITY,)

    def prepare(self, host_or_query: Any, item: Any, effect: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        if not brazen_blademaster_condition_met(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="condition_not_met_fewer_than_two_artifacts"),
                continuation_effect=FrozenMap({}),
            )
        artifact_count = count_controlled_artifacts(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{BRAZEN_BLADEMASTER_NAME}: Resolve attack trigger (+2/+1 until end of turn).",
            choice=ScalarChoice(field_name="decision", legal_values=(BRAZEN_BLADEMASTER_CHOICE_RESOLVE,)),
            public_context=FrozenMap(
                {
                    "card_name": BRAZEN_BLADEMASTER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "artifact_count": artifact_count,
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
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", None) or getattr(item, "ref", "") or "")
        decision = _extract_scalar(response, "decision")
        if decision != BRAZEN_BLADEMASTER_CHOICE_RESOLVE:
            raise SemanticChoiceError(f"Illegal decision for {BRAZEN_BLADEMASTER_NAME}: {decision}")
        return SemanticChoiceCompletion(
            intents=(
                BrazenBlademasterAttackIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            )
        )


P2_B6_14_CHOICE_HANDLERS: tuple[Any, ...] = (
    TenaciousUnderdogBlitzChoiceHandler(),
    TenaciousUnderdogGraveyardBlitzChoiceHandler(),
    TenaciousUnderdogBlitzDieChoiceHandler(),
    TenaciousUnderdogBlitzSacChoiceHandler(),
    BrazenBlademasterAttackChoiceHandler(),
)
