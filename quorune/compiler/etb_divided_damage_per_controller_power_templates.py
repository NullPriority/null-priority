"""Generic template compiler for ETB divided power damage with reciprocal hits."""

from __future__ import annotations

from typing import Any

from ..rules.etb_divided_damage_per_controller_power import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    TEMPLATE_ID,
    etb_divided_damage_effect,
    etb_divided_damage_node_capabilities,
    etb_divided_damage_target_schema,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, dependency_gate, explicit_capabilities_gate


_PRINTED = re.compile(
    r"^When this creature (?:enters|enters the battlefield), it deals X damage "
    r"divided as you choose among up to X target creatures, where X is its power\. "
    r"Each of those creatures deals damage equal to its power to this creature\.$",
    re.IGNORECASE,
)


def printed_material_text(record: Any) -> str:
    """Return printed card text when present, without falling back to oracle text."""
    value = getattr(record, "printed_text", None)
    if isinstance(value, str) and value.strip():
        return value
    return ""


def parse_etb_divided_damage_clause(text: str) -> dict[str, Any] | None:
    """Parse an exact ETB divided power damage clause into normalized metadata."""
    normalized = " ".join(text.strip().split()).replace("\u2019", "'")
    if _PRINTED.fullmatch(normalized) is None:
        return None
    effects = (etb_divided_damage_effect(),)
    target_schema = etb_divided_damage_target_schema()
    required = etb_divided_damage_node_capabilities(
        effects=effects,
        target_schema=target_schema,
        cost_schema=None,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=None,
    )
    if not required:
        return None
    return {
        "template_id": TEMPLATE_ID,
        "active_zone": ACTIVE_ZONE,
        "event": EVENT,
        "event_condition": None,
        "effects": effects,
        "target_schema": target_schema,
        "mechanics": (MECHANIC,),
        "dependencies": required,
    }


def etb_divided_damage_template(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], dict[str, Any], tuple[str, ...]] | None:
    """Compile an exact clause into ``(template_id, effects, target_schema, mechanics)``."""
    parsed = parse_etb_divided_damage_clause(text)
    if parsed is None:
        return None
    return (
        parsed["template_id"],
        parsed["effects"],
        parsed["target_schema"],
        parsed["mechanics"],
    )


def etb_divided_damage_gate(**scope: Any):
    """Return the existing-capability dependency gate for matching trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(effect, dict) and FIELD in effect for effect in effects):
        return None
    required = etb_divided_damage_node_capabilities(
        effects=effects,
        target_schema=scope.get("target_schema"),
        cost_schema=scope.get("cost_schema"),
        active_zone=scope.get("active_zone"),
        event=scope.get("event"),
        event_condition=scope.get("event_condition"),
    )
    if not required:
        return DependencyGate(blockers=tuple(f"capability:{cap}" for cap in DEPENDENCIES))
    return explicit_capabilities_gate(
        required,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )


def etb_divided_damage_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    **_unused: Any,
):
    """Build the exact OracleNode for an ETB divided power damage trigger."""
    from .ir_model import OracleNode

    parsed = parse_etb_divided_damage_clause(material_line)
    if parsed is None:
        return None
    mechanics = parsed["mechanics"]
    effects = parsed["effects"]
    target_schema = parsed["target_schema"]
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=tuple(parsed["dependencies"]),
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="ETB divided power damage trigger requires its trusted runtime",
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=None,
        lowerable=True,
        exact=not residual_ids,
        template_id=parsed["template_id"],
        effects=effects,
        target_schema=target_schema,
        mechanics=mechanics,
        runtime_coverage=(),
        residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


__all__ = [
    "etb_divided_damage_gate",
    "etb_divided_damage_node",
    "etb_divided_damage_template",
    "parse_etb_divided_damage_clause",
    "printed_material_text",
]
