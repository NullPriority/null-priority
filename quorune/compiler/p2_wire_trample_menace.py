"""Minimal P2 face handler for ``Umaro, Raging Yeti`` (``p2-trample-men``).

The other 6 declarative cards from ``p2-trample-men`` (Crimson Honor Guard,
Moldgraf Monstrosity, Abaddon the Despoiler, Kari Zev, Skyship Raider,
Vincent, Vengeful Atoner, and Anikthea, Hand of Erebos) live in
``quorune/compiler/p2_wire_specs/sb_4.json``.

``Umaro, Raging Yeti`` merges a 4-node modal span (header + 3 mode bullets,
indices ``1..5``) into a single ``triggered_ability`` node and therefore stays
in Python.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_trample_menace import (
    UMARO_BURN_DAMAGE,
    UMARO_DRAW_COUNT,
    UMARO_NAME,
    UMARO_POWER_BUFF,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

SOURCE = "p2_wire_trample_menace"
CAP_UMARO = "trigger.combat_begin.random_modal_pump_wheel_burn"

UMARO_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAP_UMARO,
            "combat.damage.assignment.trample",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

UMARO_TEMPLATE = "p2-trample-umaro-begin-combat-modal-v1"
UMARO_HEADER_TEXT = "At the beginning of combat on your turn, choose one at random —"
UMARO_MODE_TEXTS: tuple[str, ...] = (
    "• Other creatures you control get +3/+0 and gain trample until end of turn.",
    "• Discard your hand, then draw four cards.",
    "• Umaro deals 5 damage to any target.",
)


def compile_umaro_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    del material_line_for
    expected_lines = (UMARO_HEADER_TEXT, *UMARO_MODE_TEXTS)
    norm_expected = tuple(normalize_line(line) for line in expected_lines)
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != UMARO_NAME or len(nodes) != 5:
            updated.append(face)
            continue
        if any(not (1 <= i < 5) and node.residual_ids for i, node in enumerate(nodes)):
            updated.append(face)
            continue
        target_slice = nodes[1:5]
        if tuple(normalize_line(node.text) for node in target_slice) != norm_expected:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            UMARO_DEPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(
            target_slice[0].span.start,
            target_slice[-1].span.end,
            target_slice[0].span.line,
        )
        text = face.oracle_text[span.start:span.end]
        reason = (
            "Umaro, Raging Yeti requires a beginning-of-combat modal trigger choosing "
            "one eligible mode at random when placed on the stack (excluding burn if "
            "no legal target exists)."
        )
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
        new_node = OracleNode(
            node_id=target_slice[0].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="step.combat_begin.controller",
            event_condition={"turn": "controller"},
            lowerable=False,
            exact=not blocked,
            template_id=UMARO_TEMPLATE,
            effects=(
                {
                    "op": "p2_umaro_random_modal",
                    "choose_at_random_on_stack": True,
                    "exclude_burn_without_legal_target": True,
                    "modes": (
                        {
                            "mode": "pump_trample",
                            "filter": "other_creatures_you_control",
                            "power_delta": UMARO_POWER_BUFF,
                            "toughness_delta": 0,
                            "grant_keywords": ("trample",),
                            "duration": "until_end_of_turn",
                        },
                        {
                            "mode": "wheel",
                            "discard_hand": True,
                            "draw_count": UMARO_DRAW_COUNT,
                        },
                        {
                            "mode": "burn",
                            "damage": UMARO_BURN_DAMAGE,
                            "target": "any_target",
                        },
                    ),
                },
            ),
            mechanics=(
                "p2-trample-umaro-random-modal",
                "cr-507-beginning-of-combat-step",
                "cr-603-3c-modal-trigger-selection",
                "cr-700-2a-modal-spells-and-abilities",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes[:1] + [new_node]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({UMARO_NAME}),
        compile_fn=compile_umaro_faces,
        source=SOURCE,
        required_capabilities=UMARO_DEPS,
    ),
)

__all__ = [
    "CAP_UMARO",
    "P2_FACE_HANDLERS",
    "SOURCE",
    "UMARO_DEPS",
    "UMARO_TEMPLATE",
    "compile_umaro_faces",
]
