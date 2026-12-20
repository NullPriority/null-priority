"""Lower own end-step triggers checking total creature toughness thresholds 10, 20, and 40."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..rules.end_step_total_toughness import (
    CAPABILITIES, EVENT, TEMPLATE, event_condition, instruction,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_CLAUSE = re.compile(
    r"at the beginning of your end step, if creatures you control have total toughness 10 or greater, "
    r"draw a card\. then if creatures you control have total toughness 20 or greater, untap each creature "
    r"you control\. then if creatures you control have total toughness 40 or greater, each opponent loses "
    r"half their life, rounded up\.",
    re.IGNORECASE,
)


def end_step_total_toughness_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    if _CLAUSE.fullmatch(normalized) is None:
        return None
    gate = explicit_capabilities_gate(
        CAPABILITIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="End-step total toughness thresholds require aggregate toughness, draw, untap set, and half-life loss",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=event_condition(10), effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            "intervening_condition",
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        ),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "cr-121-drawing-a-card",
            "tap-and-untap",
            "half-current-player-life-loss",
            "cr-119-life",
        ),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
