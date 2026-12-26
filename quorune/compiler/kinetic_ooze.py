"""Compiler finalization for Kinetic Ooze."""

from __future__ import annotations

from ..rules.kinetic_ooze import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan


_LINE_1 = re.compile(r"This creature enters with X \+1/\+1 counters on it\.", re.I)
_LINE_2 = re.compile(
    r"When this creature enters, destroy up to one target artifact or enchantment with mana value X or less\. "
    r"If X is 5 or more, you draw a card\. "
    r"If X is 10 or more, double the number of \+1/\+1 counters on any number of other target creatures\.",
    re.I,
)


def compile_kinetic_ooze_faces(faces, *, material_line_for, capability_registry, capability_profile):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 2:
            updated.append(face)
            continue
        lines = [" ".join(material_line_for(n.text).split()) for n in nodes]
        if not (_LINE_1.fullmatch(lines[0]) and _LINE_2.fullmatch(lines[1])):
            updated.append(face)
            continue
        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
        residuals = [r for r in face.residuals if r.residual_id in nodes[0].residual_ids]
        etb_node = build_gated_triggered_node(
            node_id=f"{face.face_id}:n2",
            line=text,
            span=span,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event="permanent.enter.self",
            reason="Kinetic Ooze requires X-threshold ETB destroy/draw/counter-doubling authority.",
            template_id="kinetic-ooze-etb-x-thresholds-v1",
            effects=(effect_spec(),),
            target_schema=target_schema(),
            mechanics=(MECHANIC, "cr-603-handling-triggered-abilities", "cr-107-3m-x-counters", "cr-115-targets"),
            runtime_coverage=(),
        )
        updated.append(OracleFaceIR(
            face_id=face.face_id,
            face_name=face.face_name,
            oracle_text=face.oracle_text,
            nodes=(nodes[0], etb_node),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
