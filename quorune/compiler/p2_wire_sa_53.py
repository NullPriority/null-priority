"""Compiler auto-discovery wiring for the Stage A ``sa-53`` Commander precon family.

Wires the five previously residual cards in ``quorune.rules.p2_sa_53`` under fail-closed
capability gating while leaving every already-exact node and card untouched:
- Pia Nalaar, Chief Mechanic: combat-damage energy trigger (node 0) and end-step
  variable energy payment Vehicle token creation (node 1).
- Prophet of the Scarab: ETB draw max(Zombies controlled, Zombie cards in graveyard) (node 1).
  Node 0 (Vigilance) is untouched.
- Rampaging Aetherhood: upkeep energy gain + optional variable energy payment for +1/+1
  counters (node 1). Node 0 (Trample, ward {2}) is untouched.
- Rhet-Tomb Mystic: static grant of cycling {1}{U} to creature cards in hand (node 1).
  Node 0 (Flying) is untouched.
- Rot Hulk: ETB return up to X target Zombie cards from graveyard (node 1).
  Node 0 (Menace) is untouched.

``Priest of the Crossing`` already compiles cleanly to ``status="exact"`` with
``material_residuals=()`` in the base compiler and is not registered here.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

MARKER_FIELD = "p2_sa_53_version"

PIA_NAALAR_NAME = "Pia Nalaar, Chief Mechanic"
PIA_NAALAR_CAPABILITY = "p2.sa_53.pia_nalaar_energy_combat_vehicle"
PIA_NAALAR_DEPENDENCIES = tuple(
    sorted(
        {
            PIA_NAALAR_CAPABILITY,
            "activation.crew.fixed_power",
            "cost.energy.fixed_resolution_payment",
            "token.creation.fixed_vehicle_crew",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        }
    )
)
_PIA_COMBAT_TEXT = (
    "Whenever one or more artifact creatures you control deal combat damage to a player, "
    "you get {E}{E} ."
)
_PIA_END_STEP_TEXT = (
    "At the beginning of your end step, you may pay one or more {E}. If you do, create an X/X "
    "colorless Vehicle artifact token named Nalaar Aetherjet with flying and crew 2, where X is "
    "the amount of {E} paid this way."
)

PROPHET_NAME = "Prophet of the Scarab"
PROPHET_CAPABILITY = "p2.sa_53.prophet_of_the_scarab_etb_zombie_draw"
PROPHET_DEPENDENCIES = tuple(
    sorted(
        {
            PROPHET_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
_PROPHET_ETB_TEXT = (
    "When this creature enters, draw cards equal to the number of Zombies you control or the "
    "number of Zombie cards in your graveyard, whichever is greater."
)

RAMPAGING_NAME = "Rampaging Aetherhood"
RAMPAGING_CAPABILITY = "p2.sa_53.rampaging_aetherhood_upkeep_energy_counters"
RAMPAGING_DEPENDENCIES = tuple(
    sorted(
        {
            RAMPAGING_CAPABILITY,
            "cost.energy.fixed_resolution_payment",
            "counter.producer.fixed_effect",
            "trigger.placement.apnap",
        }
    )
)
_RAMPAGING_UPKEEP_TEXT = (
    "At the beginning of your upkeep, you get an amount of {E} equal to this "
    "creature's power. Then you may pay one or more {E}. If you do, put that many +1/+1 counters "
    "on this creature."
)

RHET_TOMB_NAME = "Rhet-Tomb Mystic"
RHET_TOMB_CAPABILITY = "p2.sa_53.rhet_tomb_mystic_hand_creature_cycling"
RHET_TOMB_DEPENDENCIES = tuple(
    sorted(
        {
            RHET_TOMB_CAPABILITY,
            "activation.cycling.hand",
            "continuous.characteristics.fixed_public_state",
        }
    )
)
_RHET_TOMB_STATIC_TEXT = (
    "Each creature card in your hand has cycling {1}{U}."
)

ROT_HULK_NAME = "Rot Hulk"
ROT_HULK_CAPABILITY = "p2.sa_53.rot_hulk_etb_reanimate_zombies"
ROT_HULK_DEPENDENCIES = tuple(
    sorted(
        {
            ROT_HULK_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.graveyard.return_apnap_chosen_type_union",
        }
    )
)
_ROT_HULK_ETB_TEXT = (
    "When this creature enters, return up to X target Zombie cards from your graveyard to the "
    "battlefield, where X is the number of opponents you have."
)

WIRED_CAPABILITIES: tuple[str, ...] = (
    PIA_NAALAR_CAPABILITY,
    PROPHET_CAPABILITY,
    RAMPAGING_CAPABILITY,
    RHET_TOMB_CAPABILITY,
    ROT_HULK_CAPABILITY,
)


def _normalize_line(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _keep_untouched_residuals(
    face: OracleFaceIR,
    replaced_ids: frozenset[str],
) -> list[Any]:
    return [r for r in face.residuals if r.residual_id not in replaced_ids]


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    kind: str,
    event: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    reason: str,
    template_id: str,
    op: str,
    mechanics: tuple[str, ...],
    residuals_out: list[Any],
) -> OracleNode:
    gate = explicit_capabilities_gate(
        dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
    blocked = (
        (
            append_residual(
                residuals_out,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone="battlefield",
        event=event,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": op, MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_pia_nalaar_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != PIA_NAALAR_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[0].text) != _PIA_COMBAT_TEXT.casefold():
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[1].text) != _PIA_END_STEP_TEXT.casefold():
            updated.append(face)
            continue
        replaced = frozenset(nodes[0].residual_ids) | frozenset(nodes[1].residual_ids)
        residuals = _keep_untouched_residuals(face, replaced)
        n0 = _wire_node(
            face,
            nodes[0],
            kind="triggered_ability",
            event="combat.damage_dealt",
            dependencies=PIA_NAALAR_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Pia Nalaar requires batch artifact-creature combat-damage energy gain.",
            template_id="p2-pia-nalaar-combat-energy-v1",
            op="p2_pia_nalaar_combat_energy",
            mechanics=("p2-sa-53", "cr-107-14-energy", "cr-510-2-combat-damage", "cr-603-2-triggers"),
            residuals_out=residuals,
        )
        n1 = _wire_node(
            face,
            nodes[1],
            kind="triggered_ability",
            event="step.end",
            dependencies=PIA_NAALAR_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Pia Nalaar requires optional variable energy payment to create Nalaar Aetherjet.",
            template_id="p2-pia-nalaar-end-step-vehicle-v1",
            op="p2_pia_nalaar_end_step_vehicle",
            mechanics=("p2-sa-53", "cr-107-14-energy", "cr-111-1-tokens", "cr-301-7-vehicles", "cr-702-122a-crew"),
            residuals_out=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_prophet_of_the_scarab_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != PROPHET_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[1].text) != _PROPHET_ETB_TEXT.casefold():
            updated.append(face)
            continue
        residuals = _keep_untouched_residuals(face, frozenset(nodes[1].residual_ids))
        n1 = _wire_node(
            face,
            nodes[1],
            kind="triggered_ability",
            event="zone.enter_battlefield",
            dependencies=PROPHET_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Prophet of the Scarab requires max(battlefield Zombies, graveyard Zombie cards) draw.",
            template_id="p2-prophet-of-the-scarab-etb-draw-v1",
            op="p2_prophet_of_the_scarab_etb_draw",
            mechanics=("p2-sa-53", "cr-121-1-drawing-cards", "cr-603-6a-etb", "cr-608-2h-last-known"),
            residuals_out=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rampaging_aetherhood_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != RAMPAGING_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[1].text) != _RAMPAGING_UPKEEP_TEXT.casefold():
            updated.append(face)
            continue
        residuals = _keep_untouched_residuals(face, frozenset(nodes[1].residual_ids))
        n1 = _wire_node(
            face,
            nodes[1],
            kind="triggered_ability",
            event="step.upkeep",
            dependencies=RAMPAGING_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Rampaging Aetherhood requires sequential power-based energy gain and optional +1/+1 counter payment.",
            template_id="p2-rampaging-aetherhood-upkeep-energy-v1",
            op="p2_rampaging_aetherhood_upkeep_energy",
            mechanics=("p2-sa-53", "cr-107-14-energy", "cr-122-1a-plus-one-counters", "cr-503-1-upkeep"),
            residuals_out=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rhet_tomb_mystic_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != RHET_TOMB_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[1].text) != _RHET_TOMB_STATIC_TEXT.casefold():
            updated.append(face)
            continue
        residuals = _keep_untouched_residuals(face, frozenset(nodes[1].residual_ids))
        n1 = _wire_node(
            face,
            nodes[1],
            kind="static_ability",
            event="continuous",
            dependencies=RHET_TOMB_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Rhet-Tomb Mystic requires a static layer-6 grant of cycling {1}{U} to creature cards in hand.",
            template_id="p2-rhet-tomb-mystic-hand-cycling-v1",
            op="p2_rhet_tomb_mystic_hand_cycling",
            mechanics=("p2-sa-53", "cr-402-1-hand", "cr-613-1f-layer6-abilities", "cr-702-29a-cycling"),
            residuals_out=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_rot_hulk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ROT_HULK_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        if _normalize_line(material_line_for, nodes[1].text) != _ROT_HULK_ETB_TEXT.casefold():
            updated.append(face)
            continue
        residuals = _keep_untouched_residuals(face, frozenset(nodes[1].residual_ids))
        n1 = _wire_node(
            face,
            nodes[1],
            kind="triggered_ability",
            event="zone.enter_battlefield",
            dependencies=ROT_HULK_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Rot Hulk requires ETB reanimation of up to opponent-count target Zombie cards from graveyard.",
            template_id="p2-rot-hulk-etb-reanimate-zombies-v1",
            op="p2_rot_hulk_etb_reanimate_zombies",
            mechanics=("p2-sa-53", "cr-102-3-opponents", "cr-115-1d-targets", "cr-603-6a-etb"),
            residuals_out=residuals,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({PIA_NAALAR_NAME}),
        compile_fn=compile_pia_nalaar_faces,
        source="p2_wire_sa_53",
        required_capabilities=PIA_NAALAR_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({PROPHET_NAME}),
        compile_fn=compile_prophet_of_the_scarab_faces,
        source="p2_wire_sa_53",
        required_capabilities=PROPHET_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({RAMPAGING_NAME}),
        compile_fn=compile_rampaging_aetherhood_faces,
        source="p2_wire_sa_53",
        required_capabilities=RAMPAGING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({RHET_TOMB_NAME}),
        compile_fn=compile_rhet_tomb_mystic_faces,
        source="p2_wire_sa_53",
        required_capabilities=RHET_TOMB_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ROT_HULK_NAME}),
        compile_fn=compile_rot_hulk_faces,
        source="p2_wire_sa_53",
        required_capabilities=ROT_HULK_DEPENDENCIES,
    ),
)

__all__ = [
    "MARKER_FIELD",
    "P2_FACE_HANDLERS",
    "PIA_NAALAR_CAPABILITY",
    "PIA_NAALAR_DEPENDENCIES",
    "PIA_NAALAR_NAME",
    "PROPHET_CAPABILITY",
    "PROPHET_DEPENDENCIES",
    "PROPHET_NAME",
    "RAMPAGING_CAPABILITY",
    "RAMPAGING_DEPENDENCIES",
    "RAMPAGING_NAME",
    "RHET_TOMB_CAPABILITY",
    "RHET_TOMB_DEPENDENCIES",
    "RHET_TOMB_NAME",
    "ROT_HULK_CAPABILITY",
    "ROT_HULK_DEPENDENCIES",
    "ROT_HULK_NAME",
    "WIRED_CAPABILITIES",
    "compile_pia_nalaar_faces",
    "compile_prophet_of_the_scarab_faces",
    "compile_rampaging_aetherhood_faces",
    "compile_rhet_tomb_mystic_faces",
    "compile_rot_hulk_faces",
]
