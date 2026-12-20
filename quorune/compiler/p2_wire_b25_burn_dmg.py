"""P2 auto-discovered face handler for ``Theater of Horrors`` (``p2-b25-burn-dmg``).

All 5 purely declarative handlers in ``p2-b25-burn-dmg`` (Wildfire Devils, Bitter Feud,
Enchanter's Bane, Everlasting Torment, Flameblast Dragon) moved to
``quorune/compiler/p2_wire_specs/sb_1.json``. Only ``Theater of Horrors`` remains here
because it intentionally overrides its first two already-exact base-compiler nodes.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line

THEATER_OF_HORRORS_NAME = "Theater of Horrors"
THEATER_OF_HORRORS_ORACLE_ID = "b391a4ce-52ce-4a8c-bbe5-6053951ee1d4"
THEATER_OF_HORRORS_CAPABILITY = "zone.exile.upkeep_top_play_if_opponent_lost_life"

THEATER_UPKEEP_TEMPLATE_ID = "theater-of-horrors-upkeep-exile-top-v1"
THEATER_PLAY_TEMPLATE_ID = "theater-of-horrors-play-if-opponent-lost-life-v1"
THEATER_OF_HORRORS_DEPENDENCIES: tuple[str, ...] = (THEATER_OF_HORRORS_CAPABILITY,)

_THEATER_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "upkeep"},
        node_index=0,
        exact_material="At the beginning of your upkeep, exile the top card of your library.",
        template_id=THEATER_UPKEEP_TEMPLATE_ID,
        effects=({"op": "theater_of_horrors_upkeep_exile_top", "version": 1},),
        mechanics=("theater-of-horrors-upkeep-exile", "cr-603-handling-triggered-abilities"),
        capability_deps=THEATER_OF_HORRORS_DEPENDENCIES,
        reason=(
            "Theater of Horrors requires upkeep top-card exile linked to conditional "
            "play permission when an opponent lost life this turn."
        ),
    ),
    NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        node_index=1,
        exact_material=(
            "During your turn, if an opponent lost life this turn, you may play lands "
            "and cast spells from among cards exiled with this enchantment."
        ),
        template_id=THEATER_PLAY_TEMPLATE_ID,
        effects=({"op": "theater_of_horrors_play_from_exile", "version": 1},),
        mechanics=(
            "theater-of-horrors-play-permission",
            "cr-601-casting-spells",
            "cr-305-playing-lands",
        ),
        capability_deps=THEATER_OF_HORRORS_DEPENDENCIES,
        reason=(
            "Theater of Horrors requires turn-scoped opponent life-loss tracking "
            "(persisting if the opponent leaves the game) and normal-timing play from exile."
        ),
    ),
)


def compile_theater_of_horrors_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    # Preserve native exact lowerable linked-exile-play nodes for Theater of Horrors
    # so live upkeep exile and gated play/cast continue working end to end.
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != THEATER_OF_HORRORS_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if all(face.nodes[idx].exact and face.nodes[idx].lowerable for idx in (0, 1)):
            updated.append(face)
            continue
        if capability_registry is not None:
            from dataclasses import replace as _replace
            from ..rules.linked_exile_play import LINKED_EXILE_PLAY_CAPABILITY

            native_gate = explicit_capabilities_gate(
                (LINKED_EXILE_PLAY_CAPABILITY,),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            if native_gate.blockers:
                residuals_fb = list(face.residuals)
                node0 = face.nodes[0]
                span0 = SourceSpan(node0.span.start, node0.span.end, node0.span.line)
                rid = append_residual(
                    residuals_fb,
                    kind="dependency_contract",
                    text=face.oracle_text[span0.start : span0.end],
                    span=span0,
                    reason=_THEATER_SPECS[0].reason,
                    blockers=native_gate.blockers,
                )
                updated.append(
                    OracleFaceIR(
                        face_id=face.face_id,
                        face_name=face.face_name,
                        oracle_text=face.oracle_text,
                        nodes=(
                            _replace(
                                node0,
                                exact=False,
                                lowerable=False,
                                residual_ids=(*node0.residual_ids, rid),
                                capability_dependencies=native_gate.capabilities,
                            ),
                            face.nodes[1],
                            face.nodes[2],
                        ),
                        residuals=tuple(residuals_fb),
                    )
                )
                continue
        if any(
            normalize_line(material_line_for(face.nodes[idx].text))
            != normalize_line(material_line_for(spec.exact_material or ""))
            for idx, spec in enumerate(_THEATER_SPECS)
        ):
            updated.append(face)
            continue
        removed_ids = {
            rid
            for idx in (0, 1)
            for rid in face.nodes[idx].residual_ids
        }
        residuals: list[Any] = [r for r in face.residuals if r.residual_id not in removed_ids]
        wired: list[OracleNode] = []
        for idx, spec in enumerate(_THEATER_SPECS):
            node = face.nodes[idx]
            gate = explicit_capabilities_gate(
                spec.capability_deps,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start : span.end]
            blocked = (
                (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec.reason,
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            wired.append(
                OracleNode(
                    node_id=node.node_id,
                    kind=spec.kind,
                    text=text,
                    span=span,
                    active_zone=spec.active_zone,
                    event=spec.event,
                    event_condition=dict(spec.event_condition) if spec.event_condition is not None else None,
                    lowerable=spec.lowerable,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=tuple(dict(e) for e in spec.effects),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired[0], wired[1], face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({THEATER_OF_HORRORS_NAME}),
        compile_fn=compile_theater_of_horrors_faces,
        required_capabilities=THEATER_OF_HORRORS_DEPENDENCIES,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "THEATER_OF_HORRORS_CAPABILITY",
    "THEATER_OF_HORRORS_DEPENDENCIES",
    "THEATER_OF_HORRORS_NAME",
    "THEATER_OF_HORRORS_ORACLE_ID",
    "THEATER_PLAY_TEMPLATE_ID",
    "THEATER_UPKEEP_TEMPLATE_ID",
    "compile_theater_of_horrors_faces",
]
