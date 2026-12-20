"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-170``
(``p2-b4-50``).

1. ``FieryJusticeChoiceHandler`` — Validates and prepares/completes Fiery
   Justice's divided 5 damage (CR 601.2d) plus target opponent gaining 5 life
   (CR 119.3, CR 608.2b).
2. ``FireballAdditionalCostChoiceHandler`` — Auto-continues with
   ``FireballAdditionalCostIntent`` computing ``max(0, target_count - 1)``
   additional generic mana (CR 601.2f).
3. ``FireballDamageChoiceHandler`` — Validates and prepares/completes
   Fireball's X damage divided evenly, rounded down, among the original
   chosen targets (CR 107.3a, CR 608.2b).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_50_runtime import (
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
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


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
