"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-212``
(``p2-b5-32``).

1. ``RobotDominationGraveyardChoiceHandler`` — Auto-continues with
   ``RobotDominationGraveyardIntent`` to draw a card, lose 1 life, and put a
   plan counter on Robot Domination.
2. ``RobotDominationThirdPlanChoiceHandler`` — Auto-continues with
   ``RobotDominationThirdPlanIntent`` to sacrifice Robot Domination and create
   three 2/2 colorless Robot Villain artifact creature tokens.
3. ``StrategicInterventionChoiceHandler`` — Prompts controller to choose up to
   one target creature defending player controls to tap, while pumping the
   lone attacking creature +1/+1 until end of turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_32_runtime import (
    ROBOT_DOMINATION_GRAVEYARD_CAPABILITY,
    ROBOT_DOMINATION_GRAVEYARD_HANDLER_ID,
    ROBOT_DOMINATION_GRAVEYARD_OP,
    ROBOT_DOMINATION_NAME,
    ROBOT_DOMINATION_THIRD_PLAN_CAPABILITY,
    ROBOT_DOMINATION_THIRD_PLAN_HANDLER_ID,
    ROBOT_DOMINATION_THIRD_PLAN_OP,
    STRATEGIC_INTERVENTION_CAPABILITY,
    STRATEGIC_INTERVENTION_HANDLER_ID,
    STRATEGIC_INTERVENTION_NAME,
    STRATEGIC_INTERVENTION_OP,
    RobotDominationGraveyardIntent,
    RobotDominationThirdPlanIntent,
    StrategicInterventionIntent,
    _current_turn_sequence,
    legal_defending_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] if response[0] else None
        raise SemanticChoiceError(
            f"Expected at most 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_optional_single_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Unsupported optional single-ref response: {type(response).__name__}"
    )


def _common_fields(effect: Mapping[str, Any], context: Any) -> tuple[str, str, str | None, int]:
    actor = str(
        effect.get("_actor")
        or effect.get("controller")
        or getattr(context, "actor", "")
        or ""
    )
    source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
    raw_oid = effect.get("_source_object_id") or effect.get("source_object_id")
    source_oid = str(raw_oid) if raw_oid else None
    turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
    return actor, source_ref, source_oid, turn_seq


# ---------------------------------------------------------------------------
# 1. Robot Domination — graveyard trigger (draw, lose 1 life, +1 plan counter)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RobotDominationGraveyardChoiceHandler:
    operation: str = ROBOT_DOMINATION_GRAVEYARD_OP
    handler_id: str = ROBOT_DOMINATION_GRAVEYARD_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.graveyard.plan_counter"
    rule_references: tuple[str, ...] = ("119.4", "121.1", "122.1", "603.2c", "603.3")
    capability_dependencies: tuple[str, ...] = (ROBOT_DOMINATION_GRAVEYARD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_32_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.life",
        "cards.counters",
    )
    replay_fixture: str = "robot_domination_graveyard"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {ROBOT_DOMINATION_NAME}"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        intent = RobotDominationGraveyardIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="robot_domination_graveyard_mandatory",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {ROBOT_DOMINATION_NAME}"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        intent = RobotDominationGraveyardIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Robot Domination — third plan counter (sacrifice & create 3 Robot Villains)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RobotDominationThirdPlanChoiceHandler:
    operation: str = ROBOT_DOMINATION_THIRD_PLAN_OP
    handler_id: str = ROBOT_DOMINATION_THIRD_PLAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.counter.plan_sacrifice_tokens"
    rule_references: tuple[str, ...] = ("111.10", "122.1", "603.2", "608.2", "701.17a")
    capability_dependencies: tuple[str, ...] = (ROBOT_DOMINATION_THIRD_PLAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_32_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "cards.counters",
    )
    replay_fixture: str = "robot_domination_third_plan"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {ROBOT_DOMINATION_NAME} (third plan)"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        intent = RobotDominationThirdPlanIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="robot_domination_third_plan_mandatory",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {ROBOT_DOMINATION_NAME} (third plan)"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        intent = RobotDominationThirdPlanIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Strategic Intervention — attacks alone (+1/+1 EOT, tap up to one creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StrategicInterventionChoiceHandler:
    operation: str = STRATEGIC_INTERVENTION_OP
    handler_id: str = STRATEGIC_INTERVENTION_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_alone.pump_tap"
    rule_references: tuple[str, ...] = ("115.1", "506.5", "508.1", "608.2b", "613.4c", "701.21a")
    capability_dependencies: tuple[str, ...] = (STRATEGIC_INTERVENTION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_32_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "attacker_ref",
        "defending_player",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "strategic_intervention_attacks_alone"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {STRATEGIC_INTERVENTION_NAME}"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        raw_attacker = effect.get("attacker_ref")
        attacker_ref = str(raw_attacker) if raw_attacker else None
        defending_player = str(effect.get("defending_player") or "")

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            intent = StrategicInterventionIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                attacker_ref=attacker_ref,
                defending_player=defending_player,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="strategic_intervention_target_prebound",
                    prepend_effects=(),
                ),
            )

        legal = tuple(
            effect.get("legal_target_refs")
            if "legal_target_refs" in effect
            else legal_defending_creatures(context, actor, defending_player)
        )
        if not legal:
            intent = StrategicInterventionIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                attacker_ref=attacker_ref,
                defending_player=defending_player,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_defending_creatures",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": STRATEGIC_INTERVENTION_OP,
                "p2_b5_32_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_source_object_id": source_oid or "",
                "attacker_ref": attacker_ref or "",
                "defending_player": defending_player,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{STRATEGIC_INTERVENTION_NAME}: tap up to one target creature "
                f"defending player controls."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STRATEGIC_INTERVENTION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "attacker_ref": attacker_ref or "",
                    "defending_player": defending_player,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_32_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_32_version for {STRATEGIC_INTERVENTION_NAME}"
            )
        actor, source_ref, source_oid, turn_seq = _common_fields(effect, context)
        raw_attacker = effect.get("attacker_ref")
        attacker_ref = str(raw_attacker) if raw_attacker else None
        defending_player = str(effect.get("defending_player") or "")

        target_ref = _extract_optional_single_ref(response, "target_ref")
        if target_ref is not None:
            legal = set(
                effect.get("legal_target_refs")
                if "legal_target_refs" in effect
                else legal_defending_creatures(context, actor, defending_player)
            )
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"{STRATEGIC_INTERVENTION_NAME}: illegal target {target_ref!r}"
                )

        intent = StrategicInterventionIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            attacker_ref=attacker_ref,
            defending_player=defending_player,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_32_CHOICE_HANDLERS: tuple[Any, ...] = (
    RobotDominationGraveyardChoiceHandler(),
    RobotDominationThirdPlanChoiceHandler(),
    StrategicInterventionChoiceHandler(),
)
