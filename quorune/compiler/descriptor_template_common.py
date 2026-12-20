from __future__ import annotations

"""Shared descriptor, condition, and player-target builders for compiler templates."""

from typing import Any

from ..continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
    FixedPublicStateFact,
)
from ..public_history_query_model import PublicHistoryQuerySpec


def descriptor_envelope(
    handler_id: str,
    event: str,
    *,
    schema_version: int = 1,
    **fields: Any,
) -> dict[str, Any]:
    return {
        "handler_id": handler_id,
        "schema_version": schema_version,
        "event": event,
        **fields,
    }


def player_target_schema(relation: str = "any") -> dict[str, Any]:
    if relation not in {"any", "opponent"}:
        raise ValueError("Life-change player relation is unsupported")
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": relation,
        "count": 1,
    }


def public_fact_condition(
    fact: FixedPublicStateFact,
    *,
    amount: int = 1,
    parameter: str | None = None,
    schema_version: int = 4,
) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        amount=amount,
        fact=fact,
        fact_parameter=parameter,
        schema_version=schema_version,
    )


def history_count_condition(
    query: PublicHistoryQuerySpec,
    *,
    amount: int = 1,
    at_most: bool = False,
) -> FixedPublicStateConditionSpec:
    kind = (
        FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST
        if at_most
        else FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST
    )
    return FixedPublicStateConditionSpec(
        kind,
        amount=amount,
        schema_version=8,
        history_query=query,
    )


__all__ = [
    "descriptor_envelope",
    "history_count_condition",
    "player_target_schema",
    "public_fact_condition",
]
