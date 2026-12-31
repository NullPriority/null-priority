from __future__ import annotations

"""The upkeep half of fixed Fading, sharing the self-counter action owner."""

from ..rules.capabilities import CapabilityRegistry
from .gated_node import build_gated_triggered_node
from .ir_model import OracleNode, OracleResidual, SourceSpan


FADING_UPKEEP_CAPABILITY = "counter.lifecycle.fading"


def fading_upkeep_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode:
    return build_gated_triggered_node(
        node_id=f'{node_id}:lifecycle', line=line, span=span,
        dependencies=(FADING_UPKEEP_CAPABILITY, 'counter.placement.quantity_replacement'),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin', reason='Fading upkeep lacks a trusted counter-removal and sacrifice owner',
        template_id='fading-fixed-upkeep-v1',
        effects=({'op': 'fixed_self_counter_keyword_action', 'action': 'fading', 'amount': 1, 'source': '$source'},),
        event_condition={'all': [{'field': 'player', 'op': 'eq', 'value': '$source.controller'}, {'field': 'step', 'op': 'eq', 'value': 'upkeep'}]},
        mechanics=('fading', 'cr-122-counters'), closure_is_not_none=True,
    )
