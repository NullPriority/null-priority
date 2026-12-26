"""Compile one printed intervening trigger into two disjoint source views."""

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_triggered_node
from ..rules import eminence_event_sources as owner
from ..rules.source_references import SourceReferenceSpec


def trigger_node(*, node_id, line, span, source_name, printed_card_types, capability_registry,
                 capability_profile, residuals):
    """Keep the original paragraph, including the ability word, on both programs."""
    text = " ".join(line.split())
    if "creature" not in printed_card_types or not text.casefold().startswith("eminence — "):
        return None
    match = re.fullmatch(
        r"Eminence — Whenever you (?P<event>cast another Vampire spell|attack with one or more Knights), "
        r"if (?P<self>.+?) is in the command zone or on the battlefield, (?P<result>.+)",
        text, re.I,
    )
    if not match or not source_name or not SourceReferenceSpec(source_name).matches(match["self"]):
        return None
    if match["event"].casefold() == "cast another vampire spell":
        if match["result"].casefold() != "create a 1/1 black vampire creature token.":
            return None
        event = owner.CAST
    else:
        if match["result"].casefold() != "draw a card, then discard a card.":
            return None
        event = owner.ATTACK
    gate = explicit_capabilities_gate(
        owner.dependencies(event), capability_registry=capability_registry, capability_profile=capability_profile,
    )
    return tuple(
        build_gated_triggered_node(
            node_id=f"{node_id}:active-zone:{zone}", line=line, span=span,
            event=event, active_zone=zone, event_condition=owner.condition(event, zone),
            effects=owner.effects(event), template_id=owner.TEMPLATE,
            mechanics=owner.mechanics(event), runtime_coverage=owner.coverage(event),
            gate=gate, residuals=residuals, lowerable=not gate.blockers,
            reason="Both source zones require a current printed trigger, original occurrence and complete result",
        )
        for zone in owner.ZONES
    )
