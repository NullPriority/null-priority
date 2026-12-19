"""Compiler face wiring for P2 family ``p2-planar-mana``.

Wires the residual nodes on:
- Fractured Powerstone: ``{T}: Roll the planar die. Activate only as a sorcery.``
- Ichor Elixir: ``If you would roll one or more planar dice, instead roll that many planar dice plus one and ignore one.``

Already-exact nodes are left completely untouched:
- Fractured Powerstone ``{T}: Add {C}.``
- Ichor Elixir ``{T}: Add {C}{C}.``
- Eldrazi Temple (both mana abilities are already exact under baseline compilation)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_planar_mana import (
    is_extra_planar_die_ignore_one_clause,
    is_roll_planar_die_clause,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FRACTURED_POWERSTONE_NAME = "Fractured Powerstone"
ICHOR_ELIXIR_NAME = "Ichor Elixir"

FRACTURED_POWERSTONE_CAPABILITY = "random.planar_die.activated_sorcery_roll"
ICHOR_ELIXIR_CAPABILITY = "random.planar_die.extra_roll_ignore_one"

FRACTURED_POWERSTONE_DEPS: tuple[str, ...] = (FRACTURED_POWERSTONE_CAPABILITY,)
ICHOR_ELIXIR_DEPS: tuple[str, ...] = (ICHOR_ELIXIR_CAPABILITY,)

FRACTURED_POWERSTONE_TEMPLATE_ID = "planar-die-activated-sorcery-roll-v1"
ICHOR_ELIXIR_TEMPLATE_ID = "planar-die-extra-roll-ignore-one-v1"

FRACTURED_POWERSTONE_EFFECT = {
    "op": "roll_planar_die",
    "timing": "sorcery",
    "counts_as_special_action": False,
    "planar_die_version": 1,
}
ICHOR_ELIXIR_EFFECT = {
    "op": "planar_die_extra_roll_ignore_one",
    "extra_rolls": 1,
    "ignore_count": 1,
    "planar_die_version": 1,
}


def _compile_fractured_powerstone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FRACTURED_POWERSTONE_NAME:
            updated.append(face)
            continue

        new_nodes: list[OracleNode] = []
        dropped_residuals: set[str] = set()
        new_residuals = list(face.residuals)
        changed = False

        for node in face.nodes:
            if node.kind == "activated_ability" and not node.exact and ":" in node.text:
                effect_part = material_line_for(node.text.split(":", 1)[1].strip())
                if is_roll_planar_die_clause(effect_part):
                    gate = explicit_capabilities_gate(
                        FRACTURED_POWERSTONE_DEPS,
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                    closure = gate.closure
                    span = SourceSpan(node.span.start, node.span.end, node.span.line)
                    text = face.oracle_text[span.start:span.end]
                    dropped_residuals.update(node.residual_ids)
                    blocked = (
                        (
                            append_residual(
                                new_residuals,
                                kind="dependency_contract",
                                text=text,
                                span=span,
                                reason=(
                                    "Fractured Powerstone requires trusted sorcery-speed planar die "
                                    "activation support."
                                ),
                                blockers=gate.blockers,
                            ),
                        )
                        if gate.blockers
                        else ()
                    )
                    new_nodes.append(
                        OracleNode(
                            node_id=node.node_id,
                            kind="activated_ability",
                            text=text,
                            span=span,
                            active_zone="battlefield",
                            event=None,
                            lowerable=False,
                            exact=not blocked,
                            template_id=FRACTURED_POWERSTONE_TEMPLATE_ID,
                            effects=(dict(FRACTURED_POWERSTONE_EFFECT),),
                            mechanics=(
                                "planar-die-activated-sorcery-roll",
                                "cr-602-activating-abilities",
                                "cr-901-9-planar-die",
                            ),
                            residual_ids=blocked,
                            capability_dependencies=tuple(sorted(gate.capabilities)),
                            capability_closure=closure.reachable if closure else (),
                            capability_profile=closure.profile if closure else None,
                            capability_fingerprint=closure.fingerprint if closure else None,
                        )
                    )
                    changed = True
                    continue
            new_nodes.append(node)

        if not changed:
            updated.append(face)
            continue

        kept_residuals = tuple(r for r in new_residuals if r.residual_id not in dropped_residuals)
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=kept_residuals,
            )
        )
    return tuple(updated)


def _compile_ichor_elixir_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ICHOR_ELIXIR_NAME:
            updated.append(face)
            continue

        new_nodes: list[OracleNode] = []
        dropped_residuals: set[str] = set()
        new_residuals = list(face.residuals)
        changed = False

        for node in face.nodes:
            if node.kind == "replacement_effect" and not node.exact:
                clause = material_line_for(node.text)
                if is_extra_planar_die_ignore_one_clause(clause):
                    gate = explicit_capabilities_gate(
                        ICHOR_ELIXIR_DEPS,
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                    closure = gate.closure
                    span = SourceSpan(node.span.start, node.span.end, node.span.line)
                    text = face.oracle_text[span.start:span.end]
                    dropped_residuals.update(node.residual_ids)
                    blocked = (
                        (
                            append_residual(
                                new_residuals,
                                kind="dependency_contract",
                                text=text,
                                span=span,
                                reason=(
                                    "Ichor Elixir requires trusted planar die extra-roll-and-ignore-one "
                                    "replacement support."
                                ),
                                blockers=gate.blockers,
                            ),
                        )
                        if gate.blockers
                        else ()
                    )
                    new_nodes.append(
                        OracleNode(
                            node_id=node.node_id,
                            kind="replacement_effect",
                            text=text,
                            span=span,
                            active_zone="battlefield",
                            event=None,
                            lowerable=False,
                            exact=not blocked,
                            template_id=ICHOR_ELIXIR_TEMPLATE_ID,
                            effects=(dict(ICHOR_ELIXIR_EFFECT),),
                            mechanics=(
                                "planar-die-extra-roll-ignore-one",
                                "cr-614-replacement-effects",
                                "cr-901-9-planar-die",
                            ),
                            residual_ids=blocked,
                            capability_dependencies=tuple(sorted(gate.capabilities)),
                            capability_closure=closure.reachable if closure else (),
                            capability_profile=closure.profile if closure else None,
                            capability_fingerprint=closure.fingerprint if closure else None,
                        )
                    )
                    changed = True
                    continue
            new_nodes.append(node)

        if not changed:
            updated.append(face)
            continue

        kept_residuals = tuple(r for r in new_residuals if r.residual_id not in dropped_residuals)
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=kept_residuals,
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({FRACTURED_POWERSTONE_NAME}),
        compile_fn=_compile_fractured_powerstone_faces,
        required_capabilities=FRACTURED_POWERSTONE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ICHOR_ELIXIR_NAME}),
        compile_fn=_compile_ichor_elixir_faces,
        required_capabilities=ICHOR_ELIXIR_DEPS,
    ),
)

__all__ = [
    "FRACTURED_POWERSTONE_CAPABILITY",
    "FRACTURED_POWERSTONE_DEPS",
    "FRACTURED_POWERSTONE_EFFECT",
    "FRACTURED_POWERSTONE_NAME",
    "FRACTURED_POWERSTONE_TEMPLATE_ID",
    "ICHOR_ELIXIR_CAPABILITY",
    "ICHOR_ELIXIR_DEPS",
    "ICHOR_ELIXIR_EFFECT",
    "ICHOR_ELIXIR_NAME",
    "ICHOR_ELIXIR_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
]
