"""Neutral compiler template for static hand-zone cycling grants.

Matches:
    Each <type> card in your hand has cycling <cost>.
with optional exact-cost parenthetical reminder text:
    (<cost>, Discard that card: Draw a card.)

Strictly fails closed on non-permanent sources, compound selectors,
foreign hands, non-hand zones, complex/nonmana cycling costs, mismatched
reminder text, and trailing extra clauses.
"""

from __future__ import annotations

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.hand_zone_cycling_grant import (
    CAPABILITY_ID,
    EVENT,
    FULL_DEPENDENCIES,
    SUPPORTED_HAND_CARD_TYPES,
    TEMPLATE_ID,
    build_hand_zone_cycling_descriptor,
    normalize_cycling_mana_cost,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_TYPE_PATTERN = "|".join(sorted(SUPPORTED_HAND_CARD_TYPES))
_MANA_COST_PATTERN = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+"

_GRANT_PATTERN = re.compile(
    rf"^Each (?P<card_type>{_TYPE_PATTERN}) card in your hand has cycling "
    rf"(?P<cost>{_MANA_COST_PATTERN})\."
    rf"(?:\s+\((?P<reminder_cost>{_MANA_COST_PATTERN}),\s*Discard that card:\s*Draw a card\.\))?$",
    re.IGNORECASE,
)


def parse_hand_zone_cycling_grant(text: str) -> tuple[str, str] | None:
    """Parse ``Each <type> card in your hand has cycling <cost>.`` into ``(card_type, cost)``."""
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    match = _GRANT_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    card_type = match.group("card_type").casefold()
    raw_cost = match.group("cost")
    reminder_cost = match.group("reminder_cost")
    if reminder_cost is not None and reminder_cost.upper() != raw_cost.upper():
        return None
    try:
        canonical_cost, _ = normalize_cycling_mana_cost(raw_cost)
    except ValueError:
        return None
    return card_type, canonical_cost


def hand_zone_cycling_grant_template(
    text: str,
    *,
    source_is_permanent: bool | None = True,
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile one closed hand-zone cycling grant into ``(template_id, descriptor, deps)``."""
    if source_is_permanent is not True:
        return None
    parsed = parse_hand_zone_cycling_grant(text)
    if parsed is None:
        return None
    card_type, cost_text = parsed
    descriptor = build_hand_zone_cycling_descriptor(
        card_type=card_type,
        cost_text=cost_text,
    )
    return TEMPLATE_ID, descriptor, FULL_DEPENDENCIES


def compile_hand_zone_cycling_grant_nodes(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    source_is_permanent: bool | None = True,
) -> tuple[Any, ...] | None:
    """Lower one closed hand-zone cycling grant static line into an ``OracleNode``."""
    if capability_registry is None or capability_registry.capability(CAPABILITY_ID) is None:
        return None
    compiled = hand_zone_cycling_grant_template(
        material_line,
        source_is_permanent=source_is_permanent,
    )
    if compiled is None:
        return None
    node = runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        kind="static_ability",
        event=EVENT,
        compiled=compiled,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            f"Hand-zone cycling grant requires {CAPABILITY_ID} and hand cycling activation"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return (node,)


__all__ = [
    "compile_hand_zone_cycling_grant_nodes",
    "hand_zone_cycling_grant_template",
    "parse_hand_zone_cycling_grant",
]
