"""Compiler finalization for Quakebringer (multi-zone upkeep damage trigger)."""

from __future__ import annotations

from ..rules.quakebringer import (
    ACTIVE_ZONES,
    DAMAGE_AMOUNT,
    DEPENDENCIES,
    MECHANIC,
    REQUIRED_GRAVEYARD_SUBTYPE,
    TEMPLATE_ID,
    quakebringer_damage_instruction,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

_TRIGGER_PATTERN = re.compile(
    r"At the beginning of your upkeep, Quakebringer deals 2 damage to each opponent\. "
    r"This ability triggers only if Quakebringer is on the battlefield or if Quakebringer "
    r"is in your graveyard and you control a Giant\.",
    re.I,
)


def _matches_quakebringer_trigger(text: str) -> bool:
    return _TRIGGER_PATTERN.fullmatch(" ".join(text.split())) is not None


def compile_quakebringer_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    """Lower Quakebringer's multi-zone upkeep trigger while preserving its exact siblings."""
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 3:
            updated.append(face)
            continue
        if (
            nodes[0].kind != "static_ability"
            or nodes[0].template_id != "static-life-gain-prohibition-opponent-v1"
            or nodes[1].kind != "triggered_ability"
            or nodes[1].lowerable
            or nodes[2].kind != "keyword_ability"
            or nodes[2].template_id != "fixed-public-cast-lifecycle-v1"
        ):
            updated.append(face)
            continue
        trigger_text = material_line_for(nodes[1].text)
        if not _matches_quakebringer_trigger(trigger_text):
            updated.append(face)
            continue

        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        kept_residual_ids = set(nodes[0].residual_ids) | set(nodes[2].residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in kept_residual_ids]
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=nodes[1].text,
                    span=span,
                    reason=(
                        "Quakebringer requires multi-zone battlefield-or-graveyard "
                        "Giant-conditioned upkeep damage trigger authority."
                    ),
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        closure = gate.closure
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=nodes[1].text,
            span=span,
            active_zone="battlefield|graveyard",
            event="step.begin",
            event_condition={
                "step": "upkeep",
                "player": "$controller",
                "active_zones": list(ACTIVE_ZONES),
                "graveyard_requires_controlled_subtype": REQUIRED_GRAVEYARD_SUBTYPE,
            },
            template_id=TEMPLATE_ID,
            # The rules helper has no registered semantic operation. Keep this
            # material instruction visible without generating an invalid program.
            lowerable=False,
            runtime_coverage=("requires_effect_lowering",),
            exact=not blocked,
            effects=(quakebringer_damage_instruction(DAMAGE_AMOUNT),),
            handlers=(),
            target_schema=None,
            mechanics=(
                MECHANIC,
                "cr-603-handling-triggered-abilities",
                "cr-113-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
