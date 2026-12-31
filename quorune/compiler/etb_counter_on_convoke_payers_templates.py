"""Generic template compiler for ETB counters placed on creatures that convoked the spell."""

from __future__ import annotations

from typing import Any

from ..rules.etb_counter_on_convoke_payers import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    TEMPLATE_ID,
    etb_counter_on_convoke_payers_effect,
    etb_counter_on_convoke_payers_node_capabilities,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, dependency_gate, explicit_capabilities_gate


_PRINTED = re.compile(
    r"^When this creature enters, put a (?P<counter>\+1/\+1) counter on each creature that convoked it\.$",
    re.IGNORECASE,
)


def printed_material_text(record: Any) -> str:
    """Return printed card text when present, falling back only to empty string."""
    value = getattr(record, "printed_text", None)
    if isinstance(value, str) and value.strip():
        return value
    return ""


def parse_etb_counter_on_convoke_payers_clause(text: str) -> dict[str, Any] | None:
    """Parse an exact ETB convoke-payers counter clause into normalized metadata."""
    normalized = " ".join(text.strip().split())
    match = _PRINTED.fullmatch(normalized)
    if match is None:
        return None
    counter_name = match.group("counter")
    effects = (etb_counter_on_convoke_payers_effect(counter_name=counter_name, amount=1),)
    required = etb_counter_on_convoke_payers_node_capabilities(
        effects=effects,
        target_schema=None,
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
        "counter_name": counter_name,
        "amount": 1,
        "effects": effects,
        "target_schema": None,
        "mechanics": (MECHANIC,),
        "dependencies": required,
    }


def etb_counter_on_convoke_payers_template(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Compile an exact clause into ``(template_id, effects, None, mechanics)``."""
    parsed = parse_etb_counter_on_convoke_payers_clause(text)
    if parsed is None:
        return None
    return (
        parsed["template_id"],
        parsed["effects"],
        None,
        parsed["mechanics"],
    )


def etb_counter_on_convoke_payers_gate(**scope: Any):
    """Return the existing-capability dependency gate for matching trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(effect, dict) and FIELD in effect for effect in effects):
        return None
    required = etb_counter_on_convoke_payers_node_capabilities(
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


def etb_counter_on_convoke_payers_node(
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
    """Build the exact OracleNode for an ETB convoke-payers counter trigger."""
    from .ir_model import OracleNode

    parsed = parse_etb_counter_on_convoke_payers_clause(material_line)
    if parsed is None:
        return None
    mechanics = parsed["mechanics"]
    effects = parsed["effects"]
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=None,
        trusted_mechanics=frozenset(mechanics),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=tuple(parsed["dependencies"]),
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="ETB counter placement on convoking creatures requires its trusted runtime",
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
        target_schema=None,
        mechanics=mechanics,
        runtime_coverage=(),
        residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


__all__ = [
    "etb_counter_on_convoke_payers_gate",
    "etb_counter_on_convoke_payers_node",
    "etb_counter_on_convoke_payers_template",
    "parse_etb_counter_on_convoke_payers_clause",
    "printed_material_text",
]
