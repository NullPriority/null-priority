"""P2 face-handler wiring for the ``sa-29`` Commander precon family.

Retains only the 2 non-declarative modal span-collapse handlers:
- Typhoid Mary, Fractured (wires modal attack trigger spanning ``front:n1..n4``)
- Vision, Synthezoid Avenger (preserves ``front:n1`` exact; wires modal cast trigger spanning ``front:n2..n4``)

Tri-Sentinel, Act of Vengeance and Ultimate Nullification
are declaratively wired in ``quorune/compiler/p2_wire_specs/sa_29_42.json``.
``Villainous Hideout`` is already ``exact`` and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_29 import (
    CAPABILITY_TYPHOID_MARY,
    CAPABILITY_VISION_SYNTHEZOID_AVENGER,
)
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan
from .p2_face_registry import register_face_handler
from .p2_wire_helpers import normalize_line

_MARKER_FIELD = "p2_sa_29_version"

TYPHOID_MARY_DEPS: tuple[str, ...] = (
    "choice.modal.fixed_one",
    "life.change.effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
VISION_DEPS: tuple[str, ...] = (
    "choice.modal.fixed_one",
    "counter.producer.fixed_effect",
    "permanent.phasing.fixed_phase_out",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

TYPHOID_MARY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_TYPHOID_MARY, *TYPHOID_MARY_DEPS}))
VISION_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_VISION_SYNTHEZOID_AVENGER, *VISION_DEPS}))

_TYPHOID_MARY_HEADER_TEXT = (
    "Whenever Typhoid Mary attacks, choose one at random. If you discarded a card this turn, you choose one instead."
)
_VISION_HEADER_TEXT = (
    "Whenever a player casts a spell, if it isn't that player's turn, choose one —"
)


@register_face_handler(
    frozenset({"Typhoid Mary, Fractured"}),
    source="p2_wire_sa_29",
    required_capabilities=TYPHOID_MARY_CAPS,
)
def compile_typhoid_mary_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    target = normalize_line(_TYPHOID_MARY_HEADER_TEXT)
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Typhoid Mary, Fractured"
            or len(nodes) != 4
            or (
                normalize_line(material_line_for(nodes[0].text)) != target
                and normalize_line(nodes[0].text) != target
            )
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(nodes[0].span.start, nodes[3].span.end, nodes[0].span.line)
        modal_node = build_gated_triggered_node(
            node_id=nodes[0].node_id,
            line=face.oracle_text[full_span.start : full_span.end],
            span=full_span,
            dependencies=TYPHOID_MARY_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="creature.attacks",
            lowerable=False,
            reason="Typhoid Mary requires modal attack trigger chosen at random unless controller discarded a card this turn.",
            template_id="p2-sa-29-typhoid-mary-attack-v1",
            effects=({"op": "p2_sa_29_typhoid_mary_attack", _MARKER_FIELD: 1},),
            mechanics=("p2-sa-29-modal-random-or-discard-choice", "cr-700-2-modal", "cr-508-1-attacks"),
            runtime_coverage=(),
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


@register_face_handler(
    frozenset({"Vision, Synthezoid Avenger"}),
    source="p2_wire_sa_29",
    required_capabilities=VISION_CAPS,
)
def compile_vision_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    target = normalize_line(_VISION_HEADER_TEXT)
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if (
            face.face_name != "Vision, Synthezoid Avenger"
            or len(nodes) != 4
            or not nodes[0].exact
            or (
                normalize_line(material_line_for(nodes[1].text)) != target
                and normalize_line(nodes[1].text) != target
            )
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        full_span = SourceSpan(nodes[1].span.start, nodes[3].span.end, nodes[1].span.line)
        modal_node = build_gated_triggered_node(
            node_id=nodes[1].node_id,
            line=face.oracle_text[full_span.start : full_span.end],
            span=full_span,
            dependencies=VISION_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            active_zone="battlefield",
            event="spell.cast",
            lowerable=False,
            reason="Vision requires off-turn spell-cast intervening-if modal trigger (+1/+1 counter or phase out).",
            template_id="p2-sa-29-vision-off-turn-cast-v1",
            effects=({"op": "p2_sa_29_vision_off_turn_cast", _MARKER_FIELD: 1},),
            mechanics=("p2-sa-29-off-turn-cast-modal-phase-out", "cr-603-4-intervening-if", "cr-702-26-phasing"),
            runtime_coverage=("requires_effect_lowering",),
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


__all__ = [
    "TYPHOID_MARY_CAPS",
    "TYPHOID_MARY_DEPS",
    "VISION_CAPS",
    "VISION_DEPS",
    "compile_typhoid_mary_faces",
    "compile_vision_faces",
]
