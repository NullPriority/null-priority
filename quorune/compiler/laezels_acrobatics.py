"""Compiler lowering for Lae'zel's Acrobatics (3-line d20 self-blink table)."""

from __future__ import annotations

from ..rules.laezels_acrobatics import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_ROWS = (
    r"Exile all nontoken creatures you control, then roll a d20\.",
    r"1[—–]9 \| Return those cards to the battlefield under their owner['’]s control at the beginning of the next end step\.",
    r"10[—–]20 \| Return those cards to the battlefield under their owner['’]s control, then exile them again\. Return those cards to the battlefield under their owner['’]s control at the beginning of the next end step\.",
)


def compile_laezels_acrobatics_face(
    *,
    face_id,
    face_name,
    oracle_text,
    material_rows,
    capability_registry,
    capability_profile,
    residuals,
):
    if len(material_rows) != 3:
        return None
    if any(re.fullmatch(pattern, row[1].strip(), re.IGNORECASE) is None for pattern, row in zip(_ROWS, material_rows, strict=True)):
        return None
    span = SourceSpan(material_rows[0][2].start, material_rows[-1][2].end, material_rows[0][2].line)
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
                "Mass self-creature exile with a d20 double-blink table requires "
                "capability authority for delayed owner-controlled returns."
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
        template_id="d20-mass-self-exile-return-table-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-400-7-new-object", "cr-603-7-delayed-triggers", "cr-706-rolling-a-die"),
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
