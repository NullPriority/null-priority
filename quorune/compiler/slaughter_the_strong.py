"""Compiler lowering for Slaughter the Strong."""

from __future__ import annotations

from ..rules.slaughter_the_strong import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"Each player chooses any number of creatures they control with total power "
    r"(?P<limit>[0-9]+) or less, then sacrifices all other creatures they control\.?",
    re.IGNORECASE,
)


def compile_slaughter_the_strong_face(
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
    if match is None:
        return None
    power_limit = int(match["limit"])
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
                "Each player keeping creatures up to a total power limit before simultaneous "
                "sacrifice requires APNAP subset-choice authority."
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
        template_id="each-player-keep-total-power-sacrifice-rest-v1",
        effects=(effect_spec(power_limit=power_limit),),
        mechanics=(MECHANIC, "cr-101-4-apnap", "cr-701-14-sacrifice"),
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
