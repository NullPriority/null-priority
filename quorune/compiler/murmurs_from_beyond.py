"""Compiler lowering for Murmurs from Beyond."""

from __future__ import annotations

from ..rules.murmurs_from_beyond import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"Reveal the top three cards of your library\. "
    r"An opponent chooses one of them\. "
    r"Put that card into your graveyard and the rest into your hand\.?",
    re.IGNORECASE,
)


def compile_murmurs_from_beyond_face(
    *,
    face_id,
    face_name,
    oracle_text,
    material_rows,
    capability_registry,
    capability_profile,
    residuals,
):
    if len(material_rows) != 1:
        return None
    normalized = " ".join(material_rows[0][1].split())
    if _PATTERN.fullmatch(normalized) is None:
        return None
    span = SourceSpan(material_rows[0][2].start, material_rows[0][2].end, material_rows[0][2].line)
    text = oracle_text[span.start:span.end]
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
            reason=(
                "Revealing the top three cards of your library for an opponent to choose "
                "one for the graveyard requires split-choice authority."
            ),
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(
        node_id=f"{face_id}:n1",
        kind="spell_ability",
        text=text,
        span=span,
        active_zone="stack",
        event="resolve",
        lowerable=True,
        exact=not blocked,
        template_id="reveal-top-3-opponent-chooses-1-graveyard-v1",
        effects=(effect_spec(count=3),),
        mechanics=(MECHANIC, "cr-401-4-library-order", "cr-608-2c"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    return OracleFaceIR(
        face_id=face_id,
        face_name=face_name,
        oracle_text=oracle_text,
        nodes=(node,),
        residuals=tuple(residuals) if blocked else (),
    )
