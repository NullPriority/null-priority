"""Compiler finalization for Balor (keeps Flying node exact, lowers attacks-or-dies modal trigger)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.balor import DEPENDENCIES, MECHANIC, TEMPLATE, source_condition, target_schema
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan
from .modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC


_TRIGGER_LINES = (
    re.compile(
        r"Whenever this creature attacks or dies, choose one or more\. "
        r"Each mode must target a different player\.",
        re.I,
    ),
    re.compile(
        r"• Target opponent draws three cards, then discards three cards at random\.",
        re.I,
    ),
    re.compile(
        r"• Target opponent sacrifices a nontoken artifact of their choice\.",
        re.I,
    ),
    re.compile(
        r"• This creature deals damage to target opponent equal to the number of cards in their hand\.",
        re.I,
    ),
)


def _matches_balor_block(lines: list[str]) -> bool:
    return len(lines) == 4 and all(
        pat.fullmatch(" ".join(line.split()))
        for pat, line in zip(_TRIGGER_LINES, lines)
    )


def compile_balor_faces(faces, *, material_line_for, capability_registry, capability_profile):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 5 or nodes[0].kind != "keyword_ability" or not nodes[0].exact:
            updated.append(face)
            continue
        tail_lines = [material_line_for(n.text) for n in nodes[1:]]
        if not _matches_balor_block(tail_lines):
            updated.append(face)
            continue
        span = SourceSpan(nodes[1].span.start, nodes[4].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
        residuals = [r for r in face.residuals if r.residual_id in nodes[0].residual_ids]
        # One printed ability, with two independent ways to trigger (CR 603.2c).
        trigger = build_gated_triggered_node(
            node_id=nodes[1].node_id, line=text, span=span, residuals=residuals,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            event="creature.attacks", event_condition=source_condition(),
            template_id=TEMPLATE, target_schema=target_schema(),
            reason="Balor requires distinct-opponent modal attacks-or-dies trigger authority.",
            mechanics=(MECHANIC, FIXED_NONREPEATING_MODAL_MECHANIC,
                       "cr-603-handling-triggered-abilities", "cr-115-targets"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"),
        )
        updated.append(OracleFaceIR(
            face_id=face.face_id,
            face_name=face.face_name,
            oracle_text=face.oracle_text,
            nodes=(nodes[0], trigger),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
