from ..native_rules import native
from ..rules import departing_attacking_token as rules
from .gated_node import build_gated_triggered_node


def departing_attacking_token_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_departing_attacking_token(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=rules.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.leave", event_condition=rules.condition(),
        reason="A creature token departure needs the sealed prior attacking state for its exclusive result",
        template_id=rules.TEMPLATE, effects=(rules.effect(),),
    )
