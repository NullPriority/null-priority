"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_69.py``.

Wires only the residual nodes of the six Stage A ``sa-69`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Twins of Discord — nodes 0 (attack odd/even block lock) & 1 (bloodthirst 2 static)
2. Ulalek, Fused Atrocity — node 1 (Eldrazi cast {C}{C} copy stack); keeps Devoid exact
3. Ulamog's Nullifier — node 3 (ETB process 2 to counter spell); keeps Devoid/Flash/Flying exact
4. Unstable Amulet — node 2 ({T}, Pay {E}{E} impulse exile); keeps ETB energy & non-hand ping exact
5. Vile Redeemer — node 2 (cast {C} Eldrazi Scion tokens); keeps Devoid/Flash exact
6. Wonderscape Sage — node 1 ({T}, bounce land draw/discard unless nonbasic type); keeps Flying exact
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_69 import (
    AMULET_EXILE_PLAY_DEPS,
    NULLIFIER_PROCESS_DEPS,
    REDEEMER_SCIONS_DEPS,
    TWINS_ATTACK_DEPS,
    TWINS_BLOODTHIRST_DEPS,
    ULALEK_COPY_DEPS,
    WONDERSCAPE_BOUNCE_LOOT_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

TWINS_NAME = "Twins of Discord"
ULALEK_NAME = "Ulalek, Fused Atrocity"
NULLIFIER_NAME = "Ulamog's Nullifier"
AMULET_NAME = "Unstable Amulet"
REDEEMER_NAME = "Vile Redeemer"
WONDERSCAPE_NAME = "Wonderscape Sage"


def compile_twins_of_discord_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=TWINS_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition={"field": "attacking_player", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-69-twins-attack-odd-even-v1",
                effects=({"op": "p2_sa_69_twins_attack_odd_even", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-202-3-mana-value", "cr-509-1b-blocking-restrictions"),
                capability_deps=TWINS_ATTACK_DEPS,
                reason="Twins of Discord requires choosing odd or even to restrict blocking by mana value.",
                startswith="Whenever you attack, choose odd or even.",
            ),
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-69-twins-bloodthirst-two-v1",
                effects=({"op": "p2_sa_69_twins_bloodthirst_two", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-702-54-bloodthirst", "cr-613-interaction-of-continuous-effects"),
                capability_deps=TWINS_BLOODTHIRST_DEPS,
                reason="Twins of Discord requires granting bloodthirst 2 to other colorless creatures.",
                startswith="Each other colorless creature you control has bloodthirst 2.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_ulalek_fused_atrocity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ULALEK_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="spell.cast",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-69-ulalek-copy-stack-v1",
                effects=({"op": "p2_sa_69_ulalek_copy_stack", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-707-10-copying-spells-and-abilities", "eldrazi-cast-trigger"),
                capability_deps=ULALEK_COPY_DEPS,
                reason="Ulalek requires paying {C}{C} to copy all controlled spells then other abilities.",
                startswith="Whenever you cast an Eldrazi spell, you may pay {C}{C}.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_ulamogs_nullifier_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=NULLIFIER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=3,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-69-nullifier-process-counter-v1",
                effects=({"op": "p2_sa_69_nullifier_process_counter", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-701-5-counter", "processor-exile-to-graveyard"),
                capability_deps=NULLIFIER_PROCESS_DEPS,
                reason="Ulamog's Nullifier requires processing two opponents' exiled cards to counter a spell.",
                startswith="When this creature enters, you may put two cards your opponents own from exile",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=4,
        require_siblings_exact=True,
    )


def compile_unstable_amulet_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=AMULET_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-69-unstable-amulet-exile-play-v1",
                effects=({"op": "p2_sa_69_unstable_amulet_exile_play", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-107-14-energy", "linked-impulse-exile"),
                capability_deps=AMULET_EXILE_PLAY_DEPS,
                reason="Unstable Amulet requires spending {E}{E} to exile top card playable until next exile.",
                startswith="{T}, Pay {E}{E}: Exile the top card of your library.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_vile_redeemer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=REDEEMER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="stack",
                event="spell.cast",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-69-vile-redeemer-scions-v1",
                effects=({"op": "p2_sa_69_vile_redeemer_scions", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-111-10c-eldrazi-scion", "nontoken-death-history"),
                capability_deps=REDEEMER_SCIONS_DEPS,
                reason="Vile Redeemer requires paying {C} on cast to create Eldrazi Scions per nontoken death.",
                startswith="When you cast this spell, you may pay {C}.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_wonderscape_sage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=WONDERSCAPE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-69-wonderscape-sage-bounce-loot-v1",
                effects=({"op": "p2_sa_69_wonderscape_sage_bounce_loot", "p2_sa_69_version": 1},),
                mechanics=("p2-sa-69", "cr-205-3i-land-types", "cr-608-2h-last-known-information"),
                capability_deps=WONDERSCAPE_BOUNCE_LOOT_DEPS,
                reason="Wonderscape Sage requires checking last-known nonbasic land types for discard waiver.",
                startswith="{T}, Return a land you control to its owner's hand:",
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
        face_names=frozenset({TWINS_NAME}),
        compile_fn=compile_twins_of_discord_faces,
        required_capabilities=tuple(dict.fromkeys((*TWINS_ATTACK_DEPS, *TWINS_BLOODTHIRST_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({ULALEK_NAME}),
        compile_fn=compile_ulalek_fused_atrocity_faces,
        required_capabilities=ULALEK_COPY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({NULLIFIER_NAME}),
        compile_fn=compile_ulamogs_nullifier_faces,
        required_capabilities=NULLIFIER_PROCESS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({AMULET_NAME}),
        compile_fn=compile_unstable_amulet_faces,
        required_capabilities=AMULET_EXILE_PLAY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({REDEEMER_NAME}),
        compile_fn=compile_vile_redeemer_faces,
        required_capabilities=REDEEMER_SCIONS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({WONDERSCAPE_NAME}),
        compile_fn=compile_wonderscape_sage_faces,
        required_capabilities=WONDERSCAPE_BOUNCE_LOOT_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_twins_of_discord_faces",
    "compile_ulalek_fused_atrocity_faces",
    "compile_ulamogs_nullifier_faces",
    "compile_unstable_amulet_faces",
    "compile_vile_redeemer_faces",
    "compile_wonderscape_sage_faces",
]
