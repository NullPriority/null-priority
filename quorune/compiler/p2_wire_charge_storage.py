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

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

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


def _normalize_material(text: str, material_line_for: Any) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _keep_untouched_residuals(
    face: OracleFaceIR,
    replaced_ids: frozenset[str],
) -> list[Any]:
    return [r for r in face.residuals if r.residual_id not in replaced_ids]


def compile_elena_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Elena, Turk Recruit's ETB trigger while keeping node 1 untouched."""
    updated: list[OracleFaceIR] = []
    expected = ELENA_ETB_TEXT.casefold()
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ELENA_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if _normalize_material(nodes[0].text, material_line_for) != expected:
            updated.append(face)
            continue
        if nodes[1].residual_ids:
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[0].residual_ids))
        gate = explicit_capabilities_gate(
            ELENA_ETB_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=(
                        "Elena, Turk Recruit requires ETB graveyard return targeting "
                        "a non-Assassin historic card."
                    ),
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        etb_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="permanent.enter.self",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            lowerable=False,
            exact=not blocked,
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
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(etb_node, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_mage_ring_network_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Mage-Ring Network's storage-counter removal mana ability while keeping nodes 0-1 untouched."""
    updated: list[OracleFaceIR] = []
    expected = MAGE_RING_TEXT.casefold()
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != MAGE_RING_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if _normalize_material(nodes[2].text, material_line_for) != expected:
            updated.append(face)
            continue
        if nodes[0].residual_ids or nodes[1].residual_ids:
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[2].residual_ids))
        gate = explicit_capabilities_gate(
            MAGE_RING_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(nodes[2].span.start, nodes[2].span.end, nodes[2].span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=(
                        "Mage-Ring Network requires removing any number of storage counters "
                        "to produce that much colorless mana."
                    ),
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        mana_node = OracleNode(
            node_id=nodes[2].node_id,
            kind="mana_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="activate",
            lowerable=False,
            exact=not blocked,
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
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], mana_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_ashad_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Ashad, the Lone Cyberman's static casualty 2 grant while keeping node 1 untouched."""
    updated: list[OracleFaceIR] = []
    expected = ASHAD_CASUALTY_TEXT.casefold()
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ASHAD_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if _normalize_material(nodes[0].text, material_line_for) != expected:
            updated.append(face)
            continue
        if nodes[1].residual_ids:
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[0].residual_ids))
        gate = explicit_capabilities_gate(
            ASHAD_CASUALTY_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=(
                        "Ashad, the Lone Cyberman requires granting casualty 2 to the first "
                        "nonlegendary artifact spell you cast each turn."
                    ),
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        static_node = OracleNode(
            node_id=nodes[0].node_id,
            kind="static_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="continuous",
            lowerable=False,
            exact=not blocked,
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
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(static_node, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({ELENA_NAME}),
        compile_fn=compile_elena_faces,
        source="p2_wire_charge_storage",
        required_capabilities=ELENA_ETB_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MAGE_RING_NAME}),
        compile_fn=compile_mage_ring_network_faces,
        source="p2_wire_charge_storage",
        required_capabilities=MAGE_RING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ASHAD_NAME}),
        compile_fn=compile_ashad_faces,
        source="p2_wire_charge_storage",
        required_capabilities=ASHAD_CASUALTY_DEPENDENCIES,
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
