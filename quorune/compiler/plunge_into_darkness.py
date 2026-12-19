"""Compiler lowering for Plunge into Darkness."""

from __future__ import annotations

from ..entwine_model import ENTWINE_FIXED_MECHANIC
from ..rules.plunge_into_darkness import (
    DEPENDENCIES,
    PAY_LOOK_MECHANIC,
    SAC_GAIN_MECHANIC,
    cost_schema,
    target_schema,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC


_LINES = (
    re.compile(r"Choose one —", re.I),
    re.compile(
        r"• Sacrifice any number of creatures\. You gain 3 life for each creature sacrificed this way\.",
        re.I,
    ),
    re.compile(
        r"• Pay any amount of life, then look at that many cards from the top of your library\. "
        r"Put one of those cards into your hand and exile the rest\.",
        re.I,
    ),
    re.compile(r"Entwine \{B\}", re.I),
)


def compile_plunge_into_darkness_face(
    *,
    face_id,
    face_name,
    oracle_text,
    material_rows,
    capability_registry,
    capability_profile,
    residuals,
):
    if len(material_rows) != len(_LINES):
        return None
    if not all(
        pat.fullmatch(" ".join(row[1].split()))
        for pat, row in zip(_LINES, material_rows)
    ):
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
                "Plunge into Darkness requires Entwine modal cost, variable creature sacrifice "
                "with actual-count life gain, and private life-payment library look/pick/exile."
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
        template_id="fixed-entwine-plunge-into-darkness-v1",
        cost=cost_schema(),
        effects=(),
        target_schema=target_schema(),
        mechanics=(
            FIXED_NONREPEATING_MODAL_MECHANIC,
            SAC_GAIN_MECHANIC,
            PAY_LOOK_MECHANIC,
            ENTWINE_FIXED_MECHANIC,
            "cr-701-17-sacrifice",
            "cr-119-life",
        ),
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
