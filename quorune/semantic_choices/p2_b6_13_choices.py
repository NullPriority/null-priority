"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-253``
(``p2-b6-13``).

1. ``BloodOnTheSnowChoiceHandler`` — Modal choice between destroying all
   creatures or destroying all planeswalkers, then prepends the graveyard
   return choice (creature or planeswalker with mana value <= snow mana spent).
2. ``BloodOnTheSnowReturnChoiceHandler`` — Chooses a creature or planeswalker
   card with mana value X or less from the controller's graveyard to return to
   the battlefield.
3. ``BurnDownTheHouseChoiceHandler`` — Modal choice between dealing 5 damage
   to each creature and each planeswalker, or creating three 1/1 red Devil
   creature tokens with haste until end of turn and a dies trigger.
4. ``DevilTokenDiesChoiceHandler`` — Targets any player, creature, or
   planeswalker to deal 1 damage when a Devil token dies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_13_runtime import (
    BDTH_MODES,
    BLOOD_ON_THE_SNOW_CAPABILITY,
    BLOOD_ON_THE_SNOW_HANDLER_ID,
    BLOOD_ON_THE_SNOW_NAME,
    BLOOD_ON_THE_SNOW_OP,
    BLOOD_ON_THE_SNOW_RETURN_HANDLER_ID,
    BLOOD_ON_THE_SNOW_RETURN_OP,
    BOTS_MODES,
    BURN_DOWN_THE_HOUSE_CAPABILITY,
    BURN_DOWN_THE_HOUSE_HANDLER_ID,
    BURN_DOWN_THE_HOUSE_NAME,
    BURN_DOWN_THE_HOUSE_OP,
    DEVIL_TOKEN_DIES_HANDLER_ID,
    DEVIL_TOKEN_DIES_OP,
    BloodOnTheSnowDestroyIntent,
    BloodOnTheSnowReturnIntent,
    BurnDownTheHouseIntent,
    DevilTokenDiesIntent,
    legal_blood_on_the_snow_return_refs,
    legal_devil_damage_targets,
    parse_damage_target,
    resolve_snow_mana_spent,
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
            "mode",
            "card_ref",
            "target_ref",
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
class BloodOnTheSnowChoiceHandler:
    handler_id: str = BLOOD_ON_THE_SNOW_HANDLER_ID
    operation: str = BLOOD_ON_THE_SNOW_OP
    capability: str = BLOOD_ON_THE_SNOW_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.4h", "CR 202.3", "CR 608.2c", "CR 700.2", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (BLOOD_ON_THE_SNOW_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        snow_spent = resolve_snow_mana_spent(item, effect)
        request = SemanticChoiceRequest(
            prompt=f"{BLOOD_ON_THE_SNOW_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=BOTS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_ON_THE_SNOW_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "snow_mana_spent": snow_spent,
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
        snow_spent = resolve_snow_mana_spent(item, effect)
        mode = _extract_single_value(response, "mode")
        if mode not in BOTS_MODES:
            raise SemanticChoiceError(f"Illegal {BLOOD_ON_THE_SNOW_NAME} mode: {mode}")
        intent = BloodOnTheSnowDestroyIntent(
            controller=controller,
            source_ref=source_ref,
            mode=mode,
            snow_mana_spent=snow_spent,
        )
        return_effect = FrozenMap(
            {
                "op": BLOOD_ON_THE_SNOW_RETURN_OP,
                "p2_b6_13_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "snow_mana_spent": snow_spent,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(return_effect,),
        )


@dataclass(frozen=True)
class BloodOnTheSnowReturnChoiceHandler:
    handler_id: str = BLOOD_ON_THE_SNOW_RETURN_HANDLER_ID
    operation: str = BLOOD_ON_THE_SNOW_RETURN_OP
    capability: str = BLOOD_ON_THE_SNOW_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.4h", "CR 202.3", "CR 608.2c")
    capability_dependencies: tuple[str, ...] = (BLOOD_ON_THE_SNOW_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        snow_spent = resolve_snow_mana_spent(item, effect)
        legal_refs = legal_blood_on_the_snow_return_refs(host_or_query, controller, snow_spent)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_cards"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLOOD_ON_THE_SNOW_NAME}: Return a creature or planeswalker card "
                f"with mana value {snow_spent} or less from your graveyard to the battlefield."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLOOD_ON_THE_SNOW_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "snow_mana_spent": snow_spent,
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
        snow_spent = resolve_snow_mana_spent(item, effect)
        card_ref = _extract_single_value(response, "card_ref")
        legal = set(legal_blood_on_the_snow_return_refs(host_or_query, controller, snow_spent))
        if card_ref not in legal:
            raise SemanticChoiceError(f"Illegal {BLOOD_ON_THE_SNOW_NAME} return card: {card_ref}")
        intent = BloodOnTheSnowReturnIntent(
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            snow_mana_spent=snow_spent,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class BurnDownTheHouseChoiceHandler:
    handler_id: str = BURN_DOWN_THE_HOUSE_HANDLER_ID
    operation: str = BURN_DOWN_THE_HOUSE_OP
    capability: str = BURN_DOWN_THE_HOUSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 120.3", "CR 608.2", "CR 700.2", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (BURN_DOWN_THE_HOUSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{BURN_DOWN_THE_HOUSE_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=BDTH_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURN_DOWN_THE_HOUSE_NAME,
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
        mode = _extract_single_value(response, "mode")
        if mode not in BDTH_MODES:
            raise SemanticChoiceError(f"Illegal {BURN_DOWN_THE_HOUSE_NAME} mode: {mode}")
        intent = BurnDownTheHouseIntent(
            controller=controller,
            source_ref=source_ref,
            mode=mode,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class DevilTokenDiesChoiceHandler:
    handler_id: str = DEVIL_TOKEN_DIES_HANDLER_ID
    operation: str = DEVIL_TOKEN_DIES_OP
    capability: str = BURN_DOWN_THE_HOUSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 603.1", "CR 700.4")
    capability_dependencies: tuple[str, ...] = (BURN_DOWN_THE_HOUSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_devil_damage_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt="Devil token dies: Choose any target to deal 1 damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": "Devil",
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
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_devil_damage_targets(host_or_query))
        target_kind, target_id = parse_damage_target(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal Devil token target: {raw_target}")
        intent = DevilTokenDiesIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_13_CHOICE_HANDLERS: tuple[Any, ...] = (
    BloodOnTheSnowChoiceHandler(),
    BloodOnTheSnowReturnChoiceHandler(),
    BurnDownTheHouseChoiceHandler(),
    DevilTokenDiesChoiceHandler(),
)
