"""Compiler finalization for Unbound Flourishing."""

from __future__ import annotations

from ..rules.unbound_flourishing import (
    CAPABILITY_COPY_X,
    CAPABILITY_DOUBLE_X,
    DEPENDENCIES,
    MECHANIC,
    UNBOUND_NAME,
    copy_x_effect_spec,
    copy_x_event_condition,
    double_x_effect_spec,
    double_x_event_condition,
)
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan


_DOUBLE_RE = re.compile(
    r"Whenever you cast a permanent spell with a mana cost that contains \{X\}, double the value of X\.",
    re.I,
)

_COPY_RE = re.compile(
    r"Whenever you cast an instant or sorcery spell or activate an ability, "
    r"if that spell's mana cost or that ability's activation cost contains \{X\}, "
    r"copy that spell or ability\. You may choose new targets for the copy\.",
    re.I,
)


def compile_unbound_flourishing_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != UNBOUND_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        line0 = " ".join(material_line_for(nodes[0].text).split())
        line1 = " ".join(material_line_for(nodes[1].text).split())
        if not _DOUBLE_RE.fullmatch(line0) or not _COPY_RE.fullmatch(line1):
            updated.append(face)
            continue

        residuals = []
        span0 = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text0 = face.oracle_text[span0.start:span0.end]
        double_node = build_gated_triggered_node(
            node_id=f"{face.face_id}:n1",
            line=text0,
            span=span0,
            dependencies=(CAPABILITY_DOUBLE_X, "trigger.placement.apnap"),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event="spell.cast",
            event_condition=double_x_event_condition(),
            reason="Unbound Flourishing requires X-value doubling for permanent spells with {X} in mana cost.",
            template_id="unbound-flourishing-double-x-v1",
            effects=(double_x_effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-107-3-x-costs",
                "cr-603-handling-triggered-abilities",
            ),
            runtime_coverage=(),
        )

        span1 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text1 = face.oracle_text[span1.start:span1.end]
        copy_node = build_gated_triggered_node(
            node_id=f"{face.face_id}:n2",
            line=text1,
            span=span1,
            dependencies=DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            event="stack.spell_or_ability_with_x",
            event_condition=copy_x_event_condition(),
            reason="Unbound Flourishing requires copying instant/sorcery spells or activated abilities with {X} in cost, with optional retargeting.",
            template_id="unbound-flourishing-copy-x-v1",
            effects=(copy_x_effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-107-3-x-costs",
                "cr-707-10-copying-spells-and-abilities",
            ),
            runtime_coverage=(),
        )

        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(double_node, copy_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
