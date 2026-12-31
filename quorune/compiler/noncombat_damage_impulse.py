"""Lower the complete optional noncombat damage impulse-access trigger."""

from ..native_rules import native
from ..rules.event_player_result_shapes import noncombat_opponent_draw_condition
from ..rules.noncombat_damage_impulse import DEPENDENCIES, TEMPLATE, effect
from .gated_node import build_gated_triggered_node


def noncombat_damage_impulse_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_noncombat_opponent_damage_impulse(" ".join(material_line.casefold().split())):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="damage.dealt",
        reason="Noncombat impulse access needs its complete original damage occurrence",
        template_id=TEMPLATE, effects=(effect(),), event_condition=noncombat_opponent_draw_condition(),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-optional-effect-choice", "fixed-impulse-access"),
    )
