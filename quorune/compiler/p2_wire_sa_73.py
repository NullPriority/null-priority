"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_73.py``.

Wires only the residual nodes of the six Stage A ``sa-73`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Lock and Load — node 0 (draw 1 + other instants/sorceries cast); keeps Plot exact
2. Mari, the Killing Quill — node 0 (opponent creature dies -> exile with hit counter),
   node 1 (Assassins/Mercenaries/Rogues deathtouch + hit-counter combat trigger)
3. Nashi, Moon Sage's Scion — node 1 (combat damage exile each top, play one paying life);
   keeps Ninjutsu exact
4. Orochi Soul-Reaver — node 1 (one or more creatures combat damage -> Treasure + manifest);
   keeps Ninjutsu exact
5. Pyretic Charge — node 0 (discard hand, draw 4, creatures get +1/+0 per discarded);
   keeps Plot exact
6. Sand Scout — node 1 (one or more lands put into graveyard -> 1/1 Sand Warrior, once/turn);
   keeps ETB Desert search exact
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_73 import (
    LOCK_AND_LOAD_DEPS,
    MARI_DEATH_EXILE_DEPS,
    MARI_SUBTYPE_GRANT_DEPS,
    NASHI_DEPS,
    OROCHI_DEPS,
    PYRETIC_CHARGE_DEPS,
    SAND_SCOUT_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

LOCK_AND_LOAD_NAME = "Lock and Load"
MARI_NAME = "Mari, the Killing Quill"
NASHI_NAME = "Nashi, Moon Sage's Scion"
OROCHI_NAME = "Orochi Soul-Reaver"
PYRETIC_CHARGE_NAME = "Pyretic Charge"
SAND_SCOUT_NAME = "Sand Scout"


def compile_lock_and_load_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=LOCK_AND_LOAD_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-73-lock-and-load-draw-v1",
                effects=({"op": "p2_sa_73_lock_and_load_draw", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-121-1-draw", "cr-601-2i-cast-history"),
                capability_deps=LOCK_AND_LOAD_DEPS,
                reason="Lock and Load draws a card plus one for each other instant and sorcery spell cast this turn.",
                startswith="Draw a card, then draw a card for each other instant and sorcery spell",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_mari_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=MARI_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.dies",
                event_condition={"field": "controller", "op": "ne", "value": "$source.controller"},
                template_id="p2-sa-73-mari-opponent-creature-dies-exile-hit-v1",
                effects=({"op": "p2_sa_73_mari_death_exile_hit", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-603-6c-leaves-battlefield", "cr-122-1a-hit-counter"),
                capability_deps=MARI_DEATH_EXILE_DEPS,
                reason="Mari exiles each dying creature an opponent controls with a hit counter on it.",
                startswith="Whenever a creature an opponent controls dies, exile it with a hit counter",
            ),
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-73-mari-subtype-grant-v1",
                effects=({"op": "p2_sa_73_mari_subtype_grant", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-613-1f-layer-6-grant", "cr-702-2a-deathtouch"),
                capability_deps=MARI_SUBTYPE_GRANT_DEPS,
                reason="Mari grants Assassins, Mercenaries, and Rogues deathtouch and a hit-counter combat damage trigger.",
                startswith="Assassins, Mercenaries, and Rogues you control have deathtouch",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_nashi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=NASHI_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                event_condition={"field": "source", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-73-nashi-combat-damage-exile-play-v1",
                effects=({"op": "p2_sa_73_nashi_combat_exile_play", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-510-3a-combat-damage-trigger", "cr-118-9-alternative-cost-life"),
                capability_deps=NASHI_DEPS,
                reason="Nashi exiles the top card of each player's library and lets you play one, paying life equal to MV for spells.",
                startswith="Whenever Nashi deals combat damage to a player, exile the top card",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_orochi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=OROCHI_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt",
                event_condition={"field": "combat", "op": "eq", "value": True},
                template_id="p2-sa-73-orochi-combat-damage-treasure-manifest-v1",
                effects=({"op": "p2_sa_73_orochi_combat_treasure_manifest", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-510-3a-combat-damage-trigger", "cr-701-34a-manifest"),
                capability_deps=OROCHI_DEPS,
                reason="Orochi Soul-Reaver creates a Treasure token and manifests the top card of the damaged player's library.",
                startswith="Whenever one or more creatures you control deal combat damage to a player",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_pyretic_charge_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=PYRETIC_CHARGE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-73-pyretic-charge-wheel-pump-v1",
                effects=({"op": "p2_sa_73_pyretic_charge_wheel_pump", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-701-8a-discard", "cr-611-2c-locked-set-pump"),
                capability_deps=PYRETIC_CHARGE_DEPS,
                reason="Pyretic Charge discards your hand, draws four cards, and gives creatures you control +1/+0 per discarded card.",
                startswith="Discard your hand, then draw four cards.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_sand_scout_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SAND_SCOUT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="zone.change",
                event_condition={"field": "to_zone", "op": "eq", "value": "graveyard"},
                template_id="p2-sa-73-sand-scout-land-gy-token-v1",
                effects=({"op": "p2_sa_73_sand_scout_land_gy_token", "p2_sa_73_version": 1},),
                mechanics=("p2-sa-73", "cr-603-2-trigger", "cr-603-10a-on-battlefield-check"),
                capability_deps=SAND_SCOUT_DEPS,
                reason="Sand Scout creates a 1/1 Sand Warrior token once each turn when one or more lands enter your graveyard.",
                startswith="Whenever one or more land cards are put into your graveyard from anywhere",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({LOCK_AND_LOAD_NAME}),
        compile_fn=compile_lock_and_load_faces,
        required_capabilities=LOCK_AND_LOAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({MARI_NAME}),
        compile_fn=compile_mari_faces,
        required_capabilities=MARI_DEATH_EXILE_DEPS + MARI_SUBTYPE_GRANT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({NASHI_NAME}),
        compile_fn=compile_nashi_faces,
        required_capabilities=NASHI_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({OROCHI_NAME}),
        compile_fn=compile_orochi_faces,
        required_capabilities=OROCHI_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({PYRETIC_CHARGE_NAME}),
        compile_fn=compile_pyretic_charge_faces,
        required_capabilities=PYRETIC_CHARGE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SAND_SCOUT_NAME}),
        compile_fn=compile_sand_scout_faces,
        required_capabilities=SAND_SCOUT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_lock_and_load_faces",
    "compile_mari_faces",
    "compile_nashi_faces",
    "compile_orochi_faces",
    "compile_pyretic_charge_faces",
    "compile_sand_scout_faces",
]
