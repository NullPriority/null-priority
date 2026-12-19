"""Compiler lowering for upkeep draw-unless-target-opponent-sacrifices-or-pays-life triggers."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.indulgent_tormentor import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason=(
                "Upkeep draw-unless target opponent sacrifices a creature or pays life "
                "requires interactive compound opponent choice authority."
            ),
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    condition = {
        "all": [
            {"field": "step", "op": "eq", "value": "upkeep"},
            {"field": "active_player", "op": "eq", "value": "$source.controller"},
        ]
    }
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="step.begin",
        event_condition=condition,
        target_schema=target_schema(),
        lowerable=True,
        exact=not blocked,
        template_id="upkeep-draw-unless-target-opponent-sac-or-pay-life-v1",
        effects=(effect_spec(life_amount=life_amount, draw_count=1),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-119-life", "cr-121-drawing-a-card", "cr-701-14-sacrifice"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
