"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_65.py``.

Wires only the residual nodes of the six Stage A ``sa-65`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Garruk, Apex Predator — node 3 (−8 opponent emblem); keeps nodes 0–2 exact
2. Gluttonous Hellkite — node 0 (cast sacrifice X + ETB counters); keeps node 1 exact
3. Hideous Taskmaster — node 1 (cast threaten/untap/keywords); keeps nodes 0 & 2–4 exact
4. Hourglass of the Lost — nodes 0 (mana + time counter) & 1 (remove X + exile reanimate)
5. Infested Thrinax — node 1 (ETB delayed nontoken death Saprolings); keeps Flash exact
6. Izzet Generatorium — nodes 0 (+1 {E} replacement) & 1 (tap draw if paid/lost >=4 {E})
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_65 import (
    GARRUK_EMBLEM_DEPS,
    GENERATORIUM_DRAW_DEPS,
    GENERATORIUM_REPLACE_DEPS,
    HELLKITE_CAST_DEPS,
    HOURGLASS_MANA_DEPS,
    HOURGLASS_REANIMATE_DEPS,
    TASKMASTER_CAST_DEPS,
    THRINAX_ETB_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

GARRUK_NAME = "Garruk, Apex Predator"
HELLKITE_NAME = "Gluttonous Hellkite"
TASKMASTER_NAME = "Hideous Taskmaster"
HOURGLASS_NAME = "Hourglass of the Lost"
THRINAX_NAME = "Infested Thrinax"
GENERATORIUM_NAME = "Izzet Generatorium"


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


def compile_garruk_apex_predator_faces(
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
        template_id="p2-sa-65-garruk-opponent-emblem-v1",
        effect={"op": "p2_sa_65_garruk_opponent_emblem", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-114-emblems", "cr-306-planeswalkers"),
        dependencies=GARRUK_EMBLEM_DEPS,
        reason="Garruk, Apex Predator requires an opponent-owned emblem with an attack-pump trigger.",
        expected_prefix="−8: Target opponent gets an emblem with",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GARRUK_NAME,
        expected_node_count=4,
        specs_by_index={3: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_gluttonous_hellkite_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="stack",
        event="spell.cast",
        template_id="p2-sa-65-gluttonous-hellkite-cast-v1",
        effect={"op": "p2_sa_65_gluttonous_hellkite_cast", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-601-cast-trigger", "cr-701-17-sacrifice"),
        dependencies=HELLKITE_CAST_DEPS,
        reason="Gluttonous Hellkite requires a cast trigger tracking actual sacrifices for ETB counters.",
        expected_prefix="When you cast this spell, each player sacrifices X creatures.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=HELLKITE_NAME,
        expected_node_count=2,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_hideous_taskmaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="stack",
        event="spell.cast",
        template_id="p2-sa-65-hideous-taskmaster-cast-v1",
        effect={"op": "p2_sa_65_hideous_taskmaster_cast", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-601-cast-trigger", "cr-701-26-untap", "cr-702-86-annihilator"),
        dependencies=TASKMASTER_CAST_DEPS,
        reason="Hideous Taskmaster requires a cast trigger granting temporary control, untap, and keywords.",
        expected_prefix="When you cast this spell, for each opponent, gain control of up to one",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=TASKMASTER_NAME,
        expected_node_count=5,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_hourglass_of_the_lost_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    mana_spec = _NodeWireSpec(
        kind="mana_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-65-hourglass-mana-time-v1",
        effect={"op": "p2_sa_65_hourglass_mana", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-605-mana-abilities", "cr-122-counters"),
        dependencies=HOURGLASS_MANA_DEPS,
        reason="Hourglass of the Lost requires adding {W} and placing a time counter as a mana ability.",
        expected_prefix="{T}: Add {W}. Put a time counter on this artifact.",
    )
    reanimate_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-65-hourglass-reanimate-mv-x-v1",
        effect={"op": "p2_sa_65_hourglass_reanimate", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-202-3e-x-mana-value", "cr-602-activated-abilities"),
        dependencies=HOURGLASS_REANIMATE_DEPS,
        reason="Hourglass of the Lost requires removing X time counters and exiling self to reanimate MV X permanents.",
        expected_prefix="{T}, Remove X time counters from this artifact and exile it:",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=HOURGLASS_NAME,
        expected_node_count=2,
        specs_by_index={0: mana_spec, 1: reanimate_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_infested_thrinax_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        template_id="p2-sa-65-infested-thrinax-etb-v1",
        effect={"op": "p2_sa_65_infested_thrinax_etb", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-603-7-delayed-triggers", "cr-608-2h-lki"),
        dependencies=THRINAX_ETB_DEPS,
        reason="Infested Thrinax requires a delayed end-of-turn death trigger using LKI power for Saproling tokens.",
        expected_prefix="When this creature enters, until end of turn, whenever a nontoken creature",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=THRINAX_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_izzet_generatorium_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    replace_spec = _NodeWireSpec(
        kind="replacement_effect",
        active_zone="battlefield",
        event="replace",
        template_id="p2-sa-65-izzet-generatorium-replace-v1",
        effect={"op": "p2_sa_65_izzet_generatorium_replace", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-107-14-energy", "cr-614-replacement-effects"),
        dependencies=GENERATORIUM_REPLACE_DEPS,
        reason="Izzet Generatorium requires an additive +1 {E} replacement effect.",
        expected_prefix="If you would get one or more {E}",
    )
    draw_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-65-izzet-generatorium-draw-v1",
        effect={"op": "p2_sa_65_izzet_generatorium_draw", "p2_sa_65_version": 1},
        mechanics=("p2-sa-65", "cr-107-14-energy", "cr-602-activated-abilities"),
        dependencies=GENERATORIUM_DRAW_DEPS,
        reason="Izzet Generatorium requires tracking {E} paid or lost this turn to gate card draw.",
        expected_prefix="{T}: Draw a card. Activate only if you've paid or lost four or more {E}",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GENERATORIUM_NAME,
        expected_node_count=2,
        specs_by_index={0: replace_spec, 1: draw_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({GARRUK_NAME}),
        compile_fn=compile_garruk_apex_predator_faces,
        required_capabilities=GARRUK_EMBLEM_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HELLKITE_NAME}),
        compile_fn=compile_gluttonous_hellkite_faces,
        required_capabilities=HELLKITE_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({TASKMASTER_NAME}),
        compile_fn=compile_hideous_taskmaster_faces,
        required_capabilities=TASKMASTER_CAST_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HOURGLASS_NAME}),
        compile_fn=compile_hourglass_of_the_lost_faces,
        required_capabilities=tuple(dict.fromkeys((*HOURGLASS_MANA_DEPS, *HOURGLASS_REANIMATE_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({THRINAX_NAME}),
        compile_fn=compile_infested_thrinax_faces,
        required_capabilities=THRINAX_ETB_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GENERATORIUM_NAME}),
        compile_fn=compile_izzet_generatorium_faces,
        required_capabilities=tuple(dict.fromkeys((*GENERATORIUM_REPLACE_DEPS, *GENERATORIUM_DRAW_DEPS))),
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_garruk_apex_predator_faces",
    "compile_gluttonous_hellkite_faces",
    "compile_hideous_taskmaster_faces",
    "compile_hourglass_of_the_lost_faces",
    "compile_infested_thrinax_faces",
    "compile_izzet_generatorium_faces",
]
