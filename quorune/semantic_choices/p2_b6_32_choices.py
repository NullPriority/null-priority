"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-272``
(``p2-b6-32``).

1. ``NimbleHobbitChoiceHandler`` — Attack trigger optional cost: decline,
   pay ``{2}{W}``, or sacrifice a Food you control. When paid, prepends
   ``p2_b6_32_nimble_hobbit_tap``.
2. ``NimbleHobbitTapChoiceHandler`` — Reflexive target choice: tap target
   creature an opponent controls.
3. ``PippinsBraveryChoiceHandler`` — Selects target creature on the
   battlefield; if controller controls a Food, prepends
   ``p2_b6_32_pippins_bravery_food``, otherwise emits ``PippinsBraveryIntent``
   with no Food sacrificed (+2/+2 until end of turn).
4. ``PippinsBraveryFoodChoiceHandler`` — Optional Food sacrifice: sacrifice a
   Food for +4/+4 or decline for +2/+2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_32_runtime import (
    NIMBLE_HOBBIT_CAPABILITY,
    NIMBLE_HOBBIT_HANDLER_ID,
    NIMBLE_HOBBIT_NAME,
    NIMBLE_HOBBIT_OP,
    NIMBLE_HOBBIT_TAP_HANDLER_ID,
    NIMBLE_HOBBIT_TAP_OP,
    OPTION_DECLINE,
    OPTION_PAY_MANA,
    PIPPINS_BRAVERY_CAPABILITY,
    PIPPINS_BRAVERY_FOOD_HANDLER_ID,
    PIPPINS_BRAVERY_FOOD_OP,
    PIPPINS_BRAVERY_HANDLER_ID,
    PIPPINS_BRAVERY_NAME,
    PIPPINS_BRAVERY_OP,
    SACRIFICE_FOOD_PREFIX,
    NimbleHobbitCostIntent,
    NimbleHobbitTapIntent,
    PippinsBraveryIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_controlled_foods,
    legal_nimble_hobbit_options,
    legal_opponent_creatures,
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
            "cost_choice",
            "food_choice",
            "target_ref",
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
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class NimbleHobbitChoiceHandler:
    handler_id: str = NIMBLE_HOBBIT_HANDLER_ID
    operation: str = NIMBLE_HOBBIT_OP
    capability: str = NIMBLE_HOBBIT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 400.7", "CR 603.12", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (NIMBLE_HOBBIT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        options = legal_nimble_hobbit_options(host_or_query, controller)
        if len(options) <= 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_food_or_mana_to_pay"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NIMBLE_HOBBIT_NAME}: You may sacrifice a Food or pay {{2}}{{W}}.",
            choice=ScalarChoice(
                field_name="cost_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIMBLE_HOBBIT_NAME,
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
        raw_choice = _extract_single_value(response, "cost_choice")
        legal = set(legal_nimble_hobbit_options(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Nimble Hobbit choice: {raw_choice}")
        if raw_choice == OPTION_DECLINE:
            return SemanticChoiceCompletion(
                intents=(
                    NimbleHobbitCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=OPTION_DECLINE,
                    ),
                )
            )
        if raw_choice == OPTION_PAY_MANA:
            cost_intent = NimbleHobbitCostIntent(
                controller=controller,
                source_ref=source_ref,
                mode=OPTION_PAY_MANA,
            )
        else:
            food_ref = raw_choice[len(SACRIFICE_FOOD_PREFIX):]
            cost_intent = NimbleHobbitCostIntent(
                controller=controller,
                source_ref=source_ref,
                mode="sacrifice_food",
                food_ref=food_ref,
            )
        tap_effect = FrozenMap(
            {
                "op": NIMBLE_HOBBIT_TAP_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(cost_intent,),
            prepend_effects=(tap_effect,),
        )


@dataclass(frozen=True)
class NimbleHobbitTapChoiceHandler:
    handler_id: str = NIMBLE_HOBBIT_TAP_HANDLER_ID
    operation: str = NIMBLE_HOBBIT_TAP_OP
    capability: str = NIMBLE_HOBBIT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.12", "CR 608.2b", "CR 701.21")
    capability_dependencies: tuple[str, ...] = (NIMBLE_HOBBIT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NIMBLE_HOBBIT_NAME}: Tap target creature an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(opp_refs)),
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIMBLE_HOBBIT_NAME,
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
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal opponent creature target for Nimble Hobbit: {target_ref}")
        return SemanticChoiceCompletion(
            intents=(
                NimbleHobbitTapIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            )
        )


@dataclass(frozen=True)
class PippinsBraveryChoiceHandler:
    handler_id: str = PIPPINS_BRAVERY_HANDLER_ID
    operation: str = PIPPINS_BRAVERY_OP
    capability: str = PIPPINS_BRAVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (PIPPINS_BRAVERY_CAPABILITY,)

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
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{PIPPINS_BRAVERY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIPPINS_BRAVERY_NAME,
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
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal creature target for Pippin's Bravery: {target_ref}")
        foods = legal_controlled_foods(host_or_query, controller)
        if not foods:
            return SemanticChoiceCompletion(
                intents=(
                    PippinsBraveryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        food_ref="",
                        turn_sequence=_current_turn_sequence(host_or_query),
                    ),
                )
            )
        next_effect = FrozenMap(
            {
                "op": PIPPINS_BRAVERY_FOOD_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class PippinsBraveryFoodChoiceHandler:
    handler_id: str = PIPPINS_BRAVERY_FOOD_HANDLER_ID
    operation: str = PIPPINS_BRAVERY_FOOD_OP
    capability: str = PIPPINS_BRAVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 400.7", "CR 608.2", "CR 613.4c", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (PIPPINS_BRAVERY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        foods = legal_controlled_foods(host_or_query, controller)
        options = (OPTION_DECLINE, *foods)
        request = SemanticChoiceRequest(
            prompt=f"{PIPPINS_BRAVERY_NAME}: You may sacrifice a Food for +4/+4 (otherwise +2/+2).",
            choice=ScalarChoice(
                field_name="food_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIPPINS_BRAVERY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        target_ref = str(effect.get("target_ref") or "")
        raw_choice = _extract_single_value(response, "food_choice")
        if raw_choice == OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    PippinsBraveryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        food_ref="",
                        turn_sequence=_current_turn_sequence(host_or_query),
                    ),
                )
            )
        legal_foods = set(legal_controlled_foods(host_or_query, controller))
        if raw_choice not in legal_foods:
            raise SemanticChoiceError(f"Illegal Food sacrifice choice for Pippin's Bravery: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                PippinsBraveryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    food_ref=raw_choice,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            )
        )


P2_B6_32_CHOICE_HANDLERS: tuple[Any, ...] = (
    NimbleHobbitChoiceHandler(),
    NimbleHobbitTapChoiceHandler(),
    PippinsBraveryChoiceHandler(),
    PippinsBraveryFoodChoiceHandler(),
)
