"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-115``
(``p2-b3-55``).

1. ``ImpulsiveManeuversAttackChoiceHandler`` — Auto-continues to emit
   ``ImpulsiveManeuversAttackIntent``, flipping a coin for the attacking
   creature and installing a one-shot double (win) or prevent (lose) combat
   damage modifier shield for the turn.
2. ``KarplusanMinotaurUpkeepChoiceHandler`` — Prompts controller via
   ``ScalarChoice`` whether to pay the cumulative upkeep cost (flip a coin
   for each age counter) or sacrifice Karplusan Minotaur.
3. ``KarplusanMinotaurWinDamageChoiceHandler`` — Prompts controller via
   ``ScalarChoice`` to choose any target (active player seat or battlefield
   creature/planeswalker/battle) to take 1 damage.
4. ``KarplusanMinotaurLoseDamageChoiceHandler`` — Prompts an opponent via
   ``ScalarChoice`` to choose any target to take 1 damage from Karplusan
   Minotaur.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_55_runtime import (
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
