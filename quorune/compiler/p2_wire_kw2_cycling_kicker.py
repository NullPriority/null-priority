"""P2 auto-discovered face compiler handlers for CR 702.29a (Cycling) and CR 702.33a (Kicker).

Wires the 7 non-``sa-53`` residual keyword cards under existing trusted 3-profile
capabilities while preserving every already-exact node and leaving unrelated body
residuals honestly explicit:

Cycling (CR 702.29a):
- ``New Perspectives``: node 1 static ``{0}`` cycling alt-cost (hand size >= 7).
  Node 0 (ETB draw three cards) is untouched.
- ``Gavi, Nest Warden``: node 0 static ``{0}`` cycling alt-cost (first card cycled each turn).
  Node 1 (second-draw Dinosaur Cat token trigger) is untouched.
- ``Jo Grant``: node 0 static grant of cycling ``{2}{W}`` to historic cards in hand.
  Nodes 1 (cycle trigger) and 2 (Doctor's companion) are untouched.

``Rhet-Tomb Mystic`` is ALREADY wired and exact in ``p2_wire_sa_53.py`` and is NOT
registered here (zero duplicate handler collision in ``p2_face_registry.py``).

Kicker / Multikicker (CR 702.33a):
- ``Kangee, Aerie Keeper``: node 0 ``Kicker {X}{2}``. Nodes 1/3 preserved; node 2 residual.
- ``Verdeloth the Ancient``: node 0 ``Kicker {X}``. Node 1 preserved; node 2 residual.
- ``Emblazoned Golem``: node 0 ``Kicker {X}`` + node 1 colored-unique X spending rule.
  Node 2 (ETB +1/+1 counters) remains honestly residual.
- ``Zethi, Arcane Blademaster``: node 0 ``Multikicker {W/U}``. Nodes 1/2 remain honestly residual.

CR 702.33h (sticker Kicker, ``Wicker Picker``) is NOT registered here and stays fail-closed.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.cycling_grants import (
    GAVI_NAME,
    JO_GRANT_CYCLING_COST,
    JO_GRANT_NAME,
    NEW_PERSPECTIVES_NAME,
)
from ..rules.kicker_variants import (
    COLORED_UNIQUE_X_TEMPLATE_ID,
    HYBRID_MULTIKICKER_HANDLER_ID,
    HYBRID_MULTIKICKER_TEMPLATE_ID,
    VARIABLE_KICKER_HANDLER_ID,
    VARIABLE_KICKER_TEMPLATE_ID,
    compile_hybrid_multikicker,
    compile_variable_mana_kicker,
    is_colored_unique_x_restriction_line,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

MARKER_FIELD = "p2_kw2_cycling_kicker_version"

CYCLING_GRANT_DEPENDENCIES: tuple[str, ...] = (
    "activation.cycling.hand",
    "continuous.characteristics.fixed_public_state",
)
VARIABLE_KICKER_DEPENDENCIES: tuple[str, ...] = ("casting.kicker.fixed_mana",)
HYBRID_MULTIKICKER_DEPENDENCIES: tuple[str, ...] = ("casting.multikicker.fixed_mana",)

_NEW_PERSPECTIVES_TEXT = (
    "As long as you have seven or more cards in hand, you may pay {0} rather than pay cycling costs."
)
_GAVI_TEXT = (
    "You may pay {0} rather than pay the cycling cost of the first card you cycle each turn."
)
_JO_GRANT_TEXT = "Each historic card in your hand has cycling {2}{W}."

KANGEE_NAME = "Kangee, Aerie Keeper"
VERDELOTH_NAME = "Verdeloth the Ancient"
EMBLAZONED_GOLEM_NAME = "Emblazoned Golem"
ZETHI_NAME = "Zethi, Arcane Blademaster"


def _norm(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    kind: str,
    event: str,
    active_zone: str,
    dependencies: tuple[str, ...],
    capability_registry: Any,
    capability_profile: str,
    reason: str,
    template_id: str,
    op: str,
    mechanics: tuple[str, ...],
    handlers: tuple[dict[str, Any], ...] = (),
    runtime_coverage: tuple[str, ...] = (),
    lowerable: bool = True,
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
        active_zone=active_zone,
        event=event,
        lowerable=lowerable,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": op, MARKER_FIELD: 1},),
        handlers=handlers,
        runtime_coverage=runtime_coverage,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _replace_face_nodes(
    face: OracleFaceIR,
    replacements: dict[int, OracleNode],
    residuals: list[Any],
) -> OracleFaceIR:
    nodes = tuple(replacements.get(i, node) for i, node in enumerate(face.nodes))
    return OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=nodes,
        residuals=tuple(residuals),
    )


def compile_new_perspectives_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != NEW_PERSPECTIVES_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if face.nodes[0].residual_ids:
            updated.append(face)
            continue
        if _norm(material_line_for, face.nodes[1].text) != _NEW_PERSPECTIVES_TEXT.casefold():
            updated.append(face)
            continue
        replaced = frozenset(face.nodes[1].residual_ids)
        residuals = [r for r in face.residuals if r.residual_id not in replaced]
        n1 = _wire_node(
            face,
            face.nodes[1],
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            dependencies=CYCLING_GRANT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="New Perspectives requires cycling alternative cost {0} with hand size >= 7.",
            template_id="kw2-new-perspectives-zero-cycling-v1",
            op="kw2_new_perspectives_zero_cycling",
            mechanics=("cycling", "cr-118-9-alt-cost", "cr-702-29a-cycling"),
            runtime_coverage=("cycling_alt_cost_zero_hand_threshold",),
            lowerable=False,
            residuals_out=residuals,
        )
        updated.append(_replace_face_nodes(face, {1: n1}, residuals))
    return tuple(updated)


def compile_gavi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GAVI_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if face.nodes[1].residual_ids:
            updated.append(face)
            continue
        if _norm(material_line_for, face.nodes[0].text) != _GAVI_TEXT.casefold():
            updated.append(face)
            continue
        replaced = frozenset(face.nodes[0].residual_ids)
        residuals = [r for r in face.residuals if r.residual_id not in replaced]
        n0 = _wire_node(
            face,
            face.nodes[0],
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            dependencies=CYCLING_GRANT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Gavi, Nest Warden requires first-cycle-per-turn alternative cost {0}.",
            template_id="kw2-gavi-first-zero-cycling-v1",
            op="kw2_gavi_first_zero_cycling",
            mechanics=("cycling", "cr-118-9-alt-cost", "cr-702-29a-cycling"),
            runtime_coverage=("cycling_alt_cost_zero_first_per_turn",),
            lowerable=False,
            residuals_out=residuals,
        )
        updated.append(_replace_face_nodes(face, {0: n0}, residuals))
    return tuple(updated)


def compile_jo_grant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != JO_GRANT_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if face.nodes[1].residual_ids or face.nodes[2].residual_ids:
            updated.append(face)
            continue
        if _norm(material_line_for, face.nodes[0].text) != _JO_GRANT_TEXT.casefold():
            updated.append(face)
            continue
        replaced = frozenset(face.nodes[0].residual_ids)
        residuals = [r for r in face.residuals if r.residual_id not in replaced]
        n0 = _wire_node(
            face,
            face.nodes[0],
            kind="static_ability",
            event="continuous",
            active_zone="battlefield",
            dependencies=CYCLING_GRANT_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Jo Grant requires static layer-6 grant of cycling {2}{W} to historic cards in hand.",
            template_id="kw2-jo-grant-hand-historic-cycling-v1",
            op="kw2_jo_grant_hand_historic_cycling",
            mechanics=("cycling", "cr-402-1-hand", "cr-613-1f-layer6-abilities", "cr-700-6-historic", "cr-702-29a-cycling"),
            handlers=(
                {
                    "handler_id": "continuous.cycling-grant.historic.v1",
                    "schema_version": 1,
                    "event": "continuous",
                    "grantor": JO_GRANT_NAME,
                    "cost_text": JO_GRANT_CYCLING_COST,
                },
            ),
            runtime_coverage=("cycling_hand_historic_grant",),
            lowerable=False,
            residuals_out=residuals,
        )
        updated.append(_replace_face_nodes(face, {0: n0}, residuals))
    return tuple(updated)


def compile_variable_kicker_card_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name not in {KANGEE_NAME, VERDELOTH_NAME, EMBLAZONED_GOLEM_NAME}:
            updated.append(face)
            continue
        if not face.nodes:
            updated.append(face)
            continue
        colored_unique = face.face_name == EMBLAZONED_GOLEM_NAME and any(
            is_colored_unique_x_restriction_line(material_line_for(n.text))
            for n in face.nodes
        )
        n0_raw = face.nodes[0]
        spec = compile_variable_mana_kicker(
            material_line=material_line_for(n0_raw.text),
            oracle_line=n0_raw.text,
            line_index=n0_raw.span.line - 1,
            colored_unique_x_only=colored_unique,
        )
        if spec is None:
            updated.append(face)
            continue
        replaced = set(n0_raw.residual_ids)
        replacements: dict[int, OracleNode] = {}
        residuals: list[Any] = []
        # Reserve untouched residuals after checking node 1 on Emblazoned Golem.
        restriction_idx: int | None = None
        if colored_unique:
            for idx, node in enumerate(face.nodes[1:], start=1):
                if is_colored_unique_x_restriction_line(material_line_for(node.text)):
                    restriction_idx = idx
                    replaced.update(node.residual_ids)
                    break
        residuals = [r for r in face.residuals if r.residual_id not in replaced]
        replacements[0] = _wire_node(
            face,
            n0_raw,
            kind="keyword_ability",
            event="cast.cost",
            active_zone="all",
            dependencies=VARIABLE_KICKER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Variable-mana Kicker requires trusted casting.kicker.fixed_mana closure.",
            template_id=VARIABLE_KICKER_TEMPLATE_ID,
            op="kw2_variable_mana_kicker",
            mechanics=("kicker", "cr-107-3a-variable-x", "cr-702-33a-kicker"),
            handlers=(
                {
                    "handler_id": VARIABLE_KICKER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "kicker": spec.to_dict(),
                },
            ),
            runtime_coverage=("optional_additional_variable_mana_cost", "kicked_cast_fact"),
            lowerable=True,
            residuals_out=residuals,
        )
        if restriction_idx is not None:
            replacements[restriction_idx] = _wire_node(
                face,
                face.nodes[restriction_idx],
                kind="static_ability",
                event="cast.cost",
                active_zone="all",
                dependencies=VARIABLE_KICKER_DEPENDENCIES,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                reason="Colored unique X restriction requires trusted casting.kicker.fixed_mana closure.",
                template_id=COLORED_UNIQUE_X_TEMPLATE_ID,
                op="kw2_colored_unique_x_restriction",
                mechanics=("kicker", "cr-107-3a-variable-x", "cr-702-33a-kicker"),
                runtime_coverage=("colored_unique_x_spend_restriction",),
                lowerable=True,
                residuals_out=residuals,
            )
        updated.append(_replace_face_nodes(face, replacements, residuals))
    return tuple(updated)


def compile_zethi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ZETHI_NAME or not face.nodes:
            updated.append(face)
            continue
        n0_raw = face.nodes[0]
        spec = compile_hybrid_multikicker(
            material_line=material_line_for(n0_raw.text),
            oracle_line=n0_raw.text,
            line_index=n0_raw.span.line - 1,
        )
        if spec is None:
            updated.append(face)
            continue
        replaced = frozenset(n0_raw.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id not in replaced]
        n0 = _wire_node(
            face,
            n0_raw,
            kind="keyword_ability",
            event="cast.cost",
            active_zone="all",
            dependencies=HYBRID_MULTIKICKER_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            reason="Hybrid Multikicker requires trusted casting.multikicker.fixed_mana closure.",
            template_id=HYBRID_MULTIKICKER_TEMPLATE_ID,
            op="kw2_hybrid_multikicker",
            mechanics=("kicker", "cr-107-4e-hybrid-mana", "cr-702-33a-kicker", "cr-702-33c-multikicker"),
            handlers=(
                {
                    "handler_id": HYBRID_MULTIKICKER_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "multikicker": spec.to_dict(),
                },
            ),
            runtime_coverage=("optional_repeated_hybrid_mana_cost", "multikicker_linked_count"),
            lowerable=True,
            residuals_out=residuals,
        )
        updated.append(_replace_face_nodes(face, {0: n0}, residuals))
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({NEW_PERSPECTIVES_NAME}),
        compile_fn=compile_new_perspectives_faces,
        source="p2_wire_kw2_cycling_kicker",
        required_capabilities=CYCLING_GRANT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GAVI_NAME}),
        compile_fn=compile_gavi_faces,
        source="p2_wire_kw2_cycling_kicker",
        required_capabilities=CYCLING_GRANT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({JO_GRANT_NAME}),
        compile_fn=compile_jo_grant_faces,
        source="p2_wire_kw2_cycling_kicker",
        required_capabilities=CYCLING_GRANT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({KANGEE_NAME, VERDELOTH_NAME, EMBLAZONED_GOLEM_NAME}),
        compile_fn=compile_variable_kicker_card_faces,
        source="p2_wire_kw2_cycling_kicker",
        required_capabilities=VARIABLE_KICKER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ZETHI_NAME}),
        compile_fn=compile_zethi_faces,
        source="p2_wire_kw2_cycling_kicker",
        required_capabilities=HYBRID_MULTIKICKER_DEPENDENCIES,
    ),
)

__all__ = [
    "CYCLING_GRANT_DEPENDENCIES",
    "EMBLAZONED_GOLEM_NAME",
    "HYBRID_MULTIKICKER_DEPENDENCIES",
    "KANGEE_NAME",
    "MARKER_FIELD",
    "P2_FACE_HANDLERS",
    "VARIABLE_KICKER_DEPENDENCIES",
    "VERDELOTH_NAME",
    "ZETHI_NAME",
    "compile_gavi_faces",
    "compile_jo_grant_faces",
    "compile_new_perspectives_faces",
    "compile_variable_kicker_card_faces",
    "compile_zethi_faces",
]
