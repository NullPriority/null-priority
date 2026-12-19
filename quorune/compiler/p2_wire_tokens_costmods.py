"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_tokens_costmods.py`` cards.

Covers all 6 cards in family ``p2-tok-costmod``:
- Cobra Trap
- Kitt Kanto, Mayhem Diva
- Rukarumel, Biologist
- Alistair, the Brigadier
- Emet-Selch of the Third Seat
- Advanced Reconstruction

Each handler preserves already-exact nodes and replaces only the card's residual
node with a typed, capability-gated ``OracleNode`` entry (``lowerable=False``
because the family helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card names
COBRA_TRAP_NAME = "Cobra Trap"
KITT_KANTO_NAME = "Kitt Kanto, Mayhem Diva"
RUKARUMEL_NAME = "Rukarumel, Biologist"
ALISTAIR_NAME = "Alistair, the Brigadier"
EMET_SELCH_NAME = "Emet-Selch of the Third Seat"
ADVANCED_RECONSTRUCTION_NAME = "Advanced Reconstruction"

# Capability IDs
COBRA_TRAP_CAPABILITY = "casting.alternative_cost.trap_noncreature_destroyed_by_opponent"
KITT_KANTO_CAPABILITY = "trigger.combat.tap_two_reflexive_pump_trample_goad"
RUKARUMEL_CAPABILITY = "continuous.layer4.chosen_creature_type_addition_multi_zone"
ALISTAIR_CAPABILITY = "trigger.attack.optional_mana_payment_historic_anthem"
EMET_SELCH_CAPABILITY = "trigger.life_loss.once_per_turn_graveyard_cast_exile_rider"
ADVANCED_RECONSTRUCTION_CAPABILITY = "trigger.first_main.mill_random_graveyard_exile_play"

# Dependency tuples (sorted)
COBRA_TRAP_DEPENDENCIES: tuple[str, ...] = (COBRA_TRAP_CAPABILITY,)
KITT_KANTO_DEPENDENCIES: tuple[str, ...] = (KITT_KANTO_CAPABILITY,)
RUKARUMEL_DEPENDENCIES: tuple[str, ...] = (RUKARUMEL_CAPABILITY,)
ALISTAIR_DEPENDENCIES: tuple[str, ...] = (ALISTAIR_CAPABILITY,)
EMET_SELCH_DEPENDENCIES: tuple[str, ...] = (EMET_SELCH_CAPABILITY,)
ADVANCED_RECONSTRUCTION_DEPENDENCIES: tuple[str, ...] = (ADVANCED_RECONSTRUCTION_CAPABILITY,)

# Template IDs
COBRA_TRAP_TEMPLATE_ID = "cobra-trap-alternative-cost-v1"
KITT_KANTO_TEMPLATE_ID = "kitt-kanto-combat-tap-two-goad-v1"
RUKARUMEL_TEMPLATE_ID = "rukarumel-layer4-chosen-type-v1"
ALISTAIR_TEMPLATE_ID = "alistair-attack-pay-eight-historic-anthem-v1"
EMET_SELCH_TEMPLATE_ID = "emet-selch-life-loss-gy-cast-exile-v1"
ADVANCED_RECONSTRUCTION_TEMPLATE_ID = "advanced-reconstruction-l1-mill-random-exile-v1"

# Canonical oracle clause text (whitespace-normalized for exact matching)
_COBRA_TRAP_ALT_COST_TEXT = (
    "If a noncreature permanent under your control was destroyed this turn by a spell "
    "or ability an opponent controlled, you may pay {G} rather than pay this spell's mana cost."
)
_KITT_KANTO_COMBAT_TEXT = (
    "At the beginning of combat on each player's turn, you may tap two untapped creatures "
    "you control. When you do, target creature that player controls gets +2/+2 and gains "
    "trample until end of turn. Goad that creature."
)
_RUKARUMEL_STATIC_TEXT = (
    "Slivers you control and nontoken creatures you control are the chosen type in addition "
    "to their other creature types. The same is true for creature spells you control and "
    "creature cards you own that aren't on the battlefield."
)
_ALISTAIR_ATTACK_TEXT = (
    "Whenever Alistair attacks, you may pay {8}. If you do, creatures you control get +X/+X "
    "until end of turn, where X is the number of historic permanents you control."
)
_EMET_SELCH_TRIGGER_TEXT = (
    "Whenever one or more opponents lose life, you may cast target instant or sorcery card "
    "from your graveyard. If that spell would be put into your graveyard, exile it instead. "
    "Do this only once each turn."
)
_ADVANCED_RECONSTRUCTION_L1_TEXT = (
    "At the beginning of your first main phase, mill a card, then exile a card from your "
    "graveyard at random. You may play the exiled card this turn."
)


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    target_index: int,
    expected_text: str,
    material_line_for: Any,
    capability: str,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str = "battlefield",
    event_condition: dict[str, Any] | None = None,
) -> tuple[OracleFaceIR, ...]:
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=({"op": effect_op, "version": 1},),
        capability_deps=(capability,),
        reason=reason,
        mechanics=mechanics,
        node_index=target_index,
        exact_material=expected_text,
        event_condition=event_condition,
    )
    return rewrite_residual_nodes(
        faces,
        face_name=face_name,
        node_specs=(spec,),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=expected_node_count,
    )


def compile_cobra_trap_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=COBRA_TRAP_NAME,
        expected_node_count=2,
        target_index=0,
        expected_text=_COBRA_TRAP_ALT_COST_TEXT,
        material_line_for=material_line_for,
        capability=COBRA_TRAP_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="spell_ability",
        event="cast.cost.modify",
        active_zone="hand",
        template_id=COBRA_TRAP_TEMPLATE_ID,
        effect_op="cobra_trap_conditional_alternative_cost",
        mechanics=(
            "cobra-trap-alternative-cost",
            "cr-118-9-alternative-costs",
            "cr-202-3-mana-value",
            "cr-601-2f-total-cost",
        ),
        reason=(
            "Cobra Trap requires conditional Trap alternative cost {G} when a noncreature "
            "permanent you control was destroyed this turn by an opponent's spell or ability."
        ),
    )


def compile_kitt_kanto_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=KITT_KANTO_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=_KITT_KANTO_COMBAT_TEXT,
        material_line_for=material_line_for,
        capability=KITT_KANTO_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "beginning_of_combat"},
        template_id=KITT_KANTO_TEMPLATE_ID,
        effect_op="kitt_kanto_combat_tap_two_goad",
        mechanics=(
            "kitt-kanto-combat-reflexive-goad",
            "cr-603-12-reflexive-triggered-abilities",
            "cr-701-38-goad",
        ),
        reason=(
            "Kitt Kanto, Mayhem Diva requires a beginning-of-combat optional tap-two cost "
            "with a reflexive +2/+2, trample, and goad trigger."
        ),
    )


def compile_rukarumel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=RUKARUMEL_NAME,
        expected_node_count=3,
        target_index=1,
        expected_text=_RUKARUMEL_STATIC_TEXT,
        material_line_for=material_line_for,
        capability=RUKARUMEL_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="static_ability",
        event="continuous",
        template_id=RUKARUMEL_TEMPLATE_ID,
        effect_op="rukarumel_layer4_chosen_creature_type",
        mechanics=(
            "rukarumel-layer4-type-addition",
            "cr-205-3m-creature-types",
            "cr-613-1d-layer-4-type-changing",
            "cr-614-12-as-enters-replacement",
        ),
        reason=(
            "Rukarumel, Biologist requires Layer 4 chosen creature type addition across "
            "Slivers, nontoken creatures, creature spells, and owned off-battlefield creature cards."
        ),
    )


def compile_alistair_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=ALISTAIR_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=_ALISTAIR_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability=ALISTAIR_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        template_id=ALISTAIR_TEMPLATE_ID,
        effect_op="alistair_attack_pay_eight_historic_anthem",
        mechanics=(
            "alistair-attack-historic-anthem",
            "cr-508-1-declare-attackers",
            "cr-608-2g-optional-payment-on-resolution",
            "cr-700-6-historic",
        ),
        reason=(
            "Alistair, the Brigadier requires an attack trigger with optional {8} payment "
            "chosen at resolution granting +X/+X per historic permanent you control."
        ),
    )


def compile_emet_selch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=EMET_SELCH_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=_EMET_SELCH_TRIGGER_TEXT,
        material_line_for=material_line_for,
        capability=EMET_SELCH_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="player.lose_life",
        event_condition={"field": "opponents_only", "op": "eq", "value": True},
        template_id=EMET_SELCH_TEMPLATE_ID,
        effect_op="emet_selch_life_loss_graveyard_cast_exile",
        mechanics=(
            "emet-selch-batched-life-loss-cast",
            "cr-601-2f-total-cost",
            "cr-603-1-triggered-abilities",
            "cr-614-1a-replacement-exile",
        ),
        reason=(
            "Emet-Selch of the Third Seat requires a once-each-turn batched opponent life-loss "
            "trigger casting a target instant or sorcery from graveyard with exile replacement."
        ),
    )


def compile_advanced_reconstruction_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name=ADVANCED_RECONSTRUCTION_NAME,
        expected_node_count=8,
        target_index=1,
        expected_text=_ADVANCED_RECONSTRUCTION_L1_TEXT,
        material_line_for=material_line_for,
        capability=ADVANCED_RECONSTRUCTION_CAPABILITY,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        kind="triggered_ability",
        event="step.begin",
        event_condition={"field": "phase", "op": "eq", "value": "first_main"},
        template_id=ADVANCED_RECONSTRUCTION_TEMPLATE_ID,
        effect_op="advanced_reconstruction_l1_mill_random_exile_play",
        mechanics=(
            "advanced-reconstruction-l1-mill-exile",
            "cr-716-classes",
            "cr-701-13-mill",
            "cr-601-2-play-exiled-card-timing",
        ),
        reason=(
            "Advanced Reconstruction requires a first-main-phase trigger that mills one card, "
            "exiles a card from your graveyard at random, and grants normal-timing play permission."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({COBRA_TRAP_NAME}),
        compile_fn=compile_cobra_trap_faces,
        required_capabilities=COBRA_TRAP_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({KITT_KANTO_NAME}),
        compile_fn=compile_kitt_kanto_faces,
        required_capabilities=KITT_KANTO_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({RUKARUMEL_NAME}),
        compile_fn=compile_rukarumel_faces,
        required_capabilities=RUKARUMEL_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ALISTAIR_NAME}),
        compile_fn=compile_alistair_faces,
        required_capabilities=ALISTAIR_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({EMET_SELCH_NAME}),
        compile_fn=compile_emet_selch_faces,
        required_capabilities=EMET_SELCH_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ADVANCED_RECONSTRUCTION_NAME}),
        compile_fn=compile_advanced_reconstruction_faces,
        required_capabilities=ADVANCED_RECONSTRUCTION_DEPENDENCIES,
    ),
)

__all__ = [
    "ADVANCED_RECONSTRUCTION_CAPABILITY",
    "ADVANCED_RECONSTRUCTION_DEPENDENCIES",
    "ADVANCED_RECONSTRUCTION_NAME",
    "ADVANCED_RECONSTRUCTION_TEMPLATE_ID",
    "ALISTAIR_CAPABILITY",
    "ALISTAIR_DEPENDENCIES",
    "ALISTAIR_NAME",
    "ALISTAIR_TEMPLATE_ID",
    "COBRA_TRAP_CAPABILITY",
    "COBRA_TRAP_DEPENDENCIES",
    "COBRA_TRAP_NAME",
    "COBRA_TRAP_TEMPLATE_ID",
    "EMET_SELCH_CAPABILITY",
    "EMET_SELCH_DEPENDENCIES",
    "EMET_SELCH_NAME",
    "EMET_SELCH_TEMPLATE_ID",
    "KITT_KANTO_CAPABILITY",
    "KITT_KANTO_DEPENDENCIES",
    "KITT_KANTO_NAME",
    "KITT_KANTO_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "RUKARUMEL_CAPABILITY",
    "RUKARUMEL_DEPENDENCIES",
    "RUKARUMEL_NAME",
    "RUKARUMEL_TEMPLATE_ID",
    "compile_advanced_reconstruction_faces",
    "compile_alistair_faces",
    "compile_cobra_trap_faces",
    "compile_emet_selch_faces",
    "compile_kitt_kanto_faces",
    "compile_rukarumel_faces",
]
