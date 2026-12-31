"""Compile the exact off-turn opponent cast and fixed token production."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.spell_cast_events import (
    OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES, OFF_TURN_OPPONENT_TOKEN_TEMPLATE,
    off_turn_opponent_token_condition, off_turn_opponent_token_effect,
)
from .gated_node import build_gated_triggered_node


def off_turn_opponent_token_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.native_off_turn_opponent_elephant_text(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        event_condition=off_turn_opponent_token_condition(),
        reason="Off-turn opponent token creation needs the original cast fact and fixed token",
        template_id=OFF_TURN_OPPONENT_TOKEN_TEMPLATE,
        effects=(off_turn_opponent_token_effect(),),
        mechanics=("cr-111-tokens", "cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
    )
