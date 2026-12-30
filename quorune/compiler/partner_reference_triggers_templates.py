from __future__ import annotations

"""Neutral compiler templates for partner-reference triggered abilities (CR 702.124n)."""

from typing import Any

from ..rules.partner_reference_triggers import (
    PARTNER_CAST_DRAW_CORE_MECHANICS,
    PARTNER_CAST_DRAW_COVERAGE,
    PARTNER_CAST_DRAW_TEMPLATE_ID,
    SAGA_REVEAL_PARTNER_CORE_MECHANICS,
    SAGA_REVEAL_PARTNER_COVERAGE,
    SAGA_REVEAL_PARTNER_TEMPLATE_ID,
    parse_partner_cast_draw_clause,
    parse_saga_reveal_partner_clause,
    partner_cast_draw_condition,
    partner_cast_draw_dependencies,
    partner_cast_draw_effect,
    saga_reveal_partner_dependencies,
    saga_reveal_partner_effect,
)
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_triggered_node


def printed_material_text(record: Any) -> str:
    """Return authoritative ``printed_text`` only; never fall back to ``oracle_text``."""
    raw = getattr(record, "printed_text", None)
    if type(raw) is not str:
        return ""
    return raw


def partner_cast_draw_template(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Return ``(template_id, effects, target_schema, mechanics)`` or ``None``."""
    if not source_is_permanent:
        return None
    spec = parse_partner_cast_draw_clause(text)
    if spec is None:
        return None
    return (
        PARTNER_CAST_DRAW_TEMPLATE_ID,
        (partner_cast_draw_effect(spec),),
        None,
        PARTNER_CAST_DRAW_CORE_MECHANICS,
    )


def partner_cast_draw_gate(
    text: str,
    *,
    capability_registry: Any,
    capability_profile: str | None,
):
    """Build the dependency gate for a cast-draw clause using existing capabilities."""
    spec = parse_partner_cast_draw_clause(text)
    if spec is None:
        return None
    return explicit_capabilities_gate(
        partner_cast_draw_dependencies(spec),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def partner_cast_draw_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
):
    """Lower a partner-reference cast-draw clause into a capability-gated IR node."""
    spec = parse_partner_cast_draw_clause(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        runtime_coverage=PARTNER_CAST_DRAW_COVERAGE,
        reason=(
            "Partner-reference cast draw requires trusted commander pairing, "
            "spell-cast trigger, APNAP placement, and library draw capabilities."
        ),
        event="spell.cast",
        template_id=PARTNER_CAST_DRAW_TEMPLATE_ID,
        event_condition=partner_cast_draw_condition(spec),
        effects=(partner_cast_draw_effect(spec),),
        target_schema=None,
        mechanics=PARTNER_CAST_DRAW_CORE_MECHANICS,
        dependencies=partner_cast_draw_dependencies(spec),
    )


def saga_reveal_partner_template(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Return ``(template_id, effects, target_schema, mechanics)`` or ``None``."""
    if not source_is_permanent:
        return None
    spec = parse_saga_reveal_partner_clause(text)
    if spec is None:
        return None
    return (
        SAGA_REVEAL_PARTNER_TEMPLATE_ID,
        (saga_reveal_partner_effect(spec),),
        None,
        SAGA_REVEAL_PARTNER_CORE_MECHANICS,
    )


def saga_reveal_partner_gate(
    text: str,
    *,
    capability_registry: Any,
    capability_profile: str | None,
):
    """Build the dependency gate for a saga reveal clause using existing capabilities."""
    spec = parse_saga_reveal_partner_clause(text)
    if spec is None:
        return None
    return explicit_capabilities_gate(
        saga_reveal_partner_dependencies(spec),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def saga_reveal_partner_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
    chapter: int | None = None,
):
    """Lower a saga reveal-until-partner clause into a capability-gated IR node."""
    spec = parse_saga_reveal_partner_clause(material_line)
    if spec is None:
        return None
    target_chapter = spec.chapters[0] if chapter is None else chapter
    if type(target_chapter) is not int or target_chapter not in spec.chapters:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        runtime_coverage=SAGA_REVEAL_PARTNER_COVERAGE,
        reason=(
            "Saga reveal-until-partner requires trusted commander pairing, "
            "saga lore counter, and reveal-until library selection capabilities."
        ),
        event=f"saga.chapter.{target_chapter}",
        template_id=SAGA_REVEAL_PARTNER_TEMPLATE_ID,
        event_condition={"field": "chapter", "op": "eq", "value": target_chapter},
        effects=(saga_reveal_partner_effect(spec),),
        target_schema=None,
        mechanics=SAGA_REVEAL_PARTNER_CORE_MECHANICS,
        dependencies=saga_reveal_partner_dependencies(spec),
    )


def saga_reveal_partner_chapter_nodes(
    *,
    node_id_prefix: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
) -> tuple[Any, ...]:
    """Emit one capability-gated ``saga.chapter.<N>`` IR node per chapter in ``spec.chapters``."""
    spec = parse_saga_reveal_partner_clause(material_line)
    if spec is None:
        return ()
    nodes = []
    for chapter in spec.chapters:
        node = saga_reveal_partner_node(
            node_id=f"{node_id_prefix}:chapter:{chapter}",
            line=line,
            material_line=material_line,
            span=span,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            chapter=chapter,
        )
        if node is None:
            return ()
        nodes.append(node)
    return tuple(nodes)


__all__ = [
    "partner_cast_draw_gate",
    "partner_cast_draw_node",
    "partner_cast_draw_template",
    "printed_material_text",
    "saga_reveal_partner_chapter_nodes",
    "saga_reveal_partner_gate",
    "saga_reveal_partner_node",
    "saga_reveal_partner_template",
]
