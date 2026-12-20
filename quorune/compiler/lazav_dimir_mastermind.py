"""Compiler finalization for Lazav, Dimir Mastermind."""

from __future__ import annotations

from ..rules.lazav_dimir_mastermind import (
    DEPENDENCIES,
    MECHANIC,
    effect_spec,
    event_condition,
)
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_TRIGGER_RE = re.compile(
    r"Whenever a creature card is put into an opponent's graveyard from anywhere, "
    r"you may have Lazav become a copy of that card, except its name is Lazav, Dimir Mastermind, "
    r"it's legendary in addition to its other types, and it has hexproof and this ability\.",
    re.I,
)


def compile_lazav_dimir_mastermind_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Lazav, Dimir Mastermind" or len(nodes) != 2:
            updated.append(face)
            continue
        trigger_line = " ".join(material_line_for(nodes[1].text).split())
        if not _TRIGGER_RE.fullmatch(trigger_line):
            updated.append(face)
            continue
        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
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
                reason="Lazav, Dimir Mastermind requires optional graveyard-creature self-copy authority with CR 707.9 exceptions.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        closure = gate.closure
        copy_node = OracleNode(
            node_id=f"{face.face_id}:n2",
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="card.enter_graveyard",
            event_condition=event_condition(),
            lowerable=True,
            exact=not blocked,
            template_id="lazav-dimir-mastermind-graveyard-copy-v1",
            effects=(effect_spec(),),
            mechanics=(
                MECHANIC,
                "cr-603-handling-triggered-abilities",
                "cr-707-2-copyable-values",
                "cr-707-9-copy-exceptions",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], copy_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
