"""Validate and freeze the instruction bound to an optional mana payment."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..compiler.optional_payment_templates import OPTIONAL_MANA_PAYMENT_OPERATION
from ..replacement.immutable import FrozenMap, freeze_value
from .context import SemanticChoiceQuery
from .model import SemanticChoiceError


def validated_paid_effects(
    effect: Mapping[str, Any],
    *,
    actor: str,
    query: SemanticChoiceQuery,
) -> tuple[str, tuple[FrozenMap, ...]]:
    player = effect.get("player")
    if (
        type(player) is not str
        or player != actor
        or player not in query.active_seats
    ):
        raise SemanticChoiceError(
            "Optional effect payment must be issued to its active controller"
        )
    values = effect.get("effects")
    if (
        not isinstance(values, Sequence)
        or isinstance(values, (str, bytes))
        or len(values) != 1
        or not isinstance(values[0], Mapping)
    ):
        raise SemanticChoiceError(
            "Optional effect payment requires one represented instruction"
        )
    nested = values[0]
    if nested.get("op") in {
        "offer_optional_effect",
        OPTIONAL_MANA_PAYMENT_OPERATION,
    }:
        raise SemanticChoiceError("Optional effect payments cannot nest")
    from .optional_effect import _represented_effect

    _represented_effect(nested, actor=player, query=query)
    frozen = freeze_value(nested)
    if not isinstance(frozen, FrozenMap):
        raise SemanticChoiceError(
            "Optional effect payment continuation is malformed"
        )
    return player, (frozen,)
