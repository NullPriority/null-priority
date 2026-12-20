from ..native_rules import native
from ..rules import first_tap_untap as rules
from .gated_node import build_gated_triggered_node


def first_tap_untap_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_first_tap_untap(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.tap", event_condition=rules.condition(),
        reason="The original first tap needs the authoritative committed incarnation history",
        template_id=rules.TEMPLATE, effects=(rules.effect(),),
    )
