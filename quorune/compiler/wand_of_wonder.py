"""Compiler finalization for Wand of Wonder (d20 exile-until-instant-or-sorcery + free-cast table)."""

from __future__ import annotations

from ..fixed_top_exile import FIXED_TOP_EXILE_MECHANIC
from ..rules.wand_of_wonder import DEPENDENCIES, MECHANIC, cost_schema, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_LINES = (
    re.compile(
        r"\{4\}, \{T\}: Roll a d20\. Each opponent exiles cards from the top of their library "
        r"until they exile an instant or sorcery card, then shuffles the rest into their library\. "
        r"You may cast up to X instant and/or sorcery spells from among cards exiled this way "
        r"without paying their mana costs\.",
        re.I,
    ),
    re.compile(r"1[—–-]9\s*\|\s*X is one\.", re.I),
    re.compile(r"10[—–-]19\s*\|\s*X is two\.", re.I),
    re.compile(r"20\s*\|\s*X is three\.", re.I),
)


def compile_wand_of_wonder_faces(faces, *, material_line_for, capability_registry, capability_profile):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 4:
            updated.append(face)
            continue
        lines = [material_line_for(n.text) for n in nodes]
        if not all(pat.fullmatch(" ".join(line.split())) for pat, line in zip(_LINES, lines)):
            updated.append(face)
            continue
        span = SourceSpan(nodes[0].span.start, nodes[3].span.end, nodes[0].span.line)
        text = face.oracle_text[span.start:span.end]
        residuals: list = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        blocked = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason="Wand of Wonder requires d20 exile-until-instant-or-sorcery and free-cast authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        closure = gate.closure
        node = OracleNode(
            node_id=f"{face.face_id}:n1",
            kind="activated_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="activate",
            lowerable=True,
            exact=not blocked,
            template_id="wand-of-wonder-d20-exile-free-cast-v1",
            cost=cost_schema(),
            effects=(effect_spec(),),
            mechanics=(MECHANIC, FIXED_TOP_EXILE_MECHANIC, "cr-706-rolling-a-die", "cr-118-9-without-paying-mana-cost"),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(OracleFaceIR(
            face_id=face.face_id,
            face_name=face.face_name,
            oracle_text=face.oracle_text,
            nodes=(node,),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
