"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-275``
(``p2-b6-35``).

1. ``UnsealTheNecropolisChoiceHandler`` — Emits
   ``UnsealTheNecropolisMillIntent`` so each player mills three cards, then
   prepends the follow-up graveyard-to-hand return choice.
2. ``UnsealTheNecropolisReturnChoiceHandler`` — Allows the controller to
   return up to two distinct creature cards from their graveyard to their hand.
3. ``ElrondScryCountersChoiceHandler`` — Allows the controller to choose up to
   X distinct target creatures on the battlefield (where X is the number of
   cards looked at while scrying) to receive a +1/+1 counter.
4. ``ElrondTargetDrawChoiceHandler`` — Optional draw ("you may draw a card")
   when a creature you control with a +1/+1 counter becomes the target of a
   spell or ability an opponent controls.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_35_runtime import (
    ELROND_NAME,
    ELROND_SCRY_CAPABILITY,
    ELROND_SCRY_HANDLER_ID,
    ELROND_SCRY_OP,
    ELROND_TARGET_CAPABILITY,
    ELROND_TARGET_HANDLER_ID,
    ELROND_TARGET_OP,
    UNSEAL_MAX_RETURN,
    UNSEAL_MILL_COUNT,
    UNSEAL_THE_NECROPOLIS_CAPABILITY,
    UNSEAL_THE_NECROPOLIS_HANDLER_ID,
    UNSEAL_THE_NECROPOLIS_NAME,
    UNSEAL_THE_NECROPOLIS_OP,
    UNSEAL_THE_NECROPOLIS_RETURN_HANDLER_ID,
    UNSEAL_THE_NECROPOLIS_RETURN_OP,
    ElrondScryCountersIntent,
    ElrondTargetDrawIntent,
    UnsealTheNecropolisMillIntent,
    UnsealTheNecropolisReturnIntent,
    _card_by_ref,
    _current_turn_sequence,
    _extract_scry_count,
    _is_creature_card,
    _is_phased_out,
    _nonneg_int,
    _plus_one_counter_count,
    legal_battlefield_creatures,
    legal_graveyard_creature_cards,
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


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "return_refs",
            "target_refs",
            "selected_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_yes_no(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in ("yes", "true", "draw", "accept"):
            return True
        if norm in ("no", "false", "decline", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "draw", "accept", "value", "choice"):
            if key in response:
                return _extract_yes_no(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported yes/no response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class UnsealTheNecropolisChoiceHandler:
    handler_id: str = UNSEAL_THE_NECROPOLIS_HANDLER_ID
    operation: str = UNSEAL_THE_NECROPOLIS_OP
    capability: str = UNSEAL_THE_NECROPOLIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (UNSEAL_THE_NECROPOLIS_CAPABILITY,)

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
        mill_count = _nonneg_int(effect.get("mill_count"), UNSEAL_MILL_COUNT)
        request = SemanticChoiceRequest(
            prompt=f"{UNSEAL_THE_NECROPOLIS_NAME}: Each player mills {mill_count} cards.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSEAL_THE_NECROPOLIS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mill_count": mill_count,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        mill_count = _nonneg_int(effect.get("mill_count"), UNSEAL_MILL_COUNT)
        intent = UnsealTheNecropolisMillIntent(
            source_ref=source_ref,
            controller=controller,
            mill_count=mill_count,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        followup = FrozenMap(
            {
                "op": UNSEAL_THE_NECROPOLIS_RETURN_OP,
                "p2_b6_35_version": 1,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(followup,),
        )


@dataclass(frozen=True)
class UnsealTheNecropolisReturnChoiceHandler:
    handler_id: str = UNSEAL_THE_NECROPOLIS_RETURN_HANDLER_ID
    operation: str = UNSEAL_THE_NECROPOLIS_RETURN_OP
    capability: str = UNSEAL_THE_NECROPOLIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (UNSEAL_THE_NECROPOLIS_CAPABILITY,)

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
        legal_refs = legal_graveyard_creature_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_cards_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        max_return = min(UNSEAL_MAX_RETURN, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Return up to {max_return} creature "
                "card(s) from your graveyard to your hand."
            ),
            choice=ObjectChoice(
                field_name="return_refs",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=0,
                maximum=max_return,
                optional=True,
                distinct=True,
                owner_relation="you",
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSEAL_THE_NECROPOLIS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "max_return": max_return,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        legal_refs = set(legal_graveyard_creature_cards(host_or_query, controller))
        selected = _extract_multi_refs(response, "return_refs")
        if len(selected) > UNSEAL_MAX_RETURN:
            raise SemanticChoiceError(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Select at most {UNSEAL_MAX_RETURN} creature cards."
            )
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Selected creature refs must be distinct."
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{UNSEAL_THE_NECROPOLIS_NAME}: Illegal graveyard creature ref: {ref}"
                )
        intent = UnsealTheNecropolisReturnIntent(
            source_ref=source_ref,
            controller=controller,
            return_refs=selected,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class ElrondScryCountersChoiceHandler:
    handler_id: str = ELROND_SCRY_HANDLER_ID
    operation: str = ELROND_SCRY_OP
    capability: str = ELROND_SCRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 603.2", "CR 608.2b", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (ELROND_SCRY_CAPABILITY,)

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
        scry_count = _extract_scry_count(effect, item)
        if scry_count <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_looked_at_while_scrying"),
                continuation_effect=FrozenMap({}),
            )
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        max_targets = min(scry_count, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{ELROND_NAME}: Put a +1/+1 counter on each of up to {max_targets} "
                "target creature(s)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=max_targets,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": scry_count,
                    "max_targets": max_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "scry_count": scry_count}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        scry_count = _extract_scry_count(effect, item)
        legal_refs = set(legal_battlefield_creatures(host_or_query))
        selected = _extract_multi_refs(response, "target_refs")
        if len(selected) > scry_count:
            raise SemanticChoiceError(
                f"{ELROND_NAME}: Select at most {scry_count} target creatures."
            )
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(
                f"{ELROND_NAME}: Selected creature refs must be distinct."
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{ELROND_NAME}: Illegal creature target ref: {ref}"
                )
        intent = ElrondScryCountersIntent(
            source_ref=source_ref,
            controller=controller,
            scry_count=scry_count,
            target_refs=selected,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class ElrondTargetDrawChoiceHandler:
    handler_id: str = ELROND_TARGET_HANDLER_ID
    operation: str = ELROND_TARGET_OP
    capability: str = ELROND_TARGET_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 122.1a", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (ELROND_TARGET_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or "")
        targeting_controller = str(effect.get("targeting_controller") or "")

        if targeting_controller and targeting_controller == controller:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="targeting_controller_not_opponent"),
                continuation_effect=FrozenMap({}),
            )
        if target_ref:
            card = _card_by_ref(host_or_query, target_ref)
            if (
                card is None
                or getattr(card, "zone", None) != "battlefield"
                or _is_phased_out(card)
                or getattr(card, "controller", None) != controller
                or not _is_creature_card(host_or_query, card)
                or _plus_one_counter_count(card) <= 0
            ):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="target_not_controlled_creature_with_plus_one_counter"
                    ),
                    continuation_effect=FrozenMap({}),
                )

        request = SemanticChoiceRequest(
            prompt=f"{ELROND_NAME}: You may draw a card.",
            choice=ScalarChoice(
                field_name="draw",
                legal_values=("yes", "no"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "targeting_controller": targeting_controller,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        targeting_controller = str(effect.get("targeting_controller") or "")
        draw = _extract_yes_no(response, "draw")
        intent = ElrondTargetDrawIntent(
            source_ref=source_ref,
            controller=controller,
            target_ref=target_ref,
            targeting_controller=targeting_controller,
            draw=draw,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B6_35_CHOICE_HANDLERS: tuple[Any, ...] = (
    UnsealTheNecropolisChoiceHandler(),
    UnsealTheNecropolisReturnChoiceHandler(),
    ElrondScryCountersChoiceHandler(),
    ElrondTargetDrawChoiceHandler(),
)
