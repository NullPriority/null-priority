"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-257``
(``p2-b6-17``).

1. ``DruidicRitualMillChoiceHandler`` — Optional choice to mill three cards;
   prepends creature and land return steps from the controller's graveyard.
2. ``DruidicRitualReturnCreatureChoiceHandler`` — Returns up to one creature
   card from the controller's graveyard to hand.
3. ``DruidicRitualReturnLandChoiceHandler`` — Returns up to one land card from
   the controller's graveyard to hand.
4. ``FaerieFencingChoiceHandler`` — Selects target creature on the battlefield
   and emits ``FaerieFencingIntent`` using X and the cast-time Faerie control
   snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_druidic_faerie_runtime import (
    DRUIDIC_RITUAL_CAPABILITY,
    DRUIDIC_RITUAL_CREATURE_HANDLER_ID,
    DRUIDIC_RITUAL_CREATURE_OP,
    DRUIDIC_RITUAL_HANDLER_ID,
    DRUIDIC_RITUAL_LAND_HANDLER_ID,
    DRUIDIC_RITUAL_LAND_OP,
    DRUIDIC_RITUAL_MILL_COUNT,
    DRUIDIC_RITUAL_NAME,
    DRUIDIC_RITUAL_OP,
    DRUIDIC_RITUAL_OPTION_NO,
    DRUIDIC_RITUAL_OPTION_YES,
    FAERIE_FENCING_CAPABILITY,
    FAERIE_FENCING_HANDLER_ID,
    FAERIE_FENCING_NAME,
    FAERIE_FENCING_OP,
    DruidicRitualMillIntent,
    DruidicRitualReturnIntent,
    FaerieFencingIntent,
    _current_turn_sequence,
    extract_controlled_faerie_on_cast,
    extract_x_value,
    legal_battlefield_creatures,
    legal_graveyard_cards_of_type,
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
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_creature_ref",
            "creature_ref",
            "land_ref",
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
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, (list, tuple)) and len(response) == 0:
        return None
    val = _extract_single_ref(response, field_name)
    if val in ("", "none", "decline"):
        return None
    return val


@dataclass(frozen=True)
class DruidicRitualMillChoiceHandler:
    handler_id: str = DRUIDIC_RITUAL_HANDLER_ID
    operation: str = DRUIDIC_RITUAL_OP
    capability: str = DRUIDIC_RITUAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (DRUIDIC_RITUAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{DRUIDIC_RITUAL_NAME}: You may mill {DRUIDIC_RITUAL_MILL_COUNT} cards.",
            choice=ScalarChoice(
                field_name="mill",
                legal_values=(DRUIDIC_RITUAL_OPTION_YES, DRUIDIC_RITUAL_OPTION_NO),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRUIDIC_RITUAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mill_count": DRUIDIC_RITUAL_MILL_COUNT,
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
        choice = _extract_single_ref(response, "mill").lower()
        if choice not in (DRUIDIC_RITUAL_OPTION_YES, DRUIDIC_RITUAL_OPTION_NO):
            raise SemanticChoiceError(f"Illegal mill choice for Druidic Ritual: {choice}")
        followups = (
            FrozenMap(
                {
                    "op": DRUIDIC_RITUAL_CREATURE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
            FrozenMap(
                {
                    "op": DRUIDIC_RITUAL_LAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        if choice == DRUIDIC_RITUAL_OPTION_YES:
            return SemanticChoiceCompletion(
                intents=(
                    DruidicRitualMillIntent(
                        controller=controller,
                        source_ref=source_ref,
                        count=DRUIDIC_RITUAL_MILL_COUNT,
                    ),
                ),
                prepend_effects=followups,
            )
        return SemanticChoiceCompletion(prepend_effects=followups)


@dataclass(frozen=True)
class DruidicRitualReturnCreatureChoiceHandler:
    handler_id: str = DRUIDIC_RITUAL_CREATURE_HANDLER_ID
    operation: str = DRUIDIC_RITUAL_CREATURE_OP
    capability: str = DRUIDIC_RITUAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2",)
    capability_dependencies: tuple[str, ...] = (DRUIDIC_RITUAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_graveyard_cards_of_type(host_or_query, controller, "creature")
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_card_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DRUIDIC_RITUAL_NAME}: Return up to one creature card from your graveyard to your hand.",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=creatures,
                zones=("graveyard",),
                minimum=0,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRUIDIC_RITUAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "required_type": "creature",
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
        selected = _extract_optional_ref(response, "creature_ref")
        if selected is None:
            return SemanticChoiceCompletion()
        legal = set(legal_graveyard_cards_of_type(host_or_query, controller, "creature"))
        if selected not in legal:
            raise SemanticChoiceError(
                f"Illegal creature card choice for Druidic Ritual: {selected}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DruidicRitualReturnIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_card_ref=selected,
                    required_type="creature",
                ),
            )
        )


@dataclass(frozen=True)
class DruidicRitualReturnLandChoiceHandler:
    handler_id: str = DRUIDIC_RITUAL_LAND_HANDLER_ID
    operation: str = DRUIDIC_RITUAL_LAND_OP
    capability: str = DRUIDIC_RITUAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2",)
    capability_dependencies: tuple[str, ...] = (DRUIDIC_RITUAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        lands = legal_graveyard_cards_of_type(host_or_query, controller, "land")
        if not lands:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_land_card_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DRUIDIC_RITUAL_NAME}: Return up to one land card from your graveyard to your hand.",
            choice=ObjectChoice(
                field_name="land_ref",
                legal_refs=lands,
                zones=("graveyard",),
                minimum=0,
                maximum=min(1, len(lands)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRUIDIC_RITUAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "required_type": "land",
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
        selected = _extract_optional_ref(response, "land_ref")
        if selected is None:
            return SemanticChoiceCompletion()
        legal = set(legal_graveyard_cards_of_type(host_or_query, controller, "land"))
        if selected not in legal:
            raise SemanticChoiceError(
                f"Illegal land card choice for Druidic Ritual: {selected}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DruidicRitualReturnIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_card_ref=selected,
                    required_type="land",
                ),
            )
        )


@dataclass(frozen=True)
class FaerieFencingChoiceHandler:
    handler_id: str = FAERIE_FENCING_HANDLER_ID
    operation: str = FAERIE_FENCING_OP
    capability: str = FAERIE_FENCING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 608.2b", "CR 608.2h", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (FAERIE_FENCING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = extract_x_value(item, effect)
        controlled_faerie = extract_controlled_faerie_on_cast(
            host_or_query, item, effect, controller
        )
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FAERIE_FENCING_NAME}: Choose target creature (X={x_value}).",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FAERIE_FENCING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "controlled_faerie_on_cast": controlled_faerie,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "x_value": x_value,
                    "controlled_faerie_on_cast": controlled_faerie,
                }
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = extract_x_value(item, effect)
        controlled_faerie = extract_controlled_faerie_on_cast(
            host_or_query, item, effect, controller
        )
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target creature for Faerie Fencing: {target_ref}")
        return SemanticChoiceCompletion(
            intents=(
                FaerieFencingIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    x_value=x_value,
                    controlled_faerie=controlled_faerie,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            )
        )


P2_B6_17_CHOICE_HANDLERS: tuple[Any, ...] = (
    DruidicRitualMillChoiceHandler(),
    DruidicRitualReturnCreatureChoiceHandler(),
    DruidicRitualReturnLandChoiceHandler(),
    FaerieFencingChoiceHandler(),
)
