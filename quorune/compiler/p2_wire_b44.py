"""Minimal Python P2 face handler for ``Summon: Magus Sisters`` (non-declarative 4-node merge).

All other 6 cards from family ``p2-b44`` were migrated to declarative JSON in
``quorune/compiler/p2_wire_specs/sb_2.json``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

SUMMON_MAGUS_SISTERS_NAME = "Summon: Magus Sisters"
SUMMON_MAGUS_SISTERS_CAPABILITY = "saga.magus_sisters.random_modal_shield_fight"
SUMMON_MAGUS_SISTERS_DEPENDENCIES: tuple[str, ...] = (SUMMON_MAGUS_SISTERS_CAPABILITY,)
MAGUS_SISTERS_MODAL_TEMPLATE_ID = "summon-magus-sisters-modal-chapter-v1"

_MAGUS_HEADER_TEXT = "I, II, III — Choose one at random —"
_MAGUS_COMBINE_TEXT = "• Combine Powers! — Put three +1/+1 counters on target creature."
_MAGUS_DEFENSE_TEXT = "• Defense! — Put a shield counter on target creature. You gain 3 life."
_MAGUS_FIGHT_TEXT = "• Fight! — This creature fights up to one target creature an opponent controls."


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


def _make_gated_node(
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    *,
    kind: str,
    active_zone: str,
    template_id: str,
    effect: dict[str, Any],
    mechanics: tuple[str, ...],
    reason: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    event: str | None = None,
    event_condition: dict[str, Any] | None = None,
    override_text: str | None = None,
    override_span: SourceSpan | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = (
        override_span
        if override_span is not None
        else SourceSpan(node.span.start, node.span.end, node.span.line)
    )
    text = (
        override_text
        if override_text is not None
        else face.oracle_text[span.start : span.end]
    )
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=(effect,),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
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
        _norm(_MAGUS_HEADER_TEXT, material_line_for),
        _norm(_MAGUS_COMBINE_TEXT, material_line_for),
        _norm(_MAGUS_DEFENSE_TEXT, material_line_for),
        _norm(_MAGUS_FIGHT_TEXT, material_line_for),
    )
    for face in faces:
        if face.face_name != SUMMON_MAGUS_SISTERS_NAME or len(face.nodes) < 4:
            updated.append(face)
            continue
        actual_norms = tuple(_norm(n.text, material_line_for) for n in face.nodes[:4])
        if actual_norms != expected_norms:
            updated.append(face)
            continue
        replaced = {0, 1, 2, 3}
        residuals = _kept_residuals_for_nodes(face, replaced)
        start = face.nodes[0].span.start
        end = face.nodes[3].span.end
        combined_span = SourceSpan(start, end, face.nodes[0].span.line)
        combined_text = face.oracle_text[start:end]
        modal_node = _make_gated_node(
            face,
            face.nodes[0],
            residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="saga.chapter",
            event_condition={"chapters": [1, 2, 3]},
            template_id=MAGUS_SISTERS_MODAL_TEMPLATE_ID,
            effect={"op": "p2_b44_magus_sisters_modal", "version": 1},
            mechanics=(
                "p2-b44-summon-magus-sisters",
                "cr-122-counters",
                "cr-701-fight",
                "cr-714-saga-cards",
            ),
            reason=(
                "Summon: Magus Sisters requires random eligible-mode selection before "
                "targets, shield counters, and up-to-one fight."
            ),
            dependencies=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            override_text=combined_text,
            override_span=combined_span,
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({SUMMON_MAGUS_SISTERS_NAME}),
        compile_fn=compile_magus_sisters_faces,
        required_capabilities=SUMMON_MAGUS_SISTERS_DEPENDENCIES,
    ),
)

__all__ = [
    "MAGUS_SISTERS_MODAL_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "SUMMON_MAGUS_SISTERS_CAPABILITY",
    "SUMMON_MAGUS_SISTERS_DEPENDENCIES",
    "SUMMON_MAGUS_SISTERS_NAME",
    "compile_magus_sisters_faces",
]
