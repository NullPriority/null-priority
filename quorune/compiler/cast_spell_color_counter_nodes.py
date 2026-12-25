from __future__ import annotations

"""Compile one source-spanned count of the original spell's distinct colors."""

from ..native_rules import native
from ..rules.cast_spell_color_counters import DEPENDENCIES, MECHANIC, condition, effect
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .gated_node import build_gated_triggered_node


def cast_spell_color_counter_node(*, node_id, line, material_line, span, card_name,
                                 capability_registry, capability_profile, residuals):
    subject = native.parse_cast_color_counter_subject(" ".join(material_line.split()))
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="Cast-color counters require the original spell incarnation and exact color retention",
        template_id="current-cast-spell-color-count-counters-v1", effects=(effect(),),
        event_condition=condition(), mechanics=("cr-122-counters", MECHANIC),
    )
