"""P2 auto-discovered face compiler handlers for Aegis of the Legion & Savior of Ollenbock.

- Aegis of the Legion (CR 702.134c): lowers its equipped-creature Mentor listener trigger
  (gated on ``trigger.event.creature.mentors`` and ``trigger.mentor.aegis_shield_counter``).
- Savior of Ollenbock (CR 702.149c): lowers its linked Training exile trigger and LTB return
  trigger (gated on ``trigger.event.creature.trains`` and
  ``trigger.training.savior_linked_exile``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..attack_counter_triggers import TRAINING_RESOLVED_EVENT
from ..mentor import MENTOR_RESOLVED_EVENT
from ..rules.kw_mentor_training_cards import (
    AEGIS_MENTOR_SHIELD_CAPABILITY_ID,
    AEGIS_MENTOR_SHIELD_TEMPLATE_ID,
    AEGIS_OF_THE_LEGION_NAME,
    SAVIOR_EXILE_TEMPLATE_ID,
    SAVIOR_OF_OLLENBOCK_NAME,
    SAVIOR_RETURN_TEMPLATE_ID,
    SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, append_residual
from .p2_face_registry import P2FaceHandler

MENTOR_EVENT_CAP = f"trigger.event.{MENTOR_RESOLVED_EVENT}"
TRAINING_EVENT_CAP = f"trigger.event.{TRAINING_RESOLVED_EVENT}"


def _compile_aegis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (MENTOR_EVENT_CAP, AEGIS_MENTOR_SHIELD_CAPABILITY_ID),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != AEGIS_OF_THE_LEGION_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            if "whenever equipped creature mentors a creature" not in mat:
                new_nodes.append(node)
                continue
            changed = True
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Aegis of the Legion Mentor shield listener requires trusted "
                            f"{MENTOR_EVENT_CAP!r} and {AEGIS_MENTOR_SHIELD_CAPABILITY_ID!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            else:
                lowered_texts.add(node.text)
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="triggered_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event=MENTOR_RESOLVED_EVENT,
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=AEGIS_MENTOR_SHIELD_TEMPLATE_ID,
                    mechanics=("cr-603-handling-triggered-abilities", "cr-702.134c"),
                    handlers=(
                        {
                            "handler_id": AEGIS_MENTOR_SHIELD_TEMPLATE_ID,
                            "schema_version": 1,
                            "event": MENTOR_RESOLVED_EVENT,
                            "attachment_checked_at_resolution": True,
                            "counter": "shield",
                            "amount": 1,
                        },
                    ),
                    residual_ids=residual_ids,
                    runtime_coverage=("aegis_mentor_shield_listener",),
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


def _compile_savior_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    gate = explicit_capabilities_gate(
        (TRAINING_EVENT_CAP, SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SAVIOR_OF_OLLENBOCK_NAME:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        lowered_texts: set[str] = set()
        new_nodes: list[OracleNode] = []
        changed = False
        for node in face.nodes:
            mat = material_line_for(node.text).casefold()
            is_exile = "whenever this creature trains, exile up to one other target creature" in mat
            is_return = "leaves the battlefield, put the exiled cards onto the battlefield" in mat
            if not is_exile and not is_return:
                new_nodes.append(node)
                continue
            changed = True
            residual_ids: tuple[str, ...] = ()
            if gate.blockers:
                residual_ids = (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=node.text,
                        span=node.span,
                        reason=(
                            "Savior of Ollenbock linked exile/return requires trusted "
                            f"{TRAINING_EVENT_CAP!r} and {SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID!r}."
                        ),
                        blockers=gate.blockers,
                    ),
                )
            else:
                lowered_texts.add(node.text)
            if is_exile:
                template_id = SAVIOR_EXILE_TEMPLATE_ID
                event = TRAINING_RESOLVED_EVENT
                descriptor: dict[str, Any] = {
                    "handler_id": SAVIOR_EXILE_TEMPLATE_ID,
                    "schema_version": 1,
                    "event": TRAINING_RESOLVED_EVENT,
                    "linked_pair": "savior_exile_return",
                    "max_targets": 1,
                    "exclude_self": True,
                    "target_zones": ["battlefield", "graveyard"],
                    "link_requires_same_live_incarnation": True,
                }
                coverage = ("savior_training_linked_exile",)
            else:
                template_id = SAVIOR_RETURN_TEMPLATE_ID
                event = "permanent.leaves_battlefield.self"
                descriptor = {
                    "handler_id": SAVIOR_RETURN_TEMPLATE_ID,
                    "schema_version": 1,
                    "event": event,
                    "linked_pair": "savior_exile_return",
                    "controller": "owner",
                }
                coverage = ("savior_ltb_linked_return",)
            new_nodes.append(
                OracleNode(
                    node_id=node.node_id,
                    kind="triggered_ability",
                    text=node.text,
                    span=node.span,
                    active_zone="battlefield",
                    event=event,
                    lowerable=True,
                    exact=not residual_ids,
                    template_id=template_id,
                    mechanics=("cr-603-handling-triggered-abilities", "cr-607.2a", "cr-702.149c"),
                    handlers=(descriptor,),
                    residual_ids=residual_ids,
                    runtime_coverage=coverage,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure is not None else (),
                    capability_profile=closure.profile if closure is not None else None,
                    capability_fingerprint=closure.fingerprint if closure is not None else None,
                )
            )
        if not changed:
            updated.append(face)
            continue
        remaining = [
            r
            for r in residuals
            if not (r.text in lowered_texts and r.kind != "dependency_contract")
        ]
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(remaining),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS = (
    P2FaceHandler(
        face_names=frozenset({AEGIS_OF_THE_LEGION_NAME}),
        compile_fn=_compile_aegis_faces,
        required_capabilities=(MENTOR_EVENT_CAP, AEGIS_MENTOR_SHIELD_CAPABILITY_ID),
    ),
    P2FaceHandler(
        face_names=frozenset({SAVIOR_OF_OLLENBOCK_NAME}),
        compile_fn=_compile_savior_faces,
        required_capabilities=(TRAINING_EVENT_CAP, SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID),
    ),
)

__all__ = [
    "MENTOR_EVENT_CAP",
    "P2_FACE_HANDLERS",
    "TRAINING_EVENT_CAP",
]
