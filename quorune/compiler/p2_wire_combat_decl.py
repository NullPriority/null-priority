"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_combat_decl.py``.

Wires the six ``p2-combat-decl`` cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact node untouched:

1. Goblin Spymaster — First strike (kept exact) + opponent end-step forced-attack Goblin token trigger
2. Odric, Master Tactician — First strike (kept exact) + 4+ attackers delegated block-choice trigger
3. Sabin, Master Monk — Double strike (kept exact) + Blitz alternative cost + graveyard Blitz cast permission
4. Daxos of Meletis — Power >= 3 evasion (kept exact) + combat-damage exile/lifegain/any-color cast trigger
5. Jeskai Infiltrator — Solo evasion (kept exact) + combat-damage face-down pile shuffle & manifest trigger
6. Locke, Treasure Hunter — Greater-power evasion (kept exact) + Mug attack mill/Treasure/one-cast trigger
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_combat_decl import (
    CAPABILITY_DAXOS_HIT_EXILE,
    CAPABILITY_GOBLIN_SPYMASTER,
    CAPABILITY_JESKAI_MANIFEST_PILE,
    CAPABILITY_LOCKE_MUG,
    CAPABILITY_ODRIC_BLOCK_CHOICE,
    CAPABILITY_SABIN_BLITZ_GY,
)
from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

GOBLIN_SPYMASTER_NAME = "Goblin Spymaster"
ODRIC_MASTER_TACTICIAN_NAME = "Odric, Master Tactician"
SABIN_MASTER_MONK_NAME = "Sabin, Master Monk"
DAXOS_OF_MELETIS_NAME = "Daxos of Meletis"
JESKAI_INFILTRATOR_NAME = "Jeskai Infiltrator"
LOCKE_TREASURE_HUNTER_NAME = "Locke, Treasure Hunter"

GOBLIN_SPYMASTER_DEPS = (
    CAPABILITY_GOBLIN_SPYMASTER,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ODRIC_DEPS = (
    CAPABILITY_ODRIC_BLOCK_CHOICE,
    "combat.block.capacity",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
SABIN_DEPS = (
    CAPABILITY_SABIN_BLITZ_GY,
    "casting.lifecycle.battlefield_blitz_grant",
    "combat.damage.participation.strike_steps",
)
DAXOS_DEPS = (
    CAPABILITY_DAXOS_HIT_EXILE,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
JESKAI_DEPS = (
    CAPABILITY_JESKAI_MANIFEST_PILE,
    "keyword_action.manifest.card",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
LOCKE_DEPS = (
    CAPABILITY_LOCKE_MUG,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class _NodeWireSpec:
    kind: str
    active_zone: str
    event: str
    template_id: str
    effect: dict[str, Any]
    mechanics: tuple[str, ...]
    dependencies: tuple[str, ...]
    reason: str
    event_condition: dict[str, Any] | None = None
    expected_prefix: str = ""


_GOBLIN_SPYMASTER_LINE = (
    'At the beginning of each opponent\'s end step, that player creates a 1/1 red Goblin '
    'creature token with "Creatures you control attack each combat if able."'
)
_ODRIC_LINE = (
    "Whenever Odric and at least three other creatures attack, you choose which creatures "
    "block this combat and how those creatures block."
)
_SABIN_BLITZ_LINE = (
    "Blitz—{2}{R}{R}, Discard a card."
)
_SABIN_GY_LINE = (
    "You may cast this card from your graveyard using its blitz ability."
)
_DAXOS_LINE = (
    "Whenever Daxos deals combat damage to a player, exile the top card of that player's "
    "library. You gain life equal to that card's mana value. Until end of turn, you may "
    "cast that card and you may spend mana as though it were mana of any color to cast that spell."
)
_JESKAI_LINE = (
    "When this creature deals combat damage to a player, exile it and the top card of your "
    "library in a face-down pile, shuffle that pile, then manifest those cards."
)
_LOCKE_LINE = (
    "Mug — Whenever Locke attacks, each player mills a card. If a land card was milled "
    "this way, create a Treasure token. Until end of turn, you may cast a spell from among those cards."
)


def _norm(text: str) -> str:
    return normalize_line(text)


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
    node_specs = [
        NodeWireSpec(
            kind=spec.kind,
            active_zone=spec.active_zone,
            event=spec.event,
            event_condition=spec.event_condition,
            template_id=spec.template_id,
            effects=(dict(spec.effect),),
            capability_deps=spec.dependencies,
            reason=spec.reason,
            mechanics=spec.mechanics,
            node_index=idx,
            startswith=spec.expected_prefix or None,
        )
        for idx, spec in specs_by_index.items()
    ]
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


def compile_goblin_spymaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.end.begin",
        event_condition={"field": "player", "op": "opponent_of", "value": "$source.controller"},
        template_id="p2-goblin-spymaster-end-step-token-v1",
        effect={"op": "p2_goblin_spymaster_end_step_token", "p2_combat_decl_version": 1},
        mechanics=(
            "p2-combat-decl",
            "cr-508-1d-attack-requirements",
            "cr-603-handling-triggered-abilities",
        ),
        dependencies=GOBLIN_SPYMASTER_DEPS,
        reason=(
            "Goblin Spymaster requires opponent end-step creation of a 1/1 red Goblin token "
            "granting CR 508.1d forced-attack requirements."
        ),
        expected_prefix=_GOBLIN_SPYMASTER_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=GOBLIN_SPYMASTER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_odric_master_tactician_faces(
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
        event_condition={
            "all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "other_attackers_count", "op": "gte", "value": 3},
            ]
        },
        template_id="p2-odric-block-choice-v1",
        effect={"op": "p2_odric_delegate_blocker_choice", "p2_combat_decl_version": 1},
        mechanics=(
            "p2-combat-decl",
            "cr-509-1-declare-blockers",
            "cr-603-handling-triggered-abilities",
        ),
        dependencies=ODRIC_DEPS,
        reason=(
            "Odric, Master Tactician requires combat-scoped delegated blocker choice "
            "when Odric and at least three other creatures are declared attacking."
        ),
        expected_prefix=_ODRIC_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=ODRIC_MASTER_TACTICIAN_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_sabin_master_monk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    blitz_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="any",
        event="cast.alternative_cost",
        template_id="p2-sabin-blitz-alternative-cost-v1",
        effect={
            "op": "p2_sabin_blitz_cost",
            "cost": "{2}{R}{R}",
            "discard_count": 1,
            "p2_combat_decl_version": 1,
        },
        mechanics=(
            "p2-combat-decl",
            "cr-702-152-blitz",
        ),
        dependencies=SABIN_DEPS,
        reason=(
            "Sabin, Master Monk requires Blitz ({2}{R}{R}, discard a card) alternative cost "
            "with haste, death draw trigger, and delayed next-end-step sacrifice."
        ),
        expected_prefix=_SABIN_BLITZ_LINE,
    )
    gy_spec = _NodeWireSpec(
        kind="static_ability",
        active_zone="graveyard",
        event="cast.permission",
        template_id="p2-sabin-blitz-graveyard-permission-v1",
        effect={
            "op": "p2_sabin_blitz_graveyard_permission",
            "requires_blitz": True,
            "p2_combat_decl_version": 1,
        },
        mechanics=(
            "p2-combat-decl",
            "cr-702-152-blitz",
            "casting-from-graveyard",
        ),
        dependencies=SABIN_DEPS,
        reason=(
            "Sabin, Master Monk requires graveyard cast permission strictly via Blitz."
        ),
        expected_prefix=_SABIN_GY_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=SABIN_MASTER_MONK_NAME,
        expected_node_count=3,
        specs_by_index={1: blitz_spec, 2: gy_spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_daxos_of_meletis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        event_condition={"field": "target_kind", "op": "eq", "value": "player", "combat": True},
        template_id="p2-daxos-hit-exile-lifegain-cast-v1",
        effect={"op": "p2_daxos_combat_damage_exile_cast", "p2_combat_decl_version": 1},
        mechanics=(
            "p2-combat-decl",
            "cr-603-handling-triggered-abilities",
            "spend-mana-as-any-color",
        ),
        dependencies=DAXOS_DEPS,
        reason=(
            "Daxos of Meletis requires combat-damage-to-player exile, mana-value lifegain, "
            "and until-EOT non-land cast permission spending mana as any color."
        ),
        expected_prefix=_DAXOS_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=DAXOS_OF_MELETIS_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_jeskai_infiltrator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    spec = _NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        event_condition={"field": "target_kind", "op": "eq", "value": "player", "combat": True},
        template_id="p2-jeskai-infiltrator-manifest-pile-v1",
        effect={"op": "p2_jeskai_infiltrator_manifest_pile", "p2_combat_decl_version": 1},
        mechanics=(
            "p2-combat-decl",
            "cr-701-40-manifest",
            "cr-603-handling-triggered-abilities",
        ),
        dependencies=JESKAI_DEPS,
        reason=(
            "Jeskai Infiltrator requires exiling self and top library card into a shuffled "
            "face-down pile and manifesting them with strict owner/controller privacy."
        ),
        expected_prefix=_JESKAI_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=JESKAI_INFILTRATOR_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_locke_treasure_hunter_faces(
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
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id="p2-locke-mug-attack-trigger-v1",
        effect={"op": "p2_locke_mug_attack_trigger", "p2_combat_decl_version": 1},
        mechanics=(
            "p2-combat-decl",
            "cr-701-13-mill",
            "cr-603-handling-triggered-abilities",
        ),
        dependencies=LOCKE_DEPS,
        reason=(
            "Locke, Treasure Hunter requires Mug APNAP mill-1, at-most-one Treasure token "
            "on land milled, and until-EOT single-spell cast permission from milled cards."
        ),
        expected_prefix=_LOCKE_LINE,
    )
    return _rewrite_residual_nodes(
        faces,
        face_name=LOCKE_TREASURE_HUNTER_NAME,
        expected_node_count=2,
        specs_by_index={1: spec},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({GOBLIN_SPYMASTER_NAME}),
        compile_goblin_spymaster_faces,
        required_capabilities=GOBLIN_SPYMASTER_DEPS,
    ),
    P2FaceHandler(
        frozenset({ODRIC_MASTER_TACTICIAN_NAME}),
        compile_odric_master_tactician_faces,
        required_capabilities=ODRIC_DEPS,
    ),
    P2FaceHandler(
        frozenset({SABIN_MASTER_MONK_NAME}),
        compile_sabin_master_monk_faces,
        required_capabilities=SABIN_DEPS,
    ),
    P2FaceHandler(
        frozenset({DAXOS_OF_MELETIS_NAME}),
        compile_daxos_of_meletis_faces,
        required_capabilities=DAXOS_DEPS,
    ),
    P2FaceHandler(
        frozenset({JESKAI_INFILTRATOR_NAME}),
        compile_jeskai_infiltrator_faces,
        required_capabilities=JESKAI_DEPS,
    ),
    P2FaceHandler(
        frozenset({LOCKE_TREASURE_HUNTER_NAME}),
        compile_locke_treasure_hunter_faces,
        required_capabilities=LOCKE_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "GOBLIN_SPYMASTER_DEPS",
    "ODRIC_DEPS",
    "SABIN_DEPS",
    "DAXOS_DEPS",
    "JESKAI_DEPS",
    "LOCKE_DEPS",
    "compile_goblin_spymaster_faces",
    "compile_odric_master_tactician_faces",
    "compile_sabin_master_monk_faces",
    "compile_daxos_of_meletis_faces",
    "compile_jeskai_infiltrator_faces",
    "compile_locke_treasure_hunter_faces",
]
