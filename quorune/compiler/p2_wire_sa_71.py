"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_71.py``.

Wires only the residual nodes of the five non-exact Stage A ``sa-71`` cards to
``exact=True`` with fail-closed ``explicit_capabilities_gate`` checks, leaving
every already-exact node completely untouched:

1. Council's Judgment — node 0 (Will of the council voting & exile)
2. Crackling Spellslinger — node 1 (ETB if-cast grant storm); keeps Flash exact
3. Dead Before Sunrise — node 0 (outlaw +1/+0 and tap power damage)
4. Discreet Retreat — nodes 1 & 2 (mana restriction & first outlaw trigger); keeps Enchant land exact
5. Dune Chanter — nodes 1 & 4 (Desert type layer & mill 2 gain life); keeps Reach & mana grant exact

``Charred Graverobber`` is already 100% exact with 0 residuals and is skipped.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_sa_71 import (
    COUNCILS_JUDGMENT_DEPS,
    CRACKLING_SPELLSLINGER_DEPS,
    DEAD_BEFORE_SUNRISE_DEPS,
    DISCREET_RETREAT_MANA_DEPS,
    DISCREET_RETREAT_TRIGGER_DEPS,
    DUNE_CHANTER_DESERT_DEPS,
    DUNE_CHANTER_MILL_DEPS,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

COUNCILS_JUDGMENT_NAME = "Council's Judgment"
CRACKLING_SPELLSLINGER_NAME = "Crackling Spellslinger"
DEAD_BEFORE_SUNRISE_NAME = "Dead Before Sunrise"
DISCREET_RETREAT_NAME = "Discreet Retreat"
DUNE_CHANTER_NAME = "Dune Chanter"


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


def compile_councils_judgment_faces(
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
        template_id="p2-sa-71-councils-judgment-v1",
        effect={"op": "p2_sa_71_councils_judgment", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-207-2c-will-of-the-council", "cr-701-13a-exile"),
        dependencies=COUNCILS_JUDGMENT_DEPS,
        reason="Council's Judgment runs a non-targeting vote and exiles each permanent tied for most votes.",
        expected_prefix="Will of the council — Starting with you, each player votes",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=COUNCILS_JUDGMENT_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_crackling_spellslinger_faces(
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
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-71-crackling-spellslinger-etb-v1",
        effect={"op": "p2_sa_71_crackling_spellslinger_etb", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-603-4-intervening-if", "cr-702-40a-storm"),
        dependencies=CRACKLING_SPELLSLINGER_DEPS,
        reason="Crackling Spellslinger grants storm to the next instant or sorcery you cast this turn if cast.",
        expected_prefix="When this creature enters, if you cast it, the next instant or sorcery spell",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=CRACKLING_SPELLSLINGER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dead_before_sunrise_faces(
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
        template_id="p2-sa-71-dead-before-sunrise-v1",
        effect={"op": "p2_sa_71_dead_before_sunrise", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-700-12-outlaw", "cr-608-2h-last-known-information"),
        dependencies=DEAD_BEFORE_SUNRISE_DEPS,
        reason="Dead Before Sunrise gives outlaw creatures you control +1/+0 and a tap power-damage ability.",
        expected_prefix="Until end of turn, outlaw creatures you control get +1/+0",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DEAD_BEFORE_SUNRISE_NAME,
        expected_node_count=1,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_discreet_retreat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    mana_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-71-discreet-retreat-mana-v1",
        effect={"op": "p2_sa_71_discreet_retreat_mana", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-106-6-mana-restriction", "cr-700-12a-outlaw-source"),
        dependencies=DISCREET_RETREAT_MANA_DEPS,
        reason="Discreet Retreat grants enchanted land two mana restricted to outlaw spells or abilities.",
        expected_prefix='Enchanted land has "{T}: Add two mana of any one color.',
    )
    trigger_spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        event_condition={"field": "caster", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-71-discreet-retreat-trigger-v1",
        effect={"op": "p2_sa_71_discreet_retreat_trigger", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-700-12-outlaw", "first-spell-each-turn-draw-lose-life"),
        dependencies=DISCREET_RETREAT_TRIGGER_DEPS,
        reason="Discreet Retreat draws a card and loses 1 life on your first outlaw spell each turn.",
        expected_prefix="Whenever you cast your first outlaw spell each turn",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DISCREET_RETREAT_NAME,
        expected_node_count=3,
        specs_by_index={1: mana_spec, 2: trigger_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_dune_chanter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    desert_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        template_id="p2-sa-71-dune-chanter-desert-v1",
        effect={"op": "p2_sa_71_dune_chanter_desert", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-305-7-add-land-subtype", "cr-613-1d-layer-4"),
        dependencies=DUNE_CHANTER_DESERT_DEPS,
        reason="Dune Chanter makes lands you control and owned land cards off the battlefield Deserts.",
        expected_prefix="Lands you control and land cards you own that aren't on the battlefield are Deserts",
    )
    mill_spec = _NodeWireSpec(
        kind="activated_ability",
        active_zone="battlefield",
        event="activate",
        template_id="p2-sa-71-dune-chanter-mill-v1",
        effect={"op": "p2_sa_71_dune_chanter_mill", "p2_sa_71_version": 1},
        mechanics=("p2-sa-71", "cr-701-17a-mill", "cr-119-3-gain-life"),
        dependencies=DUNE_CHANTER_MILL_DEPS,
        reason="Dune Chanter mills two cards and gains 1 life for each land card milled.",
        expected_prefix="{T}: Mill two cards. You gain 1 life for each land card milled this way.",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DUNE_CHANTER_NAME,
        expected_node_count=5,
        specs_by_index={1: desert_spec, 4: mill_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({COUNCILS_JUDGMENT_NAME}),
        compile_fn=compile_councils_judgment_faces,
        required_capabilities=COUNCILS_JUDGMENT_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CRACKLING_SPELLSLINGER_NAME}),
        compile_fn=compile_crackling_spellslinger_faces,
        required_capabilities=CRACKLING_SPELLSLINGER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DEAD_BEFORE_SUNRISE_NAME}),
        compile_fn=compile_dead_before_sunrise_faces,
        required_capabilities=DEAD_BEFORE_SUNRISE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({DISCREET_RETREAT_NAME}),
        compile_fn=compile_discreet_retreat_faces,
        required_capabilities=(*DISCREET_RETREAT_MANA_DEPS, *DISCREET_RETREAT_TRIGGER_DEPS),
    ),
    P2FaceHandler(
        face_names=frozenset({DUNE_CHANTER_NAME}),
        compile_fn=compile_dune_chanter_faces,
        required_capabilities=(*DUNE_CHANTER_DESERT_DEPS, *DUNE_CHANTER_MILL_DEPS),
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_councils_judgment_faces",
    "compile_crackling_spellslinger_faces",
    "compile_dead_before_sunrise_faces",
    "compile_discreet_retreat_faces",
    "compile_dune_chanter_faces",
]
