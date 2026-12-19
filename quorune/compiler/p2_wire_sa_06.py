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
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

KANG_ETB_CAPS: tuple[str, ...] = tuple(sorted({KANG_ETB_CAPABILITY, *KANG_ETB_DEPS}))
KANG_ATTACK_CAPS: tuple[str, ...] = tuple(sorted({KANG_ATTACK_CAPABILITY, *KANG_ATTACK_DEPS}))
KANG_CAPS: tuple[str, ...] = tuple(sorted(set(KANG_ETB_CAPS) | set(KANG_ATTACK_CAPS)))
KES_END_STEP_CAPS: tuple[str, ...] = tuple(sorted({KES_END_STEP_CAPABILITY, *KES_END_STEP_DEPS}))
KOLOTH_STATIC_CAPS: tuple[str, ...] = tuple(sorted({KOLOTH_STATIC_CAPABILITY, *KOLOTH_STATIC_DEPS}))
KOR_ATTACK_CAPS: tuple[str, ...] = tuple(sorted({KOR_ATTACK_CAPABILITY, *KOR_ATTACK_DEPS}))

_PRESERVE = frozenset({"cost", "target_schema", "event_condition"})

_KANG_SPECS = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enters_battlefield",
        template_id="p2-sa-06-kang-etb-goad-v1",
        effects=({"op": "p2_sa_06_kang_etb_goad", "p2_sa_06_version": 1},),
        capability_deps=KANG_ETB_CAPS,
        mechanics=("p2-sa-06-kang-etb-goad", "cr-603-2-triggered-abilities", "cr-611-2a-duration", "cr-701-15-goad"),
        reason=(
            "Kang, Suspicious Captain requires goading both Kang and a target "
            "creature an opponent controls for as long as you control Kang."
        ),
        node_index=0,
        exact_text=(
            "When Kang enters, choose target creature an opponent controls. "
            "Kang and that creature are goaded for as long as you control Kang."
        ),
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat.goaded_creatures_attack",
        template_id="p2-sa-06-kang-goaded-attack-v1",
        effects=({"op": "p2_sa_06_kang_goaded_attack", "p2_sa_06_version": 1},),
        capability_deps=KANG_ATTACK_CAPS,
        mechanics=("p2-sa-06-kang-goaded-attack", "cr-603-2c-batch-trigger", "cr-701-15-goad"),
        reason=(
            "Kang, Suspicious Captain requires triggering once when one or more "
            "goaded creatures attack to put a +1/+1 counter on target creature you control."
        ),
        node_index=1,
        exact_text=(
            "Whenever one or more goaded creatures attack, "
            "put a +1/+1 counter on target creature you control."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_KES_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="step.end.begin",
    template_id="p2-sa-06-kes-end-step-v1",
    effects=({"op": "p2_sa_06_kes_end_step", "p2_sa_06_version": 1},),
    capability_deps=KES_END_STEP_CAPS,
    mechanics=("p2-sa-06-kes-end-step", "cr-122-1-counters", "cr-603-2-triggered-abilities", "cr-608-2h-last-known-information"),
    reason=(
        "Kes, Evolving Telepath requires placing a time counter on Kes, drawing X "
        "cards (using LKI if Kes left the battlefield), and sacrificing her at 9+ counters."
    ),
    node_index=0,
    exact_text=(
        "At the beginning of your end step, put a time counter on Kes, "
        "then draw X cards, where X is the number of time counters on her. "
        "Then if she has nine or more time counters on her, sacrifice her."
    ),
    preserve_fields=_PRESERVE,
)

_KOLOTH_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-sa-06-koloth-tribbles-static-v1",
    effects=({"op": "p2_sa_06_koloth_tribbles_static", "p2_sa_06_version": 1},),
    capability_deps=KOLOTH_STATIC_CAPS,
    mechanics=("p2-sa-06-koloth-tribbles-static", "cr-613-1f-layer-6-abilities", "cr-613-4c-layer-7c-pt-mod", "cr-701-15-goad"),
    reason=(
        "Koloth, Tribble Hunter requires giving all Tribbles +1/+0 and "
        "designating them as goaded while Koloth is on the battlefield."
    ),
    node_index=1,
    exact_text="All Tribbles get +1/+0 and are goaded.",
    preserve_fields=_PRESERVE,
)

_KOR_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="player.attacks",
    template_id="p2-sa-06-kor-attack-v1",
    effects=({"op": "p2_sa_06_kor_attack", "p2_sa_06_version": 1},),
    capability_deps=KOR_ATTACK_CAPS,
    mechanics=("p2-sa-06-kor-attack", "cr-603-2-triggered-abilities", "cr-608-2-resolving-abilities", "cr-613-4c-layer-7c-pt-mod"),
    reason=(
        "Kor, Cause of Vengeance requires an attack trigger allowing optional "
        "sacrifice of another creature to draw a card and pump Klingons and Warriors +2/+2."
    ),
    node_index=0,
    exact_text=(
        "Whenever you attack, you may sacrifice another creature. "
        "If you do, draw a card, then Klingons and Warriors you control get +2/+2 until end of turn."
    ),
    preserve_fields=_PRESERVE,
)


def compile_kang_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Kang, Suspicious Captain's ETB goad trigger and goaded-attack trigger."""
    return rewrite_residual_nodes(
        faces, face_name=KANG_NAME, node_specs=_KANG_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_kes_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Kes, Evolving Telepath's end-step time-counter/draw/sacrifice trigger."""
    return rewrite_residual_nodes(
        faces, face_name=KES_NAME, node_specs=(_KES_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


def compile_koloth_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Koloth, Tribble Hunter's front:n2 while preserving exact front:n1 untouched."""
    return rewrite_residual_nodes(
        faces, face_name=KOLOTH_NAME, node_specs=(_KOLOTH_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2, require_siblings_exact=True,
    )


def compile_kor_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    """Wire Kor, Cause of Vengeance's attack trigger."""
    return rewrite_residual_nodes(
        faces, face_name=KOR_NAME, node_specs=(_KOR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=1,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(KANG_NAME, _KANG_SPECS, expected_node_count=2),
    build_face_handler(KES_NAME, (_KES_SPEC,), expected_node_count=1),
    build_face_handler(KOLOTH_NAME, (_KOLOTH_SPEC,), expected_node_count=2, require_siblings_exact=True),
    build_face_handler(KOR_NAME, (_KOR_SPEC,), expected_node_count=1),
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
