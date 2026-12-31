from __future__ import annotations

"""Closed compiler for hand-zone Warp keyword grants (Tannuk, Steadfast Second + sibling)."""

from . import regex_working_set as re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..semantic_runtime.hand_warp_grants import (
    HAND_WARP_GRANT_CAPABILITY,
    HAND_WARP_GRANT_HANDLER,
    SLIVER_HAND_WARP_PREDICATES,
    TANNUK_HAND_WARP_PREDICATES,
    HandWarpGrantHandler,
)
from .static_runtime_nodes import runtime_handler_node
from .descriptor_template_common import descriptor_envelope


_CLOSED_GRANTS = (
    (
        re.compile(
            r"Artifact cards and red creature cards in your hand have "
            r"warp (?P<cost>(?:\{[0-9WUBRGC]+\})+)\.(?:\s*\([^()]*\))?",
            re.IGNORECASE,
        ),
        TANNUK_HAND_WARP_PREDICATES,
    ),
    (
        re.compile(
            r"Sliver cards in your hand have "
            r"warp (?P<cost>(?:\{[0-9WUBRGC]+\})+)\.(?:\s*\([^()]*\))?",
            re.IGNORECASE,
        ),
        SLIVER_HAND_WARP_PREDICATES,
    ),
)


def compile_hand_warp_nodes(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    text = " ".join(material_line.strip().split())
    matched = None
    for pattern, predicates in _CLOSED_GRANTS:
        m = pattern.fullmatch(text)
        if m is not None:
            matched = (predicates, m.group("cost").upper())
            break
    if matched is None or capability_registry is None:
        return None
    if capability_registry.capability(HAND_WARP_GRANT_CAPABILITY) is None:
        return None
    predicates, cost_text = matched
    handler = HandWarpGrantHandler()
    descriptor = descriptor_envelope(
        HAND_WARP_GRANT_HANDLER,
        "characteristics.evaluate",
        predicates_any=[pred.to_dict() for pred in predicates],
        cost_text=cost_text,
    )
    try:
        handler.validate(descriptor)
    except (TypeError, ValueError):
        return None
    node = runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        kind="static_ability",
        event=handler.event,
        compiled=("fixed-hand-warp-grant-v1", descriptor, handler.capability_dependencies),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            f"Hand-zone Warp keyword grant requires {HAND_WARP_GRANT_CAPABILITY}"
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    return (node,)
