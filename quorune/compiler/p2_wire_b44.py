"""Minimal Python P2 face handler for ``Summon: Magus Sisters`` (non-declarative 4-node merge).

All other 6 cards from family ``p2-b44`` were migrated to declarative JSON in
``quorune/compiler/p2_wire_specs/sb_2.json``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan
from .p2_face_registry import register_face_handler
from .p2_wire_helpers import normalize_line

SUMMON_MAGUS_SISTERS_NAME = "Summon: Magus Sisters"
SUMMON_MAGUS_SISTERS_CAPABILITY = "saga.magus_sisters.random_modal_shield_fight"
SUMMON_MAGUS_SISTERS_DEPENDENCIES: tuple[str, ...] = (SUMMON_MAGUS_SISTERS_CAPABILITY,)
MAGUS_SISTERS_MODAL_TEMPLATE_ID = "summon-magus-sisters-modal-chapter-v1"

_MAGUS_HEADER_TEXT = "I, II, III — Choose one at random —"
_MAGUS_COMBINE_TEXT = "• Combine Powers! — Put three +1/+1 counters on target creature."
_MAGUS_DEFENSE_TEXT = "• Defense! — Put a shield counter on target creature. You gain 3 life."
_MAGUS_FIGHT_TEXT = "• Fight! — This creature fights up to one target creature an opponent controls."


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


@register_face_handler(
    frozenset({SUMMON_MAGUS_SISTERS_NAME}),
    source="p2_wire_b44",
    required_capabilities=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
)
def compile_magus_sisters_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Summon: Magus Sisters modal chapter header + 3 bullets, preserving keyword node."""
    updated: list[OracleFaceIR] = []
    expected_norms = (
        normalize_line(material_line_for(_MAGUS_HEADER_TEXT)),
        normalize_line(material_line_for(_MAGUS_COMBINE_TEXT)),
        normalize_line(material_line_for(_MAGUS_DEFENSE_TEXT)),
        normalize_line(material_line_for(_MAGUS_FIGHT_TEXT)),
    )
    for face in faces:
        if face.face_name != SUMMON_MAGUS_SISTERS_NAME or len(face.nodes) < 4:
            updated.append(face)
            continue
        actual_norms = tuple(normalize_line(material_line_for(n.text)) for n in face.nodes[:4])
        if actual_norms != expected_norms:
            updated.append(face)
            continue
        replaced = {0, 1, 2, 3}
        residuals = _kept_residuals_for_nodes(face, replaced)
        start = face.nodes[0].span.start
        end = face.nodes[3].span.end
        combined_span = SourceSpan(start, end, face.nodes[0].span.line)
        combined_text = face.oracle_text[start:end]
        modal_node = build_gated_triggered_node(
            node_id=face.nodes[0].node_id,
            line=combined_text,
            span=combined_span,
            dependencies=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="saga.chapter",
            event_condition={"chapters": [1, 2, 3]},
            lowerable=False,
            reason=(
                "Summon: Magus Sisters requires random eligible-mode selection before "
                "targets, shield counters, and up-to-one fight."
            ),
            template_id=MAGUS_SISTERS_MODAL_TEMPLATE_ID,
            effects=({"op": "p2_b44_magus_sisters_modal", "version": 1},),
            mechanics=(
                "p2-b44-summon-magus-sisters",
                "cr-122-counters",
                "cr-701-fight",
                "cr-714-saga-cards",
            ),
            runtime_coverage=(),
        )
        new_nodes = (modal_node, *face.nodes[4:])
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=new_nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


__all__ = [
    "MAGUS_SISTERS_MODAL_TEMPLATE_ID",
    "SUMMON_MAGUS_SISTERS_CAPABILITY",
    "SUMMON_MAGUS_SISTERS_DEPENDENCIES",
    "SUMMON_MAGUS_SISTERS_NAME",
    "compile_magus_sisters_faces",
]
