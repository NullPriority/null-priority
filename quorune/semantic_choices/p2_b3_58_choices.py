"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-118``
(``p2-b3-58``).

1. ``RiskyMoveUpkeepChoiceHandler`` — Auto-continues to emit
   ``RiskyMoveUpkeepIntent`` transferring control of Risky Move to the active
   upkeep player.
2. ``RiskyMoveGainControlChoiceHandler`` — Step 1 of Risky Move's gain-control
   trigger: prompts controller via ``ObjectChoice`` to choose a creature they
   control (non-targeting). If they control no creatures, auto-continues
   directly to ``RiskyMoveFlipIntent`` so the coin flip still occurs.
3. ``RiskyMoveChooseOpponentChoiceHandler`` — Step 2 of Risky Move's
   gain-control trigger: prompts controller via ``ScalarChoice`` to choose an
   opponent and emits ``RiskyMoveFlipIntent``.
4. ``SqueesRevengeChoiceHandler`` — Prompts controller via ``ScalarChoice``
   to choose a non-negative integer and emits ``SqueesRevengeIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_58_runtime import (
    RISKY_MOVE_CHOOSE_OPPONENT_HANDLER_ID,
    RISKY_MOVE_CHOOSE_OPPONENT_OP,
    RISKY_MOVE_GAIN_CONTROL_CAPABILITY,
    RISKY_MOVE_GAIN_CONTROL_HANDLER_ID,
    RISKY_MOVE_GAIN_CONTROL_OP,
    RISKY_MOVE_NAME,
    RISKY_MOVE_UPKEEP_CAPABILITY,
    RISKY_MOVE_UPKEEP_HANDLER_ID,
    RISKY_MOVE_UPKEEP_OP,
    SQUEES_REVENGE_CAPABILITY,
    SQUEES_REVENGE_HANDLER_ID,
    SQUEES_REVENGE_NAME,
    SQUEES_REVENGE_OP,
    VALID_COIN_CALLS,
    RiskyMoveFlipIntent,
    RiskyMoveUpkeepIntent,
    SqueesRevengeIntent,
    controlled_creature_refs,
    live_opponents,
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


def _extract_call(value: Mapping[str, Any]) -> str:
    raw = value.get("call", value.get("_call", "heads"))
    if raw is None:
        return "heads"
    if raw not in VALID_COIN_CALLS:
        raise SemanticChoiceError(f"Coin call must be one of {VALID_COIN_CALLS!r}")
    return str(raw)


# ---------------------------------------------------------------------------
# 1. Risky Move — upkeep control transfer trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveUpkeepChoiceHandler:
    operation: str = RISKY_MOVE_UPKEEP_OP
    handler_id: str = RISKY_MOVE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_control_transfer"
    rule_references: tuple[str, ...] = ("603.2", "613.1b")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_UPKEEP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_upkeep_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "upkeep_player")
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move upkeep effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move upkeep requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move upkeep requires a valid source_ref")
        upkeep_player = effect.get("_upkeep_player")
        if type(upkeep_player) is not str or not upkeep_player:
            state = getattr(context, "state", None)
            upkeep_player = getattr(state, "active_player", None) or actor

        intent = RiskyMoveUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            upkeep_player=str(upkeep_player),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="risky_move_upkeep_transfer"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Risky Move upkeep handler auto-continues and does not accept responses")


# ---------------------------------------------------------------------------
# 2. Risky Move — gain-control trigger (step 1: choose creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveGainControlChoiceHandler:
    operation: str = RISKY_MOVE_GAIN_CONTROL_OP
    handler_id: str = RISKY_MOVE_GAIN_CONTROL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.gain_control_coin_flip"
    rule_references: tuple[str, ...] = ("603.2", "613.1b", "705.2")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_GAIN_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_creatures")
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-gain-control"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move gain-control effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move gain-control requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move gain-control requires a valid source_ref")
        call = _extract_call(effect)

        opponents = live_opponents(context, actor)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="risky_move_no_opponents"),
            )

        creatures = controlled_creature_refs(context, actor)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(
                    RiskyMoveFlipIntent(
                        actor=actor,
                        source_ref=source_ref,
                        creature_ref=None,
                        opponent=opponents[0],
                        call=call,
                    ),
                ),
                auto_continue=AutoContinue(reason="risky_move_no_creatures"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_call": call,
                "_legal_creatures": creatures,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{RISKY_MOVE_NAME}: Choose a creature you control.",
                choice=ObjectChoice(
                    field_name="creature_ref",
                    legal_refs=creatures,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RISKY_MOVE_NAME,
                        "source_ref": source_ref,
                        "legal_creatures": creatures,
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
        if "creature_ref" not in response:
            raise SemanticChoiceError("Risky Move requires a 'creature_ref' choice")
        raw_ref = response["creature_ref"]
        if isinstance(raw_ref, (list, tuple)):
            if len(raw_ref) != 1:
                raise SemanticChoiceError("Risky Move requires choosing exactly one creature")
            chosen_ref = raw_ref[0]
        else:
            chosen_ref = raw_ref
        if type(chosen_ref) is not str or not chosen_ref:
            raise SemanticChoiceError("Risky Move creature_ref must be a nonempty string")

        legal = tuple(continuation.get("_legal_creatures", ()))
        if chosen_ref not in legal:
            raise SemanticChoiceError(f"Chosen creature {chosen_ref!r} is not legal for {RISKY_MOVE_NAME}")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        next_effect = FrozenMap(
            {
                "op": RISKY_MOVE_CHOOSE_OPPONENT_OP,
                "p2_b3_58_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_chosen_creature_ref": chosen_ref,
                "_call": call,
            }
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 3. Risky Move — gain-control trigger (step 2: choose opponent)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveChooseOpponentChoiceHandler:
    operation: str = RISKY_MOVE_CHOOSE_OPPONENT_OP
    handler_id: str = RISKY_MOVE_CHOOSE_OPPONENT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.gain_control_coin_flip_opponent"
    rule_references: tuple[str, ...] = ("603.2", "613.1b", "705.2")
    capability_dependencies: tuple[str, ...] = (RISKY_MOVE_GAIN_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_chosen_creature_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "chosen_creature_ref",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("control",)
    replay_fixture: str = "risky-move-choose-opponent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Risky Move choose-opponent effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Risky Move choose-opponent requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Risky Move choose-opponent requires a valid source_ref")
        chosen_creature_ref = effect.get("_chosen_creature_ref")
        if chosen_creature_ref is not None and (
            type(chosen_creature_ref) is not str or not chosen_creature_ref
        ):
            raise SemanticChoiceError("Risky Move _chosen_creature_ref must be a nonempty string or None")
        call = _extract_call(effect)

        opponents = live_opponents(context, actor)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="risky_move_no_opponents"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_chosen_creature_ref": chosen_creature_ref,
                "_call": call,
                "_legal_opponents": opponents,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{RISKY_MOVE_NAME}: Choose an opponent.",
                choice=ScalarChoice(
                    field_name="opponent",
                    legal_values=opponents,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RISKY_MOVE_NAME,
                        "source_ref": source_ref,
                        "chosen_creature_ref": chosen_creature_ref,
                        "legal_opponents": opponents,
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
        if "opponent" not in response:
            raise SemanticChoiceError("Risky Move requires an 'opponent' choice")
        opponent = response["opponent"]
        if type(opponent) is not str or not opponent:
            raise SemanticChoiceError("Risky Move opponent must be a nonempty string")
        legal = tuple(continuation.get("_legal_opponents", ()))
        if opponent not in legal:
            raise SemanticChoiceError(f"Chosen opponent {opponent!r} is not legal for {RISKY_MOVE_NAME}")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        chosen_creature_ref = continuation.get("_chosen_creature_ref")
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        intent = RiskyMoveFlipIntent(
            actor=actor,
            source_ref=source_ref,
            creature_ref=str(chosen_creature_ref) if chosen_creature_ref is not None else None,
            opponent=opponent,
            call=call,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. Squee's Revenge — choose a number, flip coins, draw 2x if all won
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SqueesRevengeChoiceHandler:
    operation: str = SQUEES_REVENGE_OP
    handler_id: str = SQUEES_REVENGE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.coin_flip_draw"
    rule_references: tuple[str, ...] = ("107.1", "705.2")
    capability_dependencies: tuple[str, ...] = (SQUEES_REVENGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_58_version",
        "_actor",
        "_source_ref",
        "_call",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("hand",)
    replay_fixture: str = "squees-revenge"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_118",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_58_version") != 1:
            raise SemanticChoiceError("Squee's Revenge effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Squee's Revenge requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Squee's Revenge requires a valid source_ref")
        call = _extract_call(effect)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_call": call,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{SQUEES_REVENGE_NAME}: Choose a number of coin flips.",
                choice=ScalarChoice(
                    field_name="chosen_number",
                    value_type="integer",
                    minimum=0,
                    maximum=100,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SQUEES_REVENGE_NAME,
                        "source_ref": source_ref,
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
        if "chosen_number" not in response:
            raise SemanticChoiceError("Squee's Revenge requires a 'chosen_number' choice")
        chosen_number = response["chosen_number"]
        if type(chosen_number) is not int or chosen_number < 0:
            raise SemanticChoiceError("Squee's Revenge chosen_number must be a non-negative integer")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        call = _extract_call(response) if "call" in response else _extract_call(continuation)

        intent = SqueesRevengeIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_number=chosen_number,
            call=call,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_58_CHOICE_HANDLERS: tuple[Any, ...] = (
    RiskyMoveUpkeepChoiceHandler(),
    RiskyMoveGainControlChoiceHandler(),
    RiskyMoveChooseOpponentChoiceHandler(),
    SqueesRevengeChoiceHandler(),
)
