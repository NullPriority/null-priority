"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_76.py``.

Wires only the residual nodes of the six Stage A ``sa-76`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Battle of Hoover Dam — nodes 0, 1, 2 (as-enters choice + NCR & Legion triggers)
2. Behemoth of Vault 0 — node 2 (dies pay {E} reflexive destroy); keeps Trample & ETB {E}{E}{E}{E} exact
3. Bloatfly Swarm — node 2 (damage prevention/counter removal -> rad counters); keeps Flying & ETB +1/+1 exact
4. Brotherhood Outcast — nodes 0, 1, 2 (modal ETB reanimate Aura/Equipment or shield counter)
5. Brotherhood Scribe — node 1 (get >=1 {E} during your turn pump); keeps Metalcraft {T}: {E} exact
6. Butch DeLoria, Tunnel Snake — nodes 1, 2 (attack pump + activated menace/Rogue); keeps Menace exact
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_76 import (
    BATTLE_OF_HOOVER_DAM_DEPS,
    BEHEMOTH_OF_VAULT_0_DEPS,
    BLOATFLY_SWARM_DEPS,
    BROTHERHOOD_OUTCAST_DEPS,
    BROTHERHOOD_SCRIBE_DEPS,
    BUTCH_DELORIA_DEPS,
)
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

BATTLE_OF_HOOVER_DAM_NAME = "Battle of Hoover Dam"
BEHEMOTH_OF_VAULT_0_NAME = "Behemoth of Vault 0"
BLOATFLY_SWARM_NAME = "Bloatfly Swarm"
BROTHERHOOD_OUTCAST_NAME = "Brotherhood Outcast"
BROTHERHOOD_SCRIBE_NAME = "Brotherhood Scribe"
BUTCH_DELORIA_NAME = "Butch DeLoria, Tunnel Snake"


def compile_battle_of_hoover_dam_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BATTLE_OF_HOOVER_DAM_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="replacement_effect",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-battle-of-hoover-dam-choice-v1",
                effects=({"op": "p2_sa_76_battle_of_hoover_dam_choice", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-614-1c-as-enters-choice", "cr-707-2-copy-no-choice"),
                capability_deps=BATTLE_OF_HOOVER_DAM_DEPS,
                reason="Battle of Hoover Dam chooses NCR or Legion as it enters.",
                startswith="As this enchantment enters, choose NCR or Legion.",
            ),
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="step.end.begin",
                event_condition={"field": "active_player", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-76-battle-of-hoover-dam-ncr-v1",
                effects=({"op": "p2_sa_76_battle_of_hoover_dam_ncr", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-122-1h-finality-counter", "cr-513-1-end-step"),
                capability_deps=BATTLE_OF_HOOVER_DAM_DEPS,
                reason="Battle of Hoover Dam NCR mode returns MV<=3 creature card with a finality counter.",
                startswith="• NCR — At the beginning of your end step",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.dies",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-76-battle-of-hoover-dam-legion-v1",
                effects=({"op": "p2_sa_76_battle_of_hoover_dam_legion", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-603-10a-dies-trigger", "cr-122-1a-plus1-counter"),
                capability_deps=BATTLE_OF_HOOVER_DAM_DEPS,
                reason="Battle of Hoover Dam Legion mode puts two +1/+1 counters when a creature you control dies.",
                startswith="• Legion — Whenever a creature you control dies",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_behemoth_of_vault_0_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BEHEMOTH_OF_VAULT_0_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.dies.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-behemoth-of-vault-0-dies-v1",
                effects=({"op": "p2_sa_76_behemoth_of_vault_0_dies", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-107-14-energy-counter", "cr-603-12-reflexive-trigger"),
                capability_deps=BEHEMOTH_OF_VAULT_0_DEPS,
                reason="Behemoth of Vault 0 pays {E} equal to target nonland permanent's mana value for a reflexive destroy.",
                startswith="When this creature dies, you may pay an amount of {E}",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_bloatfly_swarm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BLOATFLY_SWARM_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=2,
                kind="replacement_effect",
                active_zone="battlefield",
                event="damage.dealt.self",
                event_condition={"field": "target", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-bloatfly-swarm-prevention-v1",
                effects=({"op": "p2_sa_76_bloatfly_swarm_prevention", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-615-1-damage-prevention", "cr-725-1-rad-counters"),
                capability_deps=BLOATFLY_SWARM_DEPS,
                reason="Bloatfly Swarm prevents damage, removes +1/+1 counters, and gives each player rad counters.",
                startswith="If damage would be dealt to this creature while it has a +1/+1 counter on it",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_brotherhood_outcast_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BROTHERHOOD_OUTCAST_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-brotherhood-outcast-etb-v1",
                effects=({"op": "p2_sa_76_brotherhood_outcast_etb", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-700-2a-modal-choice"),
                capability_deps=BROTHERHOOD_OUTCAST_DEPS,
                reason="Brotherhood Outcast ETB chooses one of two modes.",
                startswith="When this creature enters, choose one —",
            ),
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-brotherhood-outcast-mode-reanimate-v1",
                effects=({"op": "p2_sa_76_brotherhood_outcast_mode_reanimate", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-303-4f-aura-no-target-entry"),
                capability_deps=BROTHERHOOD_OUTCAST_DEPS,
                reason="Brotherhood Outcast mode 1 returns an Aura or Equipment with MV 3 or less from your graveyard.",
                startswith="• Return target Aura or Equipment card with mana value 3 or less",
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-brotherhood-outcast-mode-shield-v1",
                effects=({"op": "p2_sa_76_brotherhood_outcast_mode_shield", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-122-1c-shield-counter"),
                capability_deps=BROTHERHOOD_OUTCAST_DEPS,
                reason="Brotherhood Outcast mode 2 puts a shield counter on target creature.",
                startswith="• Put a shield counter on target creature.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_brotherhood_scribe_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BROTHERHOOD_SCRIBE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="player.counter.added",
                event_condition={"field": "player", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-76-brotherhood-scribe-trigger-v1",
                effects=({"op": "p2_sa_76_brotherhood_scribe_trigger", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-603-2c-one-or-more-energy", "cr-613-4c-pt-pump-eot"),
                capability_deps=BROTHERHOOD_SCRIBE_DEPS,
                reason="Brotherhood Scribe pumps creatures you control when you get one or more {E} during your turn.",
                startswith="Whenever you get one or more {E} during your turn",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_butch_deloria_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BUTCH_DELORIA_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.attacks",
                event_condition={"field": "attacker", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-76-butch-deloria-attack-v1",
                effects=({"op": "p2_sa_76_butch_deloria_attack", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-603-2-attack-trigger", "cr-613-4c-pt-pump-eot"),
                capability_deps=BUTCH_DELORIA_DEPS,
                reason="Butch DeLoria gets +1/+1 until end of turn for each other Rogue and/or Snake you control.",
                startswith="Tunnel Snakes Rule! — Whenever Butch DeLoria attacks",
            ),
            NodeWireSpec(
                node_index=2,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-76-butch-deloria-activate-v1",
                effects=({"op": "p2_sa_76_butch_deloria_activate", "p2_sa_76_version": 1},),
                mechanics=("p2-sa-76", "cr-122-1b-menace-counter", "cr-613-1d-layer4-subtype"),
                capability_deps=BUTCH_DELORIA_DEPS,
                reason="Butch DeLoria puts a menace counter on another target creature and makes it a Rogue.",
                startswith="{1}{B}: Put a menace counter on another target creature.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({BATTLE_OF_HOOVER_DAM_NAME}),
        compile_fn=compile_battle_of_hoover_dam_faces,
        required_capabilities=BATTLE_OF_HOOVER_DAM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BEHEMOTH_OF_VAULT_0_NAME}),
        compile_fn=compile_behemoth_of_vault_0_faces,
        required_capabilities=BEHEMOTH_OF_VAULT_0_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BLOATFLY_SWARM_NAME}),
        compile_fn=compile_bloatfly_swarm_faces,
        required_capabilities=BLOATFLY_SWARM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BROTHERHOOD_OUTCAST_NAME}),
        compile_fn=compile_brotherhood_outcast_faces,
        required_capabilities=BROTHERHOOD_OUTCAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BROTHERHOOD_SCRIBE_NAME}),
        compile_fn=compile_brotherhood_scribe_faces,
        required_capabilities=BROTHERHOOD_SCRIBE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({BUTCH_DELORIA_NAME}),
        compile_fn=compile_butch_deloria_faces,
        required_capabilities=BUTCH_DELORIA_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_battle_of_hoover_dam_faces",
    "compile_behemoth_of_vault_0_faces",
    "compile_bloatfly_swarm_faces",
    "compile_brotherhood_outcast_faces",
    "compile_brotherhood_scribe_faces",
    "compile_butch_deloria_faces",
]
