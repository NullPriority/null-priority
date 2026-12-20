"""Stage B semantic choice handler for Lonis, Cryptozoologist (``p2-b1-24`` / ``p2-sb-14``).

Handles the optional selection of one nonland permanent card with mana value X or
less from among the top X cards revealed from the target opponent's library, and
moves the rest to the bottom of that player's library in a deterministic random order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_24_runtime import (
    LONIS_HANDLER_ID,
    LONIS_NAME,
    LONIS_OP,
    LONIS_RUNTIME_DEPS,
    LonisRevealPutIntent,
    PERMANENT_TYPES,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _row_is_eligible_lonis_pick(row: Any, x_value: int) -> bool:
    types = {str(t).casefold() for t in row.types}
    if "land" in types or not (types & PERMANENT_TYPES):
        return False
    mv = row.mana_value
    if type(mv) is int:
        return mv <= x_value
    if type(mv) is float:
        return int(mv) <= x_value
    return False


@dataclass(frozen=True, slots=True)
class LonisRevealPutChoiceHandler:
    operation: str = LONIS_OP
    handler_id: str = LONIS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("202.3", "602.2", "608.2b", "701.16", "701.17")
    capability_dependencies: tuple[str, ...] = LONIS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_24_version",
        "player",
        "x_value",
        "target_player",
        "_fizzled",
        "_revealed_refs",
        "_revealed_logical_ids",
        "_eligible_map",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "target_player",
        "x_value",
        "revealed_refs",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("LonisRevealPutIntent(battlefield|bottom_random)",)
    replay_fixture: str = "lonis-cryptozoologist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_14",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        x_value = effect.get("x_value")
        target_player = effect.get("target_player")
        fizzled = bool(effect.get("_fizzled", False))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(x_value) is not int
            or x_value < 0
            or type(target_player) is not str
            or not target_player
        ):
            raise SemanticChoiceError("Lonis reveal-put effect is malformed")

        if fizzled or target_player == player or target_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Target opponent is no longer legal; Lonis's ability does nothing.",
                ),
            )

        if x_value == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="X is 0; no cards are revealed.",
                ),
            )

        lib_refs = tuple(context.query.library_refs(target_player, top_first=True)[:x_value])
        if not lib_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{target_player}'s library is empty; no cards are revealed.",
                ),
            )

        revealed_refs: list[str] = []
        revealed_logical_ids: list[str] = []
        eligible_map: dict[str, str] = {}
        for ref in lib_refs:
            row = context.query.object(ref, zones=("library",))
            if row is None or row.owner != target_player:
                continue
            revealed_refs.append(row.ref)
            revealed_logical_ids.append(row.logical_object_id)
            if _row_is_eligible_lonis_pick(row, x_value):
                eligible_map[row.ref] = row.logical_object_id

        if not revealed_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No cards could be revealed.",
                ),
            )

        reason = LONIS_NAME
        if not eligible_map:
            intent = LonisRevealPutIntent(
                actor=player,
                stack_ref=context.source.stack_ref,
                target_player=target_player,
                x_value=x_value,
                revealed_refs=tuple(revealed_refs),
                revealed_logical_ids=tuple(revealed_logical_ids),
                chosen_ref=None,
                chosen_logical_id=None,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "_revealed_refs": list(revealed_refs),
                    "_revealed_logical_ids": list(revealed_logical_ids),
                    "_eligible_map": {},
                }),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"No revealed nonland permanent card had mana value {x_value} or less; "
                        f"all {len(revealed_refs)} revealed card(s) go to the bottom randomly."
                    ),
                ),
            )

        legal_refs = tuple(sorted(eligible_map))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may put a nonland permanent card with mana value {x_value} or less "
                    f"from among the revealed cards onto the battlefield under your control. "
                    f"The rest go on the bottom of {target_player}'s library in a random order."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "target_player": target_player,
                    "x_value": x_value,
                    "revealed_refs": list(revealed_refs),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_revealed_refs": list(revealed_refs),
                "_revealed_logical_ids": list(revealed_logical_ids),
                "_eligible_map": eligible_map,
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
        x_value = effect.get("x_value")
        target_player = effect.get("target_player")
        revealed_refs = effect.get("_revealed_refs")
        revealed_logical_ids = effect.get("_revealed_logical_ids")
        eligible_map = effect.get("_eligible_map")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(x_value) is not int
            or x_value < 0
            or type(target_player) is not str
            or not isinstance(revealed_refs, (list, tuple))
            or not isinstance(revealed_logical_ids, (list, tuple))
            or len(revealed_refs) != len(revealed_logical_ids)
            or not isinstance(eligible_map, Mapping)
        ):
            raise SemanticChoiceError("Lonis reveal-put continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one nonland permanent card from the revealed cards")

        chosen_ref: str | None = None
        chosen_logical_id: str | None = None
        if selected:
            ref = selected[0]
            if type(ref) is not str or ref not in eligible_map:
                raise SemanticChoiceError(f"Card {ref!r} is not an eligible Lonis choice")
            chosen_ref = ref
            chosen_logical_id = str(eligible_map[ref])

        intent = LonisRevealPutIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_player=target_player,
            x_value=x_value,
            revealed_refs=tuple(str(r) for r in revealed_refs),
            revealed_logical_ids=tuple(str(lid) for lid in revealed_logical_ids),
            chosen_ref=chosen_ref,
            chosen_logical_id=chosen_logical_id,
            reason=LONIS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["LonisRevealPutChoiceHandler"]
