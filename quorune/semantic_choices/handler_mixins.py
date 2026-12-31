from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .model import (
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
    automatic_preparation,
)


class NoOpCompleteEffectHandlerMixin:
    """Shared no-op complete(effect, response, context) for semantic choice handlers."""

    __slots__ = ()

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion()


class TeamworkKeywordCastTimeHandlerMixin(NoOpCompleteEffectHandlerMixin):
    """Shared automatic prepare() and no-op complete() for teamwork cast-time handlers."""

    __slots__ = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return automatic_preparation(
            continuation_effect=None,
            reason="teamwork_keyword_cast_time_cost",
        )


class NoOpCompleteHost4ArgMixin:
    """Shared no-op complete(host_or_query, item, effect, response) for 4-arg handlers."""

    __slots__ = ()

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion()


class NonRepeatingHostCompleteMixin:
    """Shared non-repeating complete(host_or_query, item, continuation_effect, response) mixin."""

    __slots__ = ()

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(repeat_effect=False)
