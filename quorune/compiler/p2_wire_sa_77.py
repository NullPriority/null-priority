"""P2 auto-discovered face compiler handler for ``C.A.M.P.`` (``quorune/rules/p2_sa_77.py``).

Only ``C.A.M.P.`` remains in Python because its ``front:n2`` (``Fortify {3}``) override
rewrites a node already marked ``exact=True`` by the base compiler, which the
declarative ``p2_wire_specs/sa_71_80.json`` loader skips.

The other four Stage A ``sa-77`` handlers (``Cait, Cage Brawler``,
``Cass, Hand of Vengeance``, ``Colonel Autumn``, ``Contaminated Drink``) live in
``quorune/compiler/p2_wire_specs/sa_71_80.json``.

Skipped (already 100% exact under default capability registry):
- Commander Sofia Daguerre (2/2 nodes exact, 0 residuals)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_77 import (
    CAMP_FORTIFY_DEPS,
    CAMP_MANA_TRIGGER_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

CAMP_NAME = "C.A.M.P."


def compile_camp_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    mana_spec = NodeWireSpec(
        node_index=0,
        kind="triggered_ability",
        active_zone="battlefield",
        event="mana.produced",
        event_condition={"field": "source", "op": "eq", "value": "$source.attached_to"},
        template_id="p2-sa-77-camp-mana-trigger-v1",
        effects=({"op": "p2_sa_77_camp_mana_trigger", "p2_sa_77_version": 1},),
        mechanics=("p2-sa-77", "cr-301-6-fortification", "cr-111-10-junk-token"),
        capability_deps=CAMP_MANA_TRIGGER_DEPS,
        reason="C.A.M.P. triggers when fortified land is tapped for mana to put a +1/+1 counter and conditionally create a Junk token.",
        startswith="Whenever fortified land is tapped for mana",
    )
    updated_faces = rewrite_residual_nodes(
        faces,
        face_name=CAMP_NAME,
        node_specs=(mana_spec,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )
    # Preserve pre-consolidation IR parity on front:n2 (Fortify {3}), which is already
    # marked exact by the base compiler and therefore skipped by rewrite_residual_nodes.
    final_faces: list[OracleFaceIR] = []
    for face in updated_faces:
        if (
            face.face_name != CAMP_NAME
            or len(face.nodes) != 2
            or not normalize_line(material_line_for(face.nodes[1].text)).startswith(
                normalize_line("Fortify {3}")
            )
            or not normalize_line(material_line_for(face.nodes[0].text)).startswith(
                normalize_line("Whenever fortified land is tapped for mana")
            )
        ):
            final_faces.append(face)
            continue
        node = face.nodes[1]
        gate = explicit_capabilities_gate(
            CAMP_FORTIFY_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(node.span.start, node.span.end, node.span.line)
        text = face.oracle_text[span.start : span.end]
        residuals = list(face.residuals)
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason="Fortify {3} requires its own activation and attachment closure.",
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        fortify_node = OracleNode(
            node_id=node.node_id,
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="activate",
            event_condition=None,
            lowerable=False,
            exact=not blocked,
            template_id="p2-sa-77-camp-fortify-v1",
            effects=({"op": "p2_sa_77_camp_fortify", "p2_sa_77_version": 1, "cost": "{3}"},),
            mechanics=("p2-sa-77", "cr-702-67-fortify", "cr-301-6-fortification"),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        final_faces.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], fortify_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(final_faces)


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({CAMP_NAME}),
        compile_fn=compile_camp_faces,
        required_capabilities=CAMP_MANA_TRIGGER_DEPS + CAMP_FORTIFY_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_camp_faces",
]
