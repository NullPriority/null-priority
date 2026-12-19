"""Compiler finalization for Balor (keeps Flying node exact, lowers attacks-or-dies modal trigger)."""

from __future__ import annotations

from ..rules.balor import DEPENDENCIES, MECHANIC, target_schema
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC


_TRIGGER_LINES = (
    re.compile(
        r"Whenever this creature attacks or dies, choose one or more\. "
        r"Each mode must target a different player\.",
        re.I,
    ),
    re.compile(
        r"• Target opponent draws three cards, then discards three cards at random\.",
        re.I,
    ),
    re.compile(
        r"• Target opponent sacrifices a nontoken artifact of their choice\.",
        re.I,
    ),
    re.compile(
        r"• This creature deals damage to target opponent equal to the number of cards in their hand\.",
        re.I,
    ),
)


def _matches_balor_block(lines: list[str]) -> bool:
    return len(lines) == 4 and all(
        pat.fullmatch(" ".join(line.split()))
        for pat, line in zip(_TRIGGER_LINES, lines)
    )


def compile_balor_faces(faces, *, material_line_for, capability_registry, capability_profile):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if len(nodes) != 5 or nodes[0].kind != "keyword_ability" or not nodes[0].exact:
            updated.append(face)
            continue
        tail_lines = [material_line_for(n.text) for n in nodes[1:]]
        if not _matches_balor_block(tail_lines):
            updated.append(face)
            continue
        span = SourceSpan(nodes[1].span.start, nodes[4].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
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
                text=text,
                span=span,
                reason="Balor requires distinct-opponent modal attacks-or-dies trigger authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        closure = gate.closure
        schema = target_schema()
        mechanics = (
            MECHANIC,
            FIXED_NONREPEATING_MODAL_MECHANIC,
            "cr-603-handling-triggered-abilities",
            "cr-115-targets",
        )
        common = dict(
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            lowerable=True,
            exact=not blocked,
            effects=(),
            target_schema=schema,
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        attacks_node = OracleNode(
            node_id=f"{face.face_id}:n2",
            event="creature.attacks",
            event_condition={"subject": "$source"},
            template_id="balor-attacks-distinct-opponent-modal-v1",
            **common,
        )
        dies_node = OracleNode(
            node_id=f"{face.face_id}:n3",
            event="creature.dies",
            event_condition={"subject": "$source"},
            template_id="balor-dies-distinct-opponent-modal-v1",
            **common,
        )
        updated.append(OracleFaceIR(
            face_id=face.face_id,
            face_name=face.face_name,
            oracle_text=face.oracle_text,
            nodes=(nodes[0], attacks_node, dies_node),
            residuals=tuple(residuals),
        ))
    return tuple(updated)
