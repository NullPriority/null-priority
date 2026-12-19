"""Compiler lowering for Zoyowa's Justice."""

from __future__ import annotations

from ..rules.zoyowas_justice import DEPENDENCIES, MECHANIC, effect_spec, target_schema
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"The owner of target artifact or creature with mana value 1 or greater shuffles it into their library\. "
    r"Then that player discovers X, where X is its mana value\."
    r"(?: \(They exile cards from the top of their library until they exile a nonland card with that mana value or less\..*?\))?",
    re.IGNORECASE,
)


def compile_zoyowas_justice_face(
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
                "Shuffling a target permanent into its owner's library followed by "
                "owner-scoped Discover X requires capability authority."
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
        template_id="shuffle-permanent-owner-discovers-mv-v1",
        effects=(effect_spec(),),
        mechanics=(MECHANIC, "cr-115-targets", "cr-701-55-discover"),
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
