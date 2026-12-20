"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-123``
(``p2-b4-03``).

1. ``HauntingImitationChoiceHandler`` — Non-choice spell resolution that
   emits ``HauntingImitationIntent`` via ``AutoContinue``.
2. ``ImposingGrandeurChoiceHandler`` — Prompts each active player in APNAP
   order via ``ScalarChoice`` whether to discard their hand and draw cards
   equal to the greatest mana value of a commander they own on the battlefield
   or in the command zone. Once all players have chosen, emits
   ``ImposingGrandeurIntent`` with the ordered tuple of choosing players.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_03_runtime import (
    HAUNTING_IMITATION_CAPABILITY,
    HAUNTING_IMITATION_HANDLER_ID,
    HAUNTING_IMITATION_NAME,
    HAUNTING_IMITATION_OP,
    IMPOSING_GRANDEUR_CAPABILITY,
    IMPOSING_GRANDEUR_HANDLER_ID,
    IMPOSING_GRANDEUR_NAME,
    IMPOSING_GRANDEUR_OP,
    HauntingImitationIntent,
    ImposingGrandeurIntent,
    _active_seats_in_apnap_order,
    greatest_owned_commander_mv,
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
# 1. Haunting Imitation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntingImitationChoiceHandler:
    operation: str = HAUNTING_IMITATION_OP
    handler_id: str = HAUNTING_IMITATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reveal_top_copy_spirit_or_return"
    rule_references: tuple[str, ...] = ("111.10", "608.2", "707.9")
    capability_dependencies: tuple[str, ...] = (HAUNTING_IMITATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_03_version",
        "_actor",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.hand")
    replay_fixture: str = "haunting-imitation-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_123",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_03_version") != 1:
            raise SemanticChoiceError("Haunting Imitation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Haunting Imitation requires a valid actor")
        stack_ref = effect.get("_stack_ref")
        if type(stack_ref) is not str or not stack_ref:
            raise SemanticChoiceError("Haunting Imitation requires a valid stack_ref")

        intent = HauntingImitationIntent(
            actor=actor,
            stack_ref=stack_ref,
            reason=f"{HAUNTING_IMITATION_NAME} resolved",
        )
        return AutoContinue(
            reason=f"{HAUNTING_IMITATION_NAME}: reveal top cards and create Spirit token copies or return to hand",
            prepend_effects=(
                FrozenMap(
                    {
                        "op": "execute_intent",
                        "intent": intent,
                    }
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Haunting Imitation does not accept interactive choice responses")


# ---------------------------------------------------------------------------
# 2. Imposing Grandeur
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImposingGrandeurChoiceHandler:
    operation: str = IMPOSING_GRANDEUR_OP
    handler_id: str = IMPOSING_GRANDEUR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.each_player_may_discard_draw_commander_mv"
    rule_references: tuple[str, ...] = ("101.4", "121.1", "608.2", "903.3")
    capability_dependencies: tuple[str, ...] = (IMPOSING_GRANDEUR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_03_version",
        "_actor",
        "_stack_ref",
        "_current_player",
        "_remaining_players",
        "_choosing_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "controller",
        "player",
        "commander_mv",
        "remaining_players",
        "choosing_players",
    )
    mutation_path: tuple[str, ...] = ("zones.hand", "zones.graveyard", "zones.library")
    replay_fixture: str = "imposing-grandeur-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_123",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_03_version") != 1:
            raise SemanticChoiceError("Imposing Grandeur effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Imposing Grandeur requires a valid actor")
        stack_ref = effect.get("_stack_ref")
        if type(stack_ref) is not str or not stack_ref:
            raise SemanticChoiceError("Imposing Grandeur requires a valid stack_ref")

        if "_remaining_players" in effect and effect.get("_remaining_players") is not None:
            players = tuple(effect["_remaining_players"])
        else:
            state = getattr(context, "state", context)
            active_player = getattr(state, "active_player", None) or actor
            players = _active_seats_in_apnap_order(context, active_player)

        choosing = tuple(effect.get("_choosing_players") or ())

        if not players:
            intent = ImposingGrandeurIntent(
                actor=actor,
                stack_ref=stack_ref,
                choosing_players=choosing,
                reason=f"{IMPOSING_GRANDEUR_NAME} resolved",
            )
            return AutoContinue(
                reason=f"{IMPOSING_GRANDEUR_NAME}: no remaining players to choose",
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": "execute_intent",
                            "intent": intent,
                        }
                    ),
                ),
            )

        current_player = players[0]
        remaining = players[1:]
        commander_mv = greatest_owned_commander_mv(context, current_player)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": stack_ref,
                "_current_player": current_player,
                "_remaining_players": tuple(remaining),
                "_choosing_players": tuple(choosing),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IMPOSING_GRANDEUR_NAME}: {current_player}, discard your hand and draw "
                    f"{commander_mv} card(s)?"
                ),
                choice=ScalarChoice(
                    field_name="discard_and_draw",
                    legal_values=("yes", "no"),
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": IMPOSING_GRANDEUR_NAME,
                        "controller": actor,
                        "player": current_player,
                        "commander_mv": commander_mv,
                        "remaining_players": remaining,
                        "choosing_players": choosing,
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
        if not isinstance(response, Mapping) or "discard_and_draw" not in response:
            raise SemanticChoiceError("Imposing Grandeur requires a 'discard_and_draw' response")
        decision = response["discard_and_draw"]
        if decision not in ("yes", "no"):
            raise SemanticChoiceError(
                f"Imposing Grandeur 'discard_and_draw' must be 'yes' or 'no', got {decision!r}"
            )

        actor = continuation["_actor"]
        stack_ref = continuation["_stack_ref"]
        current_player = continuation["_current_player"]
        remaining = tuple(continuation.get("_remaining_players") or ())
        choosing = list(continuation.get("_choosing_players") or ())
        if decision == "yes":
            choosing.append(current_player)
        choosing_tuple = tuple(choosing)

        if remaining:
            next_effect = FrozenMap(
                {
                    "op": IMPOSING_GRANDEUR_OP,
                    "p2_b4_03_version": 1,
                    "_actor": actor,
                    "_stack_ref": stack_ref,
                    "_remaining_players": remaining,
                    "_choosing_players": choosing_tuple,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = ImposingGrandeurIntent(
            actor=actor,
            stack_ref=stack_ref,
            choosing_players=choosing_tuple,
            reason=f"{IMPOSING_GRANDEUR_NAME} resolved",
        )
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": "execute_intent",
                        "intent": intent,
                    }
                ),
            )
        )


P2_B4_03_CHOICE_HANDLERS: tuple[Any, ...] = (
    HauntingImitationChoiceHandler(),
    ImposingGrandeurChoiceHandler(),
)

__all__ = [
    "HAUNTING_IMITATION_HANDLER_ID",
    "IMPOSING_GRANDEUR_HANDLER_ID",
    "P2_B4_03_CHOICE_HANDLERS",
    "HauntingImitationChoiceHandler",
    "ImposingGrandeurChoiceHandler",
]
