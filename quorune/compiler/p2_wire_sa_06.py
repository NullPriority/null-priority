"""P2 face-handler wiring for Stage A ``sa-06`` (newest ``2026-11-13 TRC`` Commander cards).

Covers all 4 residual cards (5 residual nodes):
- ``Kang, Suspicious Captain`` (``front:n1``, ``front:n2``)
- ``Kes, Evolving Telepath`` (``front:n1``)
- ``Koloth, Tribble Hunter`` (``front:n2``; ``front:n1`` already exact and preserved untouched)
- ``Kor, Cause of Vengeance`` (``front:n1``)

``K'Vort-Class Raider`` and ``Lieutenant Hikaru Sulu`` are already ``exact`` in the
baseline compiler and are intentionally NOT claimed by any handler here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_06 import (
    KANG_ATTACK_CAPABILITY,
    KANG_ATTACK_DEPS,
    KANG_ETB_CAPABILITY,
    KANG_ETB_DEPS,
    KANG_NAME,
    KES_END_STEP_CAPABILITY,
    KES_END_STEP_DEPS,
    KES_NAME,
    KOLOTH_NAME,
    KOLOTH_STATIC_CAPABILITY,
    KOLOTH_STATIC_DEPS,
    KOR_ATTACK_CAPABILITY,
    KOR_ATTACK_DEPS,
    KOR_NAME,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

KANG_ETB_CAPS: tuple[str, ...] = tuple(sorted({KANG_ETB_CAPABILITY, *KANG_ETB_DEPS}))
KANG_ATTACK_CAPS: tuple[str, ...] = tuple(sorted({KANG_ATTACK_CAPABILITY, *KANG_ATTACK_DEPS}))
KANG_CAPS: tuple[str, ...] = tuple(sorted(set(KANG_ETB_CAPS) | set(KANG_ATTACK_CAPS)))
KES_END_STEP_CAPS: tuple[str, ...] = tuple(sorted({KES_END_STEP_CAPABILITY, *KES_END_STEP_DEPS}))
KOLOTH_STATIC_CAPS: tuple[str, ...] = tuple(sorted({KOLOTH_STATIC_CAPABILITY, *KOLOTH_STATIC_DEPS}))
KOR_ATTACK_CAPS: tuple[str, ...] = tuple(sorted({KOR_ATTACK_CAPABILITY, *KOR_ATTACK_DEPS}))

_MARKER_FIELD = "p2_sa_06_version"

_KANG_ETB_TEXT = (
    "When Kang enters, choose target creature an opponent controls. "
    "Kang and that creature are goaded for as long as you control Kang."
)
_KANG_ATTACK_TEXT = (
    "Whenever one or more goaded creatures attack, "
    "put a +1/+1 counter on target creature you control."
)
_KES_END_STEP_TEXT = (
    "At the beginning of your end step, put a time counter on Kes, "
    "then draw X cards, where X is the number of time counters on her. "
    "Then if she has nine or more time counters on her, sacrifice her."
)
_KOLOTH_STATIC_TEXT = "All Tribbles get +1/+0 and are goaded."
_KOR_ATTACK_TEXT = (
    "Whenever you attack, you may sacrifice another creature. "
    "If you do, draw a card, then Klingons and Warriors you control get +2/+2 until end of turn."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    expected = _norm_text(expected_text)
    return _norm_text(line) == expected or _norm_text(node.text) == expected


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str | None,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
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
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated p2-sa-06 runtime hook; op is not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        cost=node.cost,
        effects=(effect_payload,),
        target_schema=target_schema if target_schema is not None else node.target_schema,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_kang_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kang, Suspicious Captain's ETB goad trigger and goaded-attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != KANG_NAME
            or len(face.nodes) != 2
            or not _node_matches(face.nodes[0], _KANG_ETB_TEXT, material_line_for)
            or not _node_matches(face.nodes[1], _KANG_ATTACK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        etb_node = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-sa-06-kang-etb-goad-v1",
            operation="p2_sa_06_kang_etb_goad",
            mechanics=(
                "p2-sa-06-kang-etb-goad",
                "cr-603-2-triggered-abilities",
                "cr-611-2a-duration",
                "cr-701-15-goad",
            ),
            required_capabilities=KANG_ETB_CAPS,
            reason=(
                "Kang, Suspicious Captain requires goading both Kang and a target "
                "creature an opponent controls for as long as you control Kang."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        attack_node = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="combat.goaded_creatures_attack",
            active_zone="battlefield",
            template_id="p2-sa-06-kang-goaded-attack-v1",
            operation="p2_sa_06_kang_goaded_attack",
            mechanics=(
                "p2-sa-06-kang-goaded-attack",
                "cr-603-2c-batch-trigger",
                "cr-701-15-goad",
            ),
            required_capabilities=KANG_ATTACK_CAPS,
            reason=(
                "Kang, Suspicious Captain requires triggering once when one or more "
                "goaded creatures attack to put a +1/+1 counter on target creature you control."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(etb_node, attack_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kes, Evolving Telepath's end-step time-counter/draw/sacrifice trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != KES_NAME
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _KES_END_STEP_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.end.begin",
            active_zone="battlefield",
            template_id="p2-sa-06-kes-end-step-v1",
            operation="p2_sa_06_kes_end_step",
            mechanics=(
                "p2-sa-06-kes-end-step",
                "cr-122-1-counters",
                "cr-603-2-triggered-abilities",
                "cr-608-2h-last-known-information",
            ),
            required_capabilities=KES_END_STEP_CAPS,
            reason=(
                "Kes, Evolving Telepath requires placing a time counter on Kes, drawing X "
                "cards (using LKI if Kes left the battlefield), and sacrificing her at 9+ counters."
            ),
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


def compile_koloth_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Koloth, Tribble Hunter's front:n2 while preserving exact front:n1 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != KOLOTH_NAME
            or len(face.nodes) != 2
            or not face.nodes[0].exact
            or not _node_matches(face.nodes[1], _KOLOTH_STATIC_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_n2 = _wired_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            kind="static_ability",
            event=None,
            active_zone="battlefield",
            template_id="p2-sa-06-koloth-tribbles-static-v1",
            operation="p2_sa_06_koloth_tribbles_static",
            mechanics=(
                "p2-sa-06-koloth-tribbles-static",
                "cr-613-1f-layer-6-abilities",
                "cr-613-4c-layer-7c-pt-mod",
                "cr-701-15-goad",
            ),
            required_capabilities=KOLOTH_STATIC_CAPS,
            reason=(
                "Koloth, Tribble Hunter requires giving all Tribbles +1/+0 and "
                "designating them as goaded while Koloth is on the battlefield."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], wired_n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_kor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Kor, Cause of Vengeance's attack trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if (
            face.face_name != KOR_NAME
            or len(face.nodes) != 1
            or not _node_matches(face.nodes[0], _KOR_ATTACK_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="player.attacks",
            active_zone="battlefield",
            template_id="p2-sa-06-kor-attack-v1",
            operation="p2_sa_06_kor_attack",
            mechanics=(
                "p2-sa-06-kor-attack",
                "cr-603-2-triggered-abilities",
                "cr-608-2-resolving-abilities",
                "cr-613-4c-layer-7c-pt-mod",
            ),
            required_capabilities=KOR_ATTACK_CAPS,
            reason=(
                "Kor, Cause of Vengeance requires an attack trigger allowing optional "
                "sacrifice of another creature to draw a card and pump Klingons and Warriors +2/+2."
            ),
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({KANG_NAME}),
        compile_kang_faces,
        required_capabilities=KANG_CAPS,
    ),
    P2FaceHandler(
        frozenset({KES_NAME}),
        compile_kes_faces,
        required_capabilities=KES_END_STEP_CAPS,
    ),
    P2FaceHandler(
        frozenset({KOLOTH_NAME}),
        compile_koloth_faces,
        required_capabilities=KOLOTH_STATIC_CAPS,
    ),
    P2FaceHandler(
        frozenset({KOR_NAME}),
        compile_kor_faces,
        required_capabilities=KOR_ATTACK_CAPS,
    ),
)

__all__ = [
    "KANG_ATTACK_CAPABILITY",
    "KANG_ATTACK_CAPS",
    "KANG_CAPS",
    "KANG_ETB_CAPABILITY",
    "KANG_ETB_CAPS",
    "KES_END_STEP_CAPABILITY",
    "KES_END_STEP_CAPS",
    "KOLOTH_STATIC_CAPABILITY",
    "KOLOTH_STATIC_CAPS",
    "KOR_ATTACK_CAPABILITY",
    "KOR_ATTACK_CAPS",
    "P2_FACE_HANDLERS",
    "compile_kang_faces",
    "compile_kes_faces",
    "compile_koloth_faces",
    "compile_kor_faces",
]
