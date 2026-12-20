"""Stage B semantic choice handler for Paladin Elizabeth Taggerdy (``p2-b2-01``).

Two-step continuation (CR 508.4 / 608.2h; Scryfall 2024-03-08):
1. ``select_card``: Controller may choose a creature card with mana value <= X
   (where X is Taggerdy's live or last-known power) from their hand.
2. ``select_defender``: If a card was chosen during combat with multiple legal
   attack destinations (opponents, planeswalkers, battles), controller chooses
   which player, planeswalker, or battle it enters attacking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_01_runtime import (
    TAGGERDY_BATTALION_HANDLER_ID,
    TAGGERDY_BATTALION_OP,
    TAGGERDY_NAME,
    TAGGERDY_RUNTIME_DEPS,
    TaggerdyBattalionEntryIntent,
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
from .token_destination_plans import legal_attacking_destinations


def _row_mana_value(row: Any) -> int:
    raw = row.mana_value
    if type(raw) is int:
        return max(0, raw)
    if type(raw) is float:
        return max(0, int(raw))
    return 0


def _eligible_hand_creatures(query: Any, player: str, max_mv: int) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        if _row_mana_value(row) <= max_mv:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _defender_options(query: Any, player: str) -> tuple[tuple[str, str | None], ...]:
    if not getattr(query, "attacking_token_entry_allowed", False):
        return ()
    dests = legal_attacking_destinations(query, player)
    result: list[tuple[str, str | None]] = []
    for ref in dests:
        if ref in query.active_seats:
            result.append((ref, None))
        else:
            row = query.object(ref, zones=("battlefield",))
            if row is not None:
                result.append((ref, row.logical_object_id))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class TaggerdyBattalionEntryChoiceHandler:
    operation: str = TAGGERDY_BATTALION_OP
    handler_id: str = TAGGERDY_BATTALION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = TAGGERDY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_01_version",
        "player",
        "max_mana_value",
        "_step",
        "_candidates",
        "_selected_ref",
        "_selected_logical",
        "_defenders",
    )
    private_data: tuple[str, ...] = ("_candidates", "_selected_ref", "_selected_logical")
    projected_fields: tuple[str, ...] = (
        "prompt",
        "max_mana_value",
        "legal_actions.choice_schema.legal_refs",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("ZoneTransitionOwner.move_cards_simultaneously(tapped=True, attacking_entries)",)
    replay_fixture: str = "paladin-elizabeth-taggerdy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_16",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        max_mv = effect.get("max_mana_value")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(max_mv) is not int
        ):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy Battalion effect is malformed")
        step = effect.get("_step", "select_card")
        if step == "select_defender":
            defenders = effect.get("_defenders") or ()
            if not defenders:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No legal defending recipient."),
                )
            option_ids = tuple(ref for ref, _ in defenders)
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose which player, planeswalker, or battle the entering creature is attacking.",
                    choice=ScalarChoice(
                        "defender",
                        option_ids,
                    ),
                    public_context=FrozenMap({"max_mana_value": max_mv}),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )
        if max_mv < 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"No creature card in your hand has mana value {max_mv} or less."),
            )
        candidates = _eligible_hand_creatures(context.query, player, max_mv)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No creature card in your hand has mana value {max_mv} or less.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may put a creature card with mana value {max_mv} or less "
                    f"from your hand onto the battlefield tapped and attacking."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap({"max_mana_value": max_mv}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_step": "select_card",
                "_candidates": candidates,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        max_mv = effect.get("max_mana_value")
        step = effect.get("_step", "select_card")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(max_mv) is not int
        ):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy continuation is invalid")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else TAGGERDY_NAME
        )
        if step == "select_defender":
            selected_ref = effect.get("_selected_ref")
            selected_logical = effect.get("_selected_logical")
            defenders = effect.get("_defenders") or ()
            chosen_defender = response.get("defender")
            if type(selected_ref) is not str or type(selected_logical) is not str:
                raise SemanticChoiceError("Taggerdy defender step lost its chosen card")
            defender_map = {ref: logical for ref, logical in defenders}
            if type(chosen_defender) is not str or chosen_defender not in defender_map:
                raise SemanticChoiceError(f"Defender {chosen_defender!r} is not a legal attack recipient")
            intent = TaggerdyBattalionEntryIntent(
                actor=player,
                stack_ref=continuation.stack_ref,
                card_ref=selected_ref,
                expected_logical_object_id=selected_logical,
                defender_ref=chosen_defender,
                defender_logical_object_id=defender_map[chosen_defender],
                reason=reason,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy continuation is missing candidates")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature card from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Taggerdy entry card")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or _row_mana_value(row) > max_mv
        ):
            return SemanticChoiceCompletion()

        defenders = _defender_options(query, player)
        if len(defenders) == 0:
            return SemanticChoiceCompletion(
                intents=(
                    TaggerdyBattalionEntryIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        card_ref=ref,
                        expected_logical_object_id=expected_logical,
                        defender_ref=None,
                        defender_logical_object_id=None,
                        reason=reason,
                    ),
                )
            )
        if len(defenders) == 1:
            d_ref, d_logical = defenders[0]
            return SemanticChoiceCompletion(
                intents=(
                    TaggerdyBattalionEntryIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        card_ref=ref,
                        expected_logical_object_id=expected_logical,
                        defender_ref=d_ref,
                        defender_logical_object_id=d_logical,
                        reason=reason,
                    ),
                )
            )
        followup = FrozenMap({
            "op": TAGGERDY_BATTALION_OP,
            "p2_b2_01_version": 1,
            "player": player,
            "max_mana_value": max_mv,
            "_step": "select_defender",
            "_selected_ref": ref,
            "_selected_logical": expected_logical,
            "_defenders": defenders,
        })
        return SemanticChoiceCompletion(prepend_effects=(followup,))


__all__ = [
    "TaggerdyBattalionEntryChoiceHandler",
]
