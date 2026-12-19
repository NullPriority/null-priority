"""P2 auto-discovered face compiler handlers for ``quorune/rules/p2_sa_13.py``.

Wires the five residual ``sa-13`` cards to ``status="exact"`` with fail-closed
``explicit_capabilities_gate`` checks while leaving every already-exact node untouched:

1. Scrapshooter — Gift a card (kept exact) + Reach (kept exact) + gift-promised ETB destroy trigger
2. Serra Avenger — Flying, vigilance (kept exact) + cast prohibition on your 1st/2nd/3rd turns
3. Tangleweave Armor — Living weapon (kept exact) + Equip {4} (kept exact) + greatest commander MV +X/+X
4. Undead Butler — ETB mill 3 (kept exact) + dies optional self-exile reflexive GY-to-hand trigger
5. Wojek Investigator — Flying, vigilance (kept exact) + upkeep investigate per opponent with larger hand

The Elder Dragon War already compiles ``status="exact"`` under the default trusted capability
registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

SCRAPSHOOTER_NAME = "Scrapshooter"
SERRA_AVENGER_NAME = "Serra Avenger"
TANGLEWEAVE_ARMOR_NAME = "Tangleweave Armor"
UNDEAD_BUTLER_NAME = "Undead Butler"
WOJEK_INVESTIGATOR_NAME = "Wojek Investigator"

CAPABILITY_SCRAPSHOOTER = "trigger.etb.gift_promised_destroy_opponent_artifact_or_enchantment"
CAPABILITY_SERRA_AVENGER = "casting.prohibition.own_first_three_turns"
CAPABILITY_TANGLEWEAVE_ARMOR = "continuous.equipment.pump_greatest_commander_mana_value"
CAPABILITY_UNDEAD_BUTLER = "trigger.dies.optional_exile_self_reflexive_return_creature"
CAPABILITY_WOJEK_INVESTIGATOR = "trigger.upkeep.investigate_per_opponent_larger_hand"

SCRAPSHOOTER_DEPS = (
    CAPABILITY_SCRAPSHOOTER,
    "casting.additional_cost.gift_card_spell",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SERRA_AVENGER_DEPS = (CAPABILITY_SERRA_AVENGER, "casting.prohibition.fixed_public")
TANGLEWEAVE_ARMOR_DEPS = (CAPABILITY_TANGLEWEAVE_ARMOR, "attachment.equip.fixed_mana", "format.commander.designated_construction")
UNDEAD_BUTLER_DEPS = (CAPABILITY_UNDEAD_BUTLER, "trigger.event.normalized_zone_change", "trigger.placement.apnap")
WOJEK_INVESTIGATOR_DEPS = (
    CAPABILITY_WOJEK_INVESTIGATOR,
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

_SCRAPSHOOTER_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="zone.enter",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="p2-scrapshooter-gift-etb-destroy-v1",
    effects=({"op": "p2_scrapshooter_gift_etb_destroy", "p2_sa_13_version": 1},),
    mechanics=("p2-sa-13", "cr-702-174-gift", "cr-603-handling-triggered-abilities"),
    capability_deps=SCRAPSHOOTER_DEPS,
    reason="Scrapshooter requires gift-promised ETB conditional destruction of opponent artifact or enchantment.",
    node_index=2,
    startswith="When this creature enters, if the gift was promised, destroy target artifact or enchantment an opponent controls.",
)

_SERRA_AVENGER_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="all",
    event=None,
    template_id="p2-serra-avenger-own-first-three-turns-v1",
    effects=({"op": "p2_serra_avenger_cast_prohibition", "p2_sa_13_version": 1},),
    mechanics=("p2-sa-13", "cr-101-2-cant-beats-can", "cr-601-2-casting-spells"),
    capability_deps=SERRA_AVENGER_DEPS,
    reason="Serra Avenger requires a cast prohibition during the caster's first, second, or third turns.",
    node_index=0,
    startswith="You can't cast Serra Avenger during your first, second, or third turns of the game.",
)

_TANGLEWEAVE_ARMOR_SPEC = NodeWireSpec(
    kind="static_ability",
    active_zone="battlefield",
    event=None,
    template_id="p2-tangleweave-armor-commander-mv-pump-v1",
    effects=({"op": "p2_tangleweave_armor_pump", "p2_sa_13_version": 1},),
    mechanics=("p2-sa-13", "cr-613-4c-pt-modifying-effects", "cr-903-3-commander"),
    capability_deps=TANGLEWEAVE_ARMOR_DEPS,
    reason="Tangleweave Armor requires dynamic +X/+X based on the greatest mana value among your commanders.",
    node_index=1,
    startswith="Equipped creature gets +X/+X, where X is the greatest mana value among your commanders.",
)

_UNDEAD_BUTLER_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="creature.dies",
    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
    template_id="p2-undead-butler-dies-reflexive-return-v1",
    effects=({"op": "p2_undead_butler_dies_reflexive", "p2_sa_13_version": 1},),
    mechanics=("p2-sa-13", "cr-603-12-reflexive-triggered-abilities", "cr-700-4-dies"),
    capability_deps=UNDEAD_BUTLER_DEPS,
    reason="Undead Butler requires optional self-exile on death with a reflexive graveyard creature return trigger.",
    node_index=1,
    startswith="When this creature dies, you may exile it. When you do, return target creature card from your graveyard to your hand.",
)

_WOJEK_INVESTIGATOR_SPEC = NodeWireSpec(
    kind="triggered_ability",
    active_zone="battlefield",
    event="step.begin",
    event_condition={"field": "step", "op": "eq", "value": "upkeep"},
    template_id="p2-wojek-investigator-upkeep-clues-v1",
    effects=({"op": "p2_wojek_investigator_upkeep", "p2_sa_13_version": 1},),
    mechanics=("p2-sa-13", "cr-701-16-investigate", "cr-503-1-upkeep-step"),
    capability_deps=WOJEK_INVESTIGATOR_DEPS,
    reason="Wojek Investigator requires upkeep investigating once for each opponent with more cards in hand.",
    node_index=1,
    startswith="At the beginning of your upkeep, investigate once for each opponent who has more cards in hand than you.",
)


def compile_scrapshooter_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=SCRAPSHOOTER_NAME, node_specs=(_SCRAPSHOOTER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_serra_avenger_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=SERRA_AVENGER_NAME, node_specs=(_SERRA_AVENGER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_tangleweave_armor_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=TANGLEWEAVE_ARMOR_NAME, node_specs=(_TANGLEWEAVE_ARMOR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=3,
    )


def compile_undead_butler_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=UNDEAD_BUTLER_NAME, node_specs=(_UNDEAD_BUTLER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


def compile_wojek_investigator_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name=WOJEK_INVESTIGATOR_NAME, node_specs=(_WOJEK_INVESTIGATOR_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile, expected_node_count=2,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(SCRAPSHOOTER_NAME, (_SCRAPSHOOTER_SPEC,), source="p2_wire_sa_13", expected_node_count=3),
    build_face_handler(SERRA_AVENGER_NAME, (_SERRA_AVENGER_SPEC,), source="p2_wire_sa_13", expected_node_count=2),
    build_face_handler(TANGLEWEAVE_ARMOR_NAME, (_TANGLEWEAVE_ARMOR_SPEC,), source="p2_wire_sa_13", expected_node_count=3),
    build_face_handler(UNDEAD_BUTLER_NAME, (_UNDEAD_BUTLER_SPEC,), source="p2_wire_sa_13", expected_node_count=2),
    build_face_handler(WOJEK_INVESTIGATOR_NAME, (_WOJEK_INVESTIGATOR_SPEC,), source="p2_wire_sa_13", expected_node_count=2),
)

__all__ = [
    "CAPABILITY_SCRAPSHOOTER",
    "CAPABILITY_SERRA_AVENGER",
    "CAPABILITY_TANGLEWEAVE_ARMOR",
    "CAPABILITY_UNDEAD_BUTLER",
    "CAPABILITY_WOJEK_INVESTIGATOR",
    "P2_FACE_HANDLERS",
    "SCRAPSHOOTER_DEPS",
    "SCRAPSHOOTER_NAME",
    "SERRA_AVENGER_DEPS",
    "SERRA_AVENGER_NAME",
    "TANGLEWEAVE_ARMOR_DEPS",
    "TANGLEWEAVE_ARMOR_NAME",
    "UNDEAD_BUTLER_DEPS",
    "UNDEAD_BUTLER_NAME",
    "WOJEK_INVESTIGATOR_DEPS",
    "WOJEK_INVESTIGATOR_NAME",
    "compile_scrapshooter_faces",
    "compile_serra_avenger_faces",
    "compile_tangleweave_armor_faces",
    "compile_undead_butler_faces",
    "compile_wojek_investigator_faces",
]
