"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-113``
(``p2-b3-53``).

1. ``FieryGambitChoiceHandler`` — Deterministically flips a coin step by step.
   On a loss, auto-continues with ``FieryGambitIntent(..., lost=True, wins=0)``
   (no effect). On a win, prompts via ``ScalarChoice`` for ``"stop"`` or
   ``"flip"``; choosing ``"stop"`` resolves the spell for the accumulated wins
   (1+ deals 3 to target creature, 2+ deals 6 to each opponent, 3+ draws 9 and
   untaps all lands you control), while choosing ``"flip"`` prepends the next
   flip step.
2. ``FreneticSliverGrantChoiceHandler`` — Auto-continues with
   ``FreneticSliverGrantIntent`` granting the ``{0}`` coin-flip ability to all
   Slivers on the battlefield.
3. ``FreneticSliverActivateChoiceHandler`` — Auto-continues with
   ``FreneticSliverActivateIntent`` (checking battlefield presence, flipping a
   coin, exiling + scheduling delayed end-step return on a win, or sacrificing
   on a loss).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_53_runtime import (
    FIERY_GAMBIT_CAPABILITY,
    FIERY_GAMBIT_DECISIONS,
    FIERY_GAMBIT_HANDLER_ID,
    FIERY_GAMBIT_NAME,
    FIERY_GAMBIT_OP,
    FRENETIC_SLIVER_ACTIVATE_HANDLER_ID,
    FRENETIC_SLIVER_ACTIVATE_OP,
    FRENETIC_SLIVER_CAPABILITY,
    FRENETIC_SLIVER_GRANT_HANDLER_ID,
    FRENETIC_SLIVER_GRANT_OP,
    FRENETIC_SLIVER_NAME,
    FieryGambitIntent,
    FreneticSliverActivateIntent,
    FreneticSliverGrantIntent,
    _resolve_seed,
    fiery_gambit_flip,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _reward_summary(wins: int) -> str:
    if wins >= 3:
        return "3 damage to target creature, 6 damage to each opponent, draw 9 cards, untap all lands"
    if wins == 2:
        return "3 damage to target creature and 6 damage to each opponent"
    if wins == 1:
        return "3 damage to target creature"
    return "no effect"


# ---------------------------------------------------------------------------
# 1. Fiery Gambit — flip coin until lose or choose to stop
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryGambitChoiceHandler:
    operation: str = FIERY_GAMBIT_OP
    handler_id: str = FIERY_GAMBIT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_chain"
    rule_references: tuple[str, ...] = ("120.3", "121.1", "608.2b", "701.15b", "705.1")
    capability_dependencies: tuple[str, ...] = (FIERY_GAMBIT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
        "_target_creature_ref",
        "_seed",
        "_wins",
        "_flip_index",
        "_flips",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "wins",
        "flip_index",
        "current_reward",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = ("damage", "draw", "untap")
    replay_fixture: str = "fiery-gambit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Fiery Gambit effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Fiery Gambit requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Fiery Gambit requires a valid source_ref")

        target_ref = effect.get("_target_creature_ref")
        if target_ref is not None and (type(target_ref) is not str or not target_ref):
            raise SemanticChoiceError("Fiery Gambit target_creature_ref must be a non-empty string")

        wins = int(effect.get("_wins", 0))
        flip_index = int(effect.get("_flip_index", 0))
        prior_flips = tuple(bool(x) for x in (effect.get("_flips") or ()))
        seed = effect.get("_seed")
        if not isinstance(seed, int):
            seed = _resolve_seed(context)

        won = fiery_gambit_flip(
            seed=seed,
            actor=actor,
            source_ref=source_ref,
            flip_index=flip_index,
        )
        flips = (*prior_flips, won)

        if not won:
            intent = FieryGambitIntent(
                actor=actor,
                source_ref=source_ref,
                target_creature_ref=target_ref,
                wins=0,
                lost=True,
                flips=flips,
                reason=FIERY_GAMBIT_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_seed": seed,
                        "_wins": 0,
                        "_flip_index": flip_index + 1,
                        "_flips": flips,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{FIERY_GAMBIT_NAME}: lost coin flip #{flip_index + 1}; spell has no effect.",
                ),
            )

        new_wins = wins + 1
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_creature_ref": target_ref,
                "_seed": seed,
                "_wins": new_wins,
                "_flip_index": flip_index + 1,
                "_flips": flips,
            }
        )
        reward = _reward_summary(new_wins)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FIERY_GAMBIT_NAME}: You won flip #{flip_index + 1} "
                    f"({new_wins} win(s) total — {reward}). Stop or flip again?"
                ),
                choice=ScalarChoice(
                    field_name="flip_decision",
                    legal_values=FIERY_GAMBIT_DECISIONS,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FIERY_GAMBIT_NAME,
                        "source_ref": source_ref,
                        "wins": new_wins,
                        "flip_index": flip_index + 1,
                        "current_reward": reward,
                        "legal_decisions": FIERY_GAMBIT_DECISIONS,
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
            effect.get("p2_b3_53_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
        ):
            raise SemanticChoiceError("Fiery Gambit continuation is invalid")

        decision = response.get("flip_decision")
        if type(decision) is not str or decision not in FIERY_GAMBIT_DECISIONS:
            raise SemanticChoiceError(
                f"Invalid flip_decision {decision!r}; must be one of {FIERY_GAMBIT_DECISIONS}"
            )

        if decision == "stop":
            wins = int(effect.get("_wins", 0))
            flips = tuple(bool(x) for x in (effect.get("_flips") or ()))
            return SemanticChoiceCompletion(
                intents=(
                    FieryGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_creature_ref=effect.get("_target_creature_ref"),
                        wins=wins,
                        lost=False,
                        flips=flips,
                        reason=FIERY_GAMBIT_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        next_effect = FrozenMap(dict(effect))
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 2. Frenetic Sliver — static grant to all Slivers
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FreneticSliverGrantChoiceHandler:
    operation: str = FRENETIC_SLIVER_GRANT_OP
    handler_id: str = FRENETIC_SLIVER_GRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_activated_ability"
    rule_references: tuple[str, ...] = ("602.1", "613.1f")
    capability_dependencies: tuple[str, ...] = (FRENETIC_SLIVER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "frenetic-sliver-grant"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Frenetic Sliver grant effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Frenetic Sliver grant requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Frenetic Sliver grant requires a valid source_ref")

        intent = FreneticSliverGrantIntent(
            actor=actor,
            source_ref=source_ref,
            reason=FRENETIC_SLIVER_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{FRENETIC_SLIVER_NAME}: grant {{0}} coin-flip ability to all Slivers.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Frenetic Sliver grant does not accept a manual choice response")


# ---------------------------------------------------------------------------
# 3. Frenetic Sliver — activated {0} coin-flip flicker or sacrifice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FreneticSliverActivateChoiceHandler:
    operation: str = FRENETIC_SLIVER_ACTIVATE_OP
    handler_id: str = FRENETIC_SLIVER_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.coin_flip_flicker_or_sac"
    rule_references: tuple[str, ...] = ("602.1", "603.7", "701.17a", "705.1")
    capability_dependencies: tuple[str, ...] = (FRENETIC_SLIVER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_53_version",
        "_actor",
        "_source_ref",
        "_activation_key",
        "_seed",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("exile", "sacrifice", "delayed_trigger")
    replay_fixture: str = "frenetic-sliver-activate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_113",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_53_version") != 1:
            raise SemanticChoiceError("Frenetic Sliver activation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Frenetic Sliver activation requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Frenetic Sliver activation requires a valid source_ref")

        seed = effect.get("_seed")
        if not isinstance(seed, int):
            seed = _resolve_seed(context)
        activation_key = str(effect.get("_activation_key") or "0")

        intent = FreneticSliverActivateIntent(
            actor=actor,
            source_ref=source_ref,
            activation_key=activation_key,
            seed=seed,
            reason=FRENETIC_SLIVER_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{FRENETIC_SLIVER_NAME}: resolve {{0}} coin-flip ability on {source_ref}.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(
            "Frenetic Sliver activation does not accept a manual choice response"
        )


P2_B3_53_CHOICE_HANDLERS = (
    FieryGambitChoiceHandler(),
    FreneticSliverGrantChoiceHandler(),
    FreneticSliverActivateChoiceHandler(),
)


__all__ = [
    "FieryGambitChoiceHandler",
    "FreneticSliverActivateChoiceHandler",
    "FreneticSliverGrantChoiceHandler",
    "P2_B3_53_CHOICE_HANDLERS",
]
