"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-120``
(``p2-b3-60``).

1. ``KaimaEndStepGoadChoiceHandler`` — Auto-continues to emit
   ``KaimaEndStepGoadIntent`` at the beginning of the controller's end step:
   goads each opponent-controlled creature enchanted by an Aura controlled by
   the actor and puts a +1/+1 counter on Kaima for each creature goaded this
   way.
2. ``KoseiCombatDamageChoiceHandler`` — Auto-continues to emit
   ``KoseiCombatDamageIntent`` when Kosei (while enchanted, equipped, and with
   a counter on it) deals combat damage to an opponent: draws that many cards
   and deals that much damage to each other opponent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_60_runtime import (
    KAIMA_CAPABILITY,
    KAIMA_HANDLER_ID,
    KAIMA_NAME,
    KAIMA_OP,
    KOSEI_CAPABILITY,
    KOSEI_COMBAT_DAMAGE_OP,
    KOSEI_HANDLER_ID,
    KOSEI_NAME,
    KaimaEndStepGoadIntent,
    KoseiCombatDamageIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


# ---------------------------------------------------------------------------
# 1. Kaima, the Fractured Calm — end step goad trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KaimaEndStepGoadChoiceHandler:
    operation: str = KAIMA_OP
    handler_id: str = KAIMA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.end_step_goad_aura_enchanted"
    rule_references: tuple[str, ...] = ("122.1", "603.2", "701.38")
    capability_dependencies: tuple[str, ...] = (KAIMA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_60_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("goaded_by", "counters")
    replay_fixture: str = "kaima-end-step-goad"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_120",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_60_version") != 1:
            raise SemanticChoiceError("Kaima end step goad effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kaima end step goad requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kaima end step goad requires a valid source_ref")

        intent = KaimaEndStepGoadIntent(
            actor=actor,
            source_ref=source_ref,
            reason=KAIMA_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{KAIMA_NAME}: goad each creature opponents control enchanted "
                    "by an Aura you control and put a +1/+1 counter on Kaima for each."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = continuation.get("_actor")
        source_ref = continuation.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kaima end step goad continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kaima end step goad continuation missing source_ref")
        return SemanticChoiceCompletion(
            intents=(
                KaimaEndStepGoadIntent(
                    actor=actor,
                    source_ref=source_ref,
                    reason=KAIMA_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Kosei, Penitent Warlord — combat damage trigger (granted while active)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KoseiCombatDamageChoiceHandler:
    operation: str = KOSEI_COMBAT_DAMAGE_OP
    handler_id: str = KOSEI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.kosei_combat_damage"
    rule_references: tuple[str, ...] = ("120.3", "122.1", "301.5", "303.4", "603.2", "613.1f")
    capability_dependencies: tuple[str, ...] = (KOSEI_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_60_version",
        "_actor",
        "_source_ref",
        "_damaged_player",
        "_amount",
        "_lki_active",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "damaged_player",
        "amount",
    )
    mutation_path: tuple[str, ...] = ("hand", "life")
    replay_fixture: str = "kosei-combat-damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_120",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_60_version") != 1:
            raise SemanticChoiceError("Kosei combat damage effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        damaged_player = effect.get("_damaged_player")
        amount = effect.get("_amount")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kosei combat damage requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kosei combat damage requires a valid source_ref")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticChoiceError("Kosei combat damage requires a valid damaged_player")
        if type(amount) is not int or amount < 0:
            raise SemanticChoiceError(
                f"Kosei combat damage requires non-negative int amount, got {amount!r}"
            )
        lki_active = effect.get("_lki_active")
        if lki_active is not None:
            lki_active = bool(lki_active)

        intent = KoseiCombatDamageIntent(
            actor=actor,
            source_ref=source_ref,
            damaged_player=damaged_player,
            amount=amount,
            lki_active=lki_active,
            reason=KOSEI_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{KOSEI_NAME}: draw {amount} card(s) and deal {amount} "
                    f"damage to each opponent other than {damaged_player}."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = continuation.get("_actor")
        source_ref = continuation.get("_source_ref")
        damaged_player = continuation.get("_damaged_player")
        amount = continuation.get("_amount")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Kosei combat damage continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Kosei combat damage continuation missing source_ref")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticChoiceError("Kosei combat damage continuation missing damaged_player")
        if type(amount) is not int or amount < 0:
            raise SemanticChoiceError("Kosei combat damage continuation has invalid amount")
        lki_active = continuation.get("_lki_active")
        if lki_active is not None:
            lki_active = bool(lki_active)
        return SemanticChoiceCompletion(
            intents=(
                KoseiCombatDamageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    damaged_player=damaged_player,
                    amount=amount,
                    lki_active=lki_active,
                    reason=KOSEI_NAME,
                ),
            ),
            prepend_effects=(),
        )


P2_B3_60_CHOICE_HANDLERS = (
    KaimaEndStepGoadChoiceHandler(),
    KoseiCombatDamageChoiceHandler(),
)
