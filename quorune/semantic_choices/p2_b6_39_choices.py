"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-279``
(``p2-b6-39``).

1. ``FertilidsFavorChoiceHandler`` — Chooses target player.
2. ``FertilidsFavorCountersChoiceHandler`` — Chooses up to one target artifact
   or creature to receive two +1/+1 counters.
3. ``FertilidsFavorLandChoiceHandler`` — Target player chooses a basic land card
   from their library (or fails to find).
4. ``SunderTheGatewayChoiceHandler`` — Modal ``Choose one —``.
5. ``SunderDestroyChoiceHandler`` — Chooses target nontoken artifact or
   enchantment an opponent controls.
6. ``SunderTransformChoiceHandler`` — Chooses an Incubator token you control to
   transform into a 0/0 Phyrexian artifact creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_39_runtime import (
    FERTILIDS_FAVOR_CAPABILITY,
    FERTILIDS_FAVOR_COUNTERS_HANDLER_ID,
    FERTILIDS_FAVOR_COUNTERS_OP,
    FERTILIDS_FAVOR_HANDLER_ID,
    FERTILIDS_FAVOR_LAND_HANDLER_ID,
    FERTILIDS_FAVOR_LAND_OP,
    FERTILIDS_FAVOR_NAME,
    FERTILIDS_FAVOR_OP,
    OPTION_DECLINE,
    SUNDER_DESTROY_HANDLER_ID,
    SUNDER_DESTROY_OP,
    SUNDER_MODE_DESTROY,
    SUNDER_MODE_TRANSFORM,
    SUNDER_THE_GATEWAY_CAPABILITY,
    SUNDER_THE_GATEWAY_HANDLER_ID,
    SUNDER_THE_GATEWAY_NAME,
    SUNDER_THE_GATEWAY_OP,
    SUNDER_TRANSFORM_HANDLER_ID,
    SUNDER_TRANSFORM_OP,
    FertilidsFavorIntent,
    SunderDestroyAndIncubateIntent,
    SunderIncubateIntent,
    SunderTransformIntent,
    legal_artifacts_or_creatures,
    legal_basic_lands_in_library,
    legal_in_game_players,
    legal_incubator_tokens,
    legal_sunder_destroy_targets,
    legal_sunder_modes,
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
            "target_player",
            "counter_target_ref",
            "land_ref",
            "target_ref",
            "incubator_ref",
            "mode",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class FertilidsFavorChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        players = legal_in_game_players(host_or_query)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_in_game_players"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Choose target player to search their library for a basic land card.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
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
        target_player = _extract_single_value(response, "target_player")
        legal = set(legal_in_game_players(host_or_query))
        if target_player not in legal:
            raise SemanticChoiceError(f"Illegal target player for Fertilid's Favor: {target_player}")

        counter_targets = legal_artifacts_or_creatures(host_or_query)
        if counter_targets:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_COUNTERS_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if lands:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_LAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": "",
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref="",
            counter_target_ref="",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class FertilidsFavorCountersChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_COUNTERS_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_COUNTERS_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        targets = legal_artifacts_or_creatures(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_artifact_or_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Put two +1/+1 counters on up to one target artifact or creature.",
            choice=ScalarChoice(
                field_name="counter_target_ref",
                legal_values=(OPTION_DECLINE, *targets),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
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
        target_player = str(effect.get("target_player") or "")
        chosen = _extract_single_value(response, "counter_target_ref")
        if chosen == OPTION_DECLINE or chosen == "":
            counter_target_ref = ""
        else:
            legal = set(legal_artifacts_or_creatures(host_or_query))
            if chosen not in legal:
                raise SemanticChoiceError(f"Illegal counter target for Fertilid's Favor: {chosen}")
            counter_target_ref = chosen

        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if lands:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_LAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": counter_target_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref="",
            counter_target_ref=counter_target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class FertilidsFavorLandChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_LAND_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_LAND_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        counter_target_ref = str(effect.get("counter_target_ref") or "")
        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if not lands:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_basic_land_in_library"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Choose a basic land card from {target_player}'s library (or fail to find).",
            choice=ScalarChoice(
                field_name="land_ref",
                legal_values=(OPTION_DECLINE, *lands),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": counter_target_ref,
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
        target_player = str(effect.get("target_player") or "")
        counter_target_ref = str(effect.get("counter_target_ref") or "")
        chosen = _extract_single_value(response, "land_ref")
        if chosen == OPTION_DECLINE or chosen == "":
            land_ref = ""
        else:
            legal = set(legal_basic_lands_in_library(host_or_query, target_player))
            if chosen not in legal:
                raise SemanticChoiceError(f"Illegal basic land selection for Fertilid's Favor: {chosen}")
            land_ref = chosen
        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref=land_ref,
            counter_target_ref=counter_target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class SunderTheGatewayChoiceHandler:
    handler_id: str = SUNDER_THE_GATEWAY_HANDLER_ID
    operation: str = SUNDER_THE_GATEWAY_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 700.2", "CR 701.7", "CR 701.28", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        modes = legal_sunder_modes(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        legal = set(legal_sunder_modes(host_or_query, controller))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal mode for Sunder the Gateway: {mode}")

        if mode == SUNDER_MODE_DESTROY:
            next_effect = FrozenMap(
                {
                    "op": SUNDER_DESTROY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        incubate_intent = SunderIncubateIntent(
            controller=controller,
            source_ref=source_ref,
            incubate_amount=2,
        )
        transform_effect = FrozenMap(
            {
                "op": SUNDER_TRANSFORM_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(incubate_intent,),
            prepend_effects=(transform_effect,),
        )


@dataclass(frozen=True)
class SunderDestroyChoiceHandler:
    handler_id: str = SUNDER_DESTROY_HANDLER_ID
    operation: str = SUNDER_DESTROY_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.7", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_sunder_destroy_targets(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_destroy_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Destroy target nontoken artifact or enchantment an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        legal = set(legal_sunder_destroy_targets(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal destroy target for Sunder the Gateway: {target_ref}")
        intent = SunderDestroyAndIncubateIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            incubate_amount=2,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class SunderTransformChoiceHandler:
    handler_id: str = SUNDER_TRANSFORM_HANDLER_ID
    operation: str = SUNDER_TRANSFORM_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.28", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        incubators = legal_incubator_tokens(host_or_query, controller)
        if not incubators:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_untransformed_incubator_token"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Transform an Incubator token you control.",
            choice=ObjectChoice(
                field_name="incubator_ref",
                legal_refs=incubators,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        incubator_ref = _extract_single_value(response, "incubator_ref")
        legal = set(legal_incubator_tokens(host_or_query, controller))
        if incubator_ref not in legal:
            raise SemanticChoiceError(f"Illegal Incubator token for Sunder the Gateway: {incubator_ref}")
        intent = SunderTransformIntent(
            controller=controller,
            source_ref=source_ref,
            incubator_ref=incubator_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    FertilidsFavorChoiceHandler(),
    FertilidsFavorCountersChoiceHandler(),
    FertilidsFavorLandChoiceHandler(),
    SunderTheGatewayChoiceHandler(),
    SunderDestroyChoiceHandler(),
    SunderTransformChoiceHandler(),
)
