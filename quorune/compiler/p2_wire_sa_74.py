"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_74.py``.

Wires only the residual nodes of the six Stage A ``sa-74`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Smirking Spelljacker — nodes 2 (ETB exile spell) and 3 (attack intervening-if free-cast);
   keeps Flash and Flying exact
2. Vengeful Regrowth — node 0 (return up to 3 lands tapped + create Plant Warriors);
   keeps Flashback exact
3. Vihaan, Goldwaker — node 1 (beginning of combat animate Treasures);
   keeps outlaw vigilance/haste static exact
4. Void Attendant — node 1 (process exiled opponent card -> Eldrazi Scion);
   keeps Devoid exact
5. We Ride at Dawn — node 1 (commander attacks -> Mercenary token);
   keeps legendary creature convoke static exact
6. Winding Way — node 0 (choose creature/land, reveal top 4, hand/graveyard)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_74 import (
    SMIRKING_SPELLJACKER_ATTACK_DEPS,
    SMIRKING_SPELLJACKER_ETB_DEPS,
    VENGEFUL_REGROWTH_DEPS,
    VIHAAN_GOLDWAKER_DEPS,
    VOID_ATTENDANT_DEPS,
    WE_RIDE_AT_DAWN_DEPS,
    WINDING_WAY_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

SMIRKING_SPELLJACKER_NAME = "Smirking Spelljacker"
VENGEFUL_REGROWTH_NAME = "Vengeful Regrowth"
VIHAAN_GOLDWAKER_NAME = "Vihaan, Goldwaker"
VOID_ATTENDANT_NAME = "Void Attendant"
WE_RIDE_AT_DAWN_NAME = "We Ride at Dawn"
WINDING_WAY_NAME = "Winding Way"


def compile_smirking_spelljacker_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SMIRKING_SPELLJACKER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-74-smirking-spelljacker-etb-v1",
                effects=({"op": "p2_sa_74_smirking_spelljacker_etb", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-406-5-exile-linked", "cr-607-2a-linked-abilities"),
                capability_deps=SMIRKING_SPELLJACKER_ETB_DEPS,
                reason="Smirking Spelljacker exiles target opponent spell on ETB and links it to this source.",
                startswith="When this creature enters, exile target spell an opponent controls",
            ),
            NodeWireSpec(
                node_index=3,
                kind="triggered_ability",
                active_zone="battlefield",
                event="combat.attack.self",
                event_condition={"field": "attacker", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-74-smirking-spelljacker-attack-v1",
                effects=({"op": "p2_sa_74_smirking_spelljacker_attack", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-603-4-intervening-if", "cr-118-9-without-paying-mana-cost"),
                capability_deps=SMIRKING_SPELLJACKER_ATTACK_DEPS,
                reason="Smirking Spelljacker lets you cast the linked exiled card without paying its mana cost when it attacks.",
                startswith="Whenever this creature attacks, if a card is exiled with it",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=4,
        require_siblings_exact=True,
    )


def compile_vengeful_regrowth_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=VENGEFUL_REGROWTH_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-74-vengeful-regrowth-v1",
                effects=({"op": "p2_sa_74_vengeful_regrowth", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-608-2b-illegal-targets", "cr-111-1-tokens"),
                capability_deps=VENGEFUL_REGROWTH_DEPS,
                reason="Vengeful Regrowth returns up to three target land cards tapped and creates that many Plant Warrior tokens.",
                startswith="Return up to three target land cards from your graveyard to the battlefield tapped",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_vihaan_goldwaker_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=VIHAAN_GOLDWAKER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="step.begin",
                event_condition={"field": "step", "op": "eq", "value": "beginning_of_combat"},
                template_id="p2-sa-74-vihaan-goldwaker-combat-v1",
                effects=({"op": "p2_sa_74_vihaan_goldwaker_combat", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-613-1d-type-change", "cr-613-4b-base-pt", "cr-700-12-outlaw"),
                capability_deps=VIHAAN_GOLDWAKER_DEPS,
                reason="Vihaan, Goldwaker optionally animates your Treasures into 3/3 Construct Assassin artifact creatures until end of turn.",
                startswith="At the beginning of combat on your turn, you may have Treasures you control",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_void_attendant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=VOID_ATTENDANT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-74-void-attendant-activate-v1",
                effects=({"op": "p2_sa_74_void_attendant_activate", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-602-2b-pay-cost", "cr-406-3-face-down-exile", "cr-605-1a-mana-ability"),
                capability_deps=VOID_ATTENDANT_DEPS,
                reason="Void Attendant processes an opponent-owned exiled card as part of its activation cost to create an Eldrazi Scion token.",
                startswith="{1}{G}, Put a card an opponent owns from exile into that player's graveyard",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_we_ride_at_dawn_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=WE_RIDE_AT_DAWN_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="combat.attack.commander",
                event_condition={"field": "commander_owner", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-74-we-ride-at-dawn-trigger-v1",
                effects=({"op": "p2_sa_74_we_ride_at_dawn_trigger", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-903-3-commander-ownership", "cr-602-5d-sorcery-speed"),
                capability_deps=WE_RIDE_AT_DAWN_DEPS,
                reason="We Ride at Dawn creates a 1/1 red Mercenary token whenever your commander attacks.",
                startswith="Whenever your commander attacks, create a 1/1 red Mercenary creature token",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_winding_way_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=WINDING_WAY_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-74-winding-way-v1",
                effects=({"op": "p2_sa_74_winding_way", "p2_sa_74_version": 1},),
                mechanics=("p2-sa-74", "cr-701-20a-reveal", "cr-701-20b-revealed-order"),
                capability_deps=WINDING_WAY_DEPS,
                reason="Winding Way chooses creature or land, reveals the top four cards, puts matches in hand and the rest in graveyard.",
                startswith="Choose creature or land. Reveal the top four cards of your library",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({SMIRKING_SPELLJACKER_NAME}),
        compile_fn=compile_smirking_spelljacker_faces,
        required_capabilities=SMIRKING_SPELLJACKER_ETB_DEPS + SMIRKING_SPELLJACKER_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({VENGEFUL_REGROWTH_NAME}),
        compile_fn=compile_vengeful_regrowth_faces,
        required_capabilities=VENGEFUL_REGROWTH_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({VIHAAN_GOLDWAKER_NAME}),
        compile_fn=compile_vihaan_goldwaker_faces,
        required_capabilities=VIHAAN_GOLDWAKER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({VOID_ATTENDANT_NAME}),
        compile_fn=compile_void_attendant_faces,
        required_capabilities=VOID_ATTENDANT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WE_RIDE_AT_DAWN_NAME}),
        compile_fn=compile_we_ride_at_dawn_faces,
        required_capabilities=WE_RIDE_AT_DAWN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WINDING_WAY_NAME}),
        compile_fn=compile_winding_way_faces,
        required_capabilities=WINDING_WAY_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_smirking_spelljacker_faces",
    "compile_vengeful_regrowth_faces",
    "compile_vihaan_goldwaker_faces",
    "compile_void_attendant_faces",
    "compile_we_ride_at_dawn_faces",
    "compile_winding_way_faces",
]
