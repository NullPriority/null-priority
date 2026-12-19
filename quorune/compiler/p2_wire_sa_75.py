"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_75.py``.

Already-exact cards skipped (NOT registered):
- ``Yuma, Proud Protector`` (all 3 nodes already exact, 0 residuals)
- ``Acquired Mutation`` (all 3 nodes already exact, 0 residuals)

Wires only the residual nodes of the remaining four Stage A ``sa-75`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node completely untouched:

1. Agility Bobblehead — node 1 (activated haste + evasion for up to X Bobbleheads);
   keeps node 0 mana ability exact.
2. Aradesh, the Founder — node 2 (enlisted attack trigger for double strike + draw);
   keeps nodes 0 and 1 (Enlist) exact.
3. Arcade Gannon — node 1 (once-per-turn graveyard cast permission with quest counters);
   keeps node 0 loot + quest counter activated ability exact.
4. Assaultron Dominator — node 1 (artifact creature attack trigger may pay {E});
   keeps node 0 ETB energy trigger exact.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_75 import (
    AGILITY_BOBBLEHEAD_DEPS,
    ARADESH_ENLIST_TRIGGER_DEPS,
    ARCADE_GANNON_CAST_DEPS,
    ASSAULTRON_DOMINATOR_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

AGILITY_BOBBLEHEAD_NAME = "Agility Bobblehead"
ARADESH_NAME = "Aradesh, the Founder"
ARCADE_GANNON_NAME = "Arcade Gannon"
ASSAULTRON_DOMINATOR_NAME = "Assaultron Dominator"


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, _NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if any(nodes[i].residual_ids for i in range(expected_node_count) if i not in specs_by_index):
            updated.append(face)
            continue
        matched = True
        for idx, spec in specs_by_index.items():
            line = _norm(material_line_for(nodes[idx].text))
            if spec.expected_prefix and not line.startswith(_norm(spec.expected_prefix)):
                matched = False
                break
        if not matched:
            updated.append(face)
            continue

        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = specs_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
            gate = explicit_capabilities_gate(
                spec.dependencies,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            closure = gate.closure
            span = SourceSpan(node.span.start, node.span.end, node.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=spec.reason,
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind=spec.kind,
                    text=text,
                    span=span,
                    active_zone=spec.active_zone,
                    event=spec.event,
                    event_condition=spec.event_condition,
                    lowerable=False,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=(dict(spec.effect),),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_agility_bobblehead_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-75-agility-bobblehead-evasion-v1",
        effect={"op": "p2_sa_75_agility_bobblehead_evasion", "p2_sa_75_version": 1},
        mechanics=("p2-sa-75", "cr-602-2b-targets-at-activation", "cr-509-1b-haste-evasion"),
        dependencies=AGILITY_BOBBLEHEAD_DEPS,
        reason="Agility Bobblehead targets up to X creatures you control based on Bobblehead count at activation and grants haste plus haste-only blocking evasion.",
        expected_prefix="{3}, {T}: Up to X target creatures you control each gain haste",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=AGILITY_BOBBLEHEAD_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_aradesh_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-75-aradesh-enlist-trigger-v1",
        effect={"op": "p2_sa_75_aradesh_enlist_trigger", "p2_sa_75_version": 1},
        mechanics=("p2-sa-75", "cr-603-4-intervening-if", "cr-702-154a-enlist"),
        dependencies=ARADESH_ENLIST_TRIGGER_DEPS,
        reason="Aradesh, the Founder uses an intervening-if attack trigger for creatures that enlisted this combat, granting double strike and drawing a card at power 4+.",
        expected_prefix="Whenever a creature you control attacks, if it enlisted a creature this combat",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ARADESH_NAME,
        expected_node_count=3,
        specs_by_index={2: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_arcade_gannon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-75-arcade-gannon-graveyard-cast-v1",
        effect={"op": "p2_sa_75_arcade_gannon_graveyard_cast", "p2_sa_75_version": 1},
        mechanics=("p2-sa-75", "cr-601-3-cast-permission", "cr-604-2-static-ability"),
        dependencies=ARCADE_GANNON_CAST_DEPS,
        reason="Arcade Gannon grants a once-per-turn permission to cast an artifact or Human spell from your graveyard with mana value at most its quest counters.",
        expected_prefix="For Auld Lang Syne — Once during each of your turns",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ARCADE_GANNON_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_assaultron_dominator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-75-assaultron-dominator-attack-v1",
        effect={"op": "p2_sa_75_assaultron_dominator_attack", "p2_sa_75_version": 1},
        mechanics=("p2-sa-75", "cr-118-12-if-you-do", "cr-122-1b-keyword-counter"),
        dependencies=ASSAULTRON_DOMINATOR_DEPS,
        reason="Assaultron Dominator triggers for each attacking artifact creature you control with an optional {E} payment to place a choice of +1/+1, first strike, or trample counter.",
        expected_prefix="Whenever an artifact creature you control attacks, you may pay {E}",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ASSAULTRON_DOMINATOR_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({AGILITY_BOBBLEHEAD_NAME}),
        compile_fn=compile_agility_bobblehead_faces,
        required_capabilities=AGILITY_BOBBLEHEAD_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARADESH_NAME}),
        compile_fn=compile_aradesh_faces,
        required_capabilities=ARADESH_ENLIST_TRIGGER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ARCADE_GANNON_NAME}),
        compile_fn=compile_arcade_gannon_faces,
        required_capabilities=ARCADE_GANNON_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({ASSAULTRON_DOMINATOR_NAME}),
        compile_fn=compile_assaultron_dominator_faces,
        required_capabilities=ASSAULTRON_DOMINATOR_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_agility_bobblehead_faces",
    "compile_aradesh_faces",
    "compile_arcade_gannon_faces",
    "compile_assaultron_dominator_faces",
]
