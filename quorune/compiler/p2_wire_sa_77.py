"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_77.py``.

Wires only the residual nodes of the five residual Stage A ``sa-77`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node completely untouched:

1. C.A.M.P. — node 0 (fortified land mana trigger) and node 1 (Fortify {3})
2. Cait, Cage Brawler — node 1 (attack draw/discard/MV counters); keeps node 0 exact
3. Cass, Hand of Vengeance — node 1 (dies reattach Auras/Equipment); keeps Vigilance exact
4. Colonel Autumn — node 4 (exploit team +1/+1 counters); keeps nodes 0-3 exact
5. Contaminated Drink — node 0 (draw X, get ceil(X/2) rad counters)

Skipped (already 100% exact under default capability registry):
- Commander Sofia Daguerre (2/2 nodes exact, 0 residuals)
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_77 import (
    CAIT_ATTACK_DEPS,
    CAMP_FORTIFY_DEPS,
    CAMP_MANA_TRIGGER_DEPS,
    CASS_DIES_DEPS,
    COLONEL_AUTUMN_EXPLOIT_DEPS,
    CONTAMINATED_DRINK_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

CAMP_NAME = "C.A.M.P."
CAIT_CAGE_BRAWLER_NAME = "Cait, Cage Brawler"
CASS_HAND_OF_VENGEANCE_NAME = "Cass, Hand of Vengeance"
COLONEL_AUTUMN_NAME = "Colonel Autumn"
CONTAMINATED_DRINK_NAME = "Contaminated Drink"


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


def compile_camp_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    mana_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="mana.produced",
        event_condition={"field": "source", "op": "eq", "value": "$source.attached_to"},
        template_id="p2-sa-77-camp-mana-trigger-v1",
        effect={"op": "p2_sa_77_camp_mana_trigger", "p2_sa_77_version": 1},
        mechanics=("p2-sa-77", "cr-301-6-fortification", "cr-111-10-junk-token"),
        dependencies=CAMP_MANA_TRIGGER_DEPS,
        reason="C.A.M.P. triggers when fortified land is tapped for mana to put a +1/+1 counter and conditionally create a Junk token.",
        expected_prefix="Whenever fortified land is tapped for mana",
    )
    fortify_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-77-camp-fortify-v1",
        effect={"op": "p2_sa_77_camp_fortify", "p2_sa_77_version": 1, "cost": "{3}"},
        mechanics=("p2-sa-77", "cr-702-67-fortify", "cr-301-6-fortification"),
        dependencies=CAMP_FORTIFY_DEPS,
        reason="Fortify {3} requires its own activation and attachment closure.",
        expected_prefix="Fortify {3}",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CAMP_NAME,
        expected_node_count=2,
        specs_by_index={0: mana_spec, 1: fortify_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_cait_cage_brawler_faces(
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
        event_condition={"field": "attacker", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-77-cait-cage-brawler-attack-v1",
        effect={"op": "p2_sa_77_cait_cage_brawler_attack", "p2_sa_77_version": 1},
        mechanics=("p2-sa-77", "cr-202-3e-x-mana-value", "cr-701-9a-discard"),
        dependencies=CAIT_ATTACK_DEPS,
        reason="Cait, Cage Brawler has you and defending player draw/discard and puts two +1/+1 counters if you discarded the greatest or tied MV.",
        expected_prefix="Whenever Cait attacks",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CAIT_CAGE_BRAWLER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_cass_hand_of_vengeance_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.leaves.dies",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-77-cass-hand-of-vengeance-dies-v1",
        effect={"op": "p2_sa_77_cass_hand_of_vengeance_dies", "p2_sa_77_version": 1},
        mechanics=("p2-sa-77", "cr-303-4f-aura-attach", "cr-603-4-intervening-if"),
        dependencies=CASS_DIES_DEPS,
        reason="Cass, Hand of Vengeance returns legal Auras and reattaches Equipment from a dying enchanted or equipped creature you control.",
        expected_prefix="Whenever Cass or another creature you control dies",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CASS_HAND_OF_VENGEANCE_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_colonel_autumn_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.exploits",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-77-colonel-autumn-exploit-v1",
        effect={"op": "p2_sa_77_colonel_autumn_exploit", "p2_sa_77_version": 1},
        mechanics=("p2-sa-77", "cr-702-110-exploit", "cr-122-1a-plus1-counters"),
        dependencies=COLONEL_AUTUMN_EXPLOIT_DEPS,
        reason="Colonel Autumn puts a +1/+1 counter on each creature you control whenever a creature you control exploits a creature.",
        expected_prefix="Whenever a creature you control exploits a creature",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=COLONEL_AUTUMN_NAME,
        expected_node_count=5,
        specs_by_index={4: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_contaminated_drink_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-77-contaminated-drink-v1",
        effect={"op": "p2_sa_77_contaminated_drink", "p2_sa_77_version": 1},
        mechanics=("p2-sa-77", "cr-107-3a-x-spell", "cr-729-1-rad-counters"),
        dependencies=CONTAMINATED_DRINK_DEPS,
        reason="Contaminated Drink draws X cards and gives half X rad counters rounded up.",
        expected_prefix="Draw X cards, then you get half X rad counters, rounded up.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CONTAMINATED_DRINK_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({CAMP_NAME}),
        compile_fn=compile_camp_faces,
        required_capabilities=CAMP_MANA_TRIGGER_DEPS + CAMP_FORTIFY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CAIT_CAGE_BRAWLER_NAME}),
        compile_fn=compile_cait_cage_brawler_faces,
        required_capabilities=CAIT_ATTACK_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CASS_HAND_OF_VENGEANCE_NAME}),
        compile_fn=compile_cass_hand_of_vengeance_faces,
        required_capabilities=CASS_DIES_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({COLONEL_AUTUMN_NAME}),
        compile_fn=compile_colonel_autumn_faces,
        required_capabilities=COLONEL_AUTUMN_EXPLOIT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CONTAMINATED_DRINK_NAME}),
        compile_fn=compile_contaminated_drink_faces,
        required_capabilities=CONTAMINATED_DRINK_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_cait_cage_brawler_faces",
    "compile_camp_faces",
    "compile_cass_hand_of_vengeance_faces",
    "compile_colonel_autumn_faces",
    "compile_contaminated_drink_faces",
]
