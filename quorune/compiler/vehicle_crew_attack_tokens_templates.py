from __future__ import annotations

"""Neutral compiler templates for Vehicle crew-history attack tokens and once-per-turn Crew."""

from typing import Any

from ..rules.vehicle_crew_attack_tokens import (
    CREW_ONCE_EACH_TURN_CORE_MECHANICS,
    CREW_ONCE_EACH_TURN_COVERAGE,
    CREW_ONCE_EACH_TURN_FULL_DEPS,
    CREW_ONCE_EACH_TURN_TEMPLATE_ID,
    VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS,
    VEHICLE_ATTACK_CREW_TREASURE_COVERAGE,
    VEHICLE_ATTACK_CREW_TREASURE_DEPS,
    VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID,
    compile_crew_once_each_turn,
    crew_once_each_turn_effect,
    parse_vehicle_attack_crew_treasure_clause,
    vehicle_attack_crew_treasure_condition,
    vehicle_attack_crew_treasure_effect,
)
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_activated_node, build_gated_triggered_node


def printed_material_text(record: Any) -> str:
    """Return authoritative ``printed_text`` only; never fall back to ``oracle_text``."""
    raw = getattr(record, "printed_text", None)
    if type(raw) is not str:
        return ""
    return raw


def vehicle_attack_crew_treasure_template(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Return ``(template_id, effects, target_schema, mechanics)`` or ``None``."""
    if not source_is_permanent:
        return None
    spec = parse_vehicle_attack_crew_treasure_clause(text)
    if spec is None:
        return None
    return (
        VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID,
        (vehicle_attack_crew_treasure_effect(spec),),
        None,
        VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS,
    )


def vehicle_attack_crew_treasure_gate(
    *,
    capability_registry: Any,
    capability_profile: str | None,
):
    """Build the dependency gate using strictly existing trusted capabilities."""
    return explicit_capabilities_gate(
        VEHICLE_ATTACK_CREW_TREASURE_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def vehicle_attack_crew_treasure_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
):
    """Lower the Vehicle attack Treasure-per-crewer clause into a gated IR node."""
    spec = parse_vehicle_attack_crew_treasure_clause(material_line)
    if spec is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        runtime_coverage=VEHICLE_ATTACK_CREW_TREASURE_COVERAGE,
        reason=(
            "Vehicle attack Treasure-per-crewer trigger requires trusted attack, "
            "crew payment history, and fixed Treasure token creation capabilities."
        ),
        event="creature.attacks",
        template_id=VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID,
        event_condition=vehicle_attack_crew_treasure_condition(),
        effects=(vehicle_attack_crew_treasure_effect(spec),),
        target_schema=None,
        mechanics=VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS,
        dependencies=VEHICLE_ATTACK_CREW_TREASURE_DEPS,
    )


def crew_once_each_turn_template(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Return ``(template_id, effects, target_schema, mechanics)`` or ``None``."""
    if not source_is_permanent:
        return None
    threshold = compile_crew_once_each_turn(text)
    if threshold is None:
        return None
    return (
        CREW_ONCE_EACH_TURN_TEMPLATE_ID,
        (crew_once_each_turn_effect(threshold),),
        None,
        CREW_ONCE_EACH_TURN_CORE_MECHANICS,
    )


def crew_once_each_turn_gate(
    *,
    capability_registry: Any,
    capability_profile: str | None,
):
    """Build the dependency gate for once-each-turn Crew using existing capabilities."""
    return explicit_capabilities_gate(
        CREW_ONCE_EACH_TURN_FULL_DEPS,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def crew_once_each_turn_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str | None,
    residuals: list[Any],
):
    """Lower ``Crew N. Activate only once each turn.`` into a gated IR node."""
    threshold = compile_crew_once_each_turn(material_line)
    if threshold is None:
        return None
    return build_gated_activated_node(
        node_id=node_id,
        line=line,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        runtime_coverage=CREW_ONCE_EACH_TURN_COVERAGE,
        reason=(
            "Once-each-turn Crew requires trusted Crew activation, once-each-turn "
            "enforcement, and until-end-of-turn characteristic modification."
        ),
        event="activate",
        template_id=CREW_ONCE_EACH_TURN_TEMPLATE_ID,
        effects=(crew_once_each_turn_effect(threshold),),
        target_schema=None,
        mechanics=CREW_ONCE_EACH_TURN_CORE_MECHANICS,
        dependencies=CREW_ONCE_EACH_TURN_FULL_DEPS,
    )


__all__ = [
    "crew_once_each_turn_gate",
    "crew_once_each_turn_node",
    "crew_once_each_turn_template",
    "printed_material_text",
    "vehicle_attack_crew_treasure_gate",
    "vehicle_attack_crew_treasure_node",
    "vehicle_attack_crew_treasure_template",
]
