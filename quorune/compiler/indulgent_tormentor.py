"""Compiler lowering for upkeep draw-unless-target-opponent-sacrifices-or-pays-life triggers."""

from __future__ import annotations

from ..rules.indulgent_tormentor import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


_PATTERN = re.compile(
    r"At the beginning of your upkeep, draw a card unless target opponent "
    r"sacrifices a creature of their choice or pays (?P<life>[1-9][0-9]*) life\.?",
    re.IGNORECASE,
)


def indulgent_tormentor_node(
    *,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    normalized = " ".join(material_line.split())
    match = _PATTERN.fullmatch(normalized)
    if match is None:
        return None
    life_amount = int(match["life"])
    condition = {
        "all": [
            {"field": "step", "op": "eq", "value": "upkeep"},
            {"field": "active_player", "op": "eq", "value": "$source.controller"},
        ]
    }
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="step.begin",
        event_condition=condition,
        target_schema=target_schema(),
        reason=(
            "Upkeep draw-unless target opponent sacrifices a creature or pays life "
            "requires interactive compound opponent choice authority."
        ),
        template_id="upkeep-draw-unless-target-opponent-sac-or-pay-life-v1",
        effects=(effect_spec(life_amount=life_amount, draw_count=1),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-119-life", "cr-121-drawing-a-card", "cr-701-14-sacrifice"),
    )
