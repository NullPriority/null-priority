"""Compiler finalization for Quakebringer (multi-zone upkeep damage trigger)."""

from __future__ import annotations

from ..rules.quakebringer import (
    ACTIVE_ZONES,
    DEPENDENCIES,
    MECHANIC,
    TEMPLATE_ID,
    quakebringer_damage_instruction,
    upkeep_condition,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR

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

        kept_residual_ids = set(nodes[0].residual_ids) | set(nodes[2].residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in kept_residual_ids]
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        # Each program has one active zone. Both observe the same printed
        # clause, but only the graveyard subscription checks the subtype.
        triggers = tuple(
            build_gated_triggered_node(
                node_id=f"{nodes[1].node_id}:active-zone:{zone}",
                line=nodes[1].text,
                span=nodes[1].span,
                active_zone=zone,
                event="step.begin",
                event_condition=upkeep_condition(zone),
                template_id=TEMPLATE_ID,
                lowerable=not gate.blockers,
                effects=(quakebringer_damage_instruction(),),
                mechanics=(MECHANIC, "cr-603-handling-triggered-abilities", "cr-113-abilities", "cr-120-damage"),
                gate=gate,
                residuals=residuals,
                reason="The upkeep trigger requires trusted zone, subtype and opponent damage handling.",
            )
            for zone in ACTIVE_ZONES
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], *triggers, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
