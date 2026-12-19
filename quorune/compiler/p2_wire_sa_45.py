"""P2 face-handler wiring for Stage A ``sa-45`` (6 Commander precon cards).

Leaves all already-exact baseline nodes untouched:
- ``Bruse Tarl, Roving Rancher`` ``front:n1`` (double strike lord)
- ``Realmbreaker, the Invasion Tree`` ``front:n2`` (Praetor library search)
- ``Shapesharer`` ``front:n1`` (Changeling)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_45 import (
    CAPABILITY_BRENARD_DIES_COPY,
    CAPABILITY_BRENARD_STATIC,
    CAPABILITY_BRUSE_TARL_TRIGGER,
    CAPABILITY_DOUBLE_DOWN_COPY,
    CAPABILITY_REALMBREAKER_MILL_LAND,
    CAPABILITY_SHAPESHARER_COPY,
    CAPABILITY_WORLDSOULS_RAGE,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_45_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
WORLDSOULS_RAGE_DEPS: tuple[str, ...] = (
    "zone.change.destination_replacement",
)
BRENARD_STATIC_DEPS: tuple[str, ...] = (
    "combat.damage.assignment.trample",
    "continuous.ability.fixed_query_keyword_grant",
    "continuous.power_toughness.fixed_anthem",
)
BRENARD_DIES_COPY_DEPS: tuple[str, ...] = (
    "card.exile.public_graveyard",
    "token.creation.fixed_copy",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
BRUSE_TARL_TRIGGER_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
DOUBLE_DOWN_COPY_DEPS: tuple[str, ...] = (
    "stack.copy.cast_event_spell",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
REALMBREAKER_MILL_LAND_DEPS: tuple[str, ...] = (
    "activation.library_mill.fixed_cost",
    "zone.change.destination_replacement",
)
SHAPESHARER_COPY_DEPS: tuple[str, ...] = (
    "continuous.characteristics.changeling",
    "copy.card.retained_snapshot",
)

WORLDSOULS_RAGE_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_WORLDSOULS_RAGE, *WORLDSOULS_RAGE_DEPS}))
BRENARD_STATIC_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_BRENARD_STATIC, *BRENARD_STATIC_DEPS}))
BRENARD_DIES_COPY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_BRENARD_DIES_COPY, *BRENARD_DIES_COPY_DEPS}))
BRENARD_ALL_CAPS: tuple[str, ...] = tuple(sorted({*BRENARD_STATIC_CAPS, *BRENARD_DIES_COPY_CAPS}))
BRUSE_TARL_TRIGGER_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_BRUSE_TARL_TRIGGER, *BRUSE_TARL_TRIGGER_DEPS}))
DOUBLE_DOWN_COPY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_DOUBLE_DOWN_COPY, *DOUBLE_DOWN_COPY_DEPS}))
REALMBREAKER_MILL_LAND_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_REALMBREAKER_MILL_LAND, *REALMBREAKER_MILL_LAND_DEPS}))
SHAPESHARER_COPY_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_SHAPESHARER_COPY, *SHAPESHARER_COPY_DEPS}))

_WORLDSOULS_RAGE_TEXT = (
    "Worldsoul's Rage deals X damage to any target. Put up to X land cards from your hand "
    "and/or graveyard onto the battlefield tapped."
)
_BRENARD_STATIC_TEXT = (
    "Each creature you control that's a Food or a Golem gets +2/+2 and has trample."
)
_BRENARD_TRIGGER_TEXT = (
    "Whenever another nontoken creature you control dies, you may exile it. If you do, "
    "create a token that's a copy of that creature, except it's a 1/1 Food Golem artifact "
    'creature in addition to its other types and it has "{2}, {T}, Sacrifice this token: You gain 3 life."'
)
_BRUSE_TARL_TRIGGER_TEXT = (
    "Whenever Bruse Tarl enters or attacks, exile the top card of your library. If it's a "
    "land card, create a 2/2 white Ox creature token. Otherwise, you may cast it until the "
    "end of your next turn."
)
_DOUBLE_DOWN_TEXT = (
    "Whenever you cast an outlaw spell, copy that spell. (Assassins, Mercenaries, Pirates, "
    "Rogues, and Warlocks are outlaws. Copies of permanent spells become tokens.)"
)
_REALMBREAKER_ACTIVATED_TEXT = (
    '{2}, {T}: Target opponent mills three cards. Put a land card from their graveyard onto '
    'the battlefield tapped under your control. It gains "If this land would leave the '
    'battlefield, exile it instead of putting it anywhere else."'
)
_SHAPESHARER_ACTIVATED_TEXT = (
    "{2}{U}: Target Shapeshifter becomes a copy of target creature until your next turn."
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


def compile_worldsoul_rage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Worldsoul's Rage" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(node, _WORLDSOULS_RAGE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="spell_ability",
            active_zone="stack",
            event=None,
            template_id="p2-sa-45-worldsoul-rage-v1",
            operation="p2_sa_45_worldsoul_rage",
            mechanics=("p2-sa-45-x-damage-and-land-drop", "cr-120-3", "cr-608-2b"),
            required_capabilities=WORLDSOULS_RAGE_CAPS,
            reason="Worldsoul's Rage requires X damage to any target plus up to X lands from hand/graveyard tapped.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_brenard_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Brenard, Ginger Sculptor" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not (
            _node_matches(n0, _BRENARD_STATIC_TEXT, material_line_for)
            and _node_matches(n1, _BRENARD_TRIGGER_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="static_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-45-brenard-static-v1",
            operation="p2_sa_45_brenard_static",
            mechanics=("p2-sa-45-food-or-golem-lord", "cr-613-1f", "cr-205-3m"),
            required_capabilities=BRENARD_STATIC_CAPS,
            reason="Brenard static ability grants +2/+2 and trample to Food or Golem creatures you control.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="permanent.dies",
            template_id="p2-sa-45-brenard-dies-copy-v1",
            operation="p2_sa_45_brenard_dies_copy",
            mechanics=("p2-sa-45-exile-dies-food-golem-copy", "cr-603-2", "cr-707-2", "cr-707-9b"),
            required_capabilities=BRENARD_DIES_COPY_CAPS,
            reason="Brenard death trigger exiles nontoken creature to create a 1/1 Food Golem token copy.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, w1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_bruse_tarl_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Bruse Tarl, Roving Rancher" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _BRUSE_TARL_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.enters_or_attacks",
            template_id="p2-sa-45-bruse-tarl-trigger-v1",
            operation="p2_sa_45_bruse_tarl_trigger",
            mechanics=("p2-sa-45-impulse-or-ox-token", "cr-603-2", "cr-111-1"),
            required_capabilities=BRUSE_TARL_TRIGGER_CAPS,
            reason="Bruse Tarl ETB/attack trigger exiles top card, makes 2/2 Ox if land else impulse cast.",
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


def compile_double_down_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Double Down" or len(face.nodes) != 1:
            updated.append(face)
            continue
        node = face.nodes[0]
        if not _node_matches(node, _DOUBLE_DOWN_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wire_node(
            face=face,
            node=node,
            residuals=residuals,
            kind="triggered_ability",
            active_zone="battlefield",
            event="spell.cast",
            template_id="p2-sa-45-double-down-copy-v1",
            operation="p2_sa_45_double_down_copy",
            mechanics=("p2-sa-45-outlaw-spell-copy", "cr-700-1", "cr-707-10", "cr-707-10f"),
            required_capabilities=DOUBLE_DOWN_COPY_CAPS,
            reason="Double Down copies outlaw spells; copies of permanent spells become tokens (not created).",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_realmbreaker_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Realmbreaker, the Invasion Tree" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n0, _REALMBREAKER_ACTIVATED_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n2 untouched!
        preserved_ids = set(n1.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w0 = _wire_node(
            face=face,
            node=n0,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-45-realmbreaker-mill-land-v1",
            operation="p2_sa_45_realmbreaker_mill_land",
            mechanics=("p2-sa-45-mill-and-steal-land-exile", "cr-602-2", "cr-701-13", "cr-614-1a"),
            required_capabilities=REALMBREAKER_MILL_LAND_CAPS,
            reason="Realmbreaker mills opponent 3 and puts a land from their graveyard tapped with exile rider.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w0, n1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_shapesharer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Shapesharer" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n0, n1 = face.nodes
        if not _node_matches(n1, _SHAPESHARER_ACTIVATED_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact front:n1 (Changeling) untouched!
        preserved_ids = set(n0.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id in preserved_ids]
        w1 = _wire_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="activated_ability",
            active_zone="battlefield",
            event=None,
            template_id="p2-sa-45-shapesharer-copy-v1",
            operation="p2_sa_45_shapesharer_copy",
            mechanics=("p2-sa-45-temporary-shapeshifter-copy", "cr-602-2", "cr-611-2b", "cr-707-2"),
            required_capabilities=SHAPESHARER_COPY_CAPS,
            reason="Shapesharer makes target Shapeshifter copy target creature until controller's next untap.",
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Worldsoul's Rage"}),
        compile_worldsoul_rage_faces,
        required_capabilities=WORLDSOULS_RAGE_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Brenard, Ginger Sculptor"}),
        compile_brenard_faces,
        required_capabilities=BRENARD_ALL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Bruse Tarl, Roving Rancher"}),
        compile_bruse_tarl_faces,
        required_capabilities=BRUSE_TARL_TRIGGER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Double Down"}),
        compile_double_down_faces,
        required_capabilities=DOUBLE_DOWN_COPY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Realmbreaker, the Invasion Tree"}),
        compile_realmbreaker_faces,
        required_capabilities=REALMBREAKER_MILL_LAND_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Shapesharer"}),
        compile_shapesharer_faces,
        required_capabilities=SHAPESHARER_COPY_CAPS,
    ),
)

__all__ = [
    "BRENARD_ALL_CAPS",
    "BRENARD_DIES_COPY_CAPS",
    "BRENARD_DIES_COPY_DEPS",
    "BRENARD_STATIC_CAPS",
    "BRENARD_STATIC_DEPS",
    "BRUSE_TARL_TRIGGER_CAPS",
    "BRUSE_TARL_TRIGGER_DEPS",
    "DOUBLE_DOWN_COPY_CAPS",
    "DOUBLE_DOWN_COPY_DEPS",
    "P2_FACE_HANDLERS",
    "REALMBREAKER_MILL_LAND_CAPS",
    "REALMBREAKER_MILL_LAND_DEPS",
    "SHAPESHARER_COPY_CAPS",
    "SHAPESHARER_COPY_DEPS",
    "WORLDSOULS_RAGE_CAPS",
    "WORLDSOULS_RAGE_DEPS",
    "compile_brenard_faces",
    "compile_bruse_tarl_faces",
    "compile_double_down_faces",
    "compile_realmbreaker_faces",
    "compile_shapesharer_faces",
    "compile_worldsoul_rage_faces",
]
