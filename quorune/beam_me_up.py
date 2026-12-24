from __future__ import annotations

"""Backwards-compatible re-export of CR 702.196a/b Beam me up rules."""

from typing import Any

from .model import StackItem
from .rules.casting.beam_me_up import (
    BEAM_ME_UP_CAPABILITY_ID,
    BEAM_ME_UP_GRANT_SOURCE_FIELD,
    BEAM_ME_UP_OPTION_ID,
    BEAM_ME_UP_PAYMENT_FIELD,
    BEAM_ME_UP_SPEC_FIELD,
    BEAM_ME_UP_STACK_ANNOTATION,
    BEAM_ME_UP_STACK_CONTEXT_FIELD,
    BEAM_ME_UP_TEMPLATE_ID,
    BeamMeUpError,
    BeamMeUpSpec,
    CANT_BE_BEAMED_UP_ANNOTATION,
    CANT_BE_BEAMED_UP_TEMPLATE_ID,
    CantBeBeamedUpEffect,
    MAROONED_NAME,
    SCOTTY_GRANT_TEMPLATE_ID,
    SCOTTY_NAME,
    active_cant_be_beamed_up_effects,
    beam_me_up_cast_allowed,
    beam_me_up_leave_stack_destination,
    beam_me_up_stack_replacement,
    build_beam_me_up_option,
    commit_beam_me_up_return,
    compile_beam_me_up,
    compile_cant_be_beamed_up_clause,
    creature_can_be_beamed_up,
    eligible_beam_me_up_creatures,
    is_admitted_beam_me_up_option,
    is_beam_me_up_stack_item,
    mark_beam_me_up_stack_item,
    redirect_beam_me_up_stack_departure,
    register_remove_and_move_stack_item_hook,
    remove_and_move_stack_item,
    scotty_granted_beam_me_up_spec,
    validate_beam_me_up_commit,
)


def _dispatch_remove_and_move_stack_item_via_module(
    host: Any,
    item: StackItem,
    destination: str,
    *,
    reason: str = "leave_stack",
    **move_kwargs: Any,
) -> tuple[str, Any]:
    return remove_and_move_stack_item(
        host,
        item,
        destination,
        reason=reason,
        **move_kwargs,
    )


register_remove_and_move_stack_item_hook(_dispatch_remove_and_move_stack_item_via_module)


__all__ = [
    "BEAM_ME_UP_CAPABILITY_ID",
    "BEAM_ME_UP_GRANT_SOURCE_FIELD",
    "BEAM_ME_UP_OPTION_ID",
    "BEAM_ME_UP_PAYMENT_FIELD",
    "BEAM_ME_UP_SPEC_FIELD",
    "BEAM_ME_UP_STACK_ANNOTATION",
    "BEAM_ME_UP_STACK_CONTEXT_FIELD",
    "BEAM_ME_UP_TEMPLATE_ID",
    "CANT_BE_BEAMED_UP_ANNOTATION",
    "CANT_BE_BEAMED_UP_TEMPLATE_ID",
    "MAROONED_NAME",
    "SCOTTY_GRANT_TEMPLATE_ID",
    "SCOTTY_NAME",
    "BeamMeUpError",
    "BeamMeUpSpec",
    "CantBeBeamedUpEffect",
    "active_cant_be_beamed_up_effects",
    "beam_me_up_cast_allowed",
    "beam_me_up_leave_stack_destination",
    "beam_me_up_stack_replacement",
    "build_beam_me_up_option",
    "commit_beam_me_up_return",
    "compile_beam_me_up",
    "compile_cant_be_beamed_up_clause",
    "creature_can_be_beamed_up",
    "eligible_beam_me_up_creatures",
    "is_admitted_beam_me_up_option",
    "is_beam_me_up_stack_item",
    "mark_beam_me_up_stack_item",
    "redirect_beam_me_up_stack_departure",
    "remove_and_move_stack_item",
    "scotty_granted_beam_me_up_spec",
    "validate_beam_me_up_commit",
]
