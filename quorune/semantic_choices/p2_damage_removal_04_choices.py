"""Consolidated P2 Stage B choices module: p2_damage_removal_04_choices.

Bundles: p2_b3_55_choices, p2_b5_03_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_02_runtime import (
    IMPULSIVE_MANEUVERS_CAPABILITY,
    IMPULSIVE_MANEUVERS_HANDLER_ID,
    IMPULSIVE_MANEUVERS_NAME,
    IMPULSIVE_MANEUVERS_OP,
    KARPLUSAN_LOSE_CAPABILITY,
    KARPLUSAN_LOSE_HANDLER_ID,
    KARPLUSAN_LOSE_OP,
    KARPLUSAN_MINOTAUR_NAME,
    KARPLUSAN_UPKEEP_CAPABILITY,
    KARPLUSAN_UPKEEP_HANDLER_ID,
    KARPLUSAN_UPKEEP_OP,
    KARPLUSAN_WIN_CAPABILITY,
    KARPLUSAN_WIN_HANDLER_ID,
    KARPLUSAN_WIN_OP,
    ImpulsiveManeuversAttackIntent,
    KarplusanMinotaurLoseDamageIntent,
    KarplusanMinotaurUpkeepIntent,
    KarplusanMinotaurWinDamageIntent,
    legal_any_target_refs,
    opponent_seats,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.p2_damage_removal_06_runtime import (
    CHAIN_LIGHTNING_CAPABILITY,
    CHAIN_LIGHTNING_COPY_HANDLER_ID,
    CHAIN_LIGHTNING_COPY_OP,
    CHAIN_LIGHTNING_HANDLER_ID,
    CHAIN_LIGHTNING_NAME,
    CHAIN_LIGHTNING_OP,
    EDGE_OF_AUTUMN_CAPABILITY,
    EDGE_OF_AUTUMN_CYCLING_CAPABILITY,
    EDGE_OF_AUTUMN_CYCLING_HANDLER_ID,
    EDGE_OF_AUTUMN_CYCLING_OP,
    EDGE_OF_AUTUMN_HANDLER_ID,
    EDGE_OF_AUTUMN_MAX_LANDS,
    EDGE_OF_AUTUMN_NAME,
    EDGE_OF_AUTUMN_OP,
    ChainLightningCopyIntent,
    ChainLightningIntent,
    EdgeOfAutumnCyclingIntent,
    EdgeOfAutumnIntent,
    _current_turn_sequence,
    controlled_land_count,
    deciding_player_for_target,
    legal_any_targets_for_chain_lightning,
    legal_basic_lands_in_library,
    legal_lands_controlled_by,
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


# === p2_b3_55_choices ===
# ---------------------------------------------------------------------------
# 1. Impulsive Maneuvers — attack trigger coin flip
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImpulsiveManeuversAttackChoiceHandler:
    operation: str = IMPULSIVE_MANEUVERS_OP
    handler_id: str = IMPULSIVE_MANEUVERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_coin_flip"
    rule_references: tuple[str, ...] = (
        "508.1",
        "603.2",
        "614.1",
        "615.1",
        "705.1",
        "705.2",
    )
    capability_dependencies: tuple[str, ...] = (IMPULSIVE_MANEUVERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_55_version",
        "_actor",
        "_source_ref",
        "_attacking_creature_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "attacking_creature_ref",
    )
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "impulsive-maneuvers-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_115",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b3_55_version") != 1:
            raise SemanticChoiceError(
                "Impulsive Maneuvers effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Impulsive Maneuvers requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError(
                "Impulsive Maneuvers requires a valid source_ref"
            )
        attacker_ref = effect.get("_attacking_creature_ref")
        if type(attacker_ref) is not str or not attacker_ref:
            raise SemanticChoiceError(
                "Impulsive Maneuvers requires a valid _attacking_creature_ref"
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_attacking_creature_ref": attacker_ref,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IMPULSIVE_MANEUVERS_NAME}: Flip a coin for attacking "
                    f"creature {attacker_ref}."
                ),
                choice=AutoContinue(
                    reason="coin_flip_trigger",
                    prepend_effects=(),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": IMPULSIVE_MANEUVERS_NAME,
                        "source_ref": source_ref,
                        "attacking_creature_ref": attacker_ref,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        attacker_ref = effect.get("_attacking_creature_ref")
        if (
            effect.get("p2_b3_55_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
            or type(attacker_ref) is not str
            or not attacker_ref
        ):
            raise SemanticChoiceError(
                "Impulsive Maneuvers continuation is invalid"
            )
        forced_won = None
        if "forced_won" in response and response["forced_won"] is not None:
            if type(response["forced_won"]) is not bool:
                raise SemanticChoiceError("forced_won must be a bool")
            forced_won = response["forced_won"]
        elif "forced_won" in effect and effect["forced_won"] is not None:
            if type(effect["forced_won"]) is not bool:
                raise SemanticChoiceError("forced_won must be a bool")
            forced_won = effect["forced_won"]

        return SemanticChoiceCompletion(
            intents=(
                ImpulsiveManeuversAttackIntent(
                    actor=actor,
                    source_ref=source_ref,
                    attacking_creature_ref=attacker_ref,
                    reason=IMPULSIVE_MANEUVERS_NAME,
                    forced_won=forced_won,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Karplusan Minotaur — cumulative upkeep (flip a coin per age counter)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KarplusanMinotaurUpkeepChoiceHandler:
    operation: str = KARPLUSAN_UPKEEP_OP
    handler_id: str = KARPLUSAN_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cumulative_upkeep"
    rule_references: tuple[str, ...] = ("702.24", "705.1", "705.2")
    capability_dependencies: tuple[str, ...] = (KARPLUSAN_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_55_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "options")
    mutation_path: tuple[str, ...] = ("counters", "zones")
    replay_fixture: str = "karplusan-minotaur-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_115",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b3_55_version") != 1:
            raise SemanticChoiceError(
                "Karplusan Minotaur upkeep effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Karplusan Minotaur upkeep requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError(
                "Karplusan Minotaur upkeep requires a valid source_ref"
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KARPLUSAN_MINOTAUR_NAME}: Pay cumulative upkeep "
                    "(flip a coin for each age counter) or sacrifice?"
                ),
                choice=ScalarChoice(
                    field_name="pay_upkeep",
                    legal_values=("pay", "sacrifice"),
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KARPLUSAN_MINOTAUR_NAME,
                        "source_ref": source_ref,
                        "options": ("pay", "sacrifice"),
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        if (
            effect.get("p2_b3_55_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
        ):
            raise SemanticChoiceError(
                "Karplusan Minotaur upkeep continuation is invalid"
            )

        raw = response.get("pay_upkeep")
        if raw == "pay" or raw is True:
            pay = True
        elif raw == "sacrifice" or raw is False:
            pay = False
        else:
            raise SemanticChoiceError(
                f"Invalid pay_upkeep choice {raw!r}; expected 'pay' or 'sacrifice'"
            )

        forced_outcomes: tuple[bool, ...] = ()
        raw_forced = response.get("forced_outcomes") or effect.get("forced_outcomes")
        if raw_forced is not None:
            if not isinstance(raw_forced, (list, tuple)) or any(
                type(v) is not bool for v in raw_forced
            ):
                raise SemanticChoiceError("forced_outcomes must be a sequence of bools")
            forced_outcomes = tuple(raw_forced)

        return SemanticChoiceCompletion(
            intents=(
                KarplusanMinotaurUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    pay_upkeep=pay,
                    reason=KARPLUSAN_MINOTAUR_NAME,
                    forced_outcomes=forced_outcomes,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Karplusan Minotaur — win a coin flip -> 1 damage to any target
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KarplusanMinotaurWinDamageChoiceHandler:
    operation: str = KARPLUSAN_WIN_OP
    handler_id: str = KARPLUSAN_WIN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.coin_flip_damage"
    rule_references: tuple[str, ...] = ("115.4", "120.3", "603.2", "705.2")
    capability_dependencies: tuple[str, ...] = (KARPLUSAN_WIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_55_version",
        "_actor",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "legal_targets",
    )
    mutation_path: tuple[str, ...] = ("life", "marked_damage", "counters")
    replay_fixture: str = "karplusan-minotaur-win"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_115",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b3_55_version") != 1:
            raise SemanticChoiceError(
                "Karplusan Minotaur win effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Karplusan Minotaur win requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError(
                "Karplusan Minotaur win requires a valid source_ref"
            )

        raw_legal = effect.get("_legal_targets")
        if isinstance(raw_legal, (list, tuple)) and raw_legal:
            legal = tuple(str(r) for r in raw_legal)
        else:
            host = getattr(context, "query", None) or getattr(context, "host", None) or context
            legal = legal_any_target_refs(host) if hasattr(host, "state") else ()
        if not legal:
            raise SemanticChoiceError(
                "Karplusan Minotaur win requires at least one legal target"
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_targets": legal,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KARPLUSAN_MINOTAUR_NAME}: You won a coin flip. "
                    "Choose any target to be dealt 1 damage."
                ),
                choice=ScalarChoice(
                    field_name="target_ref",
                    legal_values=legal,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KARPLUSAN_MINOTAUR_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref")
        legal = tuple(effect.get("_legal_targets") or ())
        if (
            effect.get("p2_b3_55_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
            or not legal
        ):
            raise SemanticChoiceError(
                "Karplusan Minotaur win continuation is invalid"
            )

        target_ref = response.get("target_ref")
        if type(target_ref) is not str or target_ref not in legal:
            raise SemanticChoiceError(
                f"Invalid target_ref {target_ref!r}; must be one of {legal}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KarplusanMinotaurWinDamageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    reason=KARPLUSAN_MINOTAUR_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 4. Karplusan Minotaur — lose a coin flip -> 1 damage to opponent's choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KarplusanMinotaurLoseDamageChoiceHandler:
    operation: str = KARPLUSAN_LOSE_OP
    handler_id: str = KARPLUSAN_LOSE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.coin_flip_damage"
    rule_references: tuple[str, ...] = ("115.4", "120.3", "603.2", "705.2")
    capability_dependencies: tuple[str, ...] = (KARPLUSAN_LOSE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_55_version",
        "_actor",
        "_opponent_chooser",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent_chooser",
        "legal_targets",
    )
    mutation_path: tuple[str, ...] = ("life", "marked_damage", "counters")
    replay_fixture: str = "karplusan-minotaur-lose"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_115",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b3_55_version") != 1:
            raise SemanticChoiceError(
                "Karplusan Minotaur lose effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Karplusan Minotaur lose requires a valid actor"
            )
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError(
                "Karplusan Minotaur lose requires a valid source_ref"
            )

        host = getattr(context, "query", None) or getattr(context, "host", None) or context
        opponent = effect.get("_opponent_chooser")
        if not isinstance(opponent, str) or not opponent or opponent == actor:
            opps = opponent_seats(host, actor) if hasattr(host, "state") else ()
            if not opps:
                raise SemanticChoiceError(
                    "Karplusan Minotaur lose requires an opponent chooser"
                )
            opponent = opps[0]

        raw_legal = effect.get("_legal_targets")
        if isinstance(raw_legal, (list, tuple)) and raw_legal:
            legal = tuple(str(r) for r in raw_legal)
        else:
            legal = legal_any_target_refs(host) if hasattr(host, "state") else ()
        if not legal:
            raise SemanticChoiceError(
                "Karplusan Minotaur lose requires at least one legal target"
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_opponent_chooser": opponent,
                "_source_ref": source_ref,
                "_legal_targets": legal,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KARPLUSAN_MINOTAUR_NAME}: {actor} lost a coin flip. "
                    f"{opponent}, choose any target to be dealt 1 damage."
                ),
                choice=ScalarChoice(
                    field_name="target_ref",
                    legal_values=legal,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": KARPLUSAN_MINOTAUR_NAME,
                        "source_ref": source_ref,
                        "opponent_chooser": opponent,
                        "legal_targets": legal,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        opponent = effect.get("_opponent_chooser")
        source_ref = effect.get("_source_ref")
        legal = tuple(effect.get("_legal_targets") or ())
        if (
            effect.get("p2_b3_55_version") != 1
            or type(actor) is not str
            or not actor
            or type(opponent) is not str
            or not opponent
            or opponent == actor
            or type(source_ref) is not str
            or not source_ref
            or not legal
        ):
            raise SemanticChoiceError(
                "Karplusan Minotaur lose continuation is invalid"
            )

        target_ref = response.get("target_ref")
        if type(target_ref) is not str or target_ref not in legal:
            raise SemanticChoiceError(
                f"Invalid target_ref {target_ref!r}; must be one of {legal}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KarplusanMinotaurLoseDamageIntent(
                    actor=actor,
                    opponent_chooser=opponent,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    reason=KARPLUSAN_MINOTAUR_NAME,
                ),
            ),
            prepend_effects=(),
        )


P2_B3_55_CHOICE_HANDLERS = (
    ImpulsiveManeuversAttackChoiceHandler(),
    KarplusanMinotaurUpkeepChoiceHandler(),
    KarplusanMinotaurWinDamageChoiceHandler(),
    KarplusanMinotaurLoseDamageChoiceHandler(),
)


# === p2_b5_03_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "sacrifice_land_ref",
            "new_target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _chain_lightning_copy_followup(
    *,
    deciding_player: str,
    source_ref: str,
    original_target_ref: str,
) -> dict[str, Any]:
    return {
        "op": CHAIN_LIGHTNING_COPY_OP,
        "p2_b5_03_version": 1,
        "_actor": deciding_player,
        "_source_ref": source_ref,
        "original_target_ref": original_target_ref,
    }


# ---------------------------------------------------------------------------
# 1. Chain Lightning — choose any target, deal 3 damage, prepend copy offer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningChoiceHandler:
    operation: str = CHAIN_LIGHTNING_OP
    handler_id: str = CHAIN_LIGHTNING_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_any_target_pay_rr_copy"
    rule_references: tuple[str, ...] = (
        "115.1",
        "120.3",
        "608.2",
        "608.2b",
        "707.10",
        "707.10c",
        "707.10e",
    )
    capability_dependencies: tuple[str, ...] = (CHAIN_LIGHTNING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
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
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.marked_damage",
        "cards.counters",
    )
    replay_fixture: str = "chain_lightning_damage_any_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {CHAIN_LIGHTNING_NAME}: {target_ref}"
                )
            intent = ChainLightningIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            prepend: tuple[dict[str, Any], ...] = ()
            if target_ref is not None:
                deciding = deciding_player_for_target(context, target_ref)
                if deciding:
                    prepend = (
                        _chain_lightning_copy_followup(
                            deciding_player=deciding,
                            source_ref=source_ref,
                            original_target_ref=target_ref,
                        ),
                    )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = ChainLightningIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {CHAIN_LIGHTNING_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield", "player"),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHAIN_LIGHTNING_NAME,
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
                    "op": CHAIN_LIGHTNING_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_any_targets_for_chain_lightning(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {CHAIN_LIGHTNING_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ChainLightningIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        deciding = deciding_player_for_target(context, target_ref)
        prepend: tuple[dict[str, Any], ...] = (
            (
                _chain_lightning_copy_followup(
                    deciding_player=deciding,
                    source_ref=source_ref,
                    original_target_ref=target_ref,
                ),
            )
            if deciding
            else ()
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Chain Lightning copy offer — may pay {R}{R} to copy and choose new target
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningCopyChoiceHandler:
    operation: str = CHAIN_LIGHTNING_COPY_OP
    handler_id: str = CHAIN_LIGHTNING_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.chain_lightning_optional_copy"
    rule_references: tuple[str, ...] = (
        "608.2",
        "707.10",
        "707.10c",
        "707.10e",
    )
    capability_dependencies: tuple[str, ...] = (CHAIN_LIGHTNING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "original_target_ref",
        "pay_rr",
        "copy_spell",
        "new_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "deciding_player",
        "original_target_ref",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "state.stack")
    replay_fixture: str = "chain_lightning_pay_rr_copy"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME} (copy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        original_target_ref = str(effect.get("original_target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if "pay_rr" in effect:
            pay_rr = bool(effect.get("pay_rr"))
            copy_spell = bool(effect.get("copy_spell", pay_rr))
            raw_new = effect.get("new_target_ref")
            new_target_ref = str(raw_new) if raw_new else None
            if pay_rr and copy_spell and new_target_ref is not None and new_target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal new target for {CHAIN_LIGHTNING_NAME} copy: {new_target_ref}"
                )
            intent = ChainLightningCopyIntent(
                actor=actor,
                source_ref=source_ref,
                original_target_ref=original_target_ref,
                pay_rr=pay_rr,
                copy_spell=copy_spell,
                new_target_ref=new_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHAIN_LIGHTNING_COPY_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "original_target_ref": original_target_ref,
                        "pay_rr": pay_rr,
                        "copy_spell": copy_spell,
                        "new_target_ref": new_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_copy_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"May pay {{R}}{{R}} to copy {CHAIN_LIGHTNING_NAME} and optionally "
                f"choose a new target."
            ),
            choice=ScalarChoice(
                field_name="pay_rr",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHAIN_LIGHTNING_NAME,
                    "source_ref": source_ref,
                    "deciding_player": actor,
                    "original_target_ref": original_target_ref,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHAIN_LIGHTNING_COPY_OP,
                    "p2_b5_03_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "original_target_ref": original_target_ref,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {CHAIN_LIGHTNING_NAME} (copy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        original_target_ref = str(effect.get("original_target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_any_targets_for_chain_lightning(context)

        if isinstance(response, bool):
            pay_rr = response
            copy_spell = pay_rr
            new_target_ref: str | None = None
        elif isinstance(response, Mapping):
            pay_rr = bool(response.get("pay_rr", False))
            copy_spell = bool(response.get("copy_spell", pay_rr))
            raw_new = response.get("new_target_ref")
            new_target_ref = str(raw_new) if raw_new else None
        else:
            raise SemanticChoiceError(
                f"Unsupported copy choice response: {type(response).__name__}"
            )

        if pay_rr and copy_spell and new_target_ref is not None and new_target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal new target for {CHAIN_LIGHTNING_NAME} copy: {new_target_ref}"
            )

        intent = ChainLightningCopyIntent(
            actor=actor,
            source_ref=source_ref,
            original_target_ref=original_target_ref,
            pay_rr=pay_rr,
            copy_spell=copy_spell,
            new_target_ref=new_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Edge of Autumn — conditional basic land search + shuffle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EdgeOfAutumnChoiceHandler:
    operation: str = EDGE_OF_AUTUMN_OP
    handler_id: str = EDGE_OF_AUTUMN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.conditional_ramp_basic_land"
    rule_references: tuple[str, ...] = (
        "608.2",
        "701.19",
        "701.19b",
        "701.20",
    )
    capability_dependencies: tuple[str, ...] = (EDGE_OF_AUTUMN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "land_count",
        "max_lands",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
    )
    replay_fixture: str = "edge_of_autumn_basic_land_ramp"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        land_count = controlled_land_count(context, actor)

        if land_count > EDGE_OF_AUTUMN_MAX_LANDS:
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                should_search=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="controls_more_than_four_lands",
                    prepend_effects=(),
                ),
            )

        legal = legal_basic_lands_in_library(context, actor)
        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal basic land card for {EDGE_OF_AUTUMN_NAME}: {card_ref}"
                )
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                should_search=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_library_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = EdgeOfAutumnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                should_search=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_basic_lands_in_library",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library for a basic land card to put onto the "
                f"battlefield tapped ({EDGE_OF_AUTUMN_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": EDGE_OF_AUTUMN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "land_count": land_count,
                    "max_lands": EDGE_OF_AUTUMN_MAX_LANDS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": EDGE_OF_AUTUMN_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        land_count = controlled_land_count(context, actor)
        if land_count > EDGE_OF_AUTUMN_MAX_LANDS:
            return SemanticChoiceCompletion(
                intents=(
                    EdgeOfAutumnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        card_ref=None,
                        should_search=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        legal = legal_basic_lands_in_library(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land card for {EDGE_OF_AUTUMN_NAME}: {card_ref}"
            )
        intent = EdgeOfAutumnIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            should_search=True,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 4. Edge of Autumn Cycling — sacrifice a land, discard, draw a card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EdgeOfAutumnCyclingChoiceHandler:
    operation: str = EDGE_OF_AUTUMN_CYCLING_OP
    handler_id: str = EDGE_OF_AUTUMN_CYCLING_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.cycling.sacrifice_land_draw"
    rule_references: tuple[str, ...] = (
        "701.17",
        "702.29",
        "702.29a",
        "702.29b",
    )
    capability_dependencies: tuple[str, ...] = (EDGE_OF_AUTUMN_CYCLING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_03_version",
        "_actor",
        "_source_ref",
        "sacrifice_land_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
    )
    replay_fixture: str = "edge_of_autumn_cycling_sacrifice_land"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME} (cycling)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_lands_controlled_by(context, actor)

        if "sacrifice_land_ref" in effect:
            raw_land = effect.get("sacrifice_land_ref")
            land_ref = str(raw_land) if raw_land else None
            if land_ref is not None and land_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal land to sacrifice for {EDGE_OF_AUTUMN_NAME} cycling: {land_ref}"
                )
            intent = EdgeOfAutumnCyclingIntent(
                actor=actor,
                source_ref=source_ref,
                sacrifice_land_ref=land_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_CYCLING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "sacrifice_land_ref": land_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_land_sacrifice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = EdgeOfAutumnCyclingIntent(
                actor=actor,
                source_ref=source_ref,
                sacrifice_land_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EDGE_OF_AUTUMN_CYCLING_OP,
                        "p2_b5_03_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "sacrifice_land_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_land_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a land to sacrifice to cycle {EDGE_OF_AUTUMN_NAME}.",
            choice=ObjectChoice(
                field_name="sacrifice_land_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EDGE_OF_AUTUMN_NAME,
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
                    "op": EDGE_OF_AUTUMN_CYCLING_OP,
                    "p2_b5_03_version": 1,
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
        if effect.get("p2_b5_03_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_03_version for {EDGE_OF_AUTUMN_NAME} (cycling)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_lands_controlled_by(context, actor)
        land_ref = _extract_optional_ref(response, "sacrifice_land_ref")
        if land_ref is None or land_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal land to sacrifice for {EDGE_OF_AUTUMN_NAME} cycling: {land_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = EdgeOfAutumnCyclingIntent(
            actor=actor,
            source_ref=source_ref,
            sacrifice_land_ref=land_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_03_CHOICE_HANDLERS = (
    ChainLightningChoiceHandler(),
    ChainLightningCopyChoiceHandler(),
    EdgeOfAutumnChoiceHandler(),
    EdgeOfAutumnCyclingChoiceHandler(),
)
