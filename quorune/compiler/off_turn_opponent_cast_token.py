"""Compile the exact off-turn opponent cast and fixed token production."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.spell_cast_events import (
    OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES, OFF_TURN_OPPONENT_TOKEN_TEMPLATE,
    off_turn_opponent_token_condition, off_turn_opponent_token_effect,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def off_turn_opponent_token_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.native_off_turn_opponent_elephant_text(material_line):
        return None
    gate = explicit_capabilities_gate(
        OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Off-turn opponent token creation needs the original cast fact and fixed token", blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=off_turn_opponent_token_condition(), effects=(off_turn_opponent_token_effect(),),
        lowerable=True, exact=not blocked, residual_ids=blocked, template_id=OFF_TURN_OPPONENT_TOKEN_TEMPLATE,
        mechanics=("cr-111-tokens", "cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
