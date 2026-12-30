from __future__ import annotations

"""Neutral compiler template for monarch combat hand-count mana tax triggers."""

from typing import Any

from ..rules.monarch_combat_hand_tax import (
    CORE_MECHANICS,
    COVERAGE,
    DEPENDENCIES,
    MECHANIC,
    TEMPLATE_ID,
    monarch_combat_hand_tax_condition,
    monarch_combat_hand_tax_effect,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_triggered_node


_CLAUSE_PATTERN = re.compile(
    r"At the beginning of combat on each opponent's turn, "
    r"if you're the monarch, "
    r"that opponent may pay \{X\}, where X is the number of cards in their hand\. "
    r"If they don't, they can't attack you this combat\.",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def printed_material_text(record: Any) -> str:
    """Return authoritative ``printed_text`` only; never fall back to ``oracle_text``."""
    raw = getattr(record, "printed_text", None)
    if type(raw) is not str:
        return ""
    return raw


def parse_monarch_combat_hand_tax_clause(text: str) -> dict[str, Any] | None:
    """Parse the exact neutral monarch combat hand-count tax sentence."""
    if type(text) is not str:
        return None
    normalized = _normalize_text(text)
    if not normalized:
        return None
    if _CLAUSE_PATTERN.fullmatch(normalized) is None:
        return None
    return {
        "template_id": TEMPLATE_ID,
        "event": "step.begin",
        "event_condition": monarch_combat_hand_tax_condition(),
        "effects": (monarch_combat_hand_tax_effect(),),
        "target_schema": None,
        "mechanics": CORE_MECHANICS,
        "dependencies": DEPENDENCIES,
    }


def monarch_combat_hand_tax_template(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Return ``(template_id, effects, target_schema, mechanics)`` or ``None``."""
    parsed = parse_monarch_combat_hand_tax_clause(text)
    if parsed is None:
        return None
    return (
        parsed["template_id"],
        parsed["effects"],
        parsed["target_schema"],
        parsed["mechanics"],
    )


def monarch_combat_hand_tax_gate(
    *,
    capability_registry: Any,
    capability_profile: str | None,
):
    """Build the dependency gate using strictly existing trusted capabilities."""
    return explicit_capabilities_gate(
        DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def monarch_combat_hand_tax_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
    **_unused: Any,
):
    """Lower the exact monarch combat hand-count tax clause into a gated IR node."""
    parsed = parse_monarch_combat_hand_tax_clause(material_line)
    if parsed is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        runtime_coverage=COVERAGE,
        reason=(
            "Monarch combat hand-count tax requires intervening-if monarch checks, "
            "dynamic hand-count payment, and a directional player-only attack restriction."
        ),
        event=parsed["event"],
        template_id=parsed["template_id"],
        event_condition=parsed["event_condition"],
        effects=parsed["effects"],
        target_schema=parsed["target_schema"],
        mechanics=parsed["mechanics"],
        dependencies=parsed["dependencies"],
    )


__all__ = [
    "MECHANIC",
    "monarch_combat_hand_tax_gate",
    "monarch_combat_hand_tax_node",
    "monarch_combat_hand_tax_template",
    "parse_monarch_combat_hand_tax_clause",
    "printed_material_text",
]
