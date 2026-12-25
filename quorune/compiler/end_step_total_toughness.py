"""Lower own end-step triggers checking total creature toughness thresholds 10, 20, and 40."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..rules.end_step_total_toughness import (
    CAPABILITIES, EVENT, TEMPLATE, event_condition, instruction,
)
from .gated_node import build_gated_triggered_node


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
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=CAPABILITIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        reason="End-step total toughness thresholds require aggregate toughness, draw, untap set, and half-life loss",
        template_id=TEMPLATE,
        event_condition=event_condition(10),
        effects=(instruction(),),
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
    )
