"""Generic template compiler for grouped any-number ETB counter triggers."""

from __future__ import annotations

from typing import Any

from ..rules.etb_grouped_target_counters import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    FIELD,
    GroupedTargetCounterSpec,
    MECHANIC,
    SUPPORTED_COUNTERS,
    SUPPORTED_TARGET_TYPES,
    TEMPLATE_ID,
    etb_grouped_target_counters_effect,
    etb_grouped_target_counters_node_capabilities,
    etb_grouped_target_counters_target_schema,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, dependency_gate, explicit_capabilities_gate


_COUNTER_PATTERN = "|".join(re.escape(name) for name in SUPPORTED_COUNTERS)
_PLURAL_TYPE_PATTERN = "creatures|artifacts|enchantments|lands|planeswalkers"

_PRINTED = re.compile(
    rf"^When this creature enters, put a (?P<counter_a>{_COUNTER_PATTERN}) counter "
    rf"on each of any number of target (?P<type_a>{_PLURAL_TYPE_PATTERN}) "
    rf"and a (?P<counter_b>{_COUNTER_PATTERN}) counter "
    rf"on each of any number of target (?P<type_b>{_PLURAL_TYPE_PATTERN})\.$",
    re.IGNORECASE,
)


def printed_material_text(record: Any) -> str:
    """Return printed card text when present, falling back only to empty string."""
    value = getattr(record, "printed_text", None)
    if isinstance(value, str) and value.strip():
        return value
    return ""


def _plural_to_singular(plural: str) -> str:
    return {
        "artifacts": "artifact",
        "creatures": "creature",
        "enchantments": "enchantment",
        "lands": "land",
        "planeswalkers": "planeswalker",
    }[plural]


def parse_etb_grouped_target_counters_clause(text: str) -> dict[str, Any] | None:
    """Parse an exact dual any-number ETB counter clause into normalized metadata."""
    normalized = " ".join(text.strip().split())
    match = _PRINTED.fullmatch(normalized)
    if match is None:
        return None
    type_a_plural = match.group("type_a").casefold()
    type_b_plural = match.group("type_b").casefold()
    if type_a_plural == type_b_plural:
        return None
    counter_a = match.group("counter_a").casefold()
    counter_b = match.group("counter_b").casefold()
    groups = (
        GroupedTargetCounterSpec(
            group_id=SUPPORTED_TARGET_TYPES[type_a_plural],
            target_type=_plural_to_singular(type_a_plural),
            counter_name=counter_a,
            amount=1,
        ),
        GroupedTargetCounterSpec(
            group_id=SUPPORTED_TARGET_TYPES[type_b_plural],
            target_type=_plural_to_singular(type_b_plural),
            counter_name=counter_b,
            amount=1,
        ),
    )
    effects = (etb_grouped_target_counters_effect(groups),)
    target_schema = etb_grouped_target_counters_target_schema(groups)
    required = etb_grouped_target_counters_node_capabilities(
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
        "groups": groups,
        "effects": effects,
        "target_schema": target_schema,
        "mechanics": (MECHANIC,),
        "dependencies": required,
    }


def etb_grouped_target_counters_template(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], dict[str, Any], tuple[str, ...]] | None:
    """Compile an exact clause into ``(template_id, effects, target_schema, mechanics)``."""
    parsed = parse_etb_grouped_target_counters_clause(text)
    if parsed is None:
        return None
    return (
        parsed["template_id"],
        parsed["effects"],
        parsed["target_schema"],
        parsed["mechanics"],
    )


def etb_grouped_target_counters_gate(**scope: Any):
    """Return the existing-capability dependency gate for matching trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(effect, dict) and FIELD in effect for effect in effects):
        return None
    required = etb_grouped_target_counters_node_capabilities(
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


def etb_grouped_target_counters_node(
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
    """Build the exact OracleNode for a grouped any-number ETB counter trigger."""
    from .ir_model import OracleNode

    parsed = parse_etb_grouped_target_counters_clause(material_line)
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
        reason="Grouped any-number ETB counter trigger requires its trusted runtime",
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
    "etb_grouped_target_counters_gate",
    "etb_grouped_target_counters_node",
    "etb_grouped_target_counters_template",
    "parse_etb_grouped_target_counters_clause",
    "printed_material_text",
]
