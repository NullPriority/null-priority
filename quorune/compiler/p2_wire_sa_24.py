"""P2 face-handler wiring for Stage A ``sa-24`` non-declarative modal span collapse.

Only ``Kimoyo Beads`` remains in Python because it collapses 4 modal nodes
(``front:n1..n4``) into a single gated ``triggered_ability`` node with a
combined ``SourceSpan``. The other 5 ``sa-24`` handlers live declaratively in
``quorune/compiler/p2_wire_specs/sa_15_28.json``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

KIMOYO_BEADS_CAPABILITY = "trigger.end_step.kimoyo_beads_modal_unchosen_blink_reset"
KIMOYO_BEADS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            KIMOYO_BEADS_CAPABILITY,
            "life.gain.fixed_public_scope",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)
_MARKER_FIELD = "p2_sa_24_version"
_KIMOYO_HEADER = "At the beginning of your end step, choose one that hasn't been chosen —"
_KIMOYO_AV = "• AV Bead — Draw a card."
_KIMOYO_COMM = "• Communication Bead — Create two 1/1 white Soldier creature tokens."
_KIMOYO_PRIME = (
    "• Prime Bead — You gain 3 life. Exile this artifact, then return it to the "
    "battlefield under its owner's control."
)


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    target = normalize_line(expected_text)
    return normalize_line(material_line_for(node.text)) == target or normalize_line(node.text) == target


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    span_override: SourceSpan | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = span_override or SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-24 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=(effect_payload,),
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_kimoyo_beads_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Collapse Kimoyo Beads' 4 modal lines into one gated triggered_ability node."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != "Kimoyo Beads"
            or len(face.nodes) != 4
            or not _node_matches(face.nodes[0], _KIMOYO_HEADER, material_line_for)
            or not _node_matches(face.nodes[1], _KIMOYO_AV, material_line_for)
            or not _node_matches(face.nodes[2], _KIMOYO_COMM, material_line_for)
            or not _node_matches(face.nodes[3], _KIMOYO_PRIME, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(
            face.nodes[0].span.start,
            face.nodes[3].span.end,
            face.nodes[0].span.line,
        )
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.begin",
            active_zone="battlefield",
            template_id="p2-sa-24-kimoyo-beads-modal-v1",
            operation="p2_sa_24_kimoyo_beads_end_step",
            mechanics=(
                "p2-sa-24-kimoyo-beads-modal-blink-reset",
                "cr-400-7-new-object-after-zone-change",
                "cr-700-2d-mode-not-chosen",
            ),
            required_capabilities=KIMOYO_BEADS_CAPS,
            reason=(
                "Kimoyo Beads requires an end-step modal trigger choosing an unchosen mode "
                "per incarnation with Prime Bead blinking it to reset chosen modes."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            span_override=full_span,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Kimoyo Beads"}),
        compile_kimoyo_beads_faces,
        source="p2_wire_sa_24",
        required_capabilities=KIMOYO_BEADS_CAPS,
    ),
)

__all__ = [
    "KIMOYO_BEADS_CAPABILITY",
    "KIMOYO_BEADS_CAPS",
    "P2_FACE_HANDLERS",
    "compile_kimoyo_beads_faces",
]
