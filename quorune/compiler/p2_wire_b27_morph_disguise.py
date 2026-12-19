"""Auto-discovered P2 face handler for ``Component Pouch`` (``p2-b27-morph-disguise``).

The 4 purely declarative handlers in ``p2-b27-morph-disguise`` (Yedora, Grave Gardener;
Hooded Hydra; Ghastly Conscription; Clay Golem) moved to
``quorune/compiler/p2_wire_specs/sb_1.json``. Only ``Component Pouch`` remains here
because its ``results_table`` effect payload stores a Python ``tuple`` of dicts rather
than a JSON ``list``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

COMPONENT_POUCH_NAME = "Component Pouch"
COMPONENT_POUCH_CAPABILITY = "activated.die_roll.component_pouch_d20_and_mana"

COMPONENT_POUCH_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            COMPONENT_POUCH_CAPABILITY,
            "random.die.controller_extra_ignore_lowest",
        }
    )
)

COMPONENT_POUCH_MANA_TEXT = (
    "{T}, Remove a component counter from this artifact: Add two mana of different colors."
)
COMPONENT_POUCH_ROLL_TEXT = "{T}: Roll a d20."
COMPONENT_POUCH_TABLE_LOW_TEXT = "1—9 | Put a component counter on this artifact."
COMPONENT_POUCH_TABLE_HIGH_TEXT = "10—20 | Put two component counters on this artifact."


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _node_span_and_text(face: OracleFaceIR, node: OracleNode) -> tuple[SourceSpan, str]:
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    return span, face.oracle_text[span.start : span.end]


def _blocked_residual(
    residuals: list[Any],
    *,
    text: str,
    span: SourceSpan,
    reason: str,
    blockers: tuple[str, ...],
) -> tuple[str, ...]:
    if not blockers:
        return ()
    return (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=blockers,
        ),
    )


def compile_component_pouch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Component Pouch's two-color mana ability and d20 results table."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != COMPONENT_POUCH_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            _norm_line(material_line_for, nodes[0].text) != COMPONENT_POUCH_MANA_TEXT.casefold()
            or _norm_line(material_line_for, nodes[1].text) != COMPONENT_POUCH_ROLL_TEXT.casefold()
            or _norm_line(material_line_for, nodes[2].text) != COMPONENT_POUCH_TABLE_LOW_TEXT.casefold()
            or _norm_line(material_line_for, nodes[3].text) != COMPONENT_POUCH_TABLE_HIGH_TEXT.casefold()
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            COMPONENT_POUCH_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        reason = (
            "Component Pouch requires a two-different-colors mana ability costing a "
            "component counter and a d20 roll results table (1-9: +1, 10-20: +2)."
        )

        span0, text0 = _node_span_and_text(face, nodes[0])
        blocked0 = _blocked_residual(residuals, text=text0, span=span0, reason=reason, blockers=gate.blockers)
        mana_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="mana_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked0,
            template_id="component-pouch-two-different-colors-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_mana",
                    "cost": {"tap": True, "remove_counters": {"component": 1}},
                    "mana_count": 2,
                    "distinct_colors": True,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-605-mana-abilities",
            ),
            residual_ids=blocked0,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span1, text1 = _node_span_and_text(face, nodes[1])
        blocked1 = _blocked_residual(residuals, text=text1, span=span1, reason=reason, blockers=gate.blockers)
        roll_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="activated_ability",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked1,
            template_id="component-pouch-roll-d20-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_roll",
                    "sides": 20,
                    "cost": {"tap": True},
                    "results_table": (
                        {"min": 1, "max": 9, "counters_added": 1},
                        {"min": 10, "max": 20, "counters_added": 2},
                    ),
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked1,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span2, text2 = _node_span_and_text(face, nodes[2])
        blocked2 = _blocked_residual(residuals, text=text2, span=span2, reason=reason, blockers=gate.blockers)
        low_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="result_table_row",
            text=text2,
            span=span2,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked2,
            template_id="component-pouch-d20-row-1-9-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_table_row",
                    "min": 1,
                    "max": 9,
                    "counter_kind": "component",
                    "counters_added": 1,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

        span3, text3 = _node_span_and_text(face, nodes[3])
        blocked3 = _blocked_residual(residuals, text=text3, span=span3, reason=reason, blockers=gate.blockers)
        high_node = OracleNode(
            node_id=nodes[3].node_id,
            kind="result_table_row",
            text=text3,
            span=span3,
            active_zone="battlefield",
            event=None,
            lowerable=False,
            exact=not blocked3,
            template_id="component-pouch-d20-row-10-20-v1",
            effects=(
                {
                    "op": "p2_b27_component_pouch_table_row",
                    "min": 10,
                    "max": 20,
                    "counter_kind": "component",
                    "counters_added": 2,
                },
            ),
            mechanics=(
                "p2-b27-morph-disguise-component-pouch",
                "cr-706-rolling-a-die",
            ),
            residual_ids=blocked3,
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
                nodes=(mana_node, roll_node, low_node, high_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({COMPONENT_POUCH_NAME}),
        compile_fn=compile_component_pouch_faces,
        required_capabilities=COMPONENT_POUCH_DEPENDENCIES,
    ),
)

__all__ = [
    "COMPONENT_POUCH_CAPABILITY",
    "COMPONENT_POUCH_DEPENDENCIES",
    "COMPONENT_POUCH_NAME",
    "P2_FACE_HANDLERS",
    "compile_component_pouch_faces",
]
