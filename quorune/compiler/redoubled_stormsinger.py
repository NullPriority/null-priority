"""Compiler finalization for Redoubled Stormsinger (keeps First strike exact)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.redoubled_stormsinger import (
    DEPENDENCIES,
    MECHANIC,
    TEMPLATE,
    effect_spec,
    event_condition,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, append_residual


_PATTERN = re.compile(
    r"Whenever this creature attacks, for each creature token you control that entered this turn, "
    r"create a tapped and attacking token that['’]s a copy of that token\. "
    r"At the beginning of the next end step, sacrifice those tokens\.",
    re.I,
)


def compile_redoubled_stormsinger_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 2 or nodes[0].kind != "keyword_ability" or not nodes[0].exact:
            updated.append(face)
            continue
        material = " ".join(material_line_for(nodes[1].text).split())
        if _PATTERN.fullmatch(material) is None:
            updated.append(face)
            continue
        residuals = [r for r in face.residuals if r.residual_id in nodes[0].residual_ids]
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        blocked = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=nodes[1].text,
                span=nodes[1].span,
                reason="Redoubled Stormsinger requires batch attacking token copies and delayed sacrifice authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        closure = gate.closure
        trigger = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=nodes[1].text,
            span=nodes[1].span,
            active_zone="battlefield",
            event="creature.attacks",
            event_condition=event_condition(),
            effects=(effect_spec(),),
            lowerable=True,
            exact=not blocked,
            template_id=TEMPLATE,
            mechanics=(
                MECHANIC,
                "cr-111-tokens",
                "cr-508-declare-attackers-step",
                "cr-603-handling-triggered-abilities",
                "cr-707-copying-objects",
            ),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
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
            nodes=(nodes[0], trigger),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
