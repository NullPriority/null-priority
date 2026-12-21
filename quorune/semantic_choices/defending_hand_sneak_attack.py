"""SemanticChoiceHandler implementation for defending-hand creature sneak attack.

Implements the two-step player choice for Zara, Renegade Recruiter:
1. ``ZaraAttackChoiceHandler`` (op ``p2_b1_w02_zara_attack``):
   - Privately looks at the defending player's hand (CR 701.16,
     ``visibility="actor_private"``). Never leaks hand card identities into
     ``public_context``.
   - Offers an optional choice of one creature card from that hand.
   - If declined or no creature cards exist, finishes with no entry.
   - If a creature card is chosen and the defending player controls one or more
     planeswalkers, emits a public follow-up choice
     (``ZaraAttackRecipientChoiceHandler``) to choose the defending player or
     one of their planeswalkers. Otherwise emits ``ZaraSneakAttackEntryIntent``
     directly attacking the defending player.
2. ``ZaraAttackRecipientChoiceHandler`` (op ``p2_b1_w02_zara_choose_recipient``):
   - Publicly chooses whether the chosen creature enters attacking the defending
     player or a planeswalker they control, then emits
     ``ZaraSneakAttackEntryIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.defending_hand_sneak_attack import (
    ZARA_ATTACK_HANDLER_ID,
    ZARA_ATTACK_OP,
    ZARA_RECIPIENT_HANDLER_ID,
    ZARA_RECIPIENT_OP,
    ZARA_RUNTIME_DEPS,
    ZaraSneakAttackEntryIntent,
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


def _is_creature_row(row: Any) -> bool:
    return "creature" in {str(t).casefold() for t in row.types}


def _is_planeswalker_row(row: Any) -> bool:
    return "planeswalker" in {str(t).casefold() for t in row.types}


def _defending_planeswalkers(query: Any, defending_player: str) -> list[tuple[str, str]]:
    """Return sorted ``(ref, logical_object_id)`` for phased-in planeswalkers controlled by ``defending_player``."""
    pws: list[tuple[str, str]] = []
    for row in query.objects(zones=("battlefield",), controller=defending_player):
        if row.phased_out or not _is_planeswalker_row(row):
            continue
        pws.append((row.ref, row.logical_object_id))
    pws.sort(key=lambda pair: pair[0])
    return pws


@dataclass(frozen=True, slots=True)
class ZaraAttackChoiceHandler:
    operation: str = ZARA_ATTACK_OP
    handler_id: str = ZARA_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.7", "701.16")
    capability_dependencies: tuple[str, ...] = ZARA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "defending_player",
        "source_ref",
        "source_object_id",
        "source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ("defending_player_hand", "chosen_creature_ref")
    projected_fields: tuple[str, ...] = ("prompt", "operation", "defending_player", "hand_size")
    mutation_path: tuple[str, ...] = ("ZaraSneakAttackEntryIntent", ZARA_RECIPIENT_OP)
    replay_fixture: str = "zara-renegade-recruiter"
    test_modules: tuple[str, ...] = ("tests.test_zara_renegade_recruiter",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        defending_player = effect.get("defending_player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Zara attack effect is malformed")
        if type(defending_player) is not str or defending_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Defending player is no longer in the game.",
                ),
            )
        if defending_player == player:
            raise SemanticChoiceError("Zara defending_player cannot be the attacking player")

        hand_rows = list(context.query.objects(zones=("hand",), owner=defending_player))
        hand_size = len(hand_rows)
        # ref -> (object_id, logical_object_id)
        candidates: dict[str, tuple[str, str]] = {}
        for row in hand_rows:
            if _is_creature_row(row):
                candidates[row.ref] = (row.object_id, row.logical_object_id)
        legal_refs = tuple(sorted(candidates))

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Defending player's hand contains no creature cards.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Look at {defending_player}'s hand. You may put a creature card from it "
                    "onto the battlefield under your control tapped and attacking."
                ),
                choice=ObjectChoice(
                    field_name="card",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="opponent",
                ),
                public_context=FrozenMap(
                    {
                        "defending_player": defending_player,
                        "operation": self.operation,
                        "hand_size": hand_size,
                    }
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        defending_player = effect.get("defending_player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(defending_player) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Zara attack continuation is invalid")

        chosen_ref = response.get("card")
        if chosen_ref is None or chosen_ref == "":
            return SemanticChoiceCompletion()
        if type(chosen_ref) is not str:
            raise SemanticChoiceError("Selected card ref must be a string or None")
        if chosen_ref not in candidates:
            raise SemanticChoiceError(f"Selected card {chosen_ref!r} is not a legal creature card in hand")

        card_object_id, expected_logical = candidates[chosen_ref]
        if defending_player not in query.active_seats:
            return SemanticChoiceCompletion()

        row = query.object(chosen_ref, zones=("hand",))
        if (
            row is None
            or row.owner != defending_player
            or row.logical_object_id != expected_logical
            or not _is_creature_row(row)
        ):
            return SemanticChoiceCompletion()

        planeswalkers = _defending_planeswalkers(query, defending_player)
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Zara, Renegade Recruiter"
        )
        if not planeswalkers:
            intent = ZaraSneakAttackEntryIntent(
                actor=player,
                stack_ref=continuation.stack_ref,
                defending_player=defending_player,
                card_ref=chosen_ref,
                card_object_id=card_object_id,
                expected_logical_object_id=expected_logical,
                defender_ref=defending_player,
                defender_logical_object_id=None,
                source_object_id=effect.get("source_object_id"),
                source_logical_object_id=effect.get("source_logical_object_id"),
                reason=reason,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        followup = FrozenMap(
            {
                "op": ZARA_RECIPIENT_OP,
                "p2_b1_w02_version": 1,
                "player": player,
                "defending_player": defending_player,
                "card_ref": chosen_ref,
                "card_object_id": card_object_id,
                "expected_logical_object_id": expected_logical,
                "source_object_id": effect.get("source_object_id"),
                "source_logical_object_id": effect.get("source_logical_object_id"),
                "reason": reason,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(followup,))


@dataclass(frozen=True, slots=True)
class ZaraAttackRecipientChoiceHandler:
    operation: str = ZARA_RECIPIENT_OP
    handler_id: str = ZARA_RECIPIENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.7")
    capability_dependencies: tuple[str, ...] = ZARA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "defending_player",
        "card_ref",
        "card_object_id",
        "expected_logical_object_id",
        "source_object_id",
        "source_logical_object_id",
        "reason",
        "_recipients",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "defending_player", "legal_values")
    mutation_path: tuple[str, ...] = ("ZaraSneakAttackEntryIntent",)
    replay_fixture: str = "zara-renegade-recruiter"
    test_modules: tuple[str, ...] = ("tests.test_zara_renegade_recruiter",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        defending_player = effect.get("defending_player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Zara recipient choice effect is malformed")
        if type(defending_player) is not str or defending_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Defending player is no longer in the game."),
            )

        pws = _defending_planeswalkers(context.query, defending_player)
        recipients: dict[str, str | None] = {defending_player: None}
        for pw_ref, pw_logical in pws:
            recipients[pw_ref] = pw_logical
        legal_values = tuple(recipients.keys())

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose whether the creature enters attacking {defending_player} or a planeswalker they control.",
                choice=ScalarChoice("recipient", legal_values=legal_values),
                public_context=FrozenMap(
                    {
                        "defending_player": defending_player,
                        "planeswalkers": [pw_ref for pw_ref, _ in pws],
                    }
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_recipients": recipients}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        defending_player = effect.get("defending_player")
        recipients = effect.get("_recipients")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(defending_player) is not str
            or not isinstance(recipients, Mapping)
        ):
            raise SemanticChoiceError("Zara recipient continuation is invalid")

        recipient = response.get("recipient")
        if type(recipient) is not str or recipient not in recipients:
            raise SemanticChoiceError(f"Invalid attacking recipient {recipient!r}")

        recipient_logical = recipients[recipient]
        intent = ZaraSneakAttackEntryIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            defending_player=defending_player,
            card_ref=str(effect["card_ref"]),
            card_object_id=str(effect["card_object_id"]),
            expected_logical_object_id=str(effect["expected_logical_object_id"]),
            defender_ref=recipient,
            defender_logical_object_id=recipient_logical,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            reason=str(effect.get("reason") or "Zara, Renegade Recruiter"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS = (
    ZaraAttackChoiceHandler(),
    ZaraAttackRecipientChoiceHandler(),
)

__all__ = [
    "DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS",
    "ZaraAttackChoiceHandler",
    "ZaraAttackRecipientChoiceHandler",
]
