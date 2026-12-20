"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-190``
(``p2-b5-10``).

1. ``TacticalOfficerChoiceHandler`` — Auto-continues with
   ``TacticalOfficerIntent`` to put a +1/+1 counter on Tactical Officer and
   untap it when its trigger resolves (power >= 8 checked at declare attackers,
   never re-checked on resolution per rulings).
2. ``BattleScarredGoblinChoiceHandler`` — Auto-continues with
   ``BattleScarredGoblinIntent`` to deal 1 damage to each creature blocking
   Battle-Scarred Goblin (triggers once regardless of blocker count).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_10_runtime import (
    BATTLE_SCARRED_GOBLIN_CAPABILITY,
    BATTLE_SCARRED_GOBLIN_DAMAGE,
    BATTLE_SCARRED_GOBLIN_HANDLER_ID,
    BATTLE_SCARRED_GOBLIN_NAME,
    BATTLE_SCARRED_GOBLIN_OP,
    TACTICAL_OFFICER_CAPABILITY,
    TACTICAL_OFFICER_HANDLER_ID,
    TACTICAL_OFFICER_NAME,
    TACTICAL_OFFICER_OP,
    TACTICAL_OFFICER_POWER_THRESHOLD,
    BattleScarredGoblinIntent,
    TacticalOfficerIntent,
    collect_blocking_creature_refs,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


# ---------------------------------------------------------------------------
# 1. Tactical Officer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TacticalOfficerChoiceHandler:
    operation: str = TACTICAL_OFFICER_OP
    handler_id: str = TACTICAL_OFFICER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_power_threshold_counter_untap"
    face_names: frozenset[str] = frozenset({TACTICAL_OFFICER_NAME})
    rule_references: tuple[str, ...] = (
        "122.1a",
        "400.7",
        "508.3a",
        "603.2",
        "613.4c",
        "701.21b",
    )
    capability_dependencies: tuple[str, ...] = (TACTICAL_OFFICER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_10_version",
        "_actor",
        "_source_ref",
        "power_at_trigger",
        "condition_met_at_trigger",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power_at_trigger",
        "condition_met_at_trigger",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "cards.tapped",
    )
    replay_fixture: str = "tactical_officer_power_eight_attack_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_190",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {TACTICAL_OFFICER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_power = effect.get("power_at_trigger")
        power_at_trigger = int(raw_power) if raw_power is not None else None
        if power_at_trigger is not None:
            condition_met = power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
        else:
            condition_met = bool(effect.get("condition_met_at_trigger", True))

        intent = TacticalOfficerIntent(
            actor=actor,
            source_ref=source_ref,
            power_at_trigger=power_at_trigger,
            condition_met_at_trigger=condition_met,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TACTICAL_OFFICER_OP,
                    "p2_b5_10_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "power_at_trigger": power_at_trigger,
                    "condition_met_at_trigger": condition_met,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="tactical_officer_trigger_resolution",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {TACTICAL_OFFICER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_power = effect.get("power_at_trigger")
        power_at_trigger = int(raw_power) if raw_power is not None else None
        if power_at_trigger is not None:
            condition_met = power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
        else:
            condition_met = bool(effect.get("condition_met_at_trigger", True))

        return SemanticChoiceCompletion(
            intents=(
                TacticalOfficerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    power_at_trigger=power_at_trigger,
                    condition_met_at_trigger=condition_met,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Battle-Scarred Goblin
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattleScarredGoblinChoiceHandler:
    operation: str = BATTLE_SCARRED_GOBLIN_OP
    handler_id: str = BATTLE_SCARRED_GOBLIN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.becomes_blocked_damage_each_blocker"
    face_names: frozenset[str] = frozenset({BATTLE_SCARRED_GOBLIN_NAME})
    rule_references: tuple[str, ...] = (
        "113.7a",
        "120.3",
        "400.7",
        "509.1h",
        "509.3c",
        "603.2",
    )
    capability_dependencies: tuple[str, ...] = (BATTLE_SCARRED_GOBLIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_10_version",
        "_actor",
        "_source_ref",
        "blocker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "blocker_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "cards.counters",
        "players.life",
    )
    replay_fixture: str = "battle_scarred_goblin_blocked_damage_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_190",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {BATTLE_SCARRED_GOBLIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        blocker_refs = collect_blocking_creature_refs(
            context,
            source_ref,
            effect.get("blocker_refs"),
        )
        intent = BattleScarredGoblinIntent(
            actor=actor,
            source_ref=source_ref,
            blocker_refs=blocker_refs,
            damage_amount=BATTLE_SCARRED_GOBLIN_DAMAGE,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLE_SCARRED_GOBLIN_OP,
                    "p2_b5_10_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "blocker_refs": blocker_refs,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="battle_scarred_goblin_trigger_resolution",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {BATTLE_SCARRED_GOBLIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        blocker_refs = collect_blocking_creature_refs(
            context,
            source_ref,
            effect.get("blocker_refs"),
        )
        return SemanticChoiceCompletion(
            intents=(
                BattleScarredGoblinIntent(
                    actor=actor,
                    source_ref=source_ref,
                    blocker_refs=blocker_refs,
                    damage_amount=BATTLE_SCARRED_GOBLIN_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


P2_B5_10_CHOICE_HANDLERS = (
    TacticalOfficerChoiceHandler(),
    BattleScarredGoblinChoiceHandler(),
)
