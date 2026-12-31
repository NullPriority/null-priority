"""Neutral compiler template for first-face-down-creature-spell generic discounts.

Matches:
    The first face-down creature spell you cast each turn costs {N} less to cast.

where ``{N}`` is a strictly positive generic mana reduction (e.g. ``{1}``, ``{2}``,
``{3}``). Strictly fails closed on non-permanent sources, zero/variable/colored
amounts, missing "first" or "each turn" qualifiers, opponent scopes, face-up
creature wording, "next" one-shot wording, and extra trailing clauses.
"""

from __future__ import annotations

from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.first_face_down_cast_discount import (
    CAPABILITY_ID,
    EVENT,
    FULL_DEPENDENCIES,
    TEMPLATE_ID,
    build_first_face_down_cast_discount_descriptor,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_DISCOUNT_PATTERN = re.compile(
    r"^The first face-down creature spell you cast each turn costs "
    r"\{(?P<amount>[1-9]\d*)\} less to cast\.?$",
    re.IGNORECASE,
)


def parse_first_face_down_cast_discount(text: str) -> int | None:
    """Parse ``The first face-down creature spell you cast each turn costs {N} less to cast.``."""
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    match = _DISCOUNT_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    amount = int(match.group("amount"))
    return amount if amount > 0 else None


def first_face_down_cast_discount_template(
    text: str,
    *,
    source_is_permanent: bool | None = True,
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile one closed first-face-down-cast discount into ``(template_id, descriptor, deps)``."""
    if source_is_permanent is not True:
        return None
    amount = parse_first_face_down_cast_discount(text)
    if amount is None:
        return None
    descriptor = build_first_face_down_cast_discount_descriptor(
        generic_reduction=amount,
    )
    return TEMPLATE_ID, descriptor, FULL_DEPENDENCIES


def compile_first_face_down_cast_discount_nodes(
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
    """Lower one closed first-face-down-cast discount static line into an ``OracleNode``."""
    if (
        capability_registry is None
        or capability_registry.capability(CAPABILITY_ID) is None
    ):
        return None
    compiled = first_face_down_cast_discount_template(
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
            f"First face-down cast discount requires {CAPABILITY_ID} and turn-scoped cast tracking"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return (node,)


__all__ = [
    "compile_first_face_down_cast_discount_nodes",
    "first_face_down_cast_discount_template",
    "parse_first_face_down_cast_discount",
]
