"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_60.py``.

Wires only the residual nodes of the six Stage A ``sa-60`` cards to ``exact=True``
with fail-closed ``explicit_capabilities_gate`` checks, leaving every already-exact
node completely untouched:

1. Garruk, Cursed Huntsman — node 0 (`0:` Wolf tokens); keeps nodes 1–3 exact
2. Gourmand's Talent — node 1 (Level 1 static Foods); keeps nodes 0 & 2–7 exact
3. Grothama, All-Devouring — nodes 0 (attack-fight grant) & 1 (LTB draw)
4. Insatiable Frugivore — nodes 0 (ETB repeat) & 1 (sacrifice X Foods pump/menace)
5. Kodama of the East Tree — node 1 (non-recursive ETB deploy); keeps Reach & Partner exact
6. Mr. Foxglove — node 1 (attack draw-diff / deploy); keeps Lifelink exact
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_60 import (
    FOXGLOVE_ATTACK_DEPS,
    FRUGIVORE_ETB_DEPS,
    FRUGIVORE_PUMP_DEPS,
    GARRUK_WOLVES_DEPS,
    GOURMAND_FOODS_DEPS,
    GROTHAMA_FIGHT_DEPS,
    GROTHAMA_LTB_DEPS,
    KODAMA_ETB_DEPS,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, rewrite_residual_nodes

GARRUK_NAME = "Garruk, Cursed Huntsman"
GOURMAND_NAME = "Gourmand's Talent"
GROTHAMA_NAME = "Grothama, All-Devouring"
FRUGIVORE_NAME = "Insatiable Frugivore"
KODAMA_NAME = "Kodama of the East Tree"
FOXGLOVE_NAME = "Mr. Foxglove"


def _make_node_spec(
    *,
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    effect: dict[str, Any],
    mechanics: tuple[str, ...],
    dependencies: tuple[str, ...],
    reason: str,
    expected_prefix: str = "",
    event_condition: dict[str, Any] | None = None,
    node_index: int | None = None,
) -> NodeWireSpec:
    return NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=(effect,),
        mechanics=mechanics,
        capability_deps=dependencies,
        reason=reason,
        startswith=expected_prefix or None,
        event_condition=event_condition,
        node_index=node_index,
    )


def _rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    specs_by_index: dict[int, NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    node_specs = tuple(
        NodeWireSpec(
            kind=spec.kind,
            active_zone=spec.active_zone,
            event=spec.event,
            template_id=spec.template_id,
            effects=spec.effects,
            mechanics=spec.mechanics,
            capability_deps=spec.capability_deps,
            reason=spec.reason,
            startswith=spec.startswith,
            event_condition=spec.event_condition,
            node_index=idx,
        )
        for idx, spec in sorted(specs_by_index.items())
    )
    return rewrite_residual_nodes(
        faces,
        face_name=face_name,
        node_specs=node_specs,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=expected_node_count,
        require_siblings_exact=True,
    )


def compile_garruk_cursed_huntsman_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _make_node_spec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-60-garruk-wolf-tokens-v1",
        effect={"op": "p2_sa_60_garruk_wolf_tokens", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-306-planeswalkers", "token-with-triggered-ability"),
        dependencies=GARRUK_WOLVES_DEPS,
        reason="Garruk, Cursed Huntsman requires Wolf tokens with Garruk loyalty death triggers.",
        expected_prefix="0: Create two 2/2 black and green Wolf creature tokens with",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GARRUK_NAME,
        expected_node_count=4,
        specs_by_index={0: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_gourmands_talent_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _make_node_spec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-60-gourmands-talent-food-layer-v1",
        effect={"op": "p2_sa_60_gourmands_talent_foods", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-613-interaction-of-continuous-effects", "cr-716-classes"),
        dependencies=GOURMAND_FOODS_DEPS,
        reason="Gourmand's Talent requires a turn-scoped continuous layer making artifacts Foods.",
        expected_prefix="During your turn, artifacts you control are Foods",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GOURMAND_NAME,
        expected_node_count=8,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_grothama_all_devouring_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    fight_spec = _make_node_spec(
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-60-grothama-attack-fight-grant-v1",
        effect={"op": "p2_sa_60_grothama_attack_fight", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-701-12-fight", "granted-attack-trigger"),
        dependencies=GROTHAMA_FIGHT_DEPS,
        reason="Grothama requires granting other creatures an optional attack-fight trigger.",
        expected_prefix='Other creatures have "Whenever this creature attacks',
    )
    ltb_spec = _make_node_spec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.leave",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-60-grothama-ltb-draw-v1",
        effect={"op": "p2_sa_60_grothama_ltb_draw", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-603-10a-leaves-the-battlefield-trigger", "damage-history-draw"),
        dependencies=GROTHAMA_LTB_DEPS,
        reason="Grothama requires per-controller turn damage tracking for its LTB draw trigger.",
        expected_prefix="When Grothama leaves the battlefield",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GROTHAMA_NAME,
        expected_node_count=2,
        specs_by_index={0: fight_spec, 1: ltb_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_insatiable_frugivore_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    etb_spec = _make_node_spec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-60-frugivore-etb-repeat-v1",
        effect={"op": "p2_sa_60_frugivore_etb_repeat", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-111-10b-food", "repeating-resolution-loop"),
        dependencies=FRUGIVORE_ETB_DEPS,
        reason="Insatiable Frugivore requires an atomic repeating Food/exile-three ETB loop.",
        expected_prefix="When this creature enters, create a Food token",
    )
    pump_spec = _make_node_spec(
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-60-frugivore-sac-x-foods-v1",
        effect={"op": "p2_sa_60_frugivore_sac_x_foods", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-602-activating-abilities", "cr-702-111-menace"),
        dependencies=FRUGIVORE_PUMP_DEPS,
        reason="Insatiable Frugivore requires a Sacrifice X Foods cost and +X/+0 menace pump.",
        expected_prefix="{3}{B}, Sacrifice X Foods:",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FRUGIVORE_NAME,
        expected_node_count=2,
        specs_by_index={0: etb_spec, 1: pump_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kodama_east_tree_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _make_node_spec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="zone.enter",
        event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        template_id="p2-sa-60-kodama-etb-deploy-v1",
        effect={"op": "p2_sa_60_kodama_etb_deploy", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-603-4-intervening-if", "non-recursive-hand-deploy"),
        dependencies=KODAMA_ETB_DEPS,
        reason="Kodama of the East Tree requires a non-recursive ETB intervening-if hand deploy.",
        expected_prefix="Whenever another permanent you control enters",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=KODAMA_NAME,
        expected_node_count=3,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_mr_foxglove_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _make_node_spec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-sa-60-mr-foxglove-attack-v1",
        effect={"op": "p2_sa_60_mr_foxglove_attack", "p2_sa_60_version": 1},
        mechanics=("p2-sa-60", "cr-603-2-triggered-abilities", "hand-difference-draw-or-deploy"),
        dependencies=FOXGLOVE_ATTACK_DEPS,
        reason="Mr. Foxglove requires hand-difference draw or optional creature deployment.",
        expected_prefix="Whenever Mr. Foxglove attacks",
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=FOXGLOVE_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({GARRUK_NAME}),
        compile_fn=compile_garruk_cursed_huntsman_faces,
        required_capabilities=GARRUK_WOLVES_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GOURMAND_NAME}),
        compile_fn=compile_gourmands_talent_faces,
        required_capabilities=GOURMAND_FOODS_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GROTHAMA_NAME}),
        compile_fn=compile_grothama_all_devouring_faces,
        required_capabilities=tuple(dict.fromkeys((*GROTHAMA_FIGHT_DEPS, *GROTHAMA_LTB_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({FRUGIVORE_NAME}),
        compile_fn=compile_insatiable_frugivore_faces,
        required_capabilities=tuple(dict.fromkeys((*FRUGIVORE_ETB_DEPS, *FRUGIVORE_PUMP_DEPS))),
    ),
    P2FaceHandler(
        face_names=frozenset({KODAMA_NAME}),
        compile_fn=compile_kodama_east_tree_faces,
        required_capabilities=KODAMA_ETB_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({FOXGLOVE_NAME}),
        compile_fn=compile_mr_foxglove_faces,
        required_capabilities=FOXGLOVE_ATTACK_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "compile_garruk_cursed_huntsman_faces",
    "compile_gourmands_talent_faces",
    "compile_grothama_all_devouring_faces",
    "compile_insatiable_frugivore_faces",
    "compile_kodama_east_tree_faces",
    "compile_mr_foxglove_faces",
]
