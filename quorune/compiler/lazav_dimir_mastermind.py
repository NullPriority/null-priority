"""Compiler finalization for Lazav, Dimir Mastermind."""

from __future__ import annotations

from ..rules.lazav_dimir_mastermind import (
    DEPENDENCIES,
    MECHANIC,
    effect_spec,
    event_condition,
)
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan


_TRIGGER_RE = re.compile(
    r"Whenever a creature card is put into an opponent's graveyard from anywhere, "
    r"you may have Lazav become a copy of that card, except its name is Lazav, Dimir Mastermind, "
    r"it's legendary in addition to its other types, and it has hexproof and this ability\.",
    re.I,
)


def compile_lazav_dimir_mastermind_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Lazav, Dimir Mastermind" or len(nodes) != 2:
            updated.append(face)
            continue
        trigger_line = " ".join(material_line_for(nodes[1].text).split())
        if not _TRIGGER_RE.fullmatch(trigger_line):
            updated.append(face)
            continue
        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
        residuals = [r for r in face.residuals if r.residual_id in nodes[0].residual_ids]
        copy_node = build_gated_triggered_node(
            node_id=f"{face.face_id}:n2",
            line=text,
            span=span,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event="card.enter_graveyard",
            reason="Lazav, Dimir Mastermind requires optional graveyard-creature self-copy authority with CR 707.9 exceptions.",
            template_id="lazav-dimir-mastermind-graveyard-copy-v1",
            effects=(effect_spec(),),
            event_condition=event_condition(),
            mechanics=(
                MECHANIC,
                "cr-603-handling-triggered-abilities",
                "cr-707-2-copyable-values",
                "cr-707-9-copy-exceptions",
            ),
            runtime_coverage=(),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], copy_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
