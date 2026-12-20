"""Consolidated P2 Stage B choices module: tokens_counters_13_choices.

Bundles: p2_b1_17_choices, p2_b5_32_choices, p2_b6_09_choices, p2_b6_13_choices, p2_b6_38_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_09_runtime import (
    T45_KEYWORD_CHOICES,
    T45_RUNTIME_DEPS,
    T45_UPKEEP_HANDLER_ID,
    T45_UPKEEP_OP,
    T45UpkeepPayAndCounterIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_09_runtime import (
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
from ..semantic_runtime.tokens_counters_giant_heir_runtime import (
    GIANT_OPPORTUNITY_CAPABILITY,
    GIANT_OPPORTUNITY_HANDLER_ID,
    GIANT_OPPORTUNITY_NAME,
    GIANT_OPPORTUNITY_OP,
    GIANT_OPPORTUNITY_SACRIFICE_HANDLER_ID,
    GIANT_OPPORTUNITY_SACRIFICE_OP,
    GIANT_OPTION_CREATE_FOODS,
    GIANT_OPTION_SACRIFICE_TWO,
    HEIR_OF_THE_ANCIENT_FANG_CAPABILITY,
    HEIR_OF_THE_ANCIENT_FANG_HANDLER_ID,
    HEIR_OF_THE_ANCIENT_FANG_OP,
    GiantOpportunityIntent,
    HeirOfTheAncientFangIntent,
    legal_food_refs,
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
from ..semantic_runtime.tokens_counters_blood_burn_runtime import (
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
from ..semantic_runtime.tokens_counters_18_runtime import (
    ANGELIC_INTERVENTION_CAPABILITY,
    ANGELIC_INTERVENTION_HANDLER_ID,
    ANGELIC_INTERVENTION_NAME,
    ANGELIC_INTERVENTION_OP,
    ANGELIC_INTERVENTION_QUALITY_HANDLER_ID,
    ANGELIC_INTERVENTION_QUALITY_OP,
    ANGELIC_PROTECTION_QUALITIES,
    TILLER_OF_FLESH_CAPABILITY,
    TILLER_OF_FLESH_DEFAULT_AMOUNT,
    TILLER_OF_FLESH_HANDLER_ID,
    TILLER_OF_FLESH_NAME,
    TILLER_OF_FLESH_OP,
    AngelicInterventionApplyIntent,
    TillerOfFleshIncubateIntent,
    extract_spell_target_idents,
    legal_angelic_intervention_targets,
)


# === p2_b1_17_choices ===
_LEGAL_OPTIONS: tuple[str, ...] = ("decline", *T45_KEYWORD_CHOICES)


def _player_energy(query: Any, seat: str) -> int:
    """Read authoritative energy count for ``seat`` through the read-only query boundary."""
    return int(query.player_counters(seat).get("energy", 0))


@dataclass(frozen=True, slots=True)
class T45UpkeepPayAndCounterChoiceHandler:
    operation: str = T45_UPKEEP_OP
    handler_id: str = T45_UPKEEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "122.1b", "503.1", "603.2", "608.2f")
    capability_dependencies: tuple[str, ...] = T45_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_17_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "execute_energy_payment(1)",
        "set_permanent_tapped(False)",
        "prepare_counter_placements(menace|trample|lifelink)",
    )
    replay_fixture: str = "t-45-power-armor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_12",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        source_logical_object_id = effect.get("source_logical_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
            or type(source_logical_object_id) is not str
            or not source_logical_object_id
        ):
            raise SemanticChoiceError("T-45 Power Armor upkeep effect is malformed")
        energy = _player_energy(context.query, player)
        if energy < 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="You have no energy counters to pay {E} for T-45 Power Armor.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "You may pay {E}. If you do, untap equipped creature, then put your "
                    "choice of a menace, trample, or lifelink counter on it."
                ),
                choice=ScalarChoice("choice", legal_values=_LEGAL_OPTIONS),
                public_context=FrozenMap({"energy_available": energy}),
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
        source_object_id = effect.get("source_object_id")
        source_logical_object_id = effect.get("source_logical_object_id")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
            or type(source_logical_object_id) is not str
            or not source_logical_object_id
        ):
            raise SemanticNodeChoiceError("T-45 Power Armor continuation is invalid")
        selected = response.get("choice")
        if type(selected) is not str or selected not in _LEGAL_OPTIONS:
            raise SemanticChoiceError(f"Choice {selected!r} must be one of {_LEGAL_OPTIONS}")
        if selected == "decline":
            return SemanticChoiceCompletion()
        if _player_energy(query, player) < 1:
            raise SemanticChoiceError("Not enough energy counters to pay {E}")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "T-45 Power Armor"
        )
        intent = T45UpkeepPayAndCounterIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            counter_kind=selected,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# Avoid undefined name if malformed continuation hits that branch.
SemanticNodeChoiceError = SemanticChoiceError


# === p2_b5_32_choices ===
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


# === p2_b6_09_choices ===
def _extract_choice_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "mode"):
            if key in response:
                return _extract_choice_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)) and all(isinstance(x, str) for x in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "sacrifice_food_refs",
            "food_refs",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class GiantOpportunityChoiceHandler:
    handler_id: str = GIANT_OPPORTUNITY_HANDLER_ID
    operation: str = GIANT_OPPORTUNITY_OP
    capability: str = GIANT_OPPORTUNITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2d", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIANT_OPPORTUNITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="fewer_than_two_foods"),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIANT_OPPORTUNITY_NAME}: You may sacrifice two Foods to create a 7/7 green Giant token, or create three Food tokens.",
            choice=ScalarChoice(
                field_name="option",
                legal_values=(GIANT_OPTION_SACRIFICE_TWO, GIANT_OPTION_CREATE_FOODS),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIANT_OPPORTUNITY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "available_foods": len(foods),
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
        option = _extract_choice_value(response, "option")
        if option == GIANT_OPTION_CREATE_FOODS:
            return SemanticChoiceCompletion(
                intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                )
            )
        if option != GIANT_OPTION_SACRIFICE_TWO:
            raise SemanticChoiceError(f"Illegal Giant Opportunity option: {option}")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            raise SemanticChoiceError("Cannot sacrifice two Foods with fewer than two legal Foods")
        next_effect = FrozenMap(
            {
                "op": GIANT_OPPORTUNITY_SACRIFICE_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class GiantOpportunitySacrificeChoiceHandler:
    handler_id: str = GIANT_OPPORTUNITY_SACRIFICE_HANDLER_ID
    operation: str = GIANT_OPPORTUNITY_SACRIFICE_OP
    capability: str = GIANT_OPPORTUNITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 608.2d", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIANT_OPPORTUNITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        foods = legal_food_refs(host_or_query, controller)
        if len(foods) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GiantOpportunityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        sacrifice_food_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="fewer_than_two_foods"),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIANT_OPPORTUNITY_NAME}: Choose two Foods to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_food_refs",
                legal_refs=foods,
                zones=("battlefield",),
                minimum=2,
                maximum=min(2, len(foods)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIANT_OPPORTUNITY_NAME,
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
        chosen = _extract_refs(response, "sacrifice_food_refs")
        if len(chosen) != 2 or len(set(chosen)) != 2:
            raise SemanticChoiceError(
                f"Giant Opportunity requires exactly 2 distinct Food refs, got {chosen!r}"
            )
        legal = set(legal_food_refs(host_or_query, controller))
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(f"Illegal Food ref for Giant Opportunity: {ref}")
        return SemanticChoiceCompletion(
            intents=(
                GiantOpportunityIntent(
                    controller=controller,
                    source_ref=source_ref,
                    sacrifice_food_refs=chosen,
                ),
            )
        )


@dataclass(frozen=True)
class HeirOfTheAncientFangChoiceHandler:
    handler_id: str = HEIR_OF_THE_ANCIENT_FANG_HANDLER_ID
    operation: str = HEIR_OF_THE_ANCIENT_FANG_OP
    capability: str = HEIR_OF_THE_ANCIENT_FANG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 614.1c", "CR 700.9")
    capability_dependencies: tuple[str, ...] = (HEIR_OF_THE_ANCIENT_FANG_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or source_ref)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                HeirOfTheAncientFangIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="replacement_enters_check"),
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
        target_ref = str(effect.get("target_ref") or source_ref)
        return SemanticChoiceCompletion(
            intents=(
                HeirOfTheAncientFangIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            )
        )


P2_B6_09_CHOICE_HANDLERS: tuple[Any, ...] = (
    GiantOpportunityChoiceHandler(),
    GiantOpportunitySacrificeChoiceHandler(),
    HeirOfTheAncientFangChoiceHandler(),
)


# === p2_b6_13_choices ===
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


# === p2_b6_38_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "quality", "color"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(f"Expected scalar response for {field_name!r}, got {response!r}")


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if isinstance(val, str):
            return val
        if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
            return val[0]
        for key in ("refs", "selected_refs", "value"):
            alt = response.get(key)
            if isinstance(alt, str):
                return alt
            if isinstance(alt, (list, tuple)) and len(alt) == 1 and isinstance(alt[0], str):
                return alt[0]
    raise SemanticChoiceError(f"Expected single object ref for {field_name!r}, got {response!r}")


@dataclass(frozen=True, slots=True)
class TillerOfFleshChoiceHandler:
    operation: str = TILLER_OF_FLESH_OP
    capability: str = TILLER_OF_FLESH_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (TILLER_OF_FLESH_CAPABILITY,)
    handler_id: str = TILLER_OF_FLESH_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 603.1", "CR 701.53a")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        amount = int(effect.get("amount", TILLER_OF_FLESH_DEFAULT_AMOUNT))
        trigger_spell_ref = str(effect.get("trigger_spell_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            preparation_intents=(
                TillerOfFleshIncubateIntent(
                    controller=controller,
                    source_ref=source_ref,
                    amount=amount,
                    trigger_spell_ref=trigger_spell_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TILLER_OF_FLESH_NAME}: mandatory incubate {amount}",
            ),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(f"{TILLER_OF_FLESH_NAME} has no interactive choice to complete")


@dataclass(frozen=True, slots=True)
class AngelicInterventionChoiceHandler:
    operation: str = ANGELIC_INTERVENTION_OP
    capability: str = ANGELIC_INTERVENTION_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (ANGELIC_INTERVENTION_CAPABILITY,)
    handler_id: str = ANGELIC_INTERVENTION_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 702.16")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_angelic_intervention_targets(host_or_query, controller)

        preset_target = str(effect.get("target_ref") or "")
        if not preset_target:
            idents = extract_spell_target_idents(item)
            if idents:
                preset_target = idents[0]

        if preset_target:
            next_effect = FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_QUALITY_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": preset_target,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{ANGELIC_INTERVENTION_NAME}: target already selected",
                    prepend_effects=(next_effect,),
                ),
                continuation_effect=FrozenMap({}),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{ANGELIC_INTERVENTION_NAME}: no legal creature or planeswalker target",
                ),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{ANGELIC_INTERVENTION_NAME}: choose target creature or planeswalker you control",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal target for {ANGELIC_INTERVENTION_NAME}: {target_ref!r}")
        next_effect = FrozenMap(
            {
                "op": ANGELIC_INTERVENTION_QUALITY_OP,
                "p2_b6_38_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class AngelicInterventionQualityChoiceHandler:
    operation: str = ANGELIC_INTERVENTION_QUALITY_OP
    capability: str = ANGELIC_INTERVENTION_CAPABILITY
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (ANGELIC_INTERVENTION_CAPABILITY,)
    handler_id: str = ANGELIC_INTERVENTION_QUALITY_HANDLER_ID
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 702.16")

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{ANGELIC_INTERVENTION_NAME}: choose colorless or a color for protection",
            choice=ScalarChoice(
                field_name="protection_quality",
                legal_values=ANGELIC_PROTECTION_QUALITIES,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANGELIC_INTERVENTION_QUALITY_OP,
                    "p2_b6_38_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        target_ref = str(effect.get("target_ref") or "")
        quality = _extract_scalar(response, "protection_quality").strip().lower()
        if quality not in ANGELIC_PROTECTION_QUALITIES:
            raise SemanticChoiceError(
                f"Illegal protection quality for {ANGELIC_INTERVENTION_NAME}: {quality!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AngelicInterventionApplyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    protection_quality=quality,
                ),
            ),
        )


P2_B6_38_CHOICE_HANDLERS = (
    TillerOfFleshChoiceHandler(),
    AngelicInterventionChoiceHandler(),
    AngelicInterventionQualityChoiceHandler(),
)


__all__ = [
    "T45UpkeepPayAndCounterChoiceHandler",
]
