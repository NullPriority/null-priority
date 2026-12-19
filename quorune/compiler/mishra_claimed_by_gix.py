"""Compiler finalization for Mishra, Claimed by Gix."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.mishra_claimed_by_gix import (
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
    r"Whenever you attack, each opponent loses X life and you gain X life, where X is the number "
    r"of attacking creatures\. If Mishra, Claimed by Gix and a creature named Phyrexian Dragon "
    r"Engine are attacking, and you both own and control them, exile them, then meld them into "
    r"Mishra, Lost to Phyrexia\. It enters tapped and attacking\.",
    re.I,
)


def compile_mishra_claimed_by_gix_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 1 or nodes[0].kind != "triggered_ability":
            updated.append(face)
            continue
        material = " ".join(material_line_for(nodes[0].text).split())
        if _PATTERN.fullmatch(material) is None:
            updated.append(face)
            continue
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
                text=nodes[0].text,
                span=nodes[0].span,
                reason="Mishra, Claimed by Gix requires attack drain/gain and attacking meld authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        closure = gate.closure
        node = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=nodes[0].text,
            span=nodes[0].span,
            active_zone="battlefield",
            event="creature.attacks",
            event_condition=event_condition(),
            effects=(effect_spec(),),
            lowerable=True,
            exact=not blocked,
            template_id=TEMPLATE,
            mechanics=(
                MECHANIC,
                "cr-603-handling-triggered-abilities",
                "cr-508-declare-attackers-step",
                "cr-713-meld",
            ),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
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
