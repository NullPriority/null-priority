"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-60``
(``p2-b2-53`` + ``p2-b2-54``).

1. ``SierraFoodSacrificeTargetChoiceHandler`` — choose a creature you control
   for Sierra, Nuka's Biggest Fan's Food-sacrifice trigger (+X/+X until EOT).
2. ``SentryBotCombatEnergyChoiceHandler`` — optional binary choice to pay
   ``{E}{E}{E}`` at the beginning of combat on your turn (ruling 66163 / 66167 /
   66169: binary, non-repeatable, auto-continues if energy < 3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_53_runtime import (
    SENTRY_BOT_COMBAT_DEPS,
    SENTRY_BOT_COMBAT_HANDLER_ID,
    SENTRY_BOT_COMBAT_OP,
    SENTRY_BOT_ENERGY_COST,
    SENTRY_BOT_NAME,
    SIERRA_FOOD_SAC_DEPS,
    SIERRA_FOOD_SAC_HANDLER_ID,
    SIERRA_FOOD_SAC_OP,
    SIERRA_NAME,
    SentryBotCombatEnergyIntent,
    SierraFoodSacrificePumpIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class SierraFoodSacrificeTargetChoiceHandler:
    operation: str = SIERRA_FOOD_SAC_OP
    handler_id: str = SIERRA_FOOD_SAC_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.10b", "608.2b", "608.2h", "611.2", "613.4c")
    capability_dependencies: tuple[str, ...] = SIERRA_FOOD_SAC_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_53_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_expected_logical_object_id",
        "_lki_quest_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SierraFoodSacrificePumpIntent",)
    replay_fixture: str = "sierra-nukas-biggest-fan"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_60",)

    def _legal_creature_refs(self, query: Any, controller: str) -> tuple[str, ...]:
        refs: list[str] = []
        for row in query.battlefield_objects(controller=controller):
            types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
            if "creature" in types and not getattr(row, "phased_out", False):
                refs.append(row.ref)
        refs.sort()
        return tuple(refs)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Sierra Food sacrifice choice effect is malformed")
        legal_refs = self._legal_creature_refs(context.query, player)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you control on the battlefield for Sierra.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose a creature you control to get +X/+X until end of turn "
                    f"({SIERRA_NAME})."
                ),
                choice=ScalarChoice("target_ref", legal_values=legal_refs),
                public_context=FrozenMap({
                    "source_ref": str(effect.get("_source_ref") or ""),
                    "lki_quest_counters": int(effect.get("_lki_quest_counters") or 0),
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        source_object_id = str(effect.get("_source_object_id") or "")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        lki_quest = int(effect.get("_lki_quest_counters") or 0)
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Sierra Food sacrifice continuation is invalid")
        chosen_ref = response.get("target_ref")
        if type(chosen_ref) is not str or not chosen_ref:
            raise SemanticChoiceError("Sierra Food sacrifice target_ref must be a nonempty string")
        row = query.object(chosen_ref, zones=("battlefield",))
        if row is None or getattr(row, "controller", None) != player:
            raise SemanticChoiceError(f"Target {chosen_ref!r} is not a creature you control")
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            raise SemanticChoiceError(f"Target {chosen_ref!r} is not a creature")
        intent = SierraFoodSacrificePumpIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_object_id,
            expected_logical_object_id=expected_logical,
            target_object_id=row.object_id,
            target_card_ref=row.ref,
            target_logical_object_id=row.logical_object_id,
            lki_quest_counters=max(0, lki_quest),
            reason=f"{SIERRA_NAME} — Food sacrifice pump",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class SentryBotCombatEnergyChoiceHandler:
    operation: str = SENTRY_BOT_COMBAT_OP
    handler_id: str = SENTRY_BOT_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "118.12", "122.1a", "507.1", "603.5")
    capability_dependencies: tuple[str, ...] = SENTRY_BOT_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_53_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_current_energy",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SentryBotCombatEnergyIntent",)
    replay_fixture: str = "sentry-bot"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_60",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Sentry Bot combat energy choice effect is malformed")
        energy = int(effect.get("_current_energy") or 0)
        # Ruling 66169: you can't pay more energy counters than you have.
        if energy < SENTRY_BOT_ENERGY_COST:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=(
                        f"Insufficient energy ({energy} < {SENTRY_BOT_ENERGY_COST}) "
                        f"for {SENTRY_BOT_NAME}."
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Pay {{E}}{{E}}{{E}} to put a +1/+1 counter on each creature "
                    f"you control? ({SENTRY_BOT_NAME})"
                ),
                choice=ScalarChoice("decision", legal_values=("pay", "decline")),
                public_context=FrozenMap({
                    "source_ref": str(effect.get("_source_ref") or ""),
                    "energy_cost": SENTRY_BOT_ENERGY_COST,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        source_ref = str(effect.get("_source_ref") or "")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Sentry Bot combat energy continuation is invalid")
        decision = response.get("decision")
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(
                f"Decision {decision!r} must be 'pay' or 'decline'"
            )
        intent = SentryBotCombatEnergyIntent(
            actor=player,
            stack_ref=stack_ref,
            source_ref=source_ref,
            pay=(decision == "pay"),
            reason=f"{SENTRY_BOT_NAME} — beginning of combat energy payment",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_53_CHOICE_HANDLERS: tuple[Any, ...] = (
    SierraFoodSacrificeTargetChoiceHandler(),
    SentryBotCombatEnergyChoiceHandler(),
)
