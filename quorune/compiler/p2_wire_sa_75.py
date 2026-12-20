"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_75.py``.

Already-exact cards skipped (NOT registered):
- ``Yuma, Proud Protector`` (all 3 nodes already exact, 0 residuals)
- ``Acquired Mutation`` (all 3 nodes already exact, 0 residuals)

Wires only the residual nodes of the remaining four Stage A ``sa-75`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node completely untouched:

1. Agility Bobblehead — node 1 (activated haste + evasion for up to X Bobbleheads);
   keeps node 0 mana ability exact.
2. Aradesh, the Founder — node 2 (enlisted attack trigger for double strike + draw);
   keeps nodes 0 and 1 (Enlist) exact.
3. Arcade Gannon — node 1 (once-per-turn graveyard cast permission with quest counters);
   keeps node 0 loot + quest counter activated ability exact.
4. Assaultron Dominator — node 1 (artifact creature attack trigger may pay {E});
   keeps node 0 ETB energy trigger exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_75 import (
    AGILITY_BOBBLEHEAD_DEPS,
    ARADESH_ENLIST_TRIGGER_DEPS,
    ARCADE_GANNON_CAST_DEPS,
    ASSAULTRON_DOMINATOR_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

AGILITY_BOBBLEHEAD_NAME = "Agility Bobblehead"
ARADESH_NAME = "Aradesh, the Founder"
ARCADE_GANNON_NAME = "Arcade Gannon"
ASSAULTRON_DOMINATOR_NAME = "Assaultron Dominator"


def compile_agility_bobblehead_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=AGILITY_BOBBLEHEAD_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-75-agility-bobblehead-evasion-v1",
                effects=({"op": "p2_sa_75_agility_bobblehead_evasion", "p2_sa_75_version": 1},),
                mechanics=("p2-sa-75", "cr-602-2b-targets-at-activation", "cr-509-1b-haste-evasion"),
                capability_deps=AGILITY_BOBBLEHEAD_DEPS,
                reason="Agility Bobblehead targets up to X creatures you control based on Bobblehead count at activation and grants haste plus haste-only blocking evasion.",
                startswith="{3}, {T}: Up to X target creatures you control each gain haste",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_aradesh_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ARADESH_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-75-aradesh-enlist-trigger-v1",
                effects=({"op": "p2_sa_75_aradesh_enlist_trigger", "p2_sa_75_version": 1},),
                mechanics=("p2-sa-75", "cr-603-4-intervening-if", "cr-702-154a-enlist"),
                capability_deps=ARADESH_ENLIST_TRIGGER_DEPS,
                reason="Aradesh, the Founder uses an intervening-if attack trigger for creatures that enlisted this combat, granting double strike and drawing a card at power 4+.",
                startswith="Whenever a creature you control attacks, if it enlisted a creature this combat",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_arcade_gannon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ARCADE_GANNON_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-75-arcade-gannon-graveyard-cast-v1",
                effects=({"op": "p2_sa_75_arcade_gannon_graveyard_cast", "p2_sa_75_version": 1},),
                mechanics=("p2-sa-75", "cr-601-3-cast-permission", "cr-604-2-static-ability"),
                capability_deps=ARCADE_GANNON_CAST_DEPS,
                reason="Arcade Gannon grants a once-per-turn permission to cast an artifact or Human spell from your graveyard with mana value at most its quest counters.",
                startswith="For Auld Lang Syne — Once during each of your turns",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_assaultron_dominator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ASSAULTRON_DOMINATOR_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-75-assaultron-dominator-attack-v1",
                effects=({"op": "p2_sa_75_assaultron_dominator_attack", "p2_sa_75_version": 1},),
                mechanics=("p2-sa-75", "cr-118-12-if-you-do", "cr-122-1b-keyword-counter"),
                capability_deps=ASSAULTRON_DOMINATOR_DEPS,
                reason="Assaultron Dominator triggers for each attacking artifact creature you control with an optional {E} payment to place a choice of +1/+1, first strike, or trample counter.",
                startswith="Whenever an artifact creature you control attacks, you may pay {E}",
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
        face_names=frozenset({AGILITY_BOBBLEHEAD_NAME}),
        compile_fn=compile_agility_bobblehead_faces,
        required_capabilities=AGILITY_BOBBLEHEAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARADESH_NAME}),
        compile_fn=compile_aradesh_faces,
        required_capabilities=ARADESH_ENLIST_TRIGGER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARCADE_GANNON_NAME}),
        compile_fn=compile_arcade_gannon_faces,
        required_capabilities=ARCADE_GANNON_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ASSAULTRON_DOMINATOR_NAME}),
        compile_fn=compile_assaultron_dominator_faces,
        required_capabilities=ASSAULTRON_DOMINATOR_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_agility_bobblehead_faces",
    "compile_aradesh_faces",
    "compile_arcade_gannon_faces",
    "compile_assaultron_dominator_faces",
]
