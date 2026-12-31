"""Generic template compiler for attack-triggered linked-exile return to owner's hand."""

from __future__ import annotations

from typing import Any

from ..rules.attack_return_linked_exile import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    TEMPLATE_ID,
    attack_return_linked_exile_effect,
    attack_return_linked_exile_event_condition,
    attack_return_linked_exile_node_capabilities,
)
from . import regex_working_set as re
from .dependency_gate import DependencyGate, dependency_gate, explicit_capabilities_gate


_TYPE_PAIR_PATTERNS: dict[str, tuple[str, ...]] = {
    "an instant or sorcery": ("instant", "sorcery"),
}

_PRINTED = re.compile(
    r"^Whenever this creature attacks, you may return "
    r"(?P<types>an instant or sorcery) card exiled with this creature to its owner's hand\.$",
    re.IGNORECASE,
)


def printed_material_text(record: Any) -> str:
    """Return printed card text when present, falling back only to empty string."""
    value = getattr(record, "printed_text", None)
    if isinstance(value, str) and value.strip():
        return value
    return ""


def parse_attack_return_linked_exile_clause(text: str) -> dict[str, Any] | None:
    """Parse an exact self-attacks linked-exile return clause into normalized metadata."""
    normalized = " ".join(text.strip().split())
    match = _PRINTED.fullmatch(normalized)
    if match is None:
        return None
    card_types = _TYPE_PAIR_PATTERNS.get(match.group("types").casefold())
    if card_types is None:
        return None
    effects = (attack_return_linked_exile_effect(card_types),)
    event_condition = attack_return_linked_exile_event_condition()
    required = attack_return_linked_exile_node_capabilities(
        effects=effects,
        target_schema=None,
        cost_schema=None,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=event_condition,
    )
    if not required:
        return None
    return {
        "template_id": TEMPLATE_ID,
        "active_zone": ACTIVE_ZONE,
        "event": EVENT,
        "event_condition": event_condition,
        "card_types_any": card_types,
        "effects": effects,
        "target_schema": None,
        "mechanics": (MECHANIC,),
        "dependencies": required,
    }


def attack_return_linked_exile_template(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Compile an exact clause into ``(template_id, effects, None, mechanics)``."""
    parsed = parse_attack_return_linked_exile_clause(text)
    if parsed is None:
        return None
    return (
        parsed["template_id"],
        parsed["effects"],
        None,
        parsed["mechanics"],
    )


def attack_return_linked_exile_gate(**scope: Any):
    """Return the existing-capability dependency gate for matching trigger effects."""
    effects = scope.get("effects") or ()
    if not any(isinstance(effect, dict) and FIELD in effect for effect in effects):
        return None
    required = attack_return_linked_exile_node_capabilities(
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


def attack_return_linked_exile_node(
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
    """Build the exact OracleNode for a self-attacks linked-exile return trigger."""
    from .ir_model import OracleNode

    parsed = parse_attack_return_linked_exile_clause(material_line)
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
        reason="Attack-triggered linked-exile return requires its trusted runtime",
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
        event_condition=parsed["event_condition"],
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
    "attack_return_linked_exile_gate",
    "attack_return_linked_exile_node",
    "attack_return_linked_exile_template",
    "parse_attack_return_linked_exile_clause",
    "printed_material_text",
]
