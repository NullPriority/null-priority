"""Compile the exact own-turn sacrifice source-power counter result."""

from ..native_rules import native
from ..rules import sacrifice_source_power as rules
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .gated_node import build_gated_triggered_node


def sacrifice_source_power_node(*, node_id, line, material_line, span, card_name,
                                capability_registry, capability_profile, residuals):
    subject = native.sacrifice_source_power_subject(material_line)
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.sacrificed",
        reason="The own-turn sacrifice and exact other-creature residue need their original source-power owner",
        template_id=rules.TEMPLATE, effects=(rules.effect(),), event_condition=rules.condition(),
        target_schema=rules.target_schema(),
    )
