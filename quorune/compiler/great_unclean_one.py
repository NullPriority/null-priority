"""Compiler lowering for end-step life loss + tokens per opponent with less life."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.great_unclean_one import COLOR_CODES, DEPENDENCIES, MECHANIC, token_effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_PATTERN = re.compile(
    r"(?:[A-Z][A-Za-z' -]+\s+—\s+)?"
    r"At the beginning of your end step, each opponent loses (?P<loss>[1-9][0-9]*) life\. "
    r"Then for each opponent who has less life than you, create a "
    r"(?P<power>[0-9]+)/(?P<toughness>[0-9]+) (?P<color>white|blue|black|red|green) "
    r"(?P<subtype>[A-Z][a-z]+) creature token named (?P<name>[A-Z][A-Za-z0-9 '’-]+)\.?",
    re.IGNORECASE,
)


def great_unclean_one_node(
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
    color_code = COLOR_CODES.get(match["color"].casefold())
    if color_code is None:
        return None
    loss_amount = int(match["loss"])
    subtype = match["subtype"].title()
    token_name = match["name"].strip()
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
                "Creating tokens per opponent with less life than you requires comparative "
                "player-life quantity authority."
            ),
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    condition = {
        "all": [
            {"field": "step", "op": "eq", "value": "end"},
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
        lowerable=True,
        exact=not blocked,
        template_id="end-step-life-loss-tokens-per-opponent-less-life-v1",
        effects=(
            {"op": "lose_life_each_opponent", "amount": loss_amount},
            token_effect_spec(
                name=token_name,
                power=match["power"],
                toughness=match["toughness"],
                color_code=color_code,
                subtype=subtype,
            ),
        ),
        mechanics=(MECHANIC, "cr-111-tokens", "cr-119-life"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
