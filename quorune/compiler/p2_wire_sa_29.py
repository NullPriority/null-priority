"""P2 face-handler wiring for the ``sa-29`` Commander precon family.

Covers the 5 residual cards in ``quorune/rules/p2_sa_29.py``:
- The Spear of Bashenga (preserves ``front:n2`` and ``front:n4`` exact; wires ``front:n1`` and ``front:n3``)
- Tri-Sentinel, Act of Vengeance (preserves ``front:n1`` and ``front:n3`` exact; wires ``front:n2``)
- Typhoid Mary, Fractured (wires modal attack trigger spanning ``front:n1..n4``)
- Ultimate Nullification (wires ``front:n1``)
- Vision, Synthezoid Avenger (preserves ``front:n1`` exact; wires modal cast trigger spanning ``front:n2..n4``)

``Villainous Hideout`` is already ``exact`` and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_29 import (
    CAPABILITY_SPEAR_OF_BASHENGA,
    CAPABILITY_TRI_SENTINEL,
    CAPABILITY_TYPHOID_MARY,
    CAPABILITY_ULTIMATE_NULLIFICATION,
    CAPABILITY_VISION_SYNTHEZOID_AVENGER,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_29_version"

SPEAR_DEPS: tuple[str, ...] = (
    "monarch.become_controller",
    "permanent.destroy.effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
TRI_SENTINEL_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
TYPHOID_MARY_DEPS: tuple[str, ...] = (
    "choice.modal.fixed_one",
    "life.change.effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ULTIMATE_NULLIFICATION_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "casting.additional_cost.announced_creature_sacrifice",
    "permanent.exile.effect",
    "zone.change.destination_replacement",
)
VISION_DEPS: tuple[str, ...] = (
    "choice.modal.fixed_one",
    "counter.producer.fixed_effect",
    "permanent.phasing.fixed_phase_out",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

SPEAR_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_SPEAR_OF_BASHENGA, *SPEAR_DEPS}))
TRI_SENTINEL_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_TRI_SENTINEL, *TRI_SENTINEL_DEPS}))
TYPHOID_MARY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_TYPHOID_MARY, *TYPHOID_MARY_DEPS}))
ULTIMATE_NULLIFICATION_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ULTIMATE_NULLIFICATION, *ULTIMATE_NULLIFICATION_DEPS})
)
VISION_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_VISION_SYNTHEZOID_AVENGER, *VISION_DEPS}))

_SPEAR_ETB_TEXT = "When The Spear of Bashenga enters, if there is no monarch, you become the monarch."
_SPEAR_ATTACK_TEXT = (
    "Whenever equipped creature attacks the monarch, destroy target tapped nonland permanent that player controls."
)
_TRI_SENTINEL_ETB_TEXT = (
    "When Tri-Sentinel enters, for each opponent, Tri-Sentinel deals 3 damage to up to one target creature that player controls."
)
_TYPHOID_MARY_HEADER_TEXT = (
    "Whenever Typhoid Mary attacks, choose one at random. If you discarded a card this turn, you choose one instead."
)
_ULTIMATE_NULLIFICATION_TEXT = (
    "As an additional cost to cast this spell, sacrifice a legendary creature.\n"
    "Exile all creatures and graveyards. Put Ultimate Nullification on the bottom of its owner's library."
)
_VISION_HEADER_TEXT = (
    "Whenever a player casts a spell, if it isn't that player's turn, choose one —"
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _make_wired_node(
    *,
    face: OracleFaceIR,
    node_id: str,
    span: SourceSpan,
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    residuals: list[Any],
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    text = face.oracle_text[span.start:span.end]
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
        node_id=node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated sa-29 rules helpers execute outside generic SemanticProgram ops.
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


def compile_spear_of_bashenga_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "The Spear of Bashenga"
            or len(nodes) != 4
            or not _node_matches(nodes[0], _SPEAR_ETB_TEXT, material_line_for)
            or not _node_matches(nodes[2], _SPEAR_ATTACK_TEXT, material_line_for)
            or not nodes[1].exact
            or not nodes[3].exact
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _make_wired_node(
            face=face,
            node_id=nodes[0].node_id,
            span=nodes[0].span,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-sa-29-spear-of-bashenga-etb-v1",
            operation="p2_sa_29_spear_of_bashenga_etb",
            mechanics=("p2-sa-29-monarch-etb", "cr-603-4-intervening-if", "cr-724-the-monarch"),
            required_capabilities=SPEAR_CAPS,
            reason="The Spear of Bashenga ETB requires intervening-if monarch grant.",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n3 = _make_wired_node(
            face=face,
            node_id=nodes[2].node_id,
            span=nodes[2].span,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-29-spear-of-bashenga-attack-v1",
            operation="p2_sa_29_spear_of_bashenga_attack",
            mechanics=("p2-sa-29-equipped-attacks-monarch", "cr-301-5-equipment", "cr-701-7-destroy"),
            required_capabilities=SPEAR_CAPS,
            reason="The Spear of Bashenga attack trigger requires monarch defender binding and tapped nonland target destruction.",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, nodes[1], n3, nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tri_sentinel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Tri-Sentinel, Act of Vengeance"
            or len(nodes) != 3
            or not _node_matches(nodes[1], _TRI_SENTINEL_ETB_TEXT, material_line_for)
            or not nodes[0].exact
            or not nodes[2].exact
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n2 = _make_wired_node(
            face=face,
            node_id=nodes[1].node_id,
            span=nodes[1].span,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-sa-29-tri-sentinel-etb-v1",
            operation="p2_sa_29_tri_sentinel_etb",
            mechanics=("p2-sa-29-each-opponent-up-to-one-damage", "cr-120-3-damage", "cr-608-2b-partial-resolution"),
            required_capabilities=TRI_SENTINEL_CAPS,
            reason="Tri-Sentinel ETB requires per-opponent up-to-one creature targeting with 3 damage.",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n2, nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_typhoid_mary_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Typhoid Mary, Fractured"
            or len(nodes) != 4
            or not _node_matches(nodes[0], _TYPHOID_MARY_HEADER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(nodes[0].span.start, nodes[3].span.end, nodes[0].span.line)
        modal_node = _make_wired_node(
            face=face,
            node_id=nodes[0].node_id,
            span=full_span,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id="p2-sa-29-typhoid-mary-attack-v1",
            operation="p2_sa_29_typhoid_mary_attack",
            mechanics=("p2-sa-29-modal-random-or-discard-choice", "cr-700-2-modal", "cr-508-1-attacks"),
            required_capabilities=TYPHOID_MARY_CAPS,
            reason="Typhoid Mary requires modal attack trigger chosen at random unless controller discarded a card this turn.",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(modal_node,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ultimate_nullification_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Ultimate Nullification"
            or len(nodes) != 1
            or not _node_matches(nodes[0], _ULTIMATE_NULLIFICATION_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _make_wired_node(
            face=face,
            node_id=nodes[0].node_id,
            span=nodes[0].span,
            kind="spell_ability",
            event=None,
            active_zone="stack",
            template_id="p2-sa-29-ultimate-nullification-v1",
            operation="p2_sa_29_ultimate_nullification",
            mechanics=("p2-sa-29-sacrifice-legendary-exile-board-gy-bottom", "cr-118-8-additional-cost", "cr-608-2n-self-destination"),
            required_capabilities=ULTIMATE_NULLIFICATION_CAPS,
            reason="Ultimate Nullification requires legendary creature sacrifice additional cost, board+graveyard exile, and owner library bottom.",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_vision_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Vision, Synthezoid Avenger"
            or len(nodes) != 4
            or not nodes[0].exact
            or not _node_matches(nodes[1], _VISION_HEADER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(nodes[1].span.start, nodes[3].span.end, nodes[1].span.line)
        modal_node = _make_wired_node(
            face=face,
            node_id=nodes[1].node_id,
            span=full_span,
            kind="triggered_ability",
            event="spell.cast",
            active_zone="battlefield",
            template_id="p2-sa-29-vision-off-turn-cast-v1",
            operation="p2_sa_29_vision_off_turn_cast",
            mechanics=("p2-sa-29-off-turn-cast-modal-phase-out", "cr-603-4-intervening-if", "cr-702-26-phasing"),
            required_capabilities=VISION_CAPS,
            reason="Vision requires off-turn spell-cast intervening-if modal trigger (+1/+1 counter or phase out).",
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], modal_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"The Spear of Bashenga"}),
        compile_spear_of_bashenga_faces,
        required_capabilities=SPEAR_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Tri-Sentinel, Act of Vengeance"}),
        compile_tri_sentinel_faces,
        required_capabilities=TRI_SENTINEL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Typhoid Mary, Fractured"}),
        compile_typhoid_mary_faces,
        required_capabilities=TYPHOID_MARY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Ultimate Nullification"}),
        compile_ultimate_nullification_faces,
        required_capabilities=ULTIMATE_NULLIFICATION_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Vision, Synthezoid Avenger"}),
        compile_vision_faces,
        required_capabilities=VISION_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "SPEAR_CAPS",
    "SPEAR_DEPS",
    "TRI_SENTINEL_CAPS",
    "TRI_SENTINEL_DEPS",
    "TYPHOID_MARY_CAPS",
    "TYPHOID_MARY_DEPS",
    "ULTIMATE_NULLIFICATION_CAPS",
    "ULTIMATE_NULLIFICATION_DEPS",
    "VISION_CAPS",
    "VISION_DEPS",
    "compile_spear_of_bashenga_faces",
    "compile_tri_sentinel_faces",
    "compile_typhoid_mary_faces",
    "compile_ultimate_nullification_faces",
    "compile_vision_faces",
]
