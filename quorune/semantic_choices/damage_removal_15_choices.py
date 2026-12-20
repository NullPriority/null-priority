"""Consolidated P2 Stage B choices module: damage_removal_15_choices.

Bundles: p2_b3_54_choices, p2_b4_50_choices, p2_b6_44_choices, p2_b6_57_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_goblin_runtime import (
    GOBLIN_ARCHAEOLOGIST_CAPABILITY,
    GOBLIN_ARCHAEOLOGIST_HANDLER_ID,
    GOBLIN_ARCHAEOLOGIST_NAME,
    GOBLIN_ARCHAEOLOGIST_OP,
    GOBLIN_KABOOMIST_CAPABILITY,
    GOBLIN_KABOOMIST_HANDLER_ID,
    GOBLIN_KABOOMIST_NAME,
    GOBLIN_KABOOMIST_OP,
    GoblinArchaeologistIntent,
    GoblinKaboomistUpkeepIntent,
    legal_artifact_target_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_fiery_fireball_runtime import (
    FIERY_JUSTICE_CAPABILITY,
    FIERY_JUSTICE_HANDLER_ID,
    FIERY_JUSTICE_NAME,
    FIERY_JUSTICE_OP,
    FIREBALL_COST_CAPABILITY,
    FIREBALL_COST_HANDLER_ID,
    FIREBALL_COST_OP,
    FIREBALL_DAMAGE_CAPABILITY,
    FIREBALL_DAMAGE_HANDLER_ID,
    FIREBALL_NAME,
    FIREBALL_DAMAGE_OP,
    FieryJusticeResolveIntent,
    FireballAdditionalCostIntent,
    FireballResolveIntent,
    _current_turn_sequence,
    fireball_additional_generic_cost,
    legal_damage_targets,
    legal_opponent_targets,
    validate_fiery_justice_division,
)
from ..semantic_runtime.damage_removal_talon_coalborn_runtime import (
    COALBORN_CAPABILITY,
    COALBORN_ENTITY_NAME,
    COALBORN_HANDLER_ID,
    COALBORN_OP,
    TALON_ACTIVATE_CAPABILITY,
    TALON_ACTIVATE_HANDLER_ID,
    TALON_ACTIVATE_OP,
    TALON_OF_PAIN_NAME,
    TALON_TARGET_HANDLER_ID,
    TALON_TARGET_OP,
    TALON_TRIGGER_CAPABILITY,
    TALON_TRIGGER_HANDLER_ID,
    TALON_TRIGGER_OP,
    CoalbornEntityDamageIntent,
    TalonOfPainDamageIntent,
    TalonOfPainTriggerIntent,
    _card_by_object_id_or_ref,
    _get_mana_pool,
    _resolve_state,
    _total_mana,
    legal_coalborn_entity_targets,
    legal_talon_any_targets,
    parse_target_token,
    talon_of_pain_charge_counters,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_voltage_banishing_runtime import (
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


# === p2_b3_54_choices ===
# ---------------------------------------------------------------------------
# 1. Goblin Archaeologist — activated coin-flip ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoblinArchaeologistChoiceHandler:
    operation: str = GOBLIN_ARCHAEOLOGIST_OP
    handler_id: str = GOBLIN_ARCHAEOLOGIST_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.coin_flip_destroy_artifact_or_sacrifice"
    rule_references: tuple[str, ...] = ("602.1", "608.2b", "701.7", "701.17", "705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_ARCHAEOLOGIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_54_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zones", "tapped")
    replay_fixture: str = "goblin-archaeologist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_114",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_54_version") != 1:
            raise SemanticChoiceError("Goblin Archaeologist effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Archaeologist requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Archaeologist requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        prebound_target = effect.get("_target_ref")
        if isinstance(prebound_target, str) and prebound_target:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GoblinArchaeologistIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=prebound_target,
                        stack_ref=stack_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="goblin_archaeologist_target_bound"),
            )

        host = getattr(context, "query", None) or getattr(context, "host", None) or context
        legal_refs = legal_artifact_target_refs(host)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GoblinArchaeologistIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref="",
                        stack_ref=stack_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="goblin_archaeologist_no_legal_artifact"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GOBLIN_ARCHAEOLOGIST_NAME}: Choose target artifact to "
                    "destroy if you win the coin flip."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="actor_private",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GOBLIN_ARCHAEOLOGIST_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Goblin Archaeologist choice response must be a mapping")
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Archaeologist continuation missing actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Archaeologist continuation missing source_ref")

        chosen = response.get("target_ref")
        if isinstance(chosen, (list, tuple)):
            if len(chosen) != 1:
                raise SemanticChoiceError("Goblin Archaeologist requires exactly one target artifact")
            chosen = chosen[0]
        if type(chosen) is not str or not chosen:
            raise SemanticChoiceError("Goblin Archaeologist requires a target artifact ref")

        legal_refs = legal_artifact_target_refs(query)
        if legal_refs and chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Target {chosen!r} is not a legal artifact on the battlefield"
            )

        return SemanticChoiceCompletion(
            intents=(
                GoblinArchaeologistIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=chosen,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Goblin Kaboomist — upkeep trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GoblinKaboomistUpkeepChoiceHandler:
    operation: str = GOBLIN_KABOOMIST_OP
    handler_id: str = GOBLIN_KABOOMIST_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_land_mine_coin_flip"
    rule_references: tuple[str, ...] = ("111.1", "120.1", "603.2", "705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_KABOOMIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_54_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zones", "marked_damage")
    replay_fixture: str = "goblin-kaboomist-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_114",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_54_version") != 1:
            raise SemanticChoiceError("Goblin Kaboomist upkeep effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Goblin Kaboomist upkeep requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Goblin Kaboomist upkeep requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                GoblinKaboomistUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    stack_ref=stack_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="goblin_kaboomist_upkeep"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Goblin Kaboomist upkeep does not prompt for a choice")


P2_B3_54_CHOICE_HANDLERS: tuple[Any, ...] = (
    GoblinArchaeologistChoiceHandler(),
    GoblinKaboomistUpkeepChoiceHandler(),
)


# === p2_b4_50_choices ===
def _normalize_target_keys(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        out: list[str] = []
        seen: set[str] = set()
        for item in raw:
            s = str(item or "")
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return tuple(out)
    raise SemanticChoiceError(f"Unsupported target_keys payload: {type(raw).__name__}")


def _extract_response_targets(response: Any) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return _normalize_target_keys(response)
    if isinstance(response, Mapping):
        for key in ("target_keys", "selected_refs", "target_refs", "refs", "chosen_ref"):
            if key in response:
                return _normalize_target_keys(response[key])
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Fiery Justice — divided 5 damage + target opponent gains 5 life
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryJusticeChoiceHandler:
    operation: str = FIERY_JUSTICE_OP
    handler_id: str = FIERY_JUSTICE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.divided_damage_and_opponent_life_gain"
    rule_references: tuple[str, ...] = (
        "115.4",
        "119.3",
        "120.3",
        "601.2d",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (FIERY_JUSTICE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_50_version",
        "_actor",
        "_source_ref",
        "damage_division",
        "life_gain_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
        "legal_damage_targets",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.marked_damage",
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "fiery_justice_divided_damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_170",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIERY_JUSTICE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "damage_division" in effect and "life_gain_opponent" in effect:
            try:
                cleaned = validate_fiery_justice_division(effect.get("damage_division"))
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            opp = str(effect.get("life_gain_opponent") or "")
            if opp == actor:
                raise SemanticChoiceError(
                    f"{FIERY_JUSTICE_NAME} must target an opponent, not its controller"
                )
            division_tuple = tuple(cleaned.items())
            intent = FieryJusticeResolveIntent(
                actor=actor,
                source_ref=source_ref,
                damage_division=division_tuple,
                life_gain_opponent=opp,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIERY_JUSTICE_OP,
                        "p2_b4_50_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "damage_division": division_tuple,
                        "life_gain_opponent": opp,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_fiery_justice_targets",
                    prepend_effects=(),
                ),
            )

        legal_opps = legal_opponent_targets(context, actor)
        legal_dmg = legal_damage_targets(context)
        choice = ObjectChoice(
            field_name="life_gain_opponent",
            legal_refs=legal_opps,
            zones=("players",),
            minimum=1 if legal_opps else 0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose an opponent to gain 5 life and divide 5 damage for "
                f"{FIERY_JUSTICE_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FIERY_JUSTICE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": legal_opps,
                    "legal_damage_targets": legal_dmg,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FIERY_JUSTICE_OP,
                    "p2_b4_50_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIERY_JUSTICE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{FIERY_JUSTICE_NAME} completion requires a mapping response"
            )
        opp = str(response.get("life_gain_opponent") or "")
        legal_opps = legal_opponent_targets(context, actor)
        if not opp or opp == actor or opp not in legal_opps:
            raise SemanticChoiceError(
                f"Illegal opponent target for {FIERY_JUSTICE_NAME}: {opp!r}"
            )
        try:
            cleaned = validate_fiery_justice_division(response.get("damage_division"))
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
        legal_dmg = set(legal_damage_targets(context))
        for target_key in cleaned:
            if target_key not in legal_dmg:
                raise SemanticChoiceError(
                    f"Illegal damage target for {FIERY_JUSTICE_NAME}: {target_key!r}"
                )
        intent = FieryJusticeResolveIntent(
            actor=actor,
            source_ref=source_ref,
            damage_division=tuple(cleaned.items()),
            life_gain_opponent=opp,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Fireball — additional generic cost per target beyond the first
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FireballAdditionalCostChoiceHandler:
    operation: str = FIREBALL_COST_OP
    handler_id: str = FIREBALL_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cost.additional_generic_per_extra_target"
    rule_references: tuple[str, ...] = ("601.2f",)
    capability_dependencies: tuple[str, ...] = (FIREBALL_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_50_version",
        "_actor",
        "_source_ref",
        "target_count",
        "additional_generic",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_count",
        "additional_generic",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "fireball_target_count_cost"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_170",)

    def _build_intent(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> FireballAdditionalCostIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        if "target_count" in effect and effect["target_count"] is not None:
            target_count = max(0, int(effect["target_count"]))
        else:
            target_count = len(_normalize_target_keys(effect.get("target_keys")))
        additional = fireball_additional_generic_cost(target_count)
        return FireballAdditionalCostIntent(
            actor=actor,
            source_ref=source_ref,
            target_count=target_count,
            additional_generic=additional,
            x_value=x_value,
            turn_sequence=_current_turn_sequence(context),
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIREBALL_NAME} cost"
            )
        intent = self._build_intent(effect, context)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": FIREBALL_COST_OP,
                    "p2_b4_50_version": 1,
                    "_actor": intent.actor,
                    "_source_ref": intent.source_ref,
                    "target_count": intent.target_count,
                    "additional_generic": intent.additional_generic,
                    "x_value": intent.x_value,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_target_count_cost",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIREBALL_NAME} cost"
            )
        intent = self._build_intent(effect, context)
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Fireball — X damage divided evenly, rounded down
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FireballDamageChoiceHandler:
    operation: str = FIREBALL_DAMAGE_OP
    handler_id: str = FIREBALL_DAMAGE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_damage_divided_evenly_rounded_down"
    rule_references: tuple[str, ...] = ("107.3a", "120.3", "601.2d", "608.2b")
    capability_dependencies: tuple[str, ...] = (FIREBALL_DAMAGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_50_version",
        "_actor",
        "_source_ref",
        "x_value",
        "target_keys",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "legal_damage_targets",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.marked_damage",
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "fireball_divided_evenly"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_170",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIREBALL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        if "target_keys" in effect:
            target_keys = _normalize_target_keys(effect.get("target_keys"))
            intent = FireballResolveIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                target_keys=target_keys,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIREBALL_DAMAGE_OP,
                        "p2_b4_50_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "target_keys": target_keys,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_fireball_targets",
                    prepend_effects=(),
                ),
            )

        legal_dmg = legal_damage_targets(context)
        choice = ObjectChoice(
            field_name="target_keys",
            legal_refs=legal_dmg,
            zones=("battlefield", "players"),
            minimum=0,
            maximum=len(legal_dmg),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose any number of targets for {FIREBALL_NAME} "
                f"(X={x_value}, divided evenly rounded down)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FIREBALL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "legal_damage_targets": legal_dmg,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FIREBALL_DAMAGE_OP,
                    "p2_b4_50_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_50_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_50_version for {FIREBALL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        target_keys = _extract_response_targets(response)
        legal_dmg = set(legal_damage_targets(context))
        for key in target_keys:
            if key not in legal_dmg:
                raise SemanticChoiceError(
                    f"Illegal target for {FIREBALL_NAME}: {key!r}"
                )
        intent = FireballResolveIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_value,
            target_keys=target_keys,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_50_CHOICE_HANDLERS = (
    FieryJusticeChoiceHandler(),
    FireballAdditionalCostChoiceHandler(),
    FireballDamageChoiceHandler(),
)


# === p2_b6_44_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, int) and not isinstance(response, bool):
        return str(response)
    if isinstance(response, (list, tuple)) and len(response) == 1:
        return _extract_single_value(response[0], field_name)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target",
            "target_ref",
            "value",
            "choice",
            "x_value",
            "x",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class TalonOfPainTriggerChoiceHandler:
    handler_id: str = TALON_TRIGGER_HANDLER_ID
    operation: str = TALON_TRIGGER_OP
    capability: str = TALON_TRIGGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 122.1", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (TALON_TRIGGER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mandatory_trigger"),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        damage_source_ref = str(effect.get("damage_source_ref") or "")
        recipient_seat = str(effect.get("recipient_seat") or "")
        raw_amount = effect.get("damage_amount", 0)
        damage_amount = int(raw_amount) if isinstance(raw_amount, int) and not isinstance(raw_amount, bool) else 0
        intent = TalonOfPainTriggerIntent(
            controller=controller,
            source_ref=source_ref,
            damage_source_ref=damage_source_ref,
            recipient_seat=recipient_seat,
            damage_amount=damage_amount,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class TalonOfPainXChoiceHandler:
    handler_id: str = TALON_ACTIVATE_HANDLER_ID
    operation: str = TALON_ACTIVATE_OP
    capability: str = TALON_ACTIVATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 118.1", "CR 602.2")
    capability_dependencies: tuple[str, ...] = (TALON_ACTIVATE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        preset_x = effect.get("x_value")
        if isinstance(preset_x, int) and not isinstance(preset_x, bool) and preset_x >= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="preset_x_value"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        source_card = _card_by_object_id_or_ref(host_or_query, source_ref)
        max_charge = talon_of_pain_charge_counters(source_card)
        state = _resolve_state(host_or_query)
        pstate = (getattr(state, "players", None) or {}).get(controller)
        max_mana = _total_mana(_get_mana_pool(pstate)) if pstate is not None else max_charge
        max_x = min(max_charge, max_mana) if effect.get("enforce_mana", True) else max_charge
        legal_values = tuple(str(i) for i in range(0, max(0, max_x) + 1))
        request = SemanticChoiceRequest(
            prompt=f"{TALON_OF_PAIN_NAME}: Choose value of X (0 to {max(0, max_x)}).",
            choice=ScalarChoice(
                field_name="x_value",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TALON_OF_PAIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "max_x": max(0, max_x),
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        preset_x = effect.get("x_value")
        if isinstance(preset_x, int) and not isinstance(preset_x, bool) and preset_x >= 0:
            chosen_x = preset_x
        else:
            raw_x = _extract_single_value(response, "x_value")
            if not raw_x.isdigit():
                raise SemanticChoiceError(f"Illegal X value for {TALON_OF_PAIN_NAME}: {raw_x}")
            chosen_x = int(raw_x)
            if request is not None and raw_x not in set(request.choice.legal_values):
                raise SemanticChoiceError(f"X value {chosen_x} exceeds legal maximum for {TALON_OF_PAIN_NAME}")
        next_effect = FrozenMap(
            {
                "op": TALON_TARGET_OP,
                "controller": controller,
                "source_ref": source_ref,
                "x_value": chosen_x,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class TalonOfPainTargetChoiceHandler:
    handler_id: str = TALON_TARGET_HANDLER_ID
    operation: str = TALON_TARGET_OP
    capability: str = TALON_ACTIVATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (TALON_ACTIVATE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        x_value = int(effect.get("x_value", 0) or 0)
        targets = legal_talon_any_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TALON_OF_PAIN_NAME}: Choose any target for {x_value} damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TALON_OF_PAIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        x_value = int(effect.get("x_value", 0) or 0)
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_talon_any_targets(host_or_query))
        target_kind, target_id = parse_target_token(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal {TALON_OF_PAIN_NAME} target: {raw_target}")
        intent = TalonOfPainDamageIntent(
            controller=controller,
            source_ref=source_ref,
            x_value=x_value,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class CoalbornEntityChoiceHandler:
    handler_id: str = COALBORN_HANDLER_ID
    operation: str = COALBORN_OP
    capability: str = COALBORN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 120.3", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (COALBORN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        targets = legal_coalborn_entity_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{COALBORN_ENTITY_NAME}: Choose target creature token, player, or planeswalker.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COALBORN_ENTITY_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_coalborn_entity_targets(host_or_query))
        target_kind, target_id = parse_target_token(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal {COALBORN_ENTITY_NAME} target: {raw_target}")
        intent = CoalbornEntityDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_44_CHOICE_HANDLERS = (
    TalonOfPainTriggerChoiceHandler(),
    TalonOfPainXChoiceHandler(),
    TalonOfPainTargetChoiceHandler(),
    CoalbornEntityChoiceHandler(),
)


# === p2_b6_57_choices ===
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
