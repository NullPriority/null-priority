from ..native_rules import native
from ..rules import legendary_hand_reveal as rules
from .gated_node import build_gated_triggered_node


def legendary_hand_reveal_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_legendary_hand_reveal(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast", event_condition=rules.condition(),
        reason="The legendary prefix requires the original hand cast and distinct free-cast qualification",
        template_id=rules.TEMPLATE, effects=(rules.effect(),),
    )
