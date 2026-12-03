"""Typed search completion context and the affected-player search entry route."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..library_search_model import (
    SEARCHED_LAND_UNTAP_VERSION, TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION,
    is_bargain_search_effect, is_colorless_nonland_exile_search,
)
from ..model import StackItem
from ..rules.dragon_graveyard_search_copy import copy_public_dragon_search_result, is_dragon_graveyard_copy_search
from ..rules.targeted_library_exile import (
    is_targeted_library_exile_search, targeted_library_exile_life_followups, targeted_library_owner,
)
from .search_result_placement import untap_searched_land
from ..replacement_effects import ReplacementChoiceRequired
from ..rules.affected_library_search_batch import (
    advance_exile_land_search,
    commit_exile_land_search,
    is_exile_land_search,
    verify_exile_land_search,
)
from ..rules.library_search_rules import library_search_constraint, untap_search_result_after_shuffle


@dataclass(frozen=True, slots=True)
class SemanticSearchCompletionContext:
    seat: str
    response: Mapping[str, Any]
    continuation: dict[str, Any]
    stack_ref: str
    item: StackItem
    frame: dict[str, Any]
    effect: dict[str, Any]
    options: frozenset[str]


def begin_exile_land_search(host, item, effect, *, remaining, destination, note, instruction_pointer):
    if not is_exile_land_search(effect):
        return False
    batch = verify_exile_land_search(host, item, effect)
    if effect.get("commit") is True:
        try:
            commit_exile_land_search(host, item, effect, batch)
        except ReplacementChoiceRequired as required:
            from ..replacement_decisions import issue_replacement_order_choice

            issue_replacement_order_choice(
                host, item=item, effect=effect, remaining=remaining, destination=destination,
                note=note, instruction_pointer=instruction_pointer, required=required,
            )
            return True
        host._continue_resolution(
            stack_ref=item.ref, effects=remaining, destination=destination, note=note,
            instruction_pointer=instruction_pointer + 1,
        )
        return True
    searcher = effect["searching_player"]
    if not library_search_constraint(host, searcher).prohibited:
        return False
    context = SemanticSearchCompletionContext(
        seat=searcher, item=item, effect=effect, stack_ref=item.ref, response={},
        continuation={"remaining": remaining, "destination": destination, "note": note},
        frame={"instruction_pointer": instruction_pointer}, options=frozenset(),
    )
    advance_exile_land_search(host, context, (), searched=False)
    return True


def record_semantic_search_result(host, choice_id, context, *, destination_spec, destination, moved):
    seat, item, effect = context.seat, context.item, context.effect
    untap_identity = (
        (moved[0].object_id, moved[0].logical_object_id)
        if effect.get("schema_version") == SEARCHED_LAND_UNTAP_VERSION
        and moved and moved[0].zone == "battlefield"
        else None
    )
    host._log_semantic_search_result(seat, item, effect, destination_spec=destination_spec,
                                     destination=destination, moved=moved)
    if is_dragon_graveyard_copy_search(effect):
        copy_public_dragon_search_result(host, context, moved)
    exile_life = (
        effect.get("schema_version") == TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION
        and is_targeted_library_exile_search(effect)
    )
    if not exile_life and bool(effect.get("shuffle_after", True)):
        owner = targeted_library_owner(host, seat, effect) if is_targeted_library_exile_search(effect) else seat
        host.shuffle_library(owner, reason=f"{item.label} resolved")
    if moved and is_colorless_nonland_exile_search(effect):
        from ..rules.qualified_library_search import grant_colorless_search_exile_casts

        grant_colorless_search_exile_casts(host, item, moved)
    if untap_identity is not None:
        untap_searched_land(host, seat, item, untap_identity)
    else:
        untap_search_result_after_shuffle(host, context, moved)
    item.context.setdefault("semantic_continuations", []).append(
        {
            **context.frame,
            "pending_choice_id": choice_id,
            "choice_result": [card.ref for card in moved],
            "resumed": True,
        }
    )
    remaining = [dict(value) for value in context.continuation.get("remaining", [])]
    from ..library_search_model import is_repeat_plains_search
    from ..rules.library_search_rules import defer_repeat_plains_search_shuffle

    if is_repeat_plains_search(effect):
        defer_repeat_plains_search_shuffle(context, remaining)
    if exile_life:
        remaining = targeted_library_exile_life_followups(host, context, moved) + remaining
    if is_bargain_search_effect(effect):
        from .bargain_search import bargain_search_followup

        remaining = bargain_search_followup(context, moved) + remaining
    host._continue_resolution(
        stack_ref=context.stack_ref,
        effects=remaining,
        destination=context.continuation.get("destination"),
        note=str(context.continuation.get("note") or ""),
        instruction_pointer=(
            int(context.frame.get("instruction_pointer", 0)) + 1
        ),
    )
