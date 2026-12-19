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
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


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
        double_gate = explicit_capabilities_gate(
            (CAPABILITY_DOUBLE_X, "trigger.placement.apnap"),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        copy_gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

        span0 = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text0 = face.oracle_text[span0.start:span0.end]
        blocked0 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text0,
                span=span0,
                reason="Unbound Flourishing requires X-value doubling for permanent spells with {X} in mana cost.",
                blockers=double_gate.blockers,
            ),
        ) if double_gate.blockers else ()
        closure0 = double_gate.closure
        double_node = OracleNode(
            node_id=f"{face.face_id}:n1",
            kind="triggered_ability",
            text=text0,
            span=span0,
            active_zone="battlefield",
            event="spell.cast",
            event_condition=double_x_event_condition(),
            lowerable=True,
            exact=not blocked0,
            template_id="unbound-flourishing-double-x-v1",
            effects=(double_x_effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-107-3-x-costs",
                "cr-603-handling-triggered-abilities",
            ),
            residual_ids=blocked0,
            capability_dependencies=double_gate.capabilities,
            capability_closure=closure0.reachable if closure0 else (),
            capability_profile=closure0.profile if closure0 else None,
            capability_fingerprint=closure0.fingerprint if closure0 else None,
        )

        span1 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text1 = face.oracle_text[span1.start:span1.end]
        blocked1 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text1,
                span=span1,
                reason="Unbound Flourishing requires copying instant/sorcery spells or activated abilities with {X} in cost, with optional retargeting.",
                blockers=copy_gate.blockers,
            ),
        ) if copy_gate.blockers else ()
        closure1 = copy_gate.closure
        copy_node = OracleNode(
            node_id=f"{face.face_id}:n2",
            kind="triggered_ability",
            text=text1,
            span=span1,
            active_zone="battlefield",
            event="stack.spell_or_ability_with_x",
            event_condition=copy_x_event_condition(),
            lowerable=True,
            exact=not blocked1,
            template_id="unbound-flourishing-copy-x-v1",
            effects=(copy_x_effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-107-3-x-costs",
                "cr-707-10-copying-spells-and-abilities",
            ),
            residual_ids=blocked1,
            capability_dependencies=copy_gate.capabilities,
            capability_closure=closure1.reachable if closure1 else (),
            capability_profile=closure1.profile if closure1 else None,
            capability_fingerprint=closure1.fingerprint if closure1 else None,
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
