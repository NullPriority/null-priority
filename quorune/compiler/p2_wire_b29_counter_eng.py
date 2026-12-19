"""Compiler auto-discovery wiring for the P2 ``p2-b29-counter-eng`` card family.

Wires the four previously partial cards in ``quorune.rules.p2_b29_counter_eng`` under
fail-closed capability gating while leaving all already-exact nodes and cards untouched:
- Arixmethes, Slumbering Isle: layer-4 land-not-creature static ability (node 1) and
  optional cast-trigger slumber-counter removal (node 2). Nodes 0 and 3 are untouched.
- Empowered Autogenerator: increment-then-add charge-counter mana ability (node 1).
  Node 0 is untouched.
- Fractal Harness: ETB X Fractal token creation + counter placement + attach (node 0).
  Nodes 1 and 2 are untouched.
- Gavel of the Righteous: Equip—Pay {3} or remove a counter (node 3). Nodes 0-2 are untouched.

Bespoke Battlewagon and Hamletback Goliath already compile cleanly to ``status="exact"``
with ``material_residuals=()`` in the base compiler and are not altered.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

MARKER_FIELD = "p2_b29_counter_eng_version"

ARIXMETHES_NAME = "Arixmethes, Slumbering Isle"
ARIXMETHES_CAPABILITY = "p2.b29_counter_eng.arixmethes_slumber_land_cast_trigger"
ARIXMETHES_DEPENDENCIES = tuple(
    sorted(
        {
            ARIXMETHES_CAPABILITY,
            "continuous.characteristics.fixed_public_state",
            "counter.producer.fixed_self_entry",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        }
    )
)
_ARIXMETHES_STATIC_TEXT = (
    "As long as Arixmethes has a slumber counter on it, it's a land."
)
_ARIXMETHES_CAST_TEXT = (
    "Whenever you cast a spell, you may remove a slumber counter from Arixmethes."
)

EMPOWERED_NAME = "Empowered Autogenerator"
EMPOWERED_CAPABILITY = "p2.b29_counter_eng.empowered_autogenerator_charge_mana"
EMPOWERED_DEPENDENCIES = tuple(
    sorted(
        {
            EMPOWERED_CAPABILITY,
            "counter.producer.fixed_effect",
            "mana.activated.fixed_output",
            "zone.entry.tapped_state",
        }
    )
)
_EMPOWERED_MANA_TEXT = (
    "{T}: Put a charge counter on this artifact. Add X mana of any one color, "
    "where X is the number of charge counters on this artifact."
)

FRACTAL_NAME = "Fractal Harness"
FRACTAL_CAPABILITY = "p2.b29_counter_eng.fractal_harness_etb_x_token_attach"
FRACTAL_DEPENDENCIES = tuple(
    sorted(
        {
            FRACTAL_CAPABILITY,
            "attachment.action.fixed_source",
            "attachment.equip.fixed_mana",
            "counter.producer.fixed_effect",
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)
_FRACTAL_ETB_TEXT = (
    "When this Equipment enters, create a 0/0 green and blue Fractal creature token. "
    "Put X +1/+1 counters on it and attach this Equipment to it."
)

GAVEL_NAME = "Gavel of the Righteous"
GAVEL_CAPABILITY = "p2.b29_counter_eng.gavel_equip_mana_or_remove_counter"
GAVEL_DEPENDENCIES = tuple(
    sorted(
        {
            GAVEL_CAPABILITY,
            "activation.source_counter_removal.announced_named",
            "attachment.action.fixed_source",
            "attachment.equip.fixed_mana",
        }
    )
)
_GAVEL_EQUIP_TEXT = "Equip—Pay {3} or remove a counter from this Equipment."

WIRED_CAPABILITIES: tuple[str, ...] = (
    ARIXMETHES_CAPABILITY,
    EMPOWERED_CAPABILITY,
    FRACTAL_CAPABILITY,
    GAVEL_CAPABILITY,
)


def _normalize_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _keep_untouched_residuals(
    face: OracleFaceIR,
    replaced_ids: frozenset[str],
) -> list[Any]:
    return [r for r in face.residuals if r.residual_id not in replaced_ids]


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    *,
    gate: Any,
    reason: str,
    template_id: str,
    op: str,
    mechanics: tuple[str, ...],
    event: str | None = None,
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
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
    resolved_event = node.event if event is None else event
    resolved_event_condition = node.event_condition if event_condition is None else event_condition
    return OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=text,
        span=span,
        active_zone="battlefield",
        event=resolved_event,
        event_condition=resolved_event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": op, MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_arixmethes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Arixmethes, Slumbering Isle's nodes 1 and 2 while leaving nodes 0 and 3 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != ARIXMETHES_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _normalize_line(material_line_for, nodes[1].text) != _ARIXMETHES_STATIC_TEXT.casefold()
            or _normalize_line(material_line_for, nodes[2].text) != _ARIXMETHES_CAST_TEXT.casefold()
            or nodes[3].residual_ids
        ):
            updated.append(face)
            continue

        replaced = frozenset((*nodes[1].residual_ids, *nodes[2].residual_ids))
        residuals = _keep_untouched_residuals(face, replaced)
        gate = explicit_capabilities_gate(
            ARIXMETHES_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Arixmethes, Slumbering Isle requires layer-4 land-not-creature "
                "type-setting while it has a slumber counter."
            ),
            template_id="p2-arixmethes-slumber-land-static-v1",
            op="p2_arixmethes_slumber_land_static",
            mechanics=(
                "p2-b29-counter-eng",
                "cr-205-1a-type-setting",
                "cr-613-1d-type-changing",
            ),
            event="continuous",
        )
        n2 = _wire_node(
            face,
            nodes[2],
            residuals,
            gate=gate,
            reason=(
                "Arixmethes, Slumbering Isle requires an optional spell-cast trigger "
                "to remove a slumber counter."
            ),
            template_id="p2-arixmethes-cast-remove-slumber-v1",
            op="p2_arixmethes_cast_remove_slumber",
            mechanics=(
                "p2-b29-counter-eng",
                "cr-603-2-triggered-abilities",
                "cr-603-3-stacking-triggers",
            ),
            event="spell.cast",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, n2, nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_empowered_autogenerator_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Empowered Autogenerator's node 1 while leaving node 0 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != EMPOWERED_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or _normalize_line(material_line_for, nodes[1].text) != _EMPOWERED_MANA_TEXT.casefold()
        ):
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[1].residual_ids))
        gate = explicit_capabilities_gate(
            EMPOWERED_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals,
            gate=gate,
            reason=(
                "Empowered Autogenerator requires an activated mana ability that puts "
                "a charge counter on it before adding X mana of any one color."
            ),
            template_id="p2-empowered-autogenerator-charge-mana-v1",
            op="p2_empowered_autogenerator_charge_mana",
            mechanics=(
                "p2-b29-counter-eng",
                "cr-106-1a-mana-colors",
                "cr-605-1a-mana-abilities",
            ),
            event="activate",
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


def compile_fractal_harness_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Fractal Harness's node 0 while leaving nodes 1 and 2 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FRACTAL_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            _normalize_line(material_line_for, nodes[0].text) != _FRACTAL_ETB_TEXT.casefold()
            or nodes[1].residual_ids
            or nodes[2].residual_ids
        ):
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[0].residual_ids))
        gate = explicit_capabilities_gate(
            FRACTAL_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n0 = _wire_node(
            face,
            nodes[0],
            residuals,
            gate=gate,
            reason=(
                "Fractal Harness requires an ETB trigger creating a 0/0 green and blue "
                "Fractal token, placing X +1/+1 counters on it, and attaching itself."
            ),
            template_id="p2-fractal-harness-etb-x-token-attach-v1",
            op="p2_fractal_harness_etb_x_token_attach",
            mechanics=(
                "p2-b29-counter-eng",
                "cr-107-3m-x-value-on-permanent",
                "cr-301-5-equipment",
                "cr-603-6a-etb-triggers",
            ),
            event="permanent.enter.self",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, nodes[1], nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_gavel_of_the_righteous_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Gavel of the Righteous's node 3 while leaving nodes 0-2 untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != GAVEL_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if (
            nodes[0].residual_ids
            or nodes[1].residual_ids
            or nodes[2].residual_ids
            or _normalize_line(material_line_for, nodes[3].text) != _GAVEL_EQUIP_TEXT.casefold()
        ):
            updated.append(face)
            continue

        residuals = _keep_untouched_residuals(face, frozenset(nodes[3].residual_ids))
        gate = explicit_capabilities_gate(
            GAVEL_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n3 = _wire_node(
            face,
            nodes[3],
            residuals,
            gate=gate,
            reason=(
                "Gavel of the Righteous requires an Equip ability with a choice of "
                "paying {3} or removing a counter from this Equipment."
            ),
            template_id="p2-gavel-equip-mana-or-remove-counter-v1",
            op="p2_gavel_equip_mana_or_remove_counter",
            mechanics=(
                "p2-b29-counter-eng",
                "cr-118-1-costs",
                "cr-301-5-equipment",
                "cr-702-6a-equip",
            ),
            event="continuous",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], nodes[2], n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({ARIXMETHES_NAME}),
        compile_fn=compile_arixmethes_faces,
        source="p2_wire_b29_counter_eng",
        required_capabilities=ARIXMETHES_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({EMPOWERED_NAME}),
        compile_fn=compile_empowered_autogenerator_faces,
        source="p2_wire_b29_counter_eng",
        required_capabilities=EMPOWERED_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FRACTAL_NAME}),
        compile_fn=compile_fractal_harness_faces,
        source="p2_wire_b29_counter_eng",
        required_capabilities=FRACTAL_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GAVEL_NAME}),
        compile_fn=compile_gavel_of_the_righteous_faces,
        source="p2_wire_b29_counter_eng",
        required_capabilities=GAVEL_DEPENDENCIES,
    ),
)

__all__ = [
    "ARIXMETHES_CAPABILITY",
    "ARIXMETHES_DEPENDENCIES",
    "ARIXMETHES_NAME",
    "EMPOWERED_CAPABILITY",
    "EMPOWERED_DEPENDENCIES",
    "EMPOWERED_NAME",
    "FRACTAL_CAPABILITY",
    "FRACTAL_DEPENDENCIES",
    "FRACTAL_NAME",
    "GAVEL_CAPABILITY",
    "GAVEL_DEPENDENCIES",
    "GAVEL_NAME",
    "MARKER_FIELD",
    "P2_FACE_HANDLERS",
    "WIRED_CAPABILITIES",
    "compile_arixmethes_faces",
    "compile_empowered_autogenerator_faces",
    "compile_fractal_harness_faces",
    "compile_gavel_of_the_righteous_faces",
]
