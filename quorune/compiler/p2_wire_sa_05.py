"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_05.py``.

Wires all 6 newest ``2026-11-13 TRC`` Commander precon cards to ``status="exact"``
under fail-closed ``explicit_capabilities_gate`` checks while leaving every
already-exact node untouched:

1. Hugh, First of Many — ``front:n1`` wired (replicate {2}{U} grant).
2. Janice Rand, Essential Aide — ``front:n1`` wired (commander ETB/attack ramp).
3. Jean-Luc Picard, Luminary — ``front:n1`` & ``front:n2`` wired (historic draw + Seek out).
4. Join the Collective — ``front:n1`` wired (destroy all creatures + Borg tokens).
5. Julian Bashir, Frontier Doctor — ``front:n1`` kept exact, ``front:n2`` wired (attack reanimate).
6. K't'inga-Class Battle Cruiser — ``front:n1`` wired (flying grant), ``front:n2``/``front:n3``/
   ``front:station-symbol-scope`` kept exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_05 import (
    HUGH_DEPS,
    HUGH_NAME,
    JANICE_RAND_DEPS,
    JANICE_RAND_NAME,
    JEAN_LUC_PICARD_NAME,
    JOIN_THE_COLLECTIVE_DEPS,
    JOIN_THE_COLLECTIVE_NAME,
    JULIAN_BASHIR_DEPS,
    JULIAN_BASHIR_NAME,
    KTINGA_DEPS,
    KTINGA_NAME,
    PICARD_HISTORIC_DEPS,
    PICARD_SEEK_OUT_DEPS,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

_HUGH_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="sa-05-hugh-artifact-replicate-grant-v1",
    effects=({"op": "grant_artifact_spells_replicate", "cost": "{2}{U}", "p2_sa_05_version": 1},),
    mechanics=("sa-05-hugh-replicate", "cr-702-56-replicate", "cr-707-10-copying-spells"),
    capability_deps=HUGH_DEPS,
    reason="Hugh, First of Many requires trusted replicate grant capability.",
    node_index=0,
    exact_material="Artifact spells you cast have replicate {2}{U}.",
)

_JANICE_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_attacks",
    event_condition={"field": "subject", "op": "is_commander_you_control"},
    template_id="sa-05-janice-commander-counter-land-v1",
    effects=({"op": "commander_counter_and_reveal_land_tapped", "p2_sa_05_version": 1},),
    mechanics=("sa-05-janice-commander-ramp", "cr-603-triggered-abilities", "cr-903-commander"),
    capability_deps=JANICE_RAND_DEPS,
    reason="Janice Rand, Essential Aide requires trusted commander ETB/attack ramp capability.",
    node_index=0,
    exact_material=(
        "Whenever a commander you control enters or attacks, put a +1/+1 counter on it, "
        "then reveal cards from the top of your library until you reveal a land card. "
        "Put that card onto the battlefield tapped and the rest on the bottom of your "
        "library in a random order."
    ),
)

_PICARD_SPEC_1 = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters",
    event_condition={"field": "subject", "op": "other_historic_mv_ge_3_you_control"},
    template_id="sa-05-picard-historic-mv3-draw-v1",
    effects=({"op": "draw_cards", "amount": 1, "p2_sa_05_version": 1},),
    mechanics=("sa-05-picard-historic-draw", "cr-603-triggered-abilities", "cr-700-6-historic"),
    capability_deps=PICARD_HISTORIC_DEPS,
    reason="Jean-Luc Picard, Luminary requires trusted historic MV>=3 ETB draw capability.",
    node_index=0,
    exact_material=(
        "Whenever another historic permanent you control with mana value 3 or greater enters, "
        "draw a card."
    ),
)

_PICARD_SPEC_2 = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.draw_second_card",
    event_condition={"field": "player", "op": "eq", "value": "$controller"},
    template_id="sa-05-picard-seek-out-counters-v1",
    effects=({"op": "seek_out_creature_and_spacecraft_counters", "p2_sa_05_version": 1},),
    mechanics=("sa-05-picard-seek-out", "cr-603-triggered-abilities", "cr-122-counters"),
    capability_deps=PICARD_SEEK_OUT_DEPS,
    reason="Jean-Luc Picard, Luminary requires trusted Seek out counter placement capability.",
    node_index=1,
    exact_material=(
        "Seek out — Whenever you draw your second card each turn, put a +1/+1 counter on "
        "up to one other target creature and two charge counters on up to one target Spacecraft."
    ),
)

_JOIN_SPEC = NodeWireSpec(
    kind="spell_ability",
    active_zone="stack",
    event=None,
    template_id="sa-05-join-collective-sweep-v1",
    effects=({"op": "destroy_all_creatures_and_create_borg_tokens", "p2_sa_05_version": 1},),
    mechanics=("sa-05-join-collective", "cr-701-7-destroy", "cr-111-tokens"),
    capability_deps=JOIN_THE_COLLECTIVE_DEPS,
    reason="Join the Collective requires trusted sweep-and-Borg-token capability.",
    node_index=0,
    exact_material=(
        "Destroy all creatures. Create X 1/1 colorless Borg artifact creature tokens, "
        "where X is the number of nonartifact creatures destroyed this way."
    ),
)

_BASHIR_SPEC_2 = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.attacks",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="sa-05-bashir-attack-reanimate-mv-power-v1",
    effects=({"op": "reanimate_creature_mv_le_source_power", "p2_sa_05_version": 1},),
    mechanics=("sa-05-bashir-reanimate", "cr-603-triggered-abilities", "cr-400-7-lki"),
    capability_deps=JULIAN_BASHIR_DEPS,
    reason="Julian Bashir, Frontier Doctor requires trusted attack reanimate MV<=power capability.",
    node_index=1,
    exact_material=(
        "Whenever Julian Bashir attacks, return target creature card with mana value X or less "
        "from your graveyard to the battlefield, where X is Julian Bashir's power."
    ),
)

_KTINGA_SPEC_1 = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enters_or_attacks",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="sa-05-ktinga-flying-grant-v1",
    effects=({"op": "grant_klingon_or_warrior_flying_eot", "p2_sa_05_version": 1},),
    mechanics=("sa-05-ktinga-flying", "cr-702-9-flying", "cr-702-184-station"),
    capability_deps=KTINGA_DEPS,
    reason="K't'inga-Class Battle Cruiser requires trusted flying-grant trigger capability.",
    node_index=0,
    exact_material=(
        "Whenever this Spacecraft enters or attacks, one or two target Klingons and/or Warriors "
        "you control gain flying until end of turn."
    ),
)


def compile_hugh_first_of_many_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower Hugh, First of Many under strict capability gating."""
    return rewrite_residual_nodes(
        faces, face_name=HUGH_NAME, node_specs=(_HUGH_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1, require_siblings_exact=True,
    )


def compile_janice_rand_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower Janice Rand, Essential Aide under strict capability gating."""
    return rewrite_residual_nodes(
        faces, face_name=JANICE_RAND_NAME, node_specs=(_JANICE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1, require_siblings_exact=True,
    )


def compile_jean_luc_picard_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower both triggered abilities of Jean-Luc Picard, Luminary under strict gating."""
    return rewrite_residual_nodes(
        faces, face_name=JEAN_LUC_PICARD_NAME, node_specs=(_PICARD_SPEC_1, _PICARD_SPEC_2),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_join_the_collective_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower Join the Collective under strict capability gating."""
    return rewrite_residual_nodes(
        faces, face_name=JOIN_THE_COLLECTIVE_NAME, node_specs=(_JOIN_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1, require_siblings_exact=True,
    )


def compile_julian_bashir_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower Julian Bashir's attack trigger while keeping his Seek out node exact."""
    return rewrite_residual_nodes(
        faces, face_name=JULIAN_BASHIR_NAME, node_specs=(_BASHIR_SPEC_2,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2, require_siblings_exact=True,
    )


def compile_ktinga_class_battle_cruiser_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Lower K't'inga-Class Battle Cruiser's trigger while keeping its 3 station nodes exact."""
    return rewrite_residual_nodes(
        faces, face_name=KTINGA_NAME, node_specs=(_KTINGA_SPEC_1,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=4, require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(HUGH_NAME, (_HUGH_SPEC,), expected_node_count=1, require_siblings_exact=True),
    build_face_handler(JANICE_RAND_NAME, (_JANICE_SPEC,), expected_node_count=1, require_siblings_exact=True),
    build_face_handler(JEAN_LUC_PICARD_NAME, (_PICARD_SPEC_1, _PICARD_SPEC_2), expected_node_count=2),
    build_face_handler(JOIN_THE_COLLECTIVE_NAME, (_JOIN_SPEC,), expected_node_count=1, require_siblings_exact=True),
    build_face_handler(JULIAN_BASHIR_NAME, (_BASHIR_SPEC_2,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler(KTINGA_NAME, (_KTINGA_SPEC_1,), expected_node_count=4, require_siblings_exact=True),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_hugh_first_of_many_faces",
    "compile_janice_rand_faces",
    "compile_jean_luc_picard_faces",
    "compile_join_the_collective_faces",
    "compile_julian_bashir_faces",
    "compile_ktinga_class_battle_cruiser_faces",
]
