"""Compiler lowering for Chef's Kiss."""

from __future__ import annotations

from ..rules.chefs_kiss import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"Gain control of target spell that targets only a single permanent or player\. "
    r"Copy it, then reselect the targets at random for the spell and the copy\. "
    r"The new targets can['’]t be you or a permanent you control\.?",
    re.IGNORECASE,
)


def compile_chefs_kiss_face(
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
                "Gaining control of a single-target spell, copying it, and randomly "
                "retargeting excluding you requires capability authority."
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
        template_id="steal-copy-random-retarget-excluding-self-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-707-10-copy-spell"),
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
