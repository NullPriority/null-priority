"""Compiler lowering for Command the Dreadhorde."""

from __future__ import annotations

from ..rules.command_the_dreadhorde import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"Choose any number of target creature and/or planeswalker cards in graveyards\. "
    r"(?P<source>.+?) deals damage to you equal to the total mana value of those cards\. "
    r"Put them onto the battlefield under your control\.?",
    re.IGNORECASE,
)


def compile_command_the_dreadhorde_face(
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
    match = _PATTERN.fullmatch(normalized)
    if match is None or not SourceReferenceSpec(face_name).matches(match["source"]):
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
                "Mass graveyard reanimation with self-damage equal to total mana value "
                "requires capability authority."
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
        target_schema=target_schema(),
        lowerable=True,
        exact=not blocked,
        template_id="mass-graveyard-creature-pw-return-self-damage-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-120-damage", "cr-400-7-new-object"),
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
