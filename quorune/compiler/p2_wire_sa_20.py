"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_20.py``.

Wires the five non-exact Stage A ``sa-20`` Commander precon cards to
``status="exact"`` under fail-closed ``explicit_capabilities_gate`` checks while
leaving every already-exact card and node untouched:

1. Doctor Doom, King of Latveria — land-discard trigger + begin-combat Villain menace/connive trigger
2. Doom's Time Platform — attack trigger exiling target nonland graveyard card with two time counters & suspend
3. Dragon Man, Reformed Robot — Flying (kept exact) + power CDA (wired) + graveyard cast permission (kept exact)
4. Endless Ranks of HYDRA — Villain token per opponent spell + graveyard commander enters/attacks optional return trigger
5. Extract Power — look at & exile top card of each player's library face down with free-play permission

``Dora Milaje Elite`` already compiles ``status="exact"`` with zero residuals
under the default trusted capability registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_20 import (
    DOCTOR_DOOM_DEPS,
    DOOMS_TIME_PLATFORM_DEPS,
    DRAGON_MAN_DEPS,
    ENDLESS_RANKS_OF_HYDRA_DEPS,
    EXTRACT_POWER_DEPS,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

DOCTOR_DOOM_NAME = "Doctor Doom, King of Latveria"
DOOMS_TIME_PLATFORM_NAME = "Doom's Time Platform"
DRAGON_MAN_NAME = "Dragon Man, Reformed Robot"
ENDLESS_RANKS_OF_HYDRA_NAME = "Endless Ranks of HYDRA"
EXTRACT_POWER_NAME = "Extract Power"

_DOCTOR_DOOM_SPECS = (
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="player.discard",
        event_condition={"field": "cards_include_land", "op": "eq", "value": True},
        template_id="p2-sa20-doctor-doom-land-discard-v1",
        effects=({"op": "p2_sa20_doctor_doom_land_discard", "p2_sa_20_version": 1},),
        mechanics=("p2-sa-20", "cr-603-handling-triggered-abilities", "cr-701-discard"),
        capability_deps=DOCTOR_DOOM_DEPS,
        reason="Doctor Doom requires a batched one-or-more land discard trigger causing each opponent to lose 2 life.",
        node_index=0, startswith="Whenever you discard one or more land cards, each opponent loses 2 life.",
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="phase.beginning_of_combat",
        event_condition={"field": "active_player", "op": "eq", "value": "$controller"},
        template_id="p2-sa20-doctor-doom-begin-combat-v1",
        effects=({"op": "p2_sa20_doctor_doom_begin_combat", "p2_sa_20_version": 1},),
        mechanics=("p2-sa-20", "cr-507-beginning-of-combat-step", "cr-701-connive", "cr-702-menace"),
        capability_deps=DOCTOR_DOOM_DEPS,
        reason="Doctor Doom requires a beginning-of-combat trigger targeting a Villain you control for menace and connive.",
        node_index=1, startswith="At the beginning of combat on your turn, target Villain you control gains menace until end of turn. It connives.",
    ),
)

_DOOMS_TIME_PLATFORM_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="player.attacks",
    event_condition={"field": "controller", "op": "eq", "value": "$controller"},
    template_id="p2-sa20-dooms-time-platform-attack-v1",
    effects=({"op": "p2_sa20_dooms_time_platform_attack", "p2_sa_20_version": 1},),
    mechanics=("p2-sa-20", "cr-508-declare-attackers-step", "cr-702-suspend"),
    capability_deps=DOOMS_TIME_PLATFORM_DEPS,
    reason="Doom's Time Platform requires an attack trigger exiling a nonland graveyard card with two time counters and granting suspend.",
    node_index=0, startswith="Whenever you attack, exile target nonland card from your graveyard with two time counters on it. If it doesn't have suspend, it gains suspend.",
)

_DRAGON_MAN_SPEC = NodeWireSpec(
    kind="static_ability", active_zone="all", event=None,
    template_id="p2-sa20-dragon-man-power-cda-v1",
    effects=({"op": "p2_sa20_dragon_man_power_cda", "p2_sa_20_version": 1},),
    mechanics=("p2-sa-20", "cr-604-characteristic-defining-abilities", "cr-613-layer-7a-cda"),
    capability_deps=DRAGON_MAN_DEPS,
    reason="Dragon Man, Reformed Robot requires a power CDA equal to the greatest MV among controlled noncreature permanents and graveyard noncreature cards.",
    node_index=1, startswith="Dragon Man's power is equal to the greatest mana value among noncreature permanents you control and noncreature cards in your graveyard.",
)

_ENDLESS_RANKS_SPECS = (
    NodeWireSpec(
        kind="spell_ability", active_zone="stack", event=None,
        template_id="p2-sa20-endless-ranks-hydra-tokens-v1",
        effects=({"op": "p2_sa20_endless_ranks_hydra_tokens", "p2_sa_20_version": 1},),
        mechanics=("p2-sa-20", "cr-111-tokens", "cr-702-menace"),
        capability_deps=ENDLESS_RANKS_OF_HYDRA_DEPS,
        reason="Endless Ranks of HYDRA requires creating one 2/1 black Villain token with menace per opponent.",
        node_index=0, startswith="For each opponent, you create a 2/1 black Villain creature token with menace.",
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="graveyard", event="commander.enters_or_attacks",
        event_condition={"field": "owner", "op": "eq", "value": "$controller"},
        template_id="p2-sa20-endless-ranks-hydra-return-v1",
        effects=({"op": "p2_sa20_endless_ranks_hydra_return", "p2_sa_20_version": 1},),
        mechanics=("p2-sa-20", "cr-603-handling-triggered-abilities", "cr-903-commander"),
        capability_deps=ENDLESS_RANKS_OF_HYDRA_DEPS,
        reason="Endless Ranks of HYDRA requires a graveyard-zone trigger when your commander enters or attacks with an optional {1}{B} return to hand.",
        node_index=1, startswith="Whenever your commander enters or attacks, you may pay {1}{B}. If you do, return this card from your graveyard to your hand.",
    ),
)

_EXTRACT_POWER_SPEC = NodeWireSpec(
    kind="spell_ability", active_zone="stack", event=None,
    template_id="p2-sa20-extract-power-v1",
    effects=({"op": "p2_sa20_extract_power", "p2_sa_20_version": 1},),
    mechanics=("p2-sa-20", "cr-406-exile-face-down", "cr-118-without-paying-mana-cost"),
    capability_deps=EXTRACT_POWER_DEPS,
    reason="Extract Power requires looking at and exiling the top card of each player's library face down with linked free-play permission.",
    node_index=0, startswith="Look at the top card of each player's library, then exile those cards face down. You may play them without paying their mana costs for as long as they remain exiled.",
)


def compile_doctor_doom_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=DOCTOR_DOOM_NAME, node_specs=_DOCTOR_DOOM_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_dooms_time_platform_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=DOOMS_TIME_PLATFORM_NAME, node_specs=(_DOOMS_TIME_PLATFORM_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_dragon_man_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=DRAGON_MAN_NAME, node_specs=(_DRAGON_MAN_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_endless_ranks_of_hydra_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=ENDLESS_RANKS_OF_HYDRA_NAME, node_specs=_ENDLESS_RANKS_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_extract_power_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=EXTRACT_POWER_NAME, node_specs=(_EXTRACT_POWER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(DOCTOR_DOOM_NAME, _DOCTOR_DOOM_SPECS, source="p2_wire_sa_20", expected_node_count=2),
    build_face_handler(DOOMS_TIME_PLATFORM_NAME, (_DOOMS_TIME_PLATFORM_SPEC,), source="p2_wire_sa_20", expected_node_count=1),
    build_face_handler(DRAGON_MAN_NAME, (_DRAGON_MAN_SPEC,), source="p2_wire_sa_20", expected_node_count=3),
    build_face_handler(ENDLESS_RANKS_OF_HYDRA_NAME, _ENDLESS_RANKS_SPECS, source="p2_wire_sa_20", expected_node_count=2),
    build_face_handler(EXTRACT_POWER_NAME, (_EXTRACT_POWER_SPEC,), source="p2_wire_sa_20", expected_node_count=1),
)

__all__ = [
    "DOCTOR_DOOM_NAME",
    "DOOMS_TIME_PLATFORM_NAME",
    "DRAGON_MAN_NAME",
    "ENDLESS_RANKS_OF_HYDRA_NAME",
    "EXTRACT_POWER_NAME",
    "P2_FACE_HANDLERS",
    "compile_doctor_doom_faces",
    "compile_dooms_time_platform_faces",
    "compile_dragon_man_faces",
    "compile_endless_ranks_of_hydra_faces",
    "compile_extract_power_faces",
]
