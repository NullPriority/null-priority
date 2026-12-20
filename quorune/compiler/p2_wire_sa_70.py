"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_70.py``.

Wires only the residual nodes of the six Stage A ``sa-70`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Aetherborn Marauder — node 1 (ETB move +1/+1 counters); keeps Flying, lifelink exact
2. Arcane Bombardment — node 0 (first instant/sorcery exile random, copy, free-cast)
3. Back in Town — node 0 (return X target outlaw creature cards)
4. Bladegriff Prototype — node 1 (combat damage opponent-chosen destroy); keeps Flying exact
5. Bloodthirsty Adversary — node 1 (ETB pay {2}{R}* reflexive trigger); keeps Haste exact
6. Cataclysmic Prospecting — node 0 (X damage each creature, Desert mana Treasures)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_70 import (
    AETHERBORN_MARAUDER_DEPS,
    ARCANE_BOMBARDMENT_DEPS,
    BACK_IN_TOWN_DEPS,
    BLADEGRIFF_PROTOTYPE_DEPS,
    BLOODTHIRSTY_ADVERSARY_DEPS,
    CATACLYSMIC_PROSPECTING_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

AETHERBORN_MARAUDER_NAME = "Aetherborn Marauder"
ARCANE_BOMBARDMENT_NAME = "Arcane Bombardment"
BACK_IN_TOWN_NAME = "Back in Town"
BLADEGRIFF_PROTOTYPE_NAME = "Bladegriff Prototype"
BLOODTHIRSTY_ADVERSARY_NAME = "Bloodthirsty Adversary"
CATACLYSMIC_PROSPECTING_NAME = "Cataclysmic Prospecting"


def compile_aetherborn_marauder_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=AETHERBORN_MARAUDER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-70-aetherborn-marauder-etb-v1",
                effects=({"op": "p2_sa_70_aetherborn_marauder_etb", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-122-5-moving-counters", "cr-704-5g-lethal-damage"),
                capability_deps=AETHERBORN_MARAUDER_DEPS,
                reason="Aetherborn Marauder moves any number of +1/+1 counters from other permanents you control onto itself.",
                startswith="When this creature enters, move any number of +1/+1 counters",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_arcane_bombardment_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ARCANE_BOMBARDMENT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="spell.cast",
                event_condition={"field": "caster", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-70-arcane-bombardment-trigger-v1",
                effects=({"op": "p2_sa_70_arcane_bombardment_trigger", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-607-2a-linked-abilities", "cr-707-12-copy-card-free-cast"),
                capability_deps=ARCANE_BOMBARDMENT_DEPS,
                reason="Arcane Bombardment exiles a random instant/sorcery from graveyard and copies/free-casts linked exiled cards.",
                startswith="Whenever you cast your first instant or sorcery spell each turn",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_back_in_town_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BACK_IN_TOWN_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-70-back-in-town-v1",
                effects=({"op": "p2_sa_70_back_in_town", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-700-12-outlaw", "graveyard-reanimate-x-targets"),
                capability_deps=BACK_IN_TOWN_DEPS,
                reason="Back in Town returns X target outlaw creature cards from your graveyard to the battlefield.",
                startswith="Return X target outlaw creature cards from your graveyard",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_bladegriff_prototype_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BLADEGRIFF_PROTOTYPE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-70-bladegriff-prototype-trigger-v1",
                effects=({"op": "p2_sa_70_bladegriff_prototype_trigger", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-115-1d-opponent-chooses-target", "cr-800-4a-player-leaves-game"),
                capability_deps=BLADEGRIFF_PROTOTYPE_DEPS,
                reason="Bladegriff Prototype destroys a nonland permanent of the damaged player's choice controlled by an opponent.",
                startswith="Whenever this creature deals combat damage to a player, destroy target nonland permanent",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_bloodthirsty_adversary_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BLOODTHIRSTY_ADVERSARY_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-70-bloodthirsty-adversary-etb-v1",
                effects=({"op": "p2_sa_70_bloodthirsty_adversary_etb", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-603-12-reflexive-trigger", "cr-707-12-copy-card-free-cast"),
                capability_deps=BLOODTHIRSTY_ADVERSARY_DEPS,
                reason="Bloodthirsty Adversary uses a reflexive trigger when {2}{R} is paid one or more times.",
                startswith="When this creature enters, you may pay {2}{R} any number of times",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_cataclysmic_prospecting_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=CATACLYSMIC_PROSPECTING_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-70-cataclysmic-prospecting-v1",
                effects=({"op": "p2_sa_70_cataclysmic_prospecting", "p2_sa_70_version": 1},),
                mechanics=("p2-sa-70", "cr-107-3a-x-spell", "cr-111-10a-treasure-token"),
                capability_deps=CATACLYSMIC_PROSPECTING_DEPS,
                reason="Cataclysmic Prospecting deals X damage to each creature and creates tapped Treasures per Desert mana spent.",
                startswith="Cataclysmic Prospecting deals X damage to each creature",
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
        face_names=frozenset({AETHERBORN_MARAUDER_NAME}),
        compile_fn=compile_aetherborn_marauder_faces,
        required_capabilities=AETHERBORN_MARAUDER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARCANE_BOMBARDMENT_NAME}),
        compile_fn=compile_arcane_bombardment_faces,
        required_capabilities=ARCANE_BOMBARDMENT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BACK_IN_TOWN_NAME}),
        compile_fn=compile_back_in_town_faces,
        required_capabilities=BACK_IN_TOWN_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BLADEGRIFF_PROTOTYPE_NAME}),
        compile_fn=compile_bladegriff_prototype_faces,
        required_capabilities=BLADEGRIFF_PROTOTYPE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BLOODTHIRSTY_ADVERSARY_NAME}),
        compile_fn=compile_bloodthirsty_adversary_faces,
        required_capabilities=BLOODTHIRSTY_ADVERSARY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CATACLYSMIC_PROSPECTING_NAME}),
        compile_fn=compile_cataclysmic_prospecting_faces,
        required_capabilities=CATACLYSMIC_PROSPECTING_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_aetherborn_marauder_faces",
    "compile_arcane_bombardment_faces",
    "compile_back_in_town_faces",
    "compile_bladegriff_prototype_faces",
    "compile_bloodthirsty_adversary_faces",
    "compile_cataclysmic_prospecting_faces",
]
