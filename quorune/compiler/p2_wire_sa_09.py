"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_sa_09.py`` cards.

Covers all 6 cards in Stage A ``sa-09`` (2026-11-13 TRC Commander precons):
- Sins of the Father (preserves exact chapter I; wires chapters II and III)
- Starfleet Communicator (preserves exact cast trigger and Equip {1}; wires granted ability)
- T'Pring, Never Parted (wires Kal-if-fee ETB fight + delayed dies draw trigger)
- The Best of Both Worlds (preserves exact chapter II; wires chapters I and III)
- The Borg Queen (preserves exact artifact creature anthem; wires ETB/attack assimilate trigger)
- The Guardian of Forever (preserves exact Defender; wires {4}, sacrifice nontoken delayed return)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_09 import (
    BEST_OF_BOTH_WORLDS_CAPABILITY,
    BEST_OF_BOTH_WORLDS_NAME,
    BORG_QUEEN_CAPABILITY,
    BORG_QUEEN_NAME,
    GUARDIAN_OF_FOREVER_CAPABILITY,
    GUARDIAN_OF_FOREVER_NAME,
    SINS_OF_THE_FATHER_CAPABILITY,
    SINS_OF_THE_FATHER_NAME,
    STARFLEET_COMMUNICATOR_CAPABILITY,
    STARFLEET_COMMUNICATOR_NAME,
    TPRING_CAPABILITY,
    TPRING_NAME,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

SINS_CH2_TEMPLATE_ID = "sins-of-the-father-chapter-2-v1"
SINS_CH3_TEMPLATE_ID = "sins-of-the-father-chapter-3-v1"
COMMUNICATOR_GRANT_TEMPLATE_ID = "starfleet-communicator-attack-draw-lands-v1"
TPRING_FIGHT_TEMPLATE_ID = "tpring-kal-if-fee-fight-draw-v1"
BEST_CH1_TEMPLATE_ID = "best-of-both-worlds-chapter-1-assimilate-v1"
BEST_CH3_TEMPLATE_ID = "best-of-both-worlds-chapter-3-flicker-v1"
BORG_QUEEN_TRIGGER_TEMPLATE_ID = "borg-queen-etb-attack-assimilate-v1"
GUARDIAN_RETURN_TEMPLATE_ID = "guardian-of-forever-sacrifice-return-v1"

SINS_OF_THE_FATHER_DEPENDENCIES: tuple[str, ...] = (SINS_OF_THE_FATHER_CAPABILITY,)
STARFLEET_COMMUNICATOR_DEPENDENCIES: tuple[str, ...] = (STARFLEET_COMMUNICATOR_CAPABILITY,)
TPRING_DEPENDENCIES: tuple[str, ...] = (TPRING_CAPABILITY,)
BEST_OF_BOTH_WORLDS_DEPENDENCIES: tuple[str, ...] = (BEST_OF_BOTH_WORLDS_CAPABILITY,)
BORG_QUEEN_DEPENDENCIES: tuple[str, ...] = (BORG_QUEEN_CAPABILITY,)
GUARDIAN_OF_FOREVER_DEPENDENCIES: tuple[str, ...] = (GUARDIAN_OF_FOREVER_CAPABILITY,)

_SINS_SPECS = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.2",
        template_id=SINS_CH2_TEMPLATE_ID,
        effects=({"op": "sins_of_the_father_chapter_2_tokens", "version": 1},),
        capability_deps=SINS_OF_THE_FATHER_DEPENDENCIES,
        mechanics=("saga-chapter-2", "cr-111-tokens", "cr-714-sagas"),
        reason="Sins of the Father chapter II requires creating a 2/1 red Klingon Warrior token with haste per opponent.",
        node_index=1,
        exact_material="II — For each opponent, you create a 2/1 red Klingon Warrior creature token with haste.",
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.3",
        template_id=SINS_CH3_TEMPLATE_ID,
        effects=({"op": "sins_of_the_father_chapter_3_exile_drain", "version": 1},),
        capability_deps=SINS_OF_THE_FATHER_DEPENDENCIES,
        mechanics=("saga-chapter-3", "cr-406-exile", "cr-714-sagas"),
        reason="Sins of the Father chapter III requires exiling target graveyard and draining each opponent per creature card exiled.",
        node_index=2,
        exact_material=(
            "III — Exile target player's graveyard. Each opponent loses life equal to the number of "
            "creature cards exiled this way."
        ),
    ),
)

_COMMUNICATOR_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event="continuous",
    template_id=COMMUNICATOR_GRANT_TEMPLATE_ID,
    effects=({"op": "starfleet_communicator_grant_attack_trigger", "version": 1},),
    capability_deps=STARFLEET_COMMUNICATOR_DEPENDENCIES,
    mechanics=("equipment-granted-trigger", "cr-301-5-equipment", "cr-603-handling-triggered-abilities"),
    reason="Starfleet Communicator requires granting an attack trigger scaling draw and tapped land drops by other Communicator creatures.",
    node_index=1,
    exact_material=(
        'Equipped creature has "Whenever this creature attacks, draw X cards, then you may put up '
        "to X land cards from your hand onto the battlefield tapped, where X is the number of other "
        'creatures you control with a Communicator attached to them."'
    ),
)

_TPRING_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter.self",
    template_id=TPRING_FIGHT_TEMPLATE_ID,
    effects=({"op": "tpring_kal_if_fee_fight_delayed_draw", "version": 1},),
    capability_deps=TPRING_DEPENDENCIES,
    mechanics=("fight", "delayed-triggered-ability", "cr-701-12-fight", "cr-603-7-delayed-triggered-abilities"),
    reason="T'Pring, Never Parted requires an ETB optional fight between two chosen creatures with a delayed dies-this-turn card draw trigger.",
    node_index=0,
    exact_material=(
        "Kal-if-fee — When T'Pring enters, choose another target creature you control and target "
        "creature an opponent controls. You may have the chosen creatures fight each other. Whenever "
        "a creature that fought this way dies this turn, you draw a card."
    ),
)

_BEST_SPECS = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.1",
        template_id=BEST_CH1_TEMPLATE_ID,
        effects=({"op": "best_of_both_worlds_chapter_1_assimilate", "version": 1},),
        capability_deps=BEST_OF_BOTH_WORLDS_DEPENDENCIES,
        mechanics=("assimilate", "cr-613-layers", "cr-714-sagas"),
        reason="The Best of Both Worlds chapter I requires assimilating a target nonartifact opponent creature with linked tracking.",
        node_index=0,
        exact_material="I — Assimilate target nonartifact creature an opponent controls.",
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="saga.chapter.3",
        template_id=BEST_CH3_TEMPLATE_ID,
        effects=({"op": "best_of_both_worlds_chapter_3_flicker", "version": 1},),
        capability_deps=BEST_OF_BOTH_WORLDS_DEPENDENCIES,
        mechanics=("assimilate", "cr-400-7-new-object", "cr-607-linked-abilities", "cr-714-sagas"),
        reason="The Best of Both Worlds chapter III requires exiling and returning all linked assimilated permanents under owners' control.",
        node_index=2,
        exact_material=(
            "III — Exile the Borg assimilated with this Saga, then return it to the battlefield under its "
            "owner's control."
        ),
    ),
)

_BORG_QUEEN_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="permanent.enter_or_attack",
    template_id=BORG_QUEEN_TRIGGER_TEMPLATE_ID,
    effects=({"op": "borg_queen_exile_until_creature_assimilate", "version": 1},),
    capability_deps=BORG_QUEEN_DEPENDENCIES,
    mechanics=("assimilate", "cr-603-handling-triggered-abilities", "cr-613-layers"),
    reason="The Borg Queen requires an ETB/attack trigger exiling until a creature card, assimilating it, and bottoming the rest randomly.",
    node_index=1,
    exact_material=(
        "Whenever The Borg Queen enters or attacks, target opponent exiles cards from the top of "
        "their library until they exile a creature card. Assimilate that card. They put the rest on "
        "the bottom in a random order."
    ),
)

_GUARDIAN_SPEC = NodeWireSpec(
    kind="activated_ability",
    active_zone="battlefield",
    event="activate",
    template_id=GUARDIAN_RETURN_TEMPLATE_ID,
    effects=({"op": "guardian_of_forever_sacrifice_delayed_return", "version": 1},),
    capability_deps=GUARDIAN_OF_FOREVER_DEPENDENCIES,
    mechanics=("cr-602-activating-activated-abilities", "cr-603-7-delayed-triggered-abilities", "cr-400-7-new-object"),
    reason="The Guardian of Forever requires sacrificing another nontoken creature with a delayed next-end-step return under its owner's control.",
    node_index=1,
    exact_material=(
        "{4}, Sacrifice another nontoken creature: Return that card to the battlefield under its "
        "owner's control at the beginning of the next end step."
    ),
)


def compile_sins_of_the_father_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=SINS_OF_THE_FATHER_NAME, node_specs=_SINS_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_starfleet_communicator_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=STARFLEET_COMMUNICATOR_NAME, node_specs=(_COMMUNICATOR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_tpring_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=TPRING_NAME, node_specs=(_TPRING_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_best_of_both_worlds_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=BEST_OF_BOTH_WORLDS_NAME, node_specs=_BEST_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_borg_queen_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=BORG_QUEEN_NAME, node_specs=(_BORG_QUEEN_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_guardian_of_forever_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=GUARDIAN_OF_FOREVER_NAME, node_specs=(_GUARDIAN_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(SINS_OF_THE_FATHER_NAME, _SINS_SPECS, expected_node_count=3),
    build_face_handler(STARFLEET_COMMUNICATOR_NAME, (_COMMUNICATOR_SPEC,), expected_node_count=3),
    build_face_handler(TPRING_NAME, (_TPRING_SPEC,), expected_node_count=1),
    build_face_handler(BEST_OF_BOTH_WORLDS_NAME, _BEST_SPECS, expected_node_count=3),
    build_face_handler(BORG_QUEEN_NAME, (_BORG_QUEEN_SPEC,), expected_node_count=2),
    build_face_handler(GUARDIAN_OF_FOREVER_NAME, (_GUARDIAN_SPEC,), expected_node_count=2),
)

__all__ = [
    "BEST_CH1_TEMPLATE_ID",
    "BEST_CH3_TEMPLATE_ID",
    "BEST_OF_BOTH_WORLDS_DEPENDENCIES",
    "BORG_QUEEN_DEPENDENCIES",
    "BORG_QUEEN_TRIGGER_TEMPLATE_ID",
    "COMMUNICATOR_GRANT_TEMPLATE_ID",
    "GUARDIAN_OF_FOREVER_DEPENDENCIES",
    "GUARDIAN_RETURN_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "SINS_CH2_TEMPLATE_ID",
    "SINS_CH3_TEMPLATE_ID",
    "SINS_OF_THE_FATHER_DEPENDENCIES",
    "STARFLEET_COMMUNICATOR_DEPENDENCIES",
    "TPRING_DEPENDENCIES",
    "TPRING_FIGHT_TEMPLATE_ID",
    "compile_best_of_both_worlds_faces",
    "compile_borg_queen_faces",
    "compile_guardian_of_forever_faces",
    "compile_sins_of_the_father_faces",
    "compile_starfleet_communicator_faces",
    "compile_tpring_faces",
]
