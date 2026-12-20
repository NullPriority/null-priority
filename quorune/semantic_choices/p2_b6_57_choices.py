"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-297``
(``p2-b6-57``).

1. ``VoltageSurgeChoiceHandler`` — Selects target creature or planeswalker on
   the battlefield; if cast-time additional cost status is already recorded on
   the effect/context, emits ``VoltageSurgeIntent`` directly; otherwise chains
   into ``VoltageSurgeSacrificeChoiceHandler`` when the controller controls an
   artifact.
2. ``VoltageSurgeSacrificeChoiceHandler`` — Optional sacrifice of a controlled
   artifact to pay Voltage Surge's additional cost for 4 damage instead of 2.
3. ``BanishingSlashChoiceHandler`` — Selects up to one target artifact,
   enchantment, or tapped creature to destroy; still executes the conditional
   Samurai token check even when declined or when no legal targets exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_57_runtime import (
    BANISHING_SLASH_CAPABILITY,
    BANISHING_SLASH_HANDLER_ID,
    BANISHING_SLASH_NAME,
    BANISHING_SLASH_OP,
    BANISHING_SLASH_OPTION_DECLINE,
    VOLTAGE_SURGE_CAPABILITY,
    VOLTAGE_SURGE_HANDLER_ID,
    VOLTAGE_SURGE_NAME,
    VOLTAGE_SURGE_OP,
    VOLTAGE_SURGE_OPTION_DECLINE,
    VOLTAGE_SURGE_SAC_HANDLER_ID,
    VOLTAGE_SURGE_SAC_OP,
    BanishingSlashIntent,
    VoltageSurgeIntent,
    legal_banishing_slash_targets,
    legal_controlled_artifacts,
    legal_voltage_surge_targets,
    resolve_additional_cost_flag,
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
            "artifact_ref",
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


@dataclass(frozen=True)
class VoltageSurgeChoiceHandler:
    handler_id: str = VOLTAGE_SURGE_HANDLER_ID
    operation: str = VOLTAGE_SURGE_OP
    capability: str = VOLTAGE_SURGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 120.3", "CR 601.2b", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (VOLTAGE_SURGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_voltage_surge_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLTAGE_SURGE_NAME}: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLTAGE_SURGE_NAME,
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
        legal = set(legal_voltage_surge_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Voltage Surge target: {target_ref}")

        paid = resolve_additional_cost_flag(effect, item)
        if paid is not None:
            sac_ref = str(effect.get("sacrificed_artifact_ref") or "")
            intent = VoltageSurgeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                additional_cost_paid=paid,
                sacrificed_artifact_ref=sac_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        artifacts = legal_controlled_artifacts(host_or_query, controller)
        if artifacts:
            next_effect = FrozenMap(
                {
                    "op": VOLTAGE_SURGE_SAC_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = VoltageSurgeIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            additional_cost_paid=False,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class VoltageSurgeSacrificeChoiceHandler:
    handler_id: str = VOLTAGE_SURGE_SAC_HANDLER_ID
    operation: str = VOLTAGE_SURGE_SAC_OP
    capability: str = VOLTAGE_SURGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 120.3", "CR 601.2b")
    capability_dependencies: tuple[str, ...] = (VOLTAGE_SURGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        artifacts = legal_controlled_artifacts(host_or_query, controller)
        if not artifacts:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_artifact"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    VoltageSurgeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        additional_cost_paid=False,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{VOLTAGE_SURGE_NAME}: You may sacrifice an artifact to deal 4 damage instead of 2.",
            choice=ScalarChoice(
                field_name="artifact_ref",
                legal_values=(VOLTAGE_SURGE_OPTION_DECLINE, *artifacts),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VOLTAGE_SURGE_NAME,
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
        raw_choice = _extract_single_ref(response, "artifact_ref")
        if raw_choice == VOLTAGE_SURGE_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    VoltageSurgeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        additional_cost_paid=False,
                    ),
                )
            )
        legal = set(legal_controlled_artifacts(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal artifact sacrifice for Voltage Surge: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                VoltageSurgeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    additional_cost_paid=True,
                    sacrificed_artifact_ref=raw_choice,
                ),
            )
        )


@dataclass(frozen=True)
class BanishingSlashChoiceHandler:
    handler_id: str = BANISHING_SLASH_HANDLER_ID
    operation: str = BANISHING_SLASH_OP
    capability: str = BANISHING_SLASH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 608.2b", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (BANISHING_SLASH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_banishing_slash_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_destroy_targets_check_token"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BanishingSlashIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BANISHING_SLASH_NAME}: Destroy up to one target artifact, enchantment, or tapped creature.",
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=(BANISHING_SLASH_OPTION_DECLINE, *targets),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BANISHING_SLASH_NAME,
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
        raw_choice = _extract_single_ref(response, "target_ref")
        if raw_choice == BANISHING_SLASH_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    BanishingSlashIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                )
            )
        legal = set(legal_banishing_slash_targets(host_or_query))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Banishing Slash target: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                BanishingSlashIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=raw_choice,
                ),
            )
        )


P2_B6_57_CHOICE_HANDLERS: tuple[Any, ...] = (
    VoltageSurgeChoiceHandler(),
    VoltageSurgeSacrificeChoiceHandler(),
    BanishingSlashChoiceHandler(),
)
