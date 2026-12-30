"""Neutral compiler templates for static ``{0}`` alternative cycling costs.

Matches:
    As long as you have <N> or more cards in hand, you may pay {0} rather than
    pay cycling costs.
and:
    You may pay {0} rather than pay the cycling cost of the first card you
    cycle each turn.

Strictly fails closed on non-permanent sources, non-{0} costs, zero or invalid
thresholds, extra clauses, and missing trusted capabilities. Reuses strictly
existing trusted capabilities with zero new capability IDs.
"""

from __future__ import annotations

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.cycling_alt_cost import (
    CONDITION_FIRST_PER_TURN,
    CONDITION_HAND_THRESHOLD,
    DEPENDENCIES,
    EVENT,
    TEMPLATE_ID_FIRST_PER_TURN,
    TEMPLATE_ID_HAND_THRESHOLD,
    build_zero_cycling_descriptor,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_COUNT_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}

_COUNT_TOKEN = "|".join(sorted(_COUNT_WORDS, key=len, reverse=True)) + r"|[1-9]\d*"

_HAND_THRESHOLD_RE = re.compile(
    rf"^As long as you have (?P<count>{_COUNT_TOKEN}) or more cards in hand, "
    r"you may pay \{0\} rather than pay cycling costs\.$",
    re.IGNORECASE,
)

_FIRST_PER_TURN_RE = re.compile(
    r"^You may pay \{0\} rather than pay the cycling cost of the first card you cycle each turn\.$",
    re.IGNORECASE,
)


def _parse_positive_count(token: str) -> int | None:
    lowered = token.casefold()
    if lowered in _COUNT_WORDS:
        return _COUNT_WORDS[lowered]
    if lowered.isdigit():
        value = int(lowered)
        return value if value >= 1 else None
    return None


def parse_zero_cycling_alt_cost(text: str) -> tuple[str, int | None] | None:
    """Parse one static ``{0}`` cycling alt-cost line into ``(condition, threshold)``."""
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    match = _HAND_THRESHOLD_RE.fullmatch(normalized)
    if match is not None:
        count = _parse_positive_count(match.group("count"))
        if count is None:
            return None
        return CONDITION_HAND_THRESHOLD, count
    if _FIRST_PER_TURN_RE.fullmatch(normalized) is not None:
        return CONDITION_FIRST_PER_TURN, None
    return None


def zero_cycling_alt_cost_template(
    text: str,
    *,
    source_is_permanent: bool | None = True,
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile one closed ``{0}`` cycling alt-cost line into ``(template_id, descriptor, deps)``."""
    if source_is_permanent is not True:
        return None
    parsed = parse_zero_cycling_alt_cost(text)
    if parsed is None:
        return None
    condition, threshold = parsed
    descriptor = build_zero_cycling_descriptor(condition=condition, threshold=threshold)
    template_id = (
        TEMPLATE_ID_HAND_THRESHOLD
        if condition == CONDITION_HAND_THRESHOLD
        else TEMPLATE_ID_FIRST_PER_TURN
    )
    return template_id, descriptor, DEPENDENCIES


def compile_zero_cycling_alt_cost_nodes(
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
    """Lower one closed static ``{0}`` cycling alt-cost line into an ``OracleNode``."""
    if capability_registry is None:
        return None
    if any(capability_registry.capability(dep) is None for dep in DEPENDENCIES):
        return None
    compiled = zero_cycling_alt_cost_template(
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
            "Static zero cycling alternative cost requires hand cycling activation "
            "and fixed public continuous state"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return (node,)


__all__ = [
    "compile_zero_cycling_alt_cost_nodes",
    "parse_zero_cycling_alt_cost",
    "zero_cycling_alt_cost_template",
]
