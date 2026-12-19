"""Compiler lowering for Hostile Negotiations."""

from __future__ import annotations

from ..rules.hostile_negotiations import DEPENDENCIES, MECHANIC, effect_spec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


_PATTERN = re.compile(
    r"Exile the top three cards of your library in a face-down pile, "
    r"then exile the top three cards of your library in another face-down pile\. "
    r"Look at the cards in each pile, then turn a pile of your choice face up\. "
    r"An opponent chooses one of those piles\. "
    r"Put that pile into your hand and the other into your graveyard\. "
    r"You lose (?P<loss>[1-9][0-9]*) life\.?",
    re.IGNORECASE,
)


def compile_hostile_negotiations_face(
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
    life_loss = int(match["loss"])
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
                "Exiling two private face-down piles, turning one face up, and having an "
                "opponent pick one requires hidden-info pile authority."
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
        template_id="exile-two-face-down-piles-opponent-choice-v1",
        effects=(effect_spec(pile_size=3, life_loss=life_loss),),
        mechanics=(MECHANIC, "cr-406-3-face-down-exile", "cr-119-life"),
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
