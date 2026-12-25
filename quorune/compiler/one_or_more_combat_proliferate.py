"""Lower one ordinary Proliferate from an entire controlled combat damage batch."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.one_or_more_combat_proliferate import DEPENDENCIES, TEMPLATE, condition, effect
from .gated_node import build_gated_triggered_node


def one_or_more_combat_proliferate_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_one_or_more_combat_proliferate(" ".join(material_line.casefold().split())):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="damage.dealt",
        reason="Grouped combat damage requires the exact damage step and ordinary Proliferate",
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=("cr-603-handling-triggered-abilities", "proliferate"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
    )
