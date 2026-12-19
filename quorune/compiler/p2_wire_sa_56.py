"""P2 face-handler wiring for Stage A ``sa-56`` (6 Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Fear of Burning Alive`` ``front:n1`` (ETB 4 damage to each opponent)
- ``Glitch Interpreter`` ``front:n2`` (colorless creatures combat damage draw)
- ``Into the Pit`` ``front:n1`` (look at top card of library any time)
- ``Kefnet the Mindful`` ``front:n1`` (Flying, indestructible) and ``front:n2``
  (can't attack or block unless seven or more cards in hand)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_56 import (
    CAPABILITY_DISORIENTING_CHOICE,
    CAPABILITY_EXPERIMENTAL_LAB,
    CAPABILITY_FEAR_OF_BURNING_ALIVE,
    CAPABILITY_GLITCH_INTERPRETER,
    CAPABILITY_INTO_THE_PIT,
    CAPABILITY_KEFNET_ACTIVATED,
    CAPABILITY_STAFF_ROOM,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_56_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
DISORIENTING_CHOICE_DEPS: tuple[str, ...] = (
    "library.search.any_number_land_type_tapped",
    "zone.change.destination_replacement",
)
EXPERIMENTAL_LAB_DEPS: tuple[str, ...] = (
    "counter.characteristic.keyword",
    "keyword_action.manifest_dread",
    "trigger.event.room_unlock",
    "trigger.placement.apnap",
)
STAFF_ROOM_DEPS: tuple[str, ...] = (
    "state_query.permanent.face_down_creature",
    "trigger.event.normalized_damage",
    "trigger.event.turn_face_up_actor",
    "trigger.placement.apnap",
)
FEAR_OF_BURNING_ALIVE_DEPS: tuple[str, ...] = (
    "condition.history.graveyard_card_types",
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.trigger.noncombat",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)
GLITCH_INTERPRETER_DEPS: tuple[str, ...] = (
    "keyword_action.manifest_dread",
    "permanent.return.owner_hand",
    "state_query.permanent.face_down_creature",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
INTO_THE_PIT_DEPS: tuple[str, ...] = (
    "casting.cost.modifier.fixed_query",
    "library.visibility.top.static",
)
KEFNET_ACTIVATED_DEPS: tuple[str, ...] = (
    "permanent.return.owner_hand",
    "zone.draw.library_to_hand",
)

DISORIENTING_CHOICE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_DISORIENTING_CHOICE, *DISORIENTING_CHOICE_DEPS})
)
EXPERIMENTAL_LAB_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_EXPERIMENTAL_LAB, *EXPERIMENTAL_LAB_DEPS})
)
STAFF_ROOM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_STAFF_ROOM, *STAFF_ROOM_DEPS})
)
EXPERIMENTAL_LAB_ROOM_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*EXPERIMENTAL_LAB_CAPS, *STAFF_ROOM_CAPS})
)
FEAR_OF_BURNING_ALIVE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_FEAR_OF_BURNING_ALIVE, *FEAR_OF_BURNING_ALIVE_DEPS})
)
GLITCH_INTERPRETER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_GLITCH_INTERPRETER, *GLITCH_INTERPRETER_DEPS})
)
INTO_THE_PIT_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_INTO_THE_PIT, *INTO_THE_PIT_DEPS})
)
KEFNET_ACTIVATED_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_KEFNET_ACTIVATED, *KEFNET_ACTIVATED_DEPS})
)

_DISORIENTING_CHOICE_TEXT = (
    "For each opponent, choose up to one target artifact or enchantment that player controls. "
    "For each permanent chosen this way, its controller may exile it. Then if one or more of "
    "the chosen permanents are still on the battlefield, you search your library for up to that "
    "many land cards, put them onto the battlefield tapped, then shuffle."
)
_EXPERIMENTAL_LAB_TEXT = (
    "When you unlock this door, manifest dread, then put two +1/+1 counters and a trample "
    "counter on that creature."
)
_STAFF_ROOM_TEXT = (
    "Whenever a creature you control deals combat damage to a player, turn that creature "
    "face up or put a +1/+1 counter on it."
)
_FEAR_OF_BURNING_ALIVE_TEXT = (
    "Delirium — Whenever a source you control deals noncombat damage to an opponent, if there "
    "are four or more card types among cards in your graveyard, this creature deals that amount "
    "of damage to target creature that player controls."
)
_GLITCH_INTERPRETER_TEXT = (
    "When this creature enters, if you control no face-down permanents, return this creature "
    "to its owner's hand and manifest dread."
)
_INTO_THE_PIT_TEXT = (
    "You may cast spells from the top of your library by sacrificing a nonland permanent "
    "in addition to paying their other costs."
)
_KEFNET_ACTIVATED_TEXT = (
    "{3}{U}: Draw a card, then you may return a land you control to its owner's hand."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=None,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_disorienting_choice_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Disorienting Choice" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(node, _DISORIENTING_CHOICE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-56-disorienting-choice-v1",
            operation="p2_sa_56_disorienting_choice",
            mechanics=("p2-sa-56-disorienting-choice", "cr-101-4", "cr-608-2b"),
            required_capabilities=DISORIENTING_CHOICE_CAPS,
            reason="Disorienting Choice lets opponents choose in turn order to exile artifacts/enchantments simultaneously, then ramps up to remaining count.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_experimental_lab_staff_room_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name == "Experimental Lab" and len(face.nodes) == 1:
            node = face.nodes[0]
            if not _node_matches(node, _EXPERIMENTAL_LAB_TEXT, material_line_for):
                updated.append(face)
                continue
            residuals: list[Any] = []
            wired = _wire_node(
                face=face,
                node=node,
                residuals=residuals,
                kind="triggered_ability",
                active_zone="battlefield",
                event="room.unlock",
                template_id="p2-sa-56-experimental-lab-v1",
                operation="p2_sa_56_experimental_lab",
                mechanics=("p2-sa-56-unlock-manifest-dread-counters", "cr-701-62", "cr-709-5e"),
                required_capabilities=EXPERIMENTAL_LAB_CAPS,
                reason="Experimental Lab unlock trigger manifests dread and puts two +1/+1 counters and a trample counter on that creature.",
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=(wired,),
                    residuals=tuple(residuals),
                )
            )
        elif face.face_name == "Staff Room" and len(face.nodes) == 1:
            node = face.nodes[0]
            if not _node_matches(node, _STAFF_ROOM_TEXT, material_line_for):
                updated.append(face)
                continue
            residuals = []
            wired = _wire_node(
                face=face,
                node=node,
                residuals=residuals,
                kind="triggered_ability",
                active_zone="battlefield",
                event="creature.deals_combat_damage_to_player",
                template_id="p2-sa-56-staff-room-v1",
                operation="p2_sa_56_staff_room",
                mechanics=("p2-sa-56-combat-damage-turn-face-up-or-counter", "cr-708-6", "cr-708-7"),
                required_capabilities=STAFF_ROOM_CAPS,
                reason="Staff Room combat-damage trigger turns the creature face up or puts a +1/+1 counter on it.",
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=(wired,),
                    residuals=tuple(residuals),
                )
            )
        else:
            updated.append(face)
    return tuple(updated)


def compile_fear_of_burning_alive_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Fear of Burning Alive" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _FEAR_OF_BURNING_ALIVE_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (ETB 4 damage to each opponent) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="source.deals_noncombat_damage_to_opponent",
            template_id="p2-sa-56-fear-of-burning-alive-v1",
            operation="p2_sa_56_fear_of_burning_alive",
            mechanics=("p2-sa-56-delirium-noncombat-damage", "cr-120-3", "cr-207-2c", "cr-603-4"),
            required_capabilities=FEAR_OF_BURNING_ALIVE_CAPS,
            reason="Fear of Burning Alive Delirium trigger deals equal damage to target creature that opponent controls.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_glitch_interpreter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Glitch Interpreter" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n0, _GLITCH_INTERPRETER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n2 (colorless combat damage draw) untouched!
        preserved_ids = set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enters",
            template_id="p2-sa-56-glitch-interpreter-v1",
            operation="p2_sa_56_glitch_interpreter",
            mechanics=("p2-sa-56-no-face-down-bounce-manifest-dread", "cr-603-4", "cr-701-62"),
            required_capabilities=GLITCH_INTERPRETER_CAPS,
            reason="Glitch Interpreter ETB trigger bounces self and manifests dread when controller has no face-down permanents.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_into_the_pit_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Into the Pit" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _INTO_THE_PIT_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (look at top card of library any time) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-56-into-the-pit-v1",
            operation="p2_sa_56_into_the_pit",
            mechanics=("p2-sa-56-cast-top-sacrifice-nonland", "cr-401-5", "cr-601-2b", "cr-601-2h"),
            required_capabilities=INTO_THE_PIT_CAPS,
            reason="Into the Pit permits casting spells from top of library by sacrificing a nonland permanent as an additional cost.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kefnet_the_mindful_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Kefnet the Mindful" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _KEFNET_ACTIVATED_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (keywords) and front:n2 (attack/block restriction) untouched!
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-56-kefnet-activated-v1",
            operation="p2_sa_56_kefnet_activated",
            mechanics=("p2-sa-56-draw-then-may-return-land", "cr-121-1", "cr-602-2", "cr-608-2c"),
            required_capabilities=KEFNET_ACTIVATED_CAPS,
            reason="Kefnet activated ability draws a card, then optionally returns a land you control to its owner's hand.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Disorienting Choice"}),
        compile_disorienting_choice_faces,
        required_capabilities=DISORIENTING_CHOICE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Experimental Lab", "Staff Room"}),
        compile_experimental_lab_staff_room_faces,
        required_capabilities=EXPERIMENTAL_LAB_ROOM_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Fear of Burning Alive"}),
        compile_fear_of_burning_alive_faces,
        required_capabilities=FEAR_OF_BURNING_ALIVE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Glitch Interpreter"}),
        compile_glitch_interpreter_faces,
        required_capabilities=GLITCH_INTERPRETER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Into the Pit"}),
        compile_into_the_pit_faces,
        required_capabilities=INTO_THE_PIT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Kefnet the Mindful"}),
        compile_kefnet_the_mindful_faces,
        required_capabilities=KEFNET_ACTIVATED_CAPS,
    ),
)

__all__ = [
    "DISORIENTING_CHOICE_CAPS",
    "DISORIENTING_CHOICE_DEPS",
    "EXPERIMENTAL_LAB_CAPS",
    "EXPERIMENTAL_LAB_DEPS",
    "EXPERIMENTAL_LAB_ROOM_ALL_CAPS",
    "FEAR_OF_BURNING_ALIVE_CAPS",
    "FEAR_OF_BURNING_ALIVE_DEPS",
    "GLITCH_INTERPRETER_CAPS",
    "GLITCH_INTERPRETER_DEPS",
    "INTO_THE_PIT_CAPS",
    "INTO_THE_PIT_DEPS",
    "KEFNET_ACTIVATED_CAPS",
    "KEFNET_ACTIVATED_DEPS",
    "P2_FACE_HANDLERS",
    "STAFF_ROOM_CAPS",
    "STAFF_ROOM_DEPS",
    "compile_disorienting_choice_faces",
    "compile_experimental_lab_staff_room_faces",
    "compile_fear_of_burning_alive_faces",
    "compile_glitch_interpreter_faces",
    "compile_into_the_pit_faces",
    "compile_kefnet_the_mindful_faces",
]
