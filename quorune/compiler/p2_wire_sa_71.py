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
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler

COUNCILS_JUDGMENT_NAME = "Council's Judgment"
CRACKLING_SPELLSLINGER_NAME = "Crackling Spellslinger"
DEAD_BEFORE_SUNRISE_NAME = "Dead Before Sunrise"
DISCREET_RETREAT_NAME = "Discreet Retreat"
DUNE_CHANTER_NAME = "Dune Chanter"


def compile_councils_judgment_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=COUNCILS_JUDGMENT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-71-councils-judgment-v1",
                effects=({"op": "p2_sa_71_councils_judgment", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-207-2c-will-of-the-council", "cr-701-13a-exile"),
                capability_deps=COUNCILS_JUDGMENT_DEPS,
                reason="Council's Judgment runs a non-targeting vote and exiles each permanent tied for most votes.",
                startswith="Will of the council — Starting with you, each player votes",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_crackling_spellslinger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=CRACKLING_SPELLSLINGER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                template_id="p2-sa-71-crackling-spellslinger-etb-v1",
                effects=({"op": "p2_sa_71_crackling_spellslinger_etb", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-603-4-intervening-if", "cr-702-40a-storm"),
                capability_deps=CRACKLING_SPELLSLINGER_DEPS,
                reason="Crackling Spellslinger grants storm to the next instant or sorcery you cast this turn if cast.",
                startswith="When this creature enters, if you cast it, the next instant or sorcery spell",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_dead_before_sunrise_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DEAD_BEFORE_SUNRISE_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=0,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                template_id="p2-sa-71-dead-before-sunrise-v1",
                effects=({"op": "p2_sa_71_dead_before_sunrise", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-700-12-outlaw", "cr-608-2h-last-known-information"),
                capability_deps=DEAD_BEFORE_SUNRISE_DEPS,
                reason="Dead Before Sunrise gives outlaw creatures you control +1/+0 and a tap power-damage ability.",
                startswith="Until end of turn, outlaw creatures you control get +1/+0",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
        require_siblings_exact=True,
    )


def compile_discreet_retreat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DISCREET_RETREAT_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-71-discreet-retreat-mana-v1",
                effects=({"op": "p2_sa_71_discreet_retreat_mana", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-106-6-mana-restriction", "cr-700-12a-outlaw-source"),
                capability_deps=DISCREET_RETREAT_MANA_DEPS,
                reason="Discreet Retreat grants enchanted land two mana restricted to outlaw spells or abilities.",
                startswith='Enchanted land has "{T}: Add two mana of any one color.',
            ),
            NodeWireSpec(
                node_index=2,
                kind="triggered_ability",
                active_zone="battlefield",
                event="spell.cast",
                event_condition={"field": "caster", "op": "eq", "value": "$source.controller"},
                template_id="p2-sa-71-discreet-retreat-trigger-v1",
                effects=({"op": "p2_sa_71_discreet_retreat_trigger", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-700-12-outlaw", "first-spell-each-turn-draw-lose-life"),
                capability_deps=DISCREET_RETREAT_TRIGGER_DEPS,
                reason="Discreet Retreat draws a card and loses 1 life on your first outlaw spell each turn.",
                startswith="Whenever you cast your first outlaw spell each turn",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_dune_chanter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=DUNE_CHANTER_NAME,
        node_specs=(
            NodeWireSpec(
                node_index=1,
                kind="static_ability",
                active_zone="battlefield",
                event="continuous",
                template_id="p2-sa-71-dune-chanter-desert-v1",
                effects=({"op": "p2_sa_71_dune_chanter_desert", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-305-7-add-land-subtype", "cr-613-1d-layer-4"),
                capability_deps=DUNE_CHANTER_DESERT_DEPS,
                reason="Dune Chanter makes lands you control and owned land cards off the battlefield Deserts.",
                startswith="Lands you control and land cards you own that aren't on the battlefield are Deserts",
            ),
            NodeWireSpec(
                node_index=4,
                kind="activated_ability",
                active_zone="battlefield",
                event="activate",
                template_id="p2-sa-71-dune-chanter-mill-v1",
                effects=({"op": "p2_sa_71_dune_chanter_mill", "p2_sa_71_version": 1},),
                mechanics=("p2-sa-71", "cr-701-17a-mill", "cr-119-3-gain-life"),
                capability_deps=DUNE_CHANTER_MILL_DEPS,
                reason="Dune Chanter mills two cards and gains 1 life for each land card milled.",
                startswith="{T}: Mill two cards. You gain 1 life for each land card milled this way.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=5,
        require_siblings_exact=True,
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
