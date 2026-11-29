"""Expose sealed public candidates to the ordinary choice query."""

from collections.abc import Mapping

from ..rules.milled_creature_land_to_hand import mill_hand_choice_candidates
from ..rules.milled_permanent_battlefield import MILL_PERMANENT_CHOICE, mill_battlefield_choice_candidates
from ..rules.mill_paid_hand_return import MILL_HAND_CHOICE_FIELD, mill_hand_choice
from ..rules.milled_creature_land_to_hand import is_committed_mill_hand_subset_choice, mill_hand_choice_candidates
from .model import SemanticChoiceError


def uses_milled_hand_subset_choice(effect) -> bool:
    # Both retained continuations share the field. Only the subset uses a versioned mapping.
    return isinstance(effect.get(MILL_HAND_CHOICE_FIELD), Mapping)


def committed_mill_choice_refs(effect, *, actor):
    if effect.get("op") != "choose_option":
        return None
    try:
        if is_committed_mill_hand_subset_choice(effect):
            return tuple(row.ref for row in mill_hand_choice_candidates(effect, actor=actor))
        if MILL_HAND_CHOICE_FIELD in effect:
            decode = mill_hand_choice_candidates if uses_milled_hand_subset_choice(effect) else mill_hand_choice
            return tuple(row.ref for row in decode(effect, actor=actor))
        if MILL_PERMANENT_CHOICE in effect:
            return tuple(row.ref for row in mill_battlefield_choice_candidates(effect, actor=actor))
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return None
