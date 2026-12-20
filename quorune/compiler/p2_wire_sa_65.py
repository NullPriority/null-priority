"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_65.py``.

Wires only the residual nodes of the six Stage A ``sa-65`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Garruk, Apex Predator — node 3 (−8 opponent emblem); keeps nodes 0–2 exact
2. Gluttonous Hellkite — node 0 (cast sacrifice X + ETB counters); keeps node 1 exact
3. Hideous Taskmaster — node 1 (cast threaten/untap/keywords); keeps nodes 0 & 2–4 exact
4. Hourglass of the Lost — nodes 0 (mana + time counter) & 1 (remove X + exile reanimate)
5. Infested Thrinax — node 1 (ETB delayed nontoken death Saprolings); keeps Flash exact
6. Izzet Generatorium — nodes 0 (+1 {E} replacement) & 1 (tap draw if paid/lost >=4 {E})
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_65 import (
    GARRUK_EMBLEM_DEPS,
    GENERATORIUM_DRAW_DEPS,
    GENERATORIUM_REPLACE_DEPS,
    HELLKITE_CAST_DEPS,
    HOURGLASS_MANA_DEPS,
    HOURGLASS_REANIMATE_DEPS,
    TASKMASTER_CAST_DEPS,
    THRINAX_ETB_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

GARRUK_NAME = "Garruk, Apex Predator"
HELLKITE_NAME = "Gluttonous Hellkite"
TASKMASTER_NAME = "Hideous Taskmaster"
HOURGLASS_NAME = "Hourglass of the Lost"
THRINAX_NAME = "Infested Thrinax"
GENERATORIUM_NAME = "Izzet Generatorium"


def compile_garruk_apex_predator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GARRUK_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=3,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-65-garruk-opponent-emblem-v1",
                effects=({"op": "p2_sa_65_garruk_opponent_emblem", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-114-emblems", "cr-306-planeswalkers"),
                capability_deps=GARRUK_EMBLEM_DEPS,
                reason="Garruk, Apex Predator requires an opponent-owned emblem with an attack-pump trigger.",
                startswith="−8: Target opponent gets an emblem with",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=4,
        require_siblings_exact=True,
    )


def compile_gluttonous_hellkite_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=HELLKITE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="stack",
                event="spell.cast",
                template_id="p2-sa-65-gluttonous-hellkite-cast-v1",
                effects=({"op": "p2_sa_65_gluttonous_hellkite_cast", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-601-cast-trigger", "cr-701-17-sacrifice"),
                capability_deps=HELLKITE_CAST_DEPS,
                reason="Gluttonous Hellkite requires a cast trigger tracking actual sacrifices for ETB counters.",
                startswith="When you cast this spell, each player sacrifices X creatures.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_hideous_taskmaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=TASKMASTER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="stack",
                event="spell.cast",
                template_id="p2-sa-65-hideous-taskmaster-cast-v1",
                effects=({"op": "p2_sa_65_hideous_taskmaster_cast", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-601-cast-trigger", "cr-701-26-untap", "cr-702-86-annihilator"),
                capability_deps=TASKMASTER_CAST_DEPS,
                reason="Hideous Taskmaster requires a cast trigger granting temporary control, untap, and keywords.",
                startswith="When you cast this spell, for each opponent, gain control of up to one",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=5,
        require_siblings_exact=True,
    )


def compile_hourglass_of_the_lost_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=HOURGLASS_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="mana_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-65-hourglass-mana-time-v1",
                effects=({"op": "p2_sa_65_hourglass_mana", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-605-mana-abilities", "cr-122-counters"),
                capability_deps=HOURGLASS_MANA_DEPS,
                reason="Hourglass of the Lost requires adding {W} and placing a time counter as a mana ability.",
                startswith="{T}: Add {W}. Put a time counter on this artifact.",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-65-hourglass-reanimate-mv-x-v1",
                effects=({"op": "p2_sa_65_hourglass_reanimate", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-202-3e-x-mana-value", "cr-602-activated-abilities"),
                capability_deps=HOURGLASS_REANIMATE_DEPS,
                reason="Hourglass of the Lost requires removing X time counters and exiling self to reanimate MV X permanents.",
                startswith="{T}, Remove X time counters from this artifact and exile it:",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_infested_thrinax_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=THRINAX_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                template_id="p2-sa-65-infested-thrinax-etb-v1",
                effects=({"op": "p2_sa_65_infested_thrinax_etb", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-603-7-delayed-triggers", "cr-608-2h-lki"),
                capability_deps=THRINAX_ETB_DEPS,
                reason="Infested Thrinax requires a delayed end-of-turn death trigger using LKI power for Saproling tokens.",
                startswith="When this creature enters, until end of turn, whenever a nontoken creature",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_izzet_generatorium_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GENERATORIUM_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="replacement_effect",
                active_zone="battlefield",
                event="replace",
                template_id="p2-sa-65-izzet-generatorium-replace-v1",
                effects=({"op": "p2_sa_65_izzet_generatorium_replace", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-107-14-energy", "cr-614-replacement-effects"),
                capability_deps=GENERATORIUM_REPLACE_DEPS,
                reason="Izzet Generatorium requires an additive +1 {E} replacement effect.",
                startswith="If you would get one or more {E}",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-65-izzet-generatorium-draw-v1",
                effects=({"op": "p2_sa_65_izzet_generatorium_draw", "p2_sa_65_version": 1},),
                mechanics=("p2-sa-65", "cr-107-14-energy", "cr-602-activated-abilities"),
                capability_deps=GENERATORIUM_DRAW_DEPS,
                reason="Izzet Generatorium requires tracking {E} paid or lost this turn to gate card draw.",
                startswith="{T}: Draw a card. Activate only if you've paid or lost four or more {E}",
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
        face_names=frozenset({GARRUK_NAME}),
        compile_fn=compile_garruk_apex_predator_faces,
        required_capabilities=GARRUK_EMBLEM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HELLKITE_NAME}),
        compile_fn=compile_gluttonous_hellkite_faces,
        required_capabilities=HELLKITE_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({TASKMASTER_NAME}),
        compile_fn=compile_hideous_taskmaster_faces,
        required_capabilities=TASKMASTER_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HOURGLASS_NAME}),
        compile_fn=compile_hourglass_of_the_lost_faces,
        required_capabilities=tuple(dict.fromkeys((*HOURGLASS_MANA_DEPS, *HOURGLASS_REANIMATE_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({THRINAX_NAME}),
        compile_fn=compile_infested_thrinax_faces,
        required_capabilities=THRINAX_ETB_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GENERATORIUM_NAME}),
        compile_fn=compile_izzet_generatorium_faces,
        required_capabilities=tuple(dict.fromkeys((*GENERATORIUM_REPLACE_DEPS, *GENERATORIUM_DRAW_DEPS))),
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_garruk_apex_predator_faces",
    "compile_gluttonous_hellkite_faces",
    "compile_hideous_taskmaster_faces",
    "compile_hourglass_of_the_lost_faces",
    "compile_infested_thrinax_faces",
    "compile_izzet_generatorium_faces",
]
