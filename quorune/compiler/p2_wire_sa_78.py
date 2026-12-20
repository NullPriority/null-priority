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
from typing import Any

from ..rules.p2_sa_78 import (
    CRAIG_BOONE_ATTACK_DEPS,
    CURIE_COPY_DEPS,
    CURIE_DRAW_DEPS,
    DESDEMONA_ESCAPE_DEPS,
    DIAMOND_CITY_MOVE_DEPS,
    DOGMEAT_ETB_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

CRAIG_BOONE_NAME = "Craig Boone, Novac Guard"
CURIE_NAME = "Curie, Emergent Intelligence"
DESDEMONA_NAME = "Desdemona, Freedom's Edge"
DIAMOND_CITY_NAME = "Diamond City"
DOGMEAT_NAME = "Dogmeat, Ever Loyal"


def compile_craig_boone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=CRAIG_BOONE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="player.attacks",
                template_id="p2-sa-78-craig-boone-attack-reflexive-v1",
                effects=({"op": "p2_sa_78_craig_boone_attack", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-603-12-reflexive-trigger", "cr-122-counters"),
                capability_deps=CRAIG_BOONE_ATTACK_DEPS,
                reason="Craig Boone puts two quest counters on attack with 2+ creatures and triggers reflexive punisher damage.",
                startswith="One for My Baby — Whenever you attack with two or more creatures,",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_curie_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=CURIE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                template_id="p2-sa-78-curie-combat-damage-draw-v1",
                effects=({"op": "p2_sa_78_curie_draw", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-208-1-base-power", "cr-603-2-triggered"),
                capability_deps=CURIE_DRAW_DEPS,
                reason="Curie draws cards equal to its base power on combat damage to a player.",
                startswith="Whenever Curie deals combat damage to a player, draw cards equal to its base power.",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event=None,
                template_id="p2-sa-78-curie-become-copy-v1",
                effects=({"op": "p2_sa_78_curie_copy", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-707-2-copy", "cr-602-2-activated"),
                capability_deps=CURIE_COPY_DEPS,
                reason="Curie exiles another nontoken artifact creature you control to become a copy with the draw trigger.",
                startswith="{1}{U}, Exile another nontoken artifact creature you control:",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_desdemona_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DESDEMONA_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                template_id="p2-sa-78-desdemona-grant-escape-v1",
                effects=({"op": "p2_sa_78_desdemona_escape", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-702-138-escape", "cr-603-2-triggered"),
                capability_deps=DESDEMONA_ESCAPE_DEPS,
                reason="Desdemona grants escape until end of turn to a target artifact or MV<=3 creature card in your graveyard.",
                startswith="Whenever Desdemona attacks, target creature card in your graveyard",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_diamond_city_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DIAMOND_CITY_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="activated_ability",
                active_zone="battlefield",
                event=None,
                template_id="p2-sa-78-diamond-city-move-shield-v1",
                effects=({"op": "p2_sa_78_diamond_city_move", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-122-5-move-counter", "cr-602-5b-restriction"),
                capability_deps=DIAMOND_CITY_MOVE_DEPS,
                reason="Diamond City moves a shield counter onto target creature if two or more creatures entered under your control this turn.",
                startswith="{T}: Move a shield counter from this land onto target creature.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_dogmeat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DOGMEAT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="zone.enter.self",
                template_id="p2-sa-78-dogmeat-etb-mill-return-v1",
                effects=({"op": "p2_sa_78_dogmeat_etb", "p2_sa_78_version": 1},),
                mechanics=("p2-sa-78", "cr-701-13-mill", "cr-603-2-triggered"),
                capability_deps=DOGMEAT_ETB_DEPS,
                reason="Dogmeat mills five cards on ETB, then returns an Aura or Equipment card from your graveyard to your hand.",
                startswith="When Dogmeat enters, mill five cards,",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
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
