"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-185``
(``p2-b5-05``).

1. ``AGoodDayToDieChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick target creature on the battlefield; grants +2/+0 until end of turn
   and arms a CR 400.7 delayed death-draw trigger for the rest of the turn.
2. ``AGoodDayToDieDrawChoiceHandler`` — Auto-continues with
   ``AGoodDayToDieDrawIntent`` when the targeted creature dies this turn.
3. ``CantankerousCaptainChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to pick target creature they control at the beginning of
   combat on their turn; grants +1/+0 until end of turn, then menace until end
   of turn if creatures they control have total power 8 or greater.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_good_cantankerous_runtime import (
    A_GOOD_DAY_TO_DIE_CAPABILITY,
    A_GOOD_DAY_TO_DIE_DRAW_HANDLER_ID,
    A_GOOD_DAY_TO_DIE_DRAW_OP,
    A_GOOD_DAY_TO_DIE_HANDLER_ID,
    A_GOOD_DAY_TO_DIE_NAME,
    A_GOOD_DAY_TO_DIE_OP,
    CANTANKEROUS_CAPTAIN_CAPABILITY,
    CANTANKEROUS_CAPTAIN_HANDLER_ID,
    CANTANKEROUS_CAPTAIN_NAME,
    CANTANKEROUS_CAPTAIN_OP,
    AGoodDayToDieDrawIntent,
    AGoodDayToDieIntent,
    CantankerousCaptainIntent,
    _current_turn_sequence,
    legal_controlled_creatures_for_cantankerous_captain,
    legal_creatures_for_a_good_day_to_die,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion


from .semantic_choice_helpers_01 import shared_extract_optional_ref_target_first as _extract_optional_ref


# ---------------------------------------------------------------------------
# 1. A Good Day to Die — choose target creature, +2/+0 + delayed death draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AGoodDayToDieChoiceHandler:
    operation: str = A_GOOD_DAY_TO_DIE_OP
    handler_id: str = A_GOOD_DAY_TO_DIE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_delayed_death_draw"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "603.7c",
        "608.2b",
        "613.4c",
        "700.4",
    )
    capability_dependencies: tuple[str, ...] = (A_GOOD_DAY_TO_DIE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_05_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "a_good_day_to_die_pump_and_arm"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {A_GOOD_DAY_TO_DIE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_for_a_good_day_to_die(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {A_GOOD_DAY_TO_DIE_NAME}: {target_ref}"
                )
            intent = AGoodDayToDieIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(
                    {
                        "op": A_GOOD_DAY_TO_DIE_OP,
                        "p2_b5_05_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                intent=intent,
                reason="presupplied_target",
            )

        if not legal:
            intent = AGoodDayToDieIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(
                    {
                        "op": A_GOOD_DAY_TO_DIE_OP,
                        "p2_b5_05_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                intent=intent,
                reason="no_legal_creature_targets",
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {A_GOOD_DAY_TO_DIE_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": A_GOOD_DAY_TO_DIE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": A_GOOD_DAY_TO_DIE_OP,
                    "p2_b5_05_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {A_GOOD_DAY_TO_DIE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_a_good_day_to_die(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {A_GOOD_DAY_TO_DIE_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = AGoodDayToDieIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return intent_completion(
            intent=intent,
        )


# ---------------------------------------------------------------------------
# 2. A Good Day to Die delayed death trigger — controller draws a card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AGoodDayToDieDrawChoiceHandler:
    operation: str = A_GOOD_DAY_TO_DIE_DRAW_OP
    handler_id: str = A_GOOD_DAY_TO_DIE_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed.a_good_day_to_die_draw"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (A_GOOD_DAY_TO_DIE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_05_version",
        "_actor",
        "_source_ref",
        "dead_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "dead_object_id",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "a_good_day_to_die_death_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {A_GOOD_DAY_TO_DIE_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        dead_object_id = str(effect.get("dead_object_id") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AGoodDayToDieDrawIntent(
            actor=actor,
            source_ref=source_ref,
            dead_object_id=dead_object_id,
            turn_sequence=turn_seq,
        )
        return automatic_preparation(
            continuation_effect=FrozenMap(
                {
                    "op": A_GOOD_DAY_TO_DIE_DRAW_OP,
                    "p2_b5_05_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "dead_object_id": dead_object_id,
                }
            ),
            intent=intent,
            reason="mandatory_draw_on_death",
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {A_GOOD_DAY_TO_DIE_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        dead_object_id = str(effect.get("dead_object_id") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AGoodDayToDieDrawIntent(
            actor=actor,
            source_ref=source_ref,
            dead_object_id=dead_object_id,
            turn_sequence=turn_seq,
        )
        return intent_completion(
            intent=intent,
        )


# ---------------------------------------------------------------------------
# 3. Cantankerous Captain — beginning of combat trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CantankerousCaptainChoiceHandler:
    operation: str = CANTANKEROUS_CAPTAIN_OP
    handler_id: str = CANTANKEROUS_CAPTAIN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.begin_combat.pump_ferocious_menace"
    rule_references: tuple[str, ...] = (
        "400.7",
        "507.1",
        "603.2",
        "613.4c",
        "613.6",
        "702.111",
    )
    capability_dependencies: tuple[str, ...] = (CANTANKEROUS_CAPTAIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_05_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "cantankerous_captain_begin_combat"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {CANTANKEROUS_CAPTAIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_creatures_for_cantankerous_captain(context, actor)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {CANTANKEROUS_CAPTAIN_NAME}: {target_ref}"
                )
            intent = CantankerousCaptainIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(
                    {
                        "op": CANTANKEROUS_CAPTAIN_OP,
                        "p2_b5_05_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                intent=intent,
                reason="presupplied_target",
            )

        if not legal:
            intent = CantankerousCaptainIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(
                    {
                        "op": CANTANKEROUS_CAPTAIN_OP,
                        "p2_b5_05_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                intent=intent,
                reason="no_legal_creature_targets",
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature you control for {CANTANKEROUS_CAPTAIN_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CANTANKEROUS_CAPTAIN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CANTANKEROUS_CAPTAIN_OP,
                    "p2_b5_05_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_05_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_05_version for {CANTANKEROUS_CAPTAIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_controlled_creatures_for_cantankerous_captain(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {CANTANKEROUS_CAPTAIN_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = CantankerousCaptainIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return intent_completion(
            intent=intent,
        )


P2_B5_05_CHOICE_HANDLERS = (
    AGoodDayToDieChoiceHandler(),
    AGoodDayToDieDrawChoiceHandler(),
    CantankerousCaptainChoiceHandler(),
)
