"""Lower an exact first multicolored cast and its noncaster draws."""

from ..rules.first_multicolored_cast_draw import DEPENDENCIES, ORDINAL, TEMPLATE, first_multicolored_draw_effect
from .gated_node import build_gated_triggered_node


def first_multicolored_cast_draw_node(*, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    normalized = " ".join(material_line.casefold().split())
    if not normalized.startswith("whenever a player casts their first multicolored "):
        return None
    from ..native_rules import native
    native_first_multicolored_other_draw_text = native.native_first_multicolored_other_draw_text

    if not native_first_multicolored_other_draw_text(normalized):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="The first multicolored cast draw requires committed color history and APNAP drawing",
        template_id=TEMPLATE, event_condition=ORDINAL.to_condition(),
        effects=(first_multicolored_draw_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast", "cr-121-drawing-a-card"),
    )
