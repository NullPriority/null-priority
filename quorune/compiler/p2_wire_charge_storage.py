"""Compiler auto-discovery wiring for the P2 ``p2-charge-ctr`` card family.

Wires the three previously partial cards in ``quorune.rules.p2_charge_storage`` under
fail-closed capability gating while leaving all already-exact nodes and cards untouched:
- Elena, Turk Recruit: ETB return non-Assassin historic card from graveyard to hand
  (node 1 ``Whenever you cast a historic spell...`` is already exact).
- Mage-Ring Network: ``{T}, Remove any number of storage counters from this land:
  Add {C} for each storage counter removed this way.``
  (nodes 0 and 1 are already exact).
- Ashad, the Lone Cyberman: ``The first nonlegendary artifact spell you cast each turn
  has casualty 2.`` (node 1 ``Whenever you sacrifice another creature...`` is already exact).

Crucible of the Spirit Dragon and Elementalist's Palette already compile cleanly to
``status="exact"`` with ``material_residuals=()`` in the base compiler and are not altered.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

ELENA_NAME = "Elena, Turk Recruit"
ELENA_ETB_CAPABILITY = "trigger.etb.return_non_assassin_historic_graveyard_to_hand"
ELENA_ETB_DEPENDENCIES = (
    ELENA_ETB_CAPABILITY,
    "card.return.own_graveyard_to_owner_hand",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
ELENA_ETB_TEMPLATE_ID = "elena-etb-return-non-assassin-historic-v1"
ELENA_ETB_TEXT = (
    "When Elena enters, return target non-Assassin historic card from your graveyard to your hand."
)

MAGE_RING_NAME = "Mage-Ring Network"
MAGE_RING_CAPABILITY = "mana.activated.remove_any_storage_counters_colorless"
MAGE_RING_DEPENDENCIES = (
    MAGE_RING_CAPABILITY,
    "activation.source_counter_removal.announced_named",
    "mana.activated.storage_split",
)
MAGE_RING_TEMPLATE_ID = "mage-ring-network-storage-colorless-mana-v1"
MAGE_RING_TEXT = (
    "{T}, Remove any number of storage counters from this land: "
    "Add {C} for each storage counter removed this way."
)

ASHAD_NAME = "Ashad, the Lone Cyberman"
ASHAD_CASUALTY_CAPABILITY = "static.spell_grant.first_nonlegendary_artifact_casualty_2"
ASHAD_CASUALTY_DEPENDENCIES = (
    ASHAD_CASUALTY_CAPABILITY,
    "casting.additional_cost.casualty_fixed",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
ASHAD_CASUALTY_TEMPLATE_ID = "ashad-first-nonlegendary-artifact-casualty-2-v1"
ASHAD_CASUALTY_TEXT = (
    "The first nonlegendary artifact spell you cast each turn has casualty 2."
)

WIRED_CAPABILITIES: tuple[str, ...] = (
    ELENA_ETB_CAPABILITY,
    MAGE_RING_CAPABILITY,
    ASHAD_CASUALTY_CAPABILITY,
)

_ELENA_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        node_index=0,
        exact_material=ELENA_ETB_TEXT,
        template_id=ELENA_ETB_TEMPLATE_ID,
        effects=(
            {
                "op": "elena_etb_return_non_assassin_historic",
                "zone_from": "graveyard",
                "zone_to": "hand",
                "owner_only": True,
                "exclude_subtypes": ("assassin",),
                "require_historic": True,
                "target_required": True,
            },
        ),
        mechanics=(
            "p2-charge-ctr",
            "cr-603-handling-triggered-abilities",
            "cr-700-6-historic",
        ),
        capability_deps=ELENA_ETB_DEPENDENCIES,
        reason=(
            "Elena, Turk Recruit requires ETB graveyard return targeting "
            "a non-Assassin historic card."
        ),
    ),
)

_MAGE_RING_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="mana_ability",
        active_zone="battlefield",
        event="activate",
        node_index=2,
        exact_material=MAGE_RING_TEXT,
        template_id=MAGE_RING_TEMPLATE_ID,
        effects=(
            {
                "op": "remove_any_storage_counters_add_colorless",
                "counter_kind": "storage",
                "produced_mana": ("C",),
                "restriction": "",
            },
        ),
        mechanics=(
            "p2-charge-ctr",
            "cr-605-mana-abilities",
            "storage-counter-mana",
        ),
        capability_deps=MAGE_RING_DEPENDENCIES,
        reason=(
            "Mage-Ring Network requires removing any number of storage counters "
            "to produce that much colorless mana."
        ),
    ),
)

_ASHAD_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        node_index=0,
        exact_material=ASHAD_CASUALTY_TEXT,
        template_id=ASHAD_CASUALTY_TEMPLATE_ID,
        effects=(
            {
                "op": "grant_first_nonlegendary_artifact_casualty_2",
                "granted_keyword": "casualty",
                "casualty_power": 2,
                "spell_type": "artifact",
                "exclude_legendary": True,
                "first_each_turn": True,
            },
        ),
        mechanics=(
            "p2-charge-ctr",
            "cr-702-153-casualty",
            "cr-613-1f-ability-grant",
        ),
        capability_deps=ASHAD_CASUALTY_DEPENDENCIES,
        reason=(
            "Ashad, the Lone Cyberman requires granting casualty 2 to the first "
            "nonlegendary artifact spell you cast each turn."
        ),
    ),
)


def compile_elena_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Elena, Turk Recruit's ETB trigger while keeping node 1 untouched."""
    return rewrite_residual_nodes(
        faces,
        face_name=ELENA_NAME,
        node_specs=_ELENA_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


def compile_mage_ring_network_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Mage-Ring Network's storage-counter removal mana ability while keeping nodes 0-1 untouched."""
    return rewrite_residual_nodes(
        faces,
        face_name=MAGE_RING_NAME,
        node_specs=_MAGE_RING_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
        require_siblings_exact=True,
    )


def compile_ashad_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ashad, the Lone Cyberman's static casualty 2 grant while keeping node 1 untouched."""
    return rewrite_residual_nodes(
        faces,
        face_name=ASHAD_NAME,
        node_specs=_ASHAD_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
        require_siblings_exact=True,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler(
        ELENA_NAME,
        _ELENA_SPECS,
        source="p2_wire_charge_storage",
        expected_node_count=2,
        require_siblings_exact=True,
    ),
    build_face_handler(
        MAGE_RING_NAME,
        _MAGE_RING_SPECS,
        source="p2_wire_charge_storage",
        expected_node_count=3,
        require_siblings_exact=True,
    ),
    build_face_handler(
        ASHAD_NAME,
        _ASHAD_SPECS,
        source="p2_wire_charge_storage",
        expected_node_count=2,
        require_siblings_exact=True,
    ),
)

__all__ = [
    "ASHAD_CASUALTY_CAPABILITY",
    "ASHAD_CASUALTY_DEPENDENCIES",
    "ASHAD_NAME",
    "ELENA_ETB_CAPABILITY",
    "ELENA_ETB_DEPENDENCIES",
    "ELENA_NAME",
    "MAGE_RING_CAPABILITY",
    "MAGE_RING_DEPENDENCIES",
    "MAGE_RING_NAME",
    "P2_FACE_HANDLERS",
    "WIRED_CAPABILITIES",
    "compile_ashad_faces",
    "compile_elena_faces",
    "compile_mage_ring_network_faces",
]
