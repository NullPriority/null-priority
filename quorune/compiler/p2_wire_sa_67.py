"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_67.py``.

Wires only the residual nodes of the six Stage A ``sa-67`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Overclocked Electromancer — nodes 1 (attack double power) & 2 (excess damage energy); keeps node 0 exact
2. Rampant Frogantua — nodes 1 (+10/+10 per player lost) & 2 (combat damage mill/land); keeps node 0 exact
3. Razorfield Ripper — nodes 0 (self/equipped attack energy pump) & 1 (Reconfigure)
4. Salvation Colossus — node 2 (Unearth—Pay eight {E}); keeps nodes 0 & 1 exact
5. Satya, Aetherflux Genius — node 1 (attack copy token + energy + end-step sac); keeps node 0 exact
6. Selective Obliteration — node 0 (each player chooses color, exile others)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_67 import (
    FROGANTUA_LOST_DEPS,
    FROGANTUA_MILL_DEPS,
    OVERCLOCKED_DOUBLE_DEPS,
    OVERCLOCKED_EXCESS_DEPS,
    RAZORFIELD_ATTACK_DEPS,
    RAZORFIELD_RECONFIGURE_DEPS,
    SALVATION_UNEARTH_DEPS,
    SATYA_ATTACK_DEPS,
    SELECTIVE_OBLITERATION_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

OVERCLOCKED_NAME = "Overclocked Electromancer"
FROGANTUA_NAME = "Rampant Frogantua"
RAZORFIELD_NAME = "Razorfield Ripper"
SALVATION_NAME = "Salvation Colossus"
SATYA_NAME = "Satya, Aetherflux Genius"
SELECTIVE_NAME = "Selective Obliteration"


def compile_overclocked_electromancer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=OVERCLOCKED_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                template_id="p2-sa-67-overclocked-double-power-v1",
                effects=({"op": "p2_sa_67_overclocked_double_power", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-613-interaction-of-continuous-effects"),
                capability_deps=OVERCLOCKED_DOUBLE_DEPS,
                reason="Overclocked Electromancer doubles its power until end of turn on attack.",
                startswith="Whenever this creature attacks, double its power until end of turn.",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                template_id="p2-sa-67-overclocked-excess-energy-v1",
                effects=({"op": "p2_sa_67_overclocked_excess_energy", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-120-damage", "cr-122-counters"),
                capability_deps=OVERCLOCKED_EXCESS_DEPS,
                reason="Overclocked Electromancer grants energy equal to excess combat damage dealt to a creature.",
                startswith="Whenever this creature deals combat damage to a creature, if that creature was dealt excess damage",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_rampant_frogantua_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=FROGANTUA_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event=None,
                template_id="p2-sa-67-frogantua-lost-players-v1",
                effects=({"op": "p2_sa_67_frogantua_lost_players", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-104-ending-the-game", "cr-613-interaction-of-continuous-effects"),
                capability_deps=FROGANTUA_LOST_DEPS,
                reason="Rampant Frogantua gets +10/+10 for each player who has lost the game.",
                startswith="This creature gets +10/+10 for each player who has lost the game.",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="damage.dealt.self",
                template_id="p2-sa-67-frogantua-combat-mill-lands-v1",
                effects=({"op": "p2_sa_67_frogantua_combat_mill", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-701-13-mill"),
                capability_deps=FROGANTUA_MILL_DEPS,
                reason="Rampant Frogantua optionally mills equal to combat damage and deploys lands tapped.",
                startswith="Whenever this creature deals combat damage to a player, you may mill that many cards.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_razorfield_ripper_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=RAZORFIELD_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                template_id="p2-sa-67-razorfield-attack-energy-pump-v1",
                effects=({"op": "p2_sa_67_razorfield_attack", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-122-counters"),
                capability_deps=RAZORFIELD_ATTACK_DEPS,
                reason="Razorfield Ripper grants {E} then pumps itself or equipped creature by +{E}/+{E} on attack.",
                startswith="Whenever this creature or equipped creature attacks, you get {E}",
            ),
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event=None,
                template_id="p2-sa-67-razorfield-reconfigure-v1",
                effects=({"op": "p2_sa_67_razorfield_reconfigure", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-702-151-reconfigure"),
                capability_deps=RAZORFIELD_RECONFIGURE_DEPS,
                reason="Razorfield Ripper has Reconfigure with alternate {2} or {E}{E}{E} payment.",
                startswith="Reconfigure—Pay {2} or {E}{E}{E}.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_salvation_colossus_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SALVATION_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="activated_ability",
                active_zone="graveyard",
                event=None,
                template_id="p2-sa-67-salvation-colossus-unearth-v1",
                effects=({"op": "p2_sa_67_salvation_unearth", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-702-84-unearth"),
                capability_deps=SALVATION_UNEARTH_DEPS,
                reason="Salvation Colossus has Unearth—Pay eight {E}.",
                startswith="Unearth—Pay eight {E}.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_satya_aetherflux_genius_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SATYA_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                template_id="p2-sa-67-satya-attack-copy-v1",
                effects=({"op": "p2_sa_67_satya_attack", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-508-4-attacking-tokens", "cr-707-2-copy"),
                capability_deps=SATYA_ATTACK_DEPS,
                reason="Satya creates a tapped and attacking copy token, grants {E}{E}, and requires end-step energy payment.",
                startswith="Whenever Satya attacks, create a tapped and attacking token",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_selective_obliteration_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=SELECTIVE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-67-selective-obliteration-v1",
                effects=({"op": "p2_sa_67_selective_obliteration", "p2_sa_67_version": 1},),
                mechanics=("p2-sa-67", "cr-105-color", "cr-701-10-exile"),
                capability_deps=SELECTIVE_OBLITERATION_DEPS,
                reason="Selective Obliteration lets each player choose a color and exiles non-colorless non-mono-chosen permanents.",
                startswith="Each player chooses a color. Then exile each permanent",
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
        face_names=frozenset({OVERCLOCKED_NAME}),
        compile_fn=compile_overclocked_electromancer_faces,
        required_capabilities=tuple(dict.fromkeys((*OVERCLOCKED_DOUBLE_DEPS, *OVERCLOCKED_EXCESS_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({FROGANTUA_NAME}),
        compile_fn=compile_rampant_frogantua_faces,
        required_capabilities=tuple(dict.fromkeys((*FROGANTUA_LOST_DEPS, *FROGANTUA_MILL_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({RAZORFIELD_NAME}),
        compile_fn=compile_razorfield_ripper_faces,
        required_capabilities=tuple(dict.fromkeys((*RAZORFIELD_ATTACK_DEPS, *RAZORFIELD_RECONFIGURE_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({SALVATION_NAME}),
        compile_fn=compile_salvation_colossus_faces,
        required_capabilities=SALVATION_UNEARTH_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SATYA_NAME}),
        compile_fn=compile_satya_aetherflux_genius_faces,
        required_capabilities=SATYA_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SELECTIVE_NAME}),
        compile_fn=compile_selective_obliteration_faces,
        required_capabilities=SELECTIVE_OBLITERATION_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_overclocked_electromancer_faces",
    "compile_rampant_frogantua_faces",
    "compile_razorfield_ripper_faces",
    "compile_salvation_colossus_faces",
    "compile_satya_aetherflux_genius_faces",
    "compile_selective_obliteration_faces",
]
