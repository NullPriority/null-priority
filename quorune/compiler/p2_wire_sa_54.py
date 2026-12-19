"""P2 face-handler wiring for Stage A ``sa-54`` (6 Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Saheeli, Radiant Creator`` ``front:n1`` (energy on Artificer/artifact cast)
- ``Gond Gate`` ``front:n2`` (``{T}: Add {C}.``)
- ``Happily Ever After`` ``front:n1`` (ETB each player gains 5 life and draws a card)
- ``Maze's End`` ``front:n1`` (enters tapped) and ``front:n2`` (``{T}: Add {C}.``)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_54 import (
    CAPABILITY_BIOVISIONARY_WIN,
    CAPABILITY_GOND_GATE_MANA,
    CAPABILITY_GOND_GATE_UNTAPPED,
    CAPABILITY_HAPPILY_EVER_AFTER_WIN,
    CAPABILITY_MAZES_END_ACTIVATE,
    CAPABILITY_SAHEELI_COMBAT_COPY,
    CAPABILITY_WIZENED_MENTOR_TRIGGER,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_54_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
SAHEELI_COMBAT_COPY_DEPS: tuple[str, ...] = (
    "cost.energy.fixed_resolution_payment",
    "token.creation.fixed_copy",
    "token.creation.fixed_haste_then_cleanup",
    "trigger.placement.apnap",
    "trigger.reflexive.fixed_action_result",
)
WIZENED_MENTOR_TRIGGER_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "trigger.usage.once_per_turn",
)
BIOVISIONARY_WIN_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)
GOND_GATE_UNTAPPED_DEPS: tuple[str, ...] = (
    "zone.change.destination_replacement",
)
GOND_GATE_MANA_DEPS: tuple[str, ...] = (
    "mana.activated.fixed_output",
)
HAPPILY_EVER_AFTER_WIN_DEPS: tuple[str, ...] = (
    "quantity_expression.player_half_starting_life_threshold",
    "trigger.placement.apnap",
)
MAZES_END_ACTIVATE_DEPS: tuple[str, ...] = (
    "activation.source_zone_change.owner_hand",
    "zone.change.destination_replacement",
)

SAHEELI_COMBAT_COPY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_SAHEELI_COMBAT_COPY, *SAHEELI_COMBAT_COPY_DEPS})
)
WIZENED_MENTOR_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_WIZENED_MENTOR_TRIGGER, *WIZENED_MENTOR_TRIGGER_DEPS})
)
BIOVISIONARY_WIN_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BIOVISIONARY_WIN, *BIOVISIONARY_WIN_DEPS})
)
GOND_GATE_UNTAPPED_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_GOND_GATE_UNTAPPED, *GOND_GATE_UNTAPPED_DEPS})
)
GOND_GATE_MANA_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_GOND_GATE_MANA, *GOND_GATE_MANA_DEPS})
)
GOND_GATE_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*GOND_GATE_UNTAPPED_CAPS, *GOND_GATE_MANA_CAPS})
)
HAPPILY_EVER_AFTER_WIN_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_HAPPILY_EVER_AFTER_WIN, *HAPPILY_EVER_AFTER_WIN_DEPS})
)
MAZES_END_ACTIVATE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_MAZES_END_ACTIVATE, *MAZES_END_ACTIVATE_DEPS})
)

_SAHEELI_COMBAT_TEXT = (
    "At the beginning of combat on your turn, you may pay {E}{E}{E}. When you do, create "
    "a token that's a copy of target permanent you control, except it's a 5/5 artifact "
    "creature in addition to its other types and has haste. Sacrifice it at the beginning "
    "of the next end step."
)
_WIZENED_MENTOR_TEXT = (
    "Whenever an opponent activates an ability of a permanent that isn't a mana ability, "
    "you create a 1/1 white Zombie creature token. This ability triggers only once each turn."
)
_BIOVISIONARY_TEXT = (
    "At the beginning of the end step, if you control four or more creatures named "
    "Biovisionary, you win the game."
)
_GOND_GATE_UNTAPPED_TEXT = "Gates you control enter untapped."
_GOND_GATE_MANA_TEXT = (
    "{T}: Add one mana of any color that a Gate you control could produce."
)
_HAPPILY_EVER_AFTER_TEXT = (
    "At the beginning of your upkeep, if there are five colors among permanents you "
    "control, there are six or more card types among permanents you control and/or cards "
    "in your graveyard, and your life total is greater than or equal to your starting life "
    "total, you win the game."
)
_MAZES_END_TEXT = (
    "{3}, {T}, Return this land to its owner's hand: Search your library for a Gate card, "
    "put it onto the battlefield, then shuffle. If you control ten or more Gates with "
    "different names, you win the game."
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


def compile_saheeli_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Saheeli, Radiant Creator" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _SAHEELI_COMBAT_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (energy on Artificer/artifact cast) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="phase.beginning_of_combat",
            template_id="p2-sa-54-saheeli-combat-copy-v1",
            operation="p2_sa_54_saheeli_combat_copy",
            mechanics=(
                "p2-sa-54-saheeli-energy-reflexive-copy",
                "cr-107-14",
                "cr-603-12",
                "cr-707-9b",
            ),
            required_capabilities=SAHEELI_COMBAT_COPY_CAPS,
            reason=(
                "Saheeli beginning-of-combat optional {E}{E}{E} reflexive copy token "
                "(5/5 artifact creature with haste, sacrifice at next end step)."
            ),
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


def compile_wizened_mentor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Wizened Mentor" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _WIZENED_MENTOR_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="ability.activated_nonmana",
            template_id="p2-sa-54-wizened-mentor-v1",
            operation="p2_sa_54_wizened_mentor_zombie",
            mechanics=(
                "p2-sa-54-opponent-nonmana-once-per-turn",
                "cr-602-2",
                "cr-603-2g",
                "cr-605-1a",
            ),
            required_capabilities=WIZENED_MENTOR_TRIGGER_CAPS,
            reason=(
                "Wizened Mentor creates a 1/1 white Zombie token once each turn when an "
                "opponent activates a nonmana ability of a permanent."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_biovisionary_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Biovisionary" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _BIOVISIONARY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="phase.beginning_of_end_step",
            template_id="p2-sa-54-biovisionary-win-v1",
            operation="p2_sa_54_biovisionary_win",
            mechanics=(
                "p2-sa-54-biovisionary-intervening-if-win",
                "cr-104-2b",
                "cr-513-1",
                "cr-603-4",
            ),
            required_capabilities=BIOVISIONARY_WIN_CAPS,
            reason=(
                "Biovisionary intervening-if end step trigger checks for four or more "
                "creatures named Biovisionary at trigger and resolution."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_gond_gate_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Gond Gate" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not (
            _node_matches(n0, _GOND_GATE_UNTAPPED_TEXT, material_line_for)
            and _node_matches(n2, _GOND_GATE_MANA_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        # Preserve already-exact front:n2 ({T}: Add {C}.) untouched!
        preserved_ids = set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-54-gond-gate-untapped-v1",
            operation="p2_sa_54_gond_gate_untapped",
            mechanics=(
                "p2-sa-54-gates-enter-untapped",
                "cr-205-3i",
                "cr-614-1c",
                "cr-614-12",
            ),
            required_capabilities=GOND_GATE_UNTAPPED_CAPS,
            reason="Gond Gate causes Gates you control to enter the battlefield untapped.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="mana_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-54-gond-gate-mana-v1",
            operation="p2_sa_54_gond_gate_mana",
            mechanics=(
                "p2-sa-54-gate-any-color-mana",
                "cr-105-1",
                "cr-205-3i",
                "cr-605-1a",
            ),
            required_capabilities=GOND_GATE_MANA_CAPS,
            reason=(
                "Gond Gate adds one mana of any color that a Gate you control could produce."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_happily_ever_after_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Happily Ever After" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _HAPPILY_EVER_AFTER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (ETB each player gains 5 life and draws) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="phase.beginning_of_upkeep",
            template_id="p2-sa-54-happily-ever-after-win-v1",
            operation="p2_sa_54_happily_ever_after_win",
            mechanics=(
                "p2-sa-54-happily-intervening-if-win",
                "cr-104-2b",
                "cr-105-2",
                "cr-503-1",
                "cr-603-4",
            ),
            required_capabilities=HAPPILY_EVER_AFTER_WIN_CAPS,
            reason=(
                "Happily Ever After intervening-if upkeep trigger checks 5 colors, 6+ card "
                "types among permanents/graveyard, and life >= starting life."
            ),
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


def compile_mazes_end_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Maze's End" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _MAZES_END_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (enters tapped) and front:n2 ({T}: Add {C}.) untouched!
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-54-mazes-end-activate-v1",
            operation="p2_sa_54_mazes_end_activate",
            mechanics=(
                "p2-sa-54-mazes-end-search-gate-win",
                "cr-104-2b",
                "cr-205-3i",
                "cr-602-2",
                "cr-701-23",
            ),
            required_capabilities=MAZES_END_ACTIVATE_CAPS,
            reason=(
                "Maze's End returns itself as part of cost, searches for a Gate card onto "
                "the battlefield, shuffles, and wins if ten or more distinct Gates are controlled."
            ),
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
        frozenset({"Saheeli, Radiant Creator"}),
        compile_saheeli_faces,
        required_capabilities=SAHEELI_COMBAT_COPY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Wizened Mentor"}),
        compile_wizened_mentor_faces,
        required_capabilities=WIZENED_MENTOR_TRIGGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Biovisionary"}),
        compile_biovisionary_faces,
        required_capabilities=BIOVISIONARY_WIN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Gond Gate"}),
        compile_gond_gate_faces,
        required_capabilities=GOND_GATE_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Happily Ever After"}),
        compile_happily_ever_after_faces,
        required_capabilities=HAPPILY_EVER_AFTER_WIN_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Maze's End"}),
        compile_mazes_end_faces,
        required_capabilities=MAZES_END_ACTIVATE_CAPS,
    ),
)

__all__ = [
    "BIOVISIONARY_WIN_CAPS",
    "BIOVISIONARY_WIN_DEPS",
    "GOND_GATE_ALL_CAPS",
    "GOND_GATE_MANA_CAPS",
    "GOND_GATE_MANA_DEPS",
    "GOND_GATE_UNTAPPED_CAPS",
    "GOND_GATE_UNTAPPED_DEPS",
    "HAPPILY_EVER_AFTER_WIN_CAPS",
    "HAPPILY_EVER_AFTER_WIN_DEPS",
    "MAZES_END_ACTIVATE_CAPS",
    "MAZES_END_ACTIVATE_DEPS",
    "P2_FACE_HANDLERS",
    "SAHEELI_COMBAT_COPY_CAPS",
    "SAHEELI_COMBAT_COPY_DEPS",
    "WIZENED_MENTOR_TRIGGER_CAPS",
    "WIZENED_MENTOR_TRIGGER_DEPS",
    "compile_biovisionary_faces",
    "compile_gond_gate_faces",
    "compile_happily_ever_after_faces",
    "compile_mazes_end_faces",
    "compile_saheeli_faces",
    "compile_wizened_mentor_faces",
]
