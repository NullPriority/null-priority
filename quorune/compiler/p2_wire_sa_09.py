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
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

# Canonical oracle clause texts (normalized whitespace)
_SINS_CH2_TEXT = (
    "II — For each opponent, you create a 2/1 red Klingon Warrior creature token with haste."
)
_SINS_CH3_TEXT = (
    "III — Exile target player's graveyard. Each opponent loses life equal to the number of "
    "creature cards exiled this way."
)
_COMMUNICATOR_GRANT_TEXT = (
    'Equipped creature has "Whenever this creature attacks, draw X cards, then you may put up '
    "to X land cards from your hand onto the battlefield tapped, where X is the number of other "
    'creatures you control with a Communicator attached to them."'
)
_TPRING_TEXT = (
    "Kal-if-fee — When T'Pring enters, choose another target creature you control and target "
    "creature an opponent controls. You may have the chosen creatures fight each other. Whenever "
    "a creature that fought this way dies this turn, you draw a card."
)
_BEST_CH1_TEXT = (
    "I — Assimilate target nonartifact creature an opponent controls. (Gain control of it and put "
    "a +1/+1 counter on it. It's a Borg artifact creature and loses all other creature types.)"
)
_BEST_CH3_TEXT = (
    "III — Exile the Borg assimilated with this Saga, then return it to the battlefield under its "
    "owner's control."
)
_BORG_QUEEN_TRIGGER_TEXT = (
    "Whenever The Borg Queen enters or attacks, target opponent exiles cards from the top of "
    "their library until they exile a creature card. Assimilate that card. They put the rest on "
    "the bottom in a random order. (To assimilate a card, put it onto the battlefield under your "
    "control with a +1/+1 counter. It's a Borg artifact creature and loses all other creature types.)"
)
_GUARDIAN_ABILITY_TEXT = (
    "{4}, Sacrifice another nontoken creature: Return that card to the battlefield under its "
    "owner's control at the beginning of the next end step."
)

# Template IDs
SINS_CH2_TEMPLATE_ID = "sins-of-the-father-chapter-2-v1"
SINS_CH3_TEMPLATE_ID = "sins-of-the-father-chapter-3-v1"
COMMUNICATOR_GRANT_TEMPLATE_ID = "starfleet-communicator-attack-draw-lands-v1"
TPRING_FIGHT_TEMPLATE_ID = "tpring-kal-if-fee-fight-draw-v1"
BEST_CH1_TEMPLATE_ID = "best-of-both-worlds-chapter-1-assimilate-v1"
BEST_CH3_TEMPLATE_ID = "best-of-both-worlds-chapter-3-flicker-v1"
BORG_QUEEN_TRIGGER_TEMPLATE_ID = "borg-queen-etb-attack-assimilate-v1"
GUARDIAN_RETURN_TEMPLATE_ID = "guardian-of-forever-sacrifice-return-v1"

# Capability dependency tuples
SINS_OF_THE_FATHER_DEPENDENCIES: tuple[str, ...] = (SINS_OF_THE_FATHER_CAPABILITY,)
STARFLEET_COMMUNICATOR_DEPENDENCIES: tuple[str, ...] = (STARFLEET_COMMUNICATOR_CAPABILITY,)
TPRING_DEPENDENCIES: tuple[str, ...] = (TPRING_CAPABILITY,)
BEST_OF_BOTH_WORLDS_DEPENDENCIES: tuple[str, ...] = (BEST_OF_BOTH_WORLDS_CAPABILITY,)
BORG_QUEEN_DEPENDENCIES: tuple[str, ...] = (BORG_QUEEN_CAPABILITY,)
GUARDIAN_OF_FOREVER_DEPENDENCIES: tuple[str, ...] = (GUARDIAN_OF_FOREVER_CAPABILITY,)


def _norm(text: str, material_line_for: Any) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    capability: str,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str = "battlefield",
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        (capability,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": effect_op, "version": 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_sins_of_the_father_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SINS_OF_THE_FATHER_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_SINS_CH2_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[2].text, material_line_for) != _norm(_SINS_CH3_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1, 2})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=SINS_OF_THE_FATHER_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="saga.chapter.2",
            template_id=SINS_CH2_TEMPLATE_ID,
            effect_op="sins_of_the_father_chapter_2_tokens",
            mechanics=("saga-chapter-2", "cr-111-tokens", "cr-714-sagas"),
            reason="Sins of the Father chapter II requires creating a 2/1 red Klingon Warrior token with haste per opponent.",
        )
        node2 = _wire_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            capability=SINS_OF_THE_FATHER_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="saga.chapter.3",
            template_id=SINS_CH3_TEMPLATE_ID,
            effect_op="sins_of_the_father_chapter_3_exile_drain",
            mechanics=("saga-chapter-3", "cr-406-exile", "cr-714-sagas"),
            reason="Sins of the Father chapter III requires exiling target graveyard and draining each opponent per creature card exiled.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], node1, node2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_starfleet_communicator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != STARFLEET_COMMUNICATOR_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_COMMUNICATOR_GRANT_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=STARFLEET_COMMUNICATOR_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=COMMUNICATOR_GRANT_TEMPLATE_ID,
            effect_op="starfleet_communicator_grant_attack_trigger",
            mechanics=("equipment-granted-trigger", "cr-301-5-equipment", "cr-603-handling-triggered-abilities"),
            reason="Starfleet Communicator requires granting an attack trigger scaling draw and tapped land drops by other Communicator creatures.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], node1, face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tpring_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != TPRING_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_TPRING_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=TPRING_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="permanent.enter.self",
            template_id=TPRING_FIGHT_TEMPLATE_ID,
            effect_op="tpring_kal_if_fee_fight_delayed_draw",
            mechanics=("fight", "delayed-triggered-ability", "cr-701-12-fight", "cr-603-7-delayed-triggered-abilities"),
            reason="T'Pring, Never Parted requires an ETB optional fight between two chosen creatures with a delayed dies-this-turn card draw trigger.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_best_of_both_worlds_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != BEST_OF_BOTH_WORLDS_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_BEST_CH1_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[2].text, material_line_for) != _norm(_BEST_CH3_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 2})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=BEST_OF_BOTH_WORLDS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="saga.chapter.1",
            template_id=BEST_CH1_TEMPLATE_ID,
            effect_op="best_of_both_worlds_chapter_1_assimilate",
            mechanics=("assimilate", "cr-613-layers", "cr-714-sagas"),
            reason="The Best of Both Worlds chapter I requires assimilating a target nonartifact opponent creature with linked tracking.",
        )
        node2 = _wire_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            capability=BEST_OF_BOTH_WORLDS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="saga.chapter.3",
            template_id=BEST_CH3_TEMPLATE_ID,
            effect_op="best_of_both_worlds_chapter_3_flicker",
            mechanics=("assimilate", "cr-400-7-new-object", "cr-607-linked-abilities", "cr-714-sagas"),
            reason="The Best of Both Worlds chapter III requires exiling and returning all linked assimilated permanents under owners' control.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0, face.nodes[1], node2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_borg_queen_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != BORG_QUEEN_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_BORG_QUEEN_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=BORG_QUEEN_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="permanent.enter_or_attack",
            template_id=BORG_QUEEN_TRIGGER_TEMPLATE_ID,
            effect_op="borg_queen_exile_until_creature_assimilate",
            mechanics=("assimilate", "cr-603-handling-triggered-abilities", "cr-613-layers"),
            reason="The Borg Queen requires an ETB/attack trigger exiling until a creature card, assimilating it, and bottoming the rest randomly.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], node1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_guardian_of_forever_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GUARDIAN_OF_FOREVER_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_GUARDIAN_ABILITY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=GUARDIAN_OF_FOREVER_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=GUARDIAN_RETURN_TEMPLATE_ID,
            effect_op="guardian_of_forever_sacrifice_delayed_return",
            mechanics=("cr-602-activating-activated-abilities", "cr-603-7-delayed-triggered-abilities", "cr-400-7-new-object"),
            reason="The Guardian of Forever requires sacrificing another nontoken creature with a delayed next-end-step return under its owner's control.",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], node1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({SINS_OF_THE_FATHER_NAME}),
        compile_fn=compile_sins_of_the_father_faces,
        required_capabilities=SINS_OF_THE_FATHER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({STARFLEET_COMMUNICATOR_NAME}),
        compile_fn=compile_starfleet_communicator_faces,
        required_capabilities=STARFLEET_COMMUNICATOR_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({TPRING_NAME}),
        compile_fn=compile_tpring_faces,
        required_capabilities=TPRING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({BEST_OF_BOTH_WORLDS_NAME}),
        compile_fn=compile_best_of_both_worlds_faces,
        required_capabilities=BEST_OF_BOTH_WORLDS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({BORG_QUEEN_NAME}),
        compile_fn=compile_borg_queen_faces,
        required_capabilities=BORG_QUEEN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GUARDIAN_OF_FOREVER_NAME}),
        compile_fn=compile_guardian_of_forever_faces,
        required_capabilities=GUARDIAN_OF_FOREVER_DEPENDENCIES,
    ),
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
