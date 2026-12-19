"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_78.py``.

Wires only the residual nodes of the five non-exact Stage A ``sa-78`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node (and ``Duchess, Wayward Tavernkeep``, which is already
exact on both nodes) completely untouched:

1. Craig Boone, Novac Guard — node 1 (attack 2+ quest counters + reflexive damage); keeps node 0 exact
2. Curie, Emergent Intelligence — nodes 0 (combat damage draw base power) & 1 (exile artifact creature copy)
3. Desdemona, Freedom's Edge — node 1 (attack grant escape to graveyard creature); keeps node 0 exact
4. Diamond City — node 2 (tap move shield counter if 2+ creatures entered); keeps nodes 0 & 1 exact
5. Dogmeat, Ever Loyal — node 0 (ETB mill 5 + return Aura/Equipment); keeps node 1 exact
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_78 import (
    CRAIG_BOONE_ATTACK_DEPS,
    CURIE_COPY_DEPS,
    CURIE_DRAW_DEPS,
    DESDEMONA_ESCAPE_DEPS,
    DIAMOND_CITY_MOVE_DEPS,
    DOGMEAT_ETB_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

CRAIG_BOONE_NAME = "Craig Boone, Novac Guard"
CURIE_NAME = "Curie, Emergent Intelligence"
DESDEMONA_NAME = "Desdemona, Freedom's Edge"
DIAMOND_CITY_NAME = "Diamond City"
DOGMEAT_NAME = "Dogmeat, Ever Loyal"


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, _NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if any(nodes[i].residual_ids for i in range(expected_node_count) if i not in specs_by_index):
            updated.append(face)
            continue
        matched = True
        for idx, spec in specs_by_index.items():
            line = _norm(material_line_for(nodes[idx].text))
            if spec.expected_prefix and not line.startswith(_norm(spec.expected_prefix)):
                matched = False
                break
        if not matched:
            updated.append(face)
            continue

        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = specs_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
            gate = explicit_capabilities_gate(
                spec.dependencies,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start:span.end]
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
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind=spec.kind,
                    text=text,
                    span=span,
                    active_zone=spec.active_zone,
                    event=spec.event,
                    event_condition=spec.event_condition,
                    lowerable=False,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=(dict(spec.effect),),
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
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_craig_boone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    attack_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.attacks",
        template_id="p2-sa-78-craig-boone-attack-reflexive-v1",
        effect={"op": "p2_sa_78_craig_boone_attack", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-603-12-reflexive-trigger", "cr-122-counters"),
        dependencies=CRAIG_BOONE_ATTACK_DEPS,
        reason="Craig Boone puts two quest counters on attack with 2+ creatures and triggers reflexive punisher damage.",
        expected_prefix="One for My Baby — Whenever you attack with two or more creatures,",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CRAIG_BOONE_NAME,
        expected_node_count=2,
        specs_by_index={1: attack_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_curie_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    draw_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-78-curie-combat-damage-draw-v1",
        effect={"op": "p2_sa_78_curie_draw", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-208-1-base-power", "cr-603-2-triggered"),
        dependencies=CURIE_DRAW_DEPS,
        reason="Curie draws cards equal to its base power on combat damage to a player.",
        expected_prefix="Whenever Curie deals combat damage to a player, draw cards equal to its base power.",
    )
    copy_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-78-curie-become-copy-v1",
        effect={"op": "p2_sa_78_curie_copy", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-707-2-copy", "cr-602-2-activated"),
        dependencies=CURIE_COPY_DEPS,
        reason="Curie exiles another nontoken artifact creature you control to become a copy with the draw trigger.",
        expected_prefix="{1}{U}, Exile another nontoken artifact creature you control:",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CURIE_NAME,
        expected_node_count=2,
        specs_by_index={0: draw_spec, 1: copy_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_desdemona_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    escape_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-78-desdemona-grant-escape-v1",
        effect={"op": "p2_sa_78_desdemona_escape", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-702-138-escape", "cr-603-2-triggered"),
        dependencies=DESDEMONA_ESCAPE_DEPS,
        reason="Desdemona grants escape until end of turn to a target artifact or MV<=3 creature card in your graveyard.",
        expected_prefix="Whenever Desdemona attacks, target creature card in your graveyard",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DESDEMONA_NAME,
        expected_node_count=2,
        specs_by_index={1: escape_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_diamond_city_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    move_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-78-diamond-city-move-shield-v1",
        effect={"op": "p2_sa_78_diamond_city_move", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-122-5-move-counter", "cr-602-5b-restriction"),
        dependencies=DIAMOND_CITY_MOVE_DEPS,
        reason="Diamond City moves a shield counter onto target creature if two or more creatures entered under your control this turn.",
        expected_prefix="{T}: Move a shield counter from this land onto target creature.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DIAMOND_CITY_NAME,
        expected_node_count=3,
        specs_by_index={2: move_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dogmeat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    etb_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter.self",
        template_id="p2-sa-78-dogmeat-etb-mill-return-v1",
        effect={"op": "p2_sa_78_dogmeat_etb", "p2_sa_78_version": 1},
        mechanics=("p2-sa-78", "cr-701-13-mill", "cr-603-2-triggered"),
        dependencies=DOGMEAT_ETB_DEPS,
        reason="Dogmeat mills five cards on ETB, then returns an Aura or Equipment card from your graveyard to your hand.",
        expected_prefix="When Dogmeat enters, mill five cards,",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DOGMEAT_NAME,
        expected_node_count=2,
        specs_by_index={0: etb_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({CRAIG_BOONE_NAME}),
        compile_fn=compile_craig_boone_faces,
        required_capabilities=CRAIG_BOONE_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CURIE_NAME}),
        compile_fn=compile_curie_faces,
        required_capabilities=tuple(dict.fromkeys((*CURIE_DRAW_DEPS, *CURIE_COPY_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({DESDEMONA_NAME}),
        compile_fn=compile_desdemona_faces,
        required_capabilities=DESDEMONA_ESCAPE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DIAMOND_CITY_NAME}),
        compile_fn=compile_diamond_city_faces,
        required_capabilities=DIAMOND_CITY_MOVE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DOGMEAT_NAME}),
        compile_fn=compile_dogmeat_faces,
        required_capabilities=DOGMEAT_ETB_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_craig_boone_faces",
    "compile_curie_faces",
    "compile_desdemona_faces",
    "compile_diamond_city_faces",
    "compile_dogmeat_faces",
]
