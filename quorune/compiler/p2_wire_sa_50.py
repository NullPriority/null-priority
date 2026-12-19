"""P2 face-handler wiring for Stage A ``sa-50`` (6 Commander precon cards).

Leaves all already-exact baseline cards and nodes untouched:
- ``Temple of the Dragon Queen`` (entire card already ``status="exact"``, NOT registered here)
- ``Steward of the Harvest`` ``front:n1`` (ETB exile up to three target lands from graveyard)
- ``Stormbreath Dragon`` ``front:n1`` (flying, haste, protection from white) and ``front:n2`` (Monstrosity 3)
- ``Tasigur, the Golden Fang`` ``front:n1:delve`` (Delve)
- ``Transcendent Dragon`` ``front:n1:flash`` (Flash) and ``front:n2`` (Flying)

Wires only the 5 residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_50 import (
    CAPABILITY_STEWARD_STATIC,
    CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER,
    CAPABILITY_TASIGUR_ACTIVATED,
    CAPABILITY_TIP_THE_SCALES_SPELL,
    CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_50_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
STEWARD_STATIC_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "continuous.ability.battlefield_creature_activation_grant",
)
STORMBREATH_MONSTROUS_TRIGGER_DEPS: tuple[str, ...] = (
    "keyword_action.monstrosity.fixed",
    "trigger.placement.apnap",
)
TASIGUR_ACTIVATED_DEPS: tuple[str, ...] = (
    "activation.library_mill.fixed_cost",
    "casting.payment.delve",
)
TIP_THE_SCALES_SPELL_DEPS: tuple[str, ...] = (
    "continuous.power_toughness.live_quantity",
    "trigger.placement.apnap",
)
TRANSCENDENT_DRAGON_TRIGGER_DEPS: tuple[str, ...] = (
    "casting.permission.classic_flash_cleanup",
    "stack.counter.destination_replacement",
    "stack.counter.effect",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

STEWARD_STATIC_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_STEWARD_STATIC, *STEWARD_STATIC_DEPS}))
STORMBREATH_MONSTROUS_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER, *STORMBREATH_MONSTROUS_TRIGGER_DEPS})
)
TASIGUR_ACTIVATED_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_TASIGUR_ACTIVATED, *TASIGUR_ACTIVATED_DEPS}))
TIP_THE_SCALES_SPELL_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TIP_THE_SCALES_SPELL, *TIP_THE_SCALES_SPELL_DEPS})
)
TRANSCENDENT_DRAGON_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER, *TRANSCENDENT_DRAGON_TRIGGER_DEPS})
)

_STEWARD_STATIC_TEXT = (
    "Creatures you control have all activated abilities of all land cards exiled with this creature."
)
_STORMBREATH_TRIGGER_TEXT = (
    "When this creature becomes monstrous, it deals damage to each opponent equal to "
    "the number of cards in that player's hand."
)
_TASIGUR_ACTIVATED_TEXT = (
    "{2}{G/U}{G/U}: Mill two cards, then return a nonland card of an opponent's choice "
    "from your graveyard to your hand."
)
_TIP_THE_SCALES_TEXT = (
    "Sacrifice a creature. When you do, all creatures get -X/-X until end of turn, "
    "where X is the sacrificed creature's toughness."
)
_TRANSCENDENT_DRAGON_TRIGGER_TEXT = (
    "When this creature enters, if you cast it, counter target spell. If that spell is "
    "countered this way, exile it instead of putting it into its owner's graveyard, "
    "then you may cast it without paying its mana cost."
)


def _norm_text(text: str) -> str:
    return " ".join(text.split()).casefold()


def _node_matches(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start:span.end]
    blocked = (
        append_residual(
            residuals,
            kind="dependency_contract",
            text=text,
            span=span,
            reason=reason,
            blockers=gate.blockers,
        ),
    ) if gate.blockers else ()
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=None,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": operation, _MARKER_FIELD: 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_steward_of_the_harvest_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Steward of the Harvest" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _STEWARD_STATIC_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-50-steward-static-v1",
            operation="p2_sa_50_steward_static",
            mechanics=("p2-sa-50-linked-exiled-land-activated-grant", "cr-607-2a", "cr-613-1f", "cr-305-6"),
            required_capabilities=STEWARD_STATIC_CAPS,
            reason="Steward of the Harvest grants activated abilities of land cards exiled with it to creatures you control.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_stormbreath_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Stormbreath Dragon" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _STORMBREATH_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 and front:n2 untouched!
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.designated_monstrous.self",
            template_id="p2-sa-50-stormbreath-monstrous-trigger-v1",
            operation="p2_sa_50_stormbreath_monstrous_trigger",
            mechanics=("p2-sa-50-monstrous-opponent-hand-damage", "cr-701-37a", "cr-120-3", "cr-608-2h"),
            required_capabilities=STORMBREATH_MONSTROUS_TRIGGER_CAPS,
            reason="Stormbreath Dragon monstrous trigger deals damage to each opponent equal to their hand size.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tasigur_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Tasigur, the Golden Fang" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _TASIGUR_ACTIVATED_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1:delve untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event="activate",
            template_id="p2-sa-50-tasigur-activated-v1",
            operation="p2_sa_50_tasigur_activated",
            mechanics=("p2-sa-50-mill-two-opponent-choice-return", "cr-602-2", "cr-701-17a", "cr-608-2d"),
            required_capabilities=TASIGUR_ACTIVATED_CAPS,
            reason="Tasigur mills two then returns a nonland card of an opponent's choice from your graveyard.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tip_the_scales_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Tip the Scales" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n0 = face.nodes[0]
        if not _node_matches(n0, _TIP_THE_SCALES_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event="resolve",
            template_id="p2-sa-50-tip-the-scales-v1",
            operation="p2_sa_50_tip_the_scales",
            mechanics=("p2-sa-50-sacrifice-reflexive-minus-x", "cr-603-12", "cr-701-21a", "cr-608-2h", "cr-613-4c"),
            required_capabilities=TIP_THE_SCALES_SPELL_CAPS,
            reason="Tip the Scales sacrifices a creature and triggers a reflexive -X/-X based on LKI toughness.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_transcendent_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Transcendent Dragon" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n0, n1, n2 = face.nodes
        if not _node_matches(n2, _TRANSCENDENT_DRAGON_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1:flash and front:n2 untouched!
        preserved_ids = set(n0.residual_ids) | set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w2 = _wire_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.enter.self",
            template_id="p2-sa-50-transcendent-dragon-trigger-v1",
            operation="p2_sa_50_transcendent_dragon_trigger",
            mechanics=("p2-sa-50-etb-if-cast-counter-exile-free-cast", "cr-603-4", "cr-701-6a", "cr-614-1a", "cr-118-9"),
            required_capabilities=TRANSCENDENT_DRAGON_TRIGGER_CAPS,
            reason="Transcendent Dragon ETB (if cast) counters target spell, exiles it, and may cast it free.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Steward of the Harvest"}),
        compile_steward_of_the_harvest_faces,
        required_capabilities=STEWARD_STATIC_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Stormbreath Dragon"}),
        compile_stormbreath_dragon_faces,
        required_capabilities=STORMBREATH_MONSTROUS_TRIGGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Tasigur, the Golden Fang"}),
        compile_tasigur_faces,
        required_capabilities=TASIGUR_ACTIVATED_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Tip the Scales"}),
        compile_tip_the_scales_faces,
        required_capabilities=TIP_THE_SCALES_SPELL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Transcendent Dragon"}),
        compile_transcendent_dragon_faces,
        required_capabilities=TRANSCENDENT_DRAGON_TRIGGER_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "STEWARD_STATIC_CAPS",
    "STEWARD_STATIC_DEPS",
    "STORMBREATH_MONSTROUS_TRIGGER_CAPS",
    "STORMBREATH_MONSTROUS_TRIGGER_DEPS",
    "TASIGUR_ACTIVATED_CAPS",
    "TASIGUR_ACTIVATED_DEPS",
    "TIP_THE_SCALES_SPELL_CAPS",
    "TIP_THE_SCALES_SPELL_DEPS",
    "TRANSCENDENT_DRAGON_TRIGGER_CAPS",
    "TRANSCENDENT_DRAGON_TRIGGER_DEPS",
    "compile_steward_of_the_harvest_faces",
    "compile_stormbreath_dragon_faces",
    "compile_tasigur_faces",
    "compile_tip_the_scales_faces",
    "compile_transcendent_dragon_faces",
]
