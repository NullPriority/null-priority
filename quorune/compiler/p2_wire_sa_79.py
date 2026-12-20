"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_79.py``.

Wires only the residual nodes of the six Stage A ``sa-79`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. ED-E, Lonesome Eyebot — nodes 1, 2 (attack trigger & sac-draw); keeps Flying exact
2. Endurance Bobblehead — node 1 (sorcery-speed up-to-X indestructible); keeps mana ability exact
3. Expert-Level Safe — nodes 0, 1 (ETB face-down exile & secret-choice unlock)
4. Gary Clone — node 2 (attack pump for creatures named Gary Clone); keeps Squad {2} exact
5. Glowing One — nodes 1, 2 (combat rad counters & mill nonland life); keeps Deathtouch exact
6. Gunner Conscript — nodes 2, 3 (dies enchanted/equipped Junk); keeps Trample & static pump exact
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_79 import (
    EDE_LONESOME_EYEBOT_DEPS,
    ENDURANCE_BOBBLEHEAD_DEPS,
    EXPERT_LEVEL_SAFE_DEPS,
    GARY_CLONE_DEPS,
    GLOWING_ONE_DEPS,
    GUNNER_CONSCRIPT_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

EDE_LONESOME_EYEBOT_NAME = "ED-E, Lonesome Eyebot"
ENDURANCE_BOBBLEHEAD_NAME = "Endurance Bobblehead"
EXPERT_LEVEL_SAFE_NAME = "Expert-Level Safe"
GARY_CLONE_NAME = "Gary Clone"
GLOWING_ONE_NAME = "Glowing One"
GUNNER_CONSCRIPT_NAME = "Gunner Conscript"


def compile_ede_lonesome_eyebot_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=EDE_LONESOME_EYEBOT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="player.attack",
                event_condition={"field": "attacker", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-79-ede-lonesome-eyebot-attack-v1",
                effects=({"op": "p2_sa_79_ede_my_love", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-603-4-intervening-if", "quest-counter"),
                capability_deps=EDE_LONESOME_EYEBOT_DEPS,
                reason="ED-E My Love uses an intervening-if check comparing attacking creatures to quest counters.",
                startswith="ED-E My Love — Whenever you attack",
            ),
            NodeWireSpec(
                node_index=2,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-79-ede-lonesome-eyebot-sac-draw-v1",
                effects=({"op": "p2_sa_79_ede_sacrifice_draw", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-121-1-draw", "quest-counter"),
                capability_deps=EDE_LONESOME_EYEBOT_DEPS,
                reason="ED-E's activated sacrifice ability draws one card plus one for each quest counter on it.",
                startswith="{2}, Sacrifice ED-E: Draw a card",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_endurance_bobblehead_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ENDURANCE_BOBBLEHEAD_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-79-endurance-bobblehead-pump-v1",
                effects=({"op": "p2_sa_79_endurance_bobblehead_pump", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-602-5d-sorcery-speed", "cr-702-12a-indestructible"),
                capability_deps=ENDURANCE_BOBBLEHEAD_DEPS,
                reason="Endurance Bobblehead locks X to Bobbleheads controlled at activation and grants +1/+0 and indestructible.",
                startswith="{3}, {T}: Up to X target creatures you control",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_expert_level_safe_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=EXPERT_LEVEL_SAFE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-79-expert-level-safe-etb-v1",
                effects=({"op": "p2_sa_79_expert_level_safe_etb", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-406-3-face-down-exile", "cr-607-2a-linked-abilities"),
                capability_deps=EXPERT_LEVEL_SAFE_DEPS,
                reason="Expert-Level Safe exiles top two cards face down linked to this instance.",
                startswith="When this artifact enters, exile the top two cards",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-79-expert-level-safe-unlock-v1",
                effects=({"op": "p2_sa_79_expert_level_safe_unlock", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-607-2a-linked-abilities", "secret-choice-reveal"),
                capability_deps=EXPERT_LEVEL_SAFE_DEPS,
                reason="Expert-Level Safe compares simultaneous secret choices of 1, 2, or 3.",
                startswith="{1}, {T}: You and target opponent each secretly choose",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_gary_clone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GARY_CLONE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition={"field": "attacker", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-79-gary-clone-attack-v1",
                effects=({"op": "p2_sa_79_gary_clone_attack", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-508-3a-attack-trigger", "cr-613-4c-pt-modify"),
                capability_deps=GARY_CLONE_DEPS,
                reason="Gary Clone grants +1/+0 until end of turn to each creature you control named Gary Clone when it attacks.",
                startswith="Whenever this creature attacks, each creature you control named Gary Clone",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_glowing_one_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GLOWING_ONE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-79-glowing-one-combat-rad-v1",
                effects=({"op": "p2_sa_79_glowing_one_combat_rad", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-729-1-rad-counters", "cr-510-3a-combat-damage"),
                capability_deps=GLOWING_ONE_DEPS,
                reason="Glowing One gives a damaged player four rad counters.",
                startswith="Whenever this creature deals combat damage to a player, they get four rad counters",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="library.mill.nonland",
                template_id="p2-sa-79-glowing-one-mill-life-v1",
                effects=({"op": "p2_sa_79_glowing_one_mill_life", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-701-17a-mill", "cr-119-3-gain-life"),
                capability_deps=GLOWING_ONE_DEPS,
                reason="Glowing One triggers once for each nonland card milled by any player to gain 1 life.",
                startswith="Whenever a player mills a nonland card, you gain 1 life",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_gunner_conscript_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=GUNNER_CONSCRIPT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.dies.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-79-gunner-conscript-dies-enchanted-v1",
                effects=({"op": "p2_sa_79_gunner_conscript_dies_enchanted", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-603-10a-look-back-trigger", "cr-111-10a-junk-token"),
                capability_deps=GUNNER_CONSCRIPT_DEPS,
                reason="Gunner Conscript creates a Junk token when it dies if it was enchanted.",
                startswith="When this creature dies, if it was enchanted, create a Junk token",
            ),
            NodeWireSpec(
                node_index=3,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.dies.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-79-gunner-conscript-dies-equipped-v1",
                effects=({"op": "p2_sa_79_gunner_conscript_dies_equipped", "p2_sa_79_version": 1},),
                mechanics=("p2-sa-79", "cr-603-10a-look-back-trigger", "cr-111-10a-junk-token"),
                capability_deps=GUNNER_CONSCRIPT_DEPS,
                reason="Gunner Conscript creates a Junk token when it dies if it was equipped.",
                startswith="When this creature dies, if it was equipped, create a Junk token",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=4,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({EDE_LONESOME_EYEBOT_NAME}),
        compile_fn=compile_ede_lonesome_eyebot_faces,
        required_capabilities=EDE_LONESOME_EYEBOT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ENDURANCE_BOBBLEHEAD_NAME}),
        compile_fn=compile_endurance_bobblehead_faces,
        required_capabilities=ENDURANCE_BOBBLEHEAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({EXPERT_LEVEL_SAFE_NAME}),
        compile_fn=compile_expert_level_safe_faces,
        required_capabilities=EXPERT_LEVEL_SAFE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GARY_CLONE_NAME}),
        compile_fn=compile_gary_clone_faces,
        required_capabilities=GARY_CLONE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GLOWING_ONE_NAME}),
        compile_fn=compile_glowing_one_faces,
        required_capabilities=GLOWING_ONE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GUNNER_CONSCRIPT_NAME}),
        compile_fn=compile_gunner_conscript_faces,
        required_capabilities=GUNNER_CONSCRIPT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_ede_lonesome_eyebot_faces",
    "compile_endurance_bobblehead_faces",
    "compile_expert_level_safe_faces",
    "compile_gary_clone_faces",
    "compile_glowing_one_faces",
    "compile_gunner_conscript_faces",
]
