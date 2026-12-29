"""Neutral compiler template for self-spell creature-type-count generic discounts.

Matches:
    This spell costs {N} less to cast for each creature type among creatures you control.
    This spell costs {N} less to cast for each creature type among creatures you control. This effect can't reduce the amount of mana this spell costs by more than {M}.

where ``{N}`` and optional ``{M}`` are strictly positive generic mana amounts.
Strictly fails closed on zero/variable/colored amounts, non-creature scopes,
opponent or graveyard scopes, missing "among creatures you control", and extra
trailing clauses.
"""

from __future__ import annotations

from typing import Any

from ..rules.creature_type_cost_reduction import (
    ACTIVE_ZONE,
    CAPABILITY_ID,
    EVENT,
    FULL_DEPENDENCIES,
    RUNTIME_COVERAGE,
    TEMPLATE_ID,
    build_creature_type_cost_reduction_descriptor,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_REDUCTION_PATTERN = re.compile(
    r"^This spell costs \{(?P<per_type>[1-9]\d*)\} less to cast "
    r"for each creature type among creatures you control\."
    r"(?: This effect can't reduce the amount of mana this spell costs "
    r"by more than \{(?P<cap>[1-9]\d*)\}\.?)?$",
    re.IGNORECASE,
)


def parse_creature_type_cost_reduction(text: str) -> tuple[int, int | None] | None:
    """Parse a creature-type-count self-spell reduction into ``(per_type, optional_cap)``."""
    if type(text) is not str:
        return None
    normalized = " ".join(text.strip().replace("\u2019", "'").split())
    if not normalized:
        return None
    if normalized.endswith("you control"):
        normalized = normalized + "."
    match = _REDUCTION_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    per_type = int(match.group("per_type"))
    if per_type <= 0:
        return None
    raw_cap = match.group("cap")
    if raw_cap is None:
        return per_type, None
    cap = int(raw_cap)
    return (per_type, cap) if cap > 0 else None


def creature_type_cost_reduction_template(
    text: str,
) -> tuple[str, dict[str, Any], tuple[str, ...]] | None:
    """Compile one closed creature-type-count reduction into ``(template_id, descriptor, deps)``."""
    parsed = parse_creature_type_cost_reduction(text)
    if parsed is None:
        return None
    per_type, max_reduction = parsed
    descriptor = build_creature_type_cost_reduction_descriptor(
        generic_per_type=per_type,
        max_generic_reduction=max_reduction,
    )
    return TEMPLATE_ID, descriptor, FULL_DEPENDENCIES


def compile_creature_type_cost_reduction_nodes(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
) -> tuple[Any, ...] | None:
    """Lower one closed creature-type-count reduction line into an ``OracleNode``."""
    if (
        capability_registry is None
        or capability_registry.capability(CAPABILITY_ID) is None
    ):
        return None
    compiled = creature_type_cost_reduction_template(material_line)
    if compiled is None:
        return None
    node = runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        kind="static_ability",
        event=EVENT,
        active_zone=ACTIVE_ZONE,
        compiled=compiled,
        runtime_coverage=RUNTIME_COVERAGE,
        dependency_reason=(
            f"Creature-type-count cost reduction requires {CAPABILITY_ID} and Layer-4 creature subtype evaluation"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return (node,)


__all__ = [
    "compile_creature_type_cost_reduction_nodes",
    "creature_type_cost_reduction_template",
    "parse_creature_type_cost_reduction",
]
