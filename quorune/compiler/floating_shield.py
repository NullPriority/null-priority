"""Compiler finalization for Floating Shield (sacrifice-for-LKI-chosen-color-protection)."""

from __future__ import annotations

from ..rules.floating_shield import (
    DEPENDENCIES,
    MECHANIC,
    TEMPLATE_ID,
    floating_shield_protection_instruction,
    target_schema,
)
from . import regex_working_set as re
from .gated_node import build_gated_activated_node
from .ir_model import OracleFaceIR, SourceSpan

_ACTIVATED_PATTERN = re.compile(
    r"Sacrifice this Aura: Target creature gains protection from the chosen color until end of turn\.",
    re.I,
)


def _matches_floating_shield_activation(text: str) -> bool:
    return _ACTIVATED_PATTERN.fullmatch(" ".join(text.split())) is not None


def compile_floating_shield_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    """Lower Floating Shield's activated ability while preserving its 3 existing nodes."""
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].template_id != "printed-keyword-list-v1"
            or nodes[1].template_id != "intrinsic-entry-designation-v1"
            or nodes[2].template_id != "continuous-attached-source-chosen-color-protection-v1"
            or nodes[3].kind != "activated_ability"
            or nodes[3].lowerable
            or not (nodes[3].cost and nodes[3].cost.get("sacrifice_source") is True)
        ):
            updated.append(face)
            continue
        activation_text = material_line_for(nodes[3].text)
        if not _matches_floating_shield_activation(activation_text):
            updated.append(face)
            continue

        span = SourceSpan(nodes[3].span.start, nodes[3].span.end, nodes[3].span.line)
        kept_residual_ids = (
            set(nodes[0].residual_ids)
            | set(nodes[1].residual_ids)
            | set(nodes[2].residual_ids)
        )
        residuals = [r for r in face.residuals if r.residual_id in kept_residual_ids]
        activated_node = build_gated_activated_node(
            node_id=nodes[3].node_id,
            line=nodes[3].text,
            span=span,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            reason=(
                "Floating Shield requires LKI chosen-color lookup on sacrifice "
                "and temporary Layer 6 protection grant authority."
            ),
            template_id=TEMPLATE_ID,
            # The rules helper has no registered semantic operation. Keep this
            # material instruction visible without generating an invalid program.
            lowerable=False,
            runtime_coverage=("requires_effect_lowering",),
            cost=nodes[3].cost,
            effects=(floating_shield_protection_instruction(),),
            handlers=(),
            target_schema=target_schema(),
            mechanics=(
                MECHANIC,
                "protection",
                "cr-115-targets",
                "cr-608-resolving-spells-and-abilities",
                "cr-611-continuous-effects",
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], nodes[2], activated_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
