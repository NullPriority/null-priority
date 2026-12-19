"""P2 compiler face wiring for the flash combat-trick & trigger-disruptor family.

Wires all four cards from ``quorune.rules.p2_flash_tricks`` via ``P2_FACE_HANDLERS``:
- Aboleth Spawn (``trigger.copy.opponent_entering_creature_etb``)
- Alms Collector (``replacement.draw.opponent_multidraw_split``)
- Portal Mage (``combat.attack.reselect_recipient``, already trusted in registry)
- Seht's Tiger (``protection.player.chosen_color_until_eot``)

Already-exact keyword nodes (Flash, Ward {2}) are preserved verbatim. Residual
trigger/replacement nodes are lowered with ``lowerable=False``, sorted
``capability_dependencies``, and fail-closed ``explicit_capabilities_gate`` checks.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_flash_tricks import (
    ABOLETH_SPAWN_CAPABILITY,
    ALMS_COLLECTOR_CAPABILITY,
    PORTAL_MAGE_CAPABILITY,
    PORTAL_MAGE_DEPENDENCIES,
    PORTAL_MAGE_EFFECT,
    PORTAL_MAGE_TARGET,
    SEHTS_TIGER_CAPABILITY,
    validate_portal_mage_oracle_line,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

ABOLETH_SPAWN_NAME = "Aboleth Spawn"
ALMS_COLLECTOR_NAME = "Alms Collector"
PORTAL_MAGE_NAME = "Portal Mage"
SEHTS_TIGER_NAME = "Seht's Tiger"

ABOLETH_SPAWN_TEMPLATE_ID = "aboleth-spawn-copy-opponent-etb-v1"
ALMS_COLLECTOR_TEMPLATE_ID = "alms-collector-multidraw-split-v1"
PORTAL_MAGE_TEMPLATE_ID = "portal-mage-declare-attackers-reselect-v1"
SEHTS_TIGER_TEMPLATE_ID = "sehts-tiger-protection-chosen-color-v1"

ABOLETH_SPAWN_ORACLE_LINE = (
    "probing telepathy — whenever a creature entering under an opponent's control "
    "causes a triggered ability of that creature to trigger, you may copy that ability. "
    "you may choose new targets for the copy."
)
ALMS_COLLECTOR_ORACLE_LINE = (
    "if an opponent would draw two or more cards, instead you and that player each draw a card."
)
SEHTS_TIGER_ORACLE_LINE = (
    "when this creature enters, you gain protection from the color of your choice until end of turn."
)

ABOLETH_SPAWN_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            ABOLETH_SPAWN_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "trigger.effect.fixed_event",
        }
    )
)
ALMS_COLLECTOR_DEPENDENCIES: tuple[str, ...] = (ALMS_COLLECTOR_CAPABILITY,)
PORTAL_MAGE_REQUIRED_DEPENDENCIES: tuple[str, ...] = tuple(sorted(set(PORTAL_MAGE_DEPENDENCIES)))
SEHTS_TIGER_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted(
        {
            SEHTS_TIGER_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "trigger.effect.fixed_event",
        }
    )
)


def _normalize_material_line(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).casefold().split())


def _lower_residual_node(
    face: OracleFaceIR,
    *,
    target_node_index: int,
    node_kind: str,
    active_zone: str,
    event: str,
    template_id: str,
    effects: tuple[dict[str, Any], ...],
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    target_schema: dict[str, Any] | None = None,
) -> OracleFaceIR:
    nodes = list(face.nodes)
    # Preserve every already-exact node untouched; refuse to rewrite if another node is unresolved.
    for idx, node in enumerate(nodes):
        if idx != target_node_index and node.residual_ids:
            return face

    target = nodes[target_node_index]
    span = SourceSpan(target.span.start, target.span.end, target.span.line)
    text = face.oracle_text[span.start:span.end]

    residuals: list[Any] = []
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    blocked = (
        (
            append_residual(
                residuals,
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
    updated_node = OracleNode(
        node_id=target.node_id,
        kind=node_kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        # Dedicated P2 rules helper semantics; not a generic SemanticProgram op.
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=effects,
        target_schema=target_schema,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    nodes[target_node_index] = updated_node
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=tuple(nodes),
        residuals=tuple(residuals),
    )


def compile_aboleth_spawn_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ABOLETH_SPAWN_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _normalize_material_line(material_line_for, face.nodes[2].text) != ABOLETH_SPAWN_ORACLE_LINE:
            updated.append(face)
            continue
        updated.append(
            _lower_residual_node(
                face,
                target_node_index=2,
                node_kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.opponent_creature_triggered",
                template_id=ABOLETH_SPAWN_TEMPLATE_ID,
                effects=(
                    {
                        "op": "copy_opponent_entering_creature_etb",
                        "aboleth_spawn_copy_etb_version": 1,
                    },
                ),
                mechanics=(
                    "aboleth-spawn-copy-etb",
                    "cr-603-handling-triggered-abilities",
                    "cr-707-10-copying-spells-and-abilities",
                ),
                required_capabilities=ABOLETH_SPAWN_DEPENDENCIES,
                reason=(
                    "Aboleth Spawn requires optional copying of an opponent's entering "
                    "creature's own triggered ability with preserved modes and target reselection."
                ),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def compile_alms_collector_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ALMS_COLLECTOR_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _normalize_material_line(material_line_for, face.nodes[1].text) != ALMS_COLLECTOR_ORACLE_LINE:
            updated.append(face)
            continue
        updated.append(
            _lower_residual_node(
                face,
                target_node_index=1,
                node_kind="replacement_effect",
                active_zone="battlefield",
                event="replace",
                template_id=ALMS_COLLECTOR_TEMPLATE_ID,
                effects=(
                    {
                        "op": "replace_opponent_multidraw_split",
                        "alms_collector_multidraw_split_version": 1,
                    },
                ),
                mechanics=(
                    "alms-collector-multidraw-split",
                    "cr-121-2-drawing-cards",
                    "cr-614-replacement-effects",
                    "cr-616-1-affected-player-choice",
                ),
                required_capabilities=ALMS_COLLECTOR_DEPENDENCIES,
                reason=(
                    "Alms Collector requires replacement of a single opponent draw of two or more "
                    "cards into each player drawing one card with affected-player ordering."
                ),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def compile_portal_mage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != PORTAL_MAGE_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if not validate_portal_mage_oracle_line(material_line_for(face.nodes[1].text)):
            updated.append(face)
            continue
        updated.append(
            _lower_residual_node(
                face,
                target_node_index=1,
                node_kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                template_id=PORTAL_MAGE_TEMPLATE_ID,
                effects=(dict(PORTAL_MAGE_EFFECT),),
                target_schema=dict(PORTAL_MAGE_TARGET),
                mechanics=(
                    "portal-mage-declare-attackers-reselect",
                    "cr-508-7-reselecting-attacked-player-or-permanent",
                    "cr-603-handling-triggered-abilities",
                ),
                required_capabilities=PORTAL_MAGE_REQUIRED_DEPENDENCIES,
                reason=(
                    "Portal Mage requires declare-attackers-only self-entry trigger to "
                    "reselect an attacking creature's recipient (CR 508.7)."
                ),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


def compile_sehts_tiger_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SEHTS_TIGER_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _normalize_material_line(material_line_for, face.nodes[1].text) != SEHTS_TIGER_ORACLE_LINE:
            updated.append(face)
            continue
        updated.append(
            _lower_residual_node(
                face,
                target_node_index=1,
                node_kind="triggered_ability",
                active_zone="battlefield",
                event="permanent.enter.self",
                template_id=SEHTS_TIGER_TEMPLATE_ID,
                effects=(
                    {
                        "op": "grant_player_protection_chosen_color_eot",
                        "sehts_tiger_protection_version": 1,
                    },
                ),
                mechanics=(
                    "sehts-tiger-player-protection-chosen-color",
                    "cr-603-handling-triggered-abilities",
                    "cr-702-16-protection",
                ),
                required_capabilities=SEHTS_TIGER_DEPENDENCIES,
                reason=(
                    "Seht's Tiger requires a self-entry trigger granting the controller "
                    "protection from a chosen color until end of turn."
                ),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({ABOLETH_SPAWN_NAME}),
        compile_fn=compile_aboleth_spawn_faces,
        required_capabilities=ABOLETH_SPAWN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ALMS_COLLECTOR_NAME}),
        compile_fn=compile_alms_collector_faces,
        required_capabilities=ALMS_COLLECTOR_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({PORTAL_MAGE_NAME}),
        compile_fn=compile_portal_mage_faces,
        required_capabilities=PORTAL_MAGE_REQUIRED_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SEHTS_TIGER_NAME}),
        compile_fn=compile_sehts_tiger_faces,
        required_capabilities=SEHTS_TIGER_DEPENDENCIES,
    ),
)

__all__ = [
    "ABOLETH_SPAWN_DEPENDENCIES",
    "ABOLETH_SPAWN_TEMPLATE_ID",
    "ALMS_COLLECTOR_DEPENDENCIES",
    "ALMS_COLLECTOR_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "PORTAL_MAGE_REQUIRED_DEPENDENCIES",
    "PORTAL_MAGE_TEMPLATE_ID",
    "SEHTS_TIGER_DEPENDENCIES",
    "SEHTS_TIGER_TEMPLATE_ID",
    "compile_aboleth_spawn_faces",
    "compile_alms_collector_faces",
    "compile_portal_mage_faces",
    "compile_sehts_tiger_faces",
]
