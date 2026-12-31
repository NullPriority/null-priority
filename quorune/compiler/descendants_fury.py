"""Compiler finalization for Descendants' Fury."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.descendants_fury import DEPENDENCIES, MECHANIC, effect_spec, event_condition
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan


_TEXT = re.compile(
    r"Whenever one or more creatures you control deal combat damage to a player, "
    r"you may sacrifice one of them\. If you do, reveal cards from the top of your library "
    r"until you reveal a creature card that shares a creature type with the sacrificed creature\. "
    r"Put that card onto the battlefield and the rest on the bottom of your library in a random order\.",
    re.I,
)


def compile_descendants_fury_faces(faces, *, material_line_for, capability_registry, capability_profile):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 1:
            updated.append(face)
            continue
        line = " ".join(material_line_for(nodes[0].text).split())
        if not _TEXT.fullmatch(line):
            updated.append(face)
            continue
        span = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text = face.oracle_text[span.start:span.end]
        residuals: list = []
        node = build_gated_triggered_node(
            node_id=f"{face.face_id}:n1",
            line=text,
            span=span,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event="damage.dealt",
            reason="Descendants' Fury requires combat damage batch participant binding and shared-type reveal-until.",
            template_id="descendants-fury-combat-sacrifice-reveal-v1",
            event_condition=event_condition(),
            effects=(effect_spec(),),
            runtime_coverage=("one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE),
            mechanics=(MECHANIC, "cr-603-handling-triggered-abilities", "cr-701-17a-sacrifice", "cr-701-20-reveal"),
        )
        updated.append(OracleFaceIR(
            face_id=face.face_id,
            face_name=face.face_name,
            oracle_text=face.oracle_text,
            nodes=(node,),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
