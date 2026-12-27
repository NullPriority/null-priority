"""Closed self-entry production for a source-bound rules-text exchange."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..text_box_exchange_model import (
    DEPENDENCIES, MECHANICS, TEMPLATE, exchange_instruction, target_schema,
)
from .gated_node import build_gated_triggered_node


_ENTRY = (
    "When this enchantment enters, choose two target creatures. "
    "For as long as this enchantment remains on the battlefield, "
    "exchange the text boxes of those creatures."
)


def entry_trigger_node(*, node_id, line, material_line, span, card_name,
                       capability_registry, capability_profile, residuals):
    if line != _ENTRY or material_line != line:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        event="permanent.enter.self", active_zone="battlefield",
        reason="A text exchange needs two revalidated creatures and the entering source incarnation",
        dependencies=DEPENDENCIES, template_id=TEMPLATE, capability_registry=capability_registry,
        capability_profile=capability_profile, target_schema=target_schema(),
        effects=(exchange_instruction(),), mechanics=MECHANICS,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), exact_uses_blockers=True,
    )
