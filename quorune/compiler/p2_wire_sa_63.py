"""P2 face-handler wiring for Stage A ``sa-63`` (6 Commander precon cards).

Preserves every already-exact baseline node untouched:
- ``Angelic Aberration``: ``front:n1:devoid`` and ``front:n2`` (Flying, vigilance)
- ``Aurora Shifter``: ``front:n1`` (combat damage -> ``{E}``)
- ``Benthic Anomaly``: ``front:n1:devoid``
- ``Bismuth Mindrender``: ``front:n1:devoid`` and ``front:n2`` (Menace)
- ``Blaster Hulk``: ``front:n2`` (Haste)
- ``Coram, the Undertaker``: ``front:n2`` (attack -> each player mills a card)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_63 import (
    CAPABILITY_ANGELIC_ABERRATION_ETB,
    CAPABILITY_AURORA_SHIFTER_COPY,
    CAPABILITY_BENTHIC_ANOMALY_CAST,
    CAPABILITY_BISMUTH_MINDRENDER_HIT,
    CAPABILITY_BLASTER_HULK_ATTACK,
    CAPABILITY_BLASTER_HULK_COST,
    CAPABILITY_CORAM_PERMISSION,
    CAPABILITY_CORAM_PT,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_63_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
ANGELIC_ABERRATION_DEPS: tuple[str, ...] = (
    "combat.attack.vigilance",
    "combat.block.flying",
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
AURORA_SHIFTER_DEPS: tuple[str, ...] = (
    "continuous.resolution.self_copy_retains_trigger",
    "cost.energy.fixed_resolution_payment",
    "counter.producer.fixed_player_effect",
    "trigger.placement.apnap",
)
BENTHIC_ANOMALY_DEPS: tuple[str, ...] = (
    "continuous.characteristics.devoid",
    "token.copy.optional_controlled_set",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
BISMUTH_MINDRENDER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.exile.combat_damage_opponent_library_cast",
)
BLASTER_HULK_COST_DEPS: tuple[str, ...] = (
    "casting.cost.battlefield_target_generic_reduction",
    "counter.producer.fixed_player_effect",
)
BLASTER_HULK_ATTACK_DEPS: tuple[str, ...] = (
    "cost.energy.fixed_resolution_payment",
    "counter.producer.fixed_player_effect",
    "damage.result.battle_defense",
    "damage.result.creature_mark",
    "damage.result.planeswalker_loyalty",
    "damage.result.player_life",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)
CORAM_PT_DEPS: tuple[str, ...] = (
    "continuous.power_toughness.live_quantity",
)
CORAM_PERMISSION_DEPS: tuple[str, ...] = (
    "casting.permission.source_current_mill",
    "zone.mill.fixed",
)

ANGELIC_ABERRATION_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ANGELIC_ABERRATION_ETB, *ANGELIC_ABERRATION_DEPS})
)
AURORA_SHIFTER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_AURORA_SHIFTER_COPY, *AURORA_SHIFTER_DEPS})
)
BENTHIC_ANOMALY_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BENTHIC_ANOMALY_CAST, *BENTHIC_ANOMALY_DEPS})
)
BISMUTH_MINDRENDER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BISMUTH_MINDRENDER_HIT, *BISMUTH_MINDRENDER_DEPS})
)
BLASTER_HULK_COST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BLASTER_HULK_COST, *BLASTER_HULK_COST_DEPS})
)
BLASTER_HULK_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BLASTER_HULK_ATTACK, *BLASTER_HULK_ATTACK_DEPS})
)
BLASTER_HULK_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*BLASTER_HULK_COST_CAPS, *BLASTER_HULK_ATTACK_CAPS})
)
CORAM_PT_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_CORAM_PT, *CORAM_PT_DEPS}))
CORAM_PERMISSION_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_CORAM_PERMISSION, *CORAM_PERMISSION_DEPS})
)
CORAM_ALL_CAPS: tuple[str, ...] = tuple(sorted({*CORAM_PT_CAPS, *CORAM_PERMISSION_CAPS}))

_ANGELIC_ABERRATION_TEXT = (
    "When this creature enters, sacrifice any number of creatures each with base "
    "power or toughness 1 or less. Create that many 4/4 colorless Eldrazi Angel "
    "creature tokens with flying and vigilance."
)
_AURORA_SHIFTER_TEXT = (
    'At the beginning of combat on your turn, you may pay {E}{E}. When you do, '
    'this creature becomes a copy of another target creature you control, except '
    'it has this ability and "Whenever this creature deals combat damage to a '
    'player, you get that many {E}."'
)
_BENTHIC_ANOMALY_TEXT = (
    "When you cast this spell, for each opponent, choose a creature that player "
    "controls. Create a token that's a copy of one of those creatures, except its "
    "power is equal to the total power of those creatures, its toughness is equal "
    "to the total toughness of those creatures, and it's a colorless Eldrazi creature."
)
_BISMUTH_MINDRENDER_TEXT = (
    "Whenever this creature deals combat damage to a player, that player exiles "
    "cards from the top of their library until they exile a nonland card. You may "
    "cast that card by paying life equal to the spell's mana value rather than "
    "paying its mana cost."
)
_BLASTER_HULK_COST_TEXT = (
    "This spell costs {1} less to cast for each {E} (energy counter) you've paid "
    "or lost this turn."
)
_BLASTER_HULK_ATTACK_TEXT = (
    "Whenever this creature attacks, you get {E}{E}, then you may pay eight {E}. "
    "When you do, this creature deals 8 damage divided as you choose among up to "
    "eight targets."
)
_CORAM_PT_TEXT = (
    "Coram gets +X/+0, where X is the greatest power among creature cards in all "
    "graveyards."
)
_CORAM_PERMISSION_TEXT = (
    "During each of your turns, you may play a land and cast a spell from among "
    "cards in graveyards that were put there from libraries this turn."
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


def _compile_single_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    specs: Sequence[dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            matched = None
            if not node.exact:
                for spec in specs:
                    if _node_matches(node, spec["text"], material_line_for):
                        matched = spec
                        break
            if matched is None:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _wire_node(
                    face=face,
                    node=node,
                    residuals=residuals,
                    kind=matched["kind"],
                    active_zone=matched["active_zone"],
                    event=matched["event"],
                    template_id=matched["template_id"],
                    operation=matched["operation"],
                    mechanics=matched["mechanics"],
                    required_capabilities=matched["required_capabilities"],
                    reason=matched["reason"],
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
            replaced = True
        if not replaced:
            updated.append(face)
            continue
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_angelic_aberration_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Angelic Aberration",
        specs=(
            {
                "text": _ANGELIC_ABERRATION_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "zone.enter_battlefield",
                "template_id": "p2-sa-63-angelic-aberration-etb-v1",
                "operation": "p2_sa_63_angelic_aberration_etb",
                "mechanics": (
                    "p2-sa-63-sacrifice-base-pt-lte-one",
                    "cr-603-2",
                    "cr-701-21a",
                    "cr-208-4",
                ),
                "required_capabilities": ANGELIC_ABERRATION_CAPS,
                "reason": (
                    "Angelic Aberration requires ETB sacrifice of any number of "
                    "creatures with base power or toughness 1 or less to create "
                    "that many 4/4 colorless Eldrazi Angel tokens with flying and vigilance."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_aurora_shifter_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Aurora Shifter",
        specs=(
            {
                "text": _AURORA_SHIFTER_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "step.beginning_of_combat",
                "template_id": "p2-sa-63-aurora-shifter-copy-v1",
                "operation": "p2_sa_63_aurora_shifter_copy",
                "mechanics": (
                    "p2-sa-63-reflexive-energy-copy",
                    "cr-507-1",
                    "cr-603-12",
                    "cr-707-2",
                ),
                "required_capabilities": AURORA_SHIFTER_CAPS,
                "reason": (
                    "Aurora Shifter requires beginning-of-combat optional {E}{E} "
                    "payment with reflexive copy trigger retaining both energy abilities."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_benthic_anomaly_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Benthic Anomaly",
        specs=(
            {
                "text": _BENTHIC_ANOMALY_TEXT,
                "kind": "triggered_ability",
                "active_zone": "stack",
                "event": "spell.cast",
                "template_id": "p2-sa-63-benthic-anomaly-cast-v1",
                "operation": "p2_sa_63_benthic_anomaly_cast",
                "mechanics": (
                    "p2-sa-63-each-opponent-total-pt-copy-token",
                    "cr-601-2",
                    "cr-707-9a",
                    "cr-707-9b",
                ),
                "required_capabilities": BENTHIC_ANOMALY_CAPS,
                "reason": (
                    "Benthic Anomaly requires cast trigger choosing one creature per "
                    "opponent and creating a colorless Eldrazi token copy with combined P/T."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_bismuth_mindrender_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Bismuth Mindrender",
        specs=(
            {
                "text": _BISMUTH_MINDRENDER_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "damage.combat_to_player",
                "template_id": "p2-sa-63-bismuth-mindrender-hit-v1",
                "operation": "p2_sa_63_bismuth_mindrender_hit",
                "mechanics": (
                    "p2-sa-63-exile-nonland-life-alt-cast",
                    "cr-510-1",
                    "cr-701-13a",
                    "cr-118-9",
                ),
                "required_capabilities": BISMUTH_MINDRENDER_CAPS,
                "reason": (
                    "Bismuth Mindrender requires combat-damage trigger exiling until "
                    "a nonland card with immediate optional cast paying life equal to MV."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_blaster_hulk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Blaster Hulk",
        specs=(
            {
                "text": _BLASTER_HULK_COST_TEXT,
                "kind": "static_ability",
                "active_zone": "stack",
                "event": None,
                "template_id": "p2-sa-63-blaster-hulk-cost-v1",
                "operation": "p2_sa_63_blaster_hulk_cost",
                "mechanics": (
                    "p2-sa-63-energy-lost-cost-reduction",
                    "cr-601-2f",
                    "cr-122-1",
                ),
                "required_capabilities": BLASTER_HULK_COST_CAPS,
                "reason": (
                    "Blaster Hulk requires generic cost reduction of {1} per {E} "
                    "paid or lost this turn."
                ),
            },
            {
                "text": _BLASTER_HULK_ATTACK_TEXT,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "combat.declare_attacker",
                "template_id": "p2-sa-63-blaster-hulk-attack-v1",
                "operation": "p2_sa_63_blaster_hulk_attack",
                "mechanics": (
                    "p2-sa-63-reflexive-pay-eight-divided-damage",
                    "cr-508-1",
                    "cr-603-12",
                    "cr-120-3",
                ),
                "required_capabilities": BLASTER_HULK_ATTACK_CAPS,
                "reason": (
                    "Blaster Hulk requires attack trigger gaining {E}{E} with optional "
                    "eight {E} payment for a reflexive 8-damage divided trigger."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_coram_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _compile_single_face(
        faces,
        face_name="Coram, the Undertaker",
        specs=(
            {
                "text": _CORAM_PT_TEXT,
                "kind": "static_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-63-coram-pt-v1",
                "operation": "p2_sa_63_coram_pt",
                "mechanics": (
                    "p2-sa-63-greatest-graveyard-power",
                    "cr-613-4c",
                    "cr-604-2",
                ),
                "required_capabilities": CORAM_PT_CAPS,
                "reason": (
                    "Coram, the Undertaker requires dynamic +X/+0 based on greatest "
                    "power among creature cards in all graveyards while on battlefield."
                ),
            },
            {
                "text": _CORAM_PERMISSION_TEXT,
                "kind": "static_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-63-coram-permission-v1",
                "operation": "p2_sa_63_coram_permission",
                "mechanics": (
                    "p2-sa-63-graveyard-milled-this-turn-permission",
                    "cr-305-1",
                    "cr-601-3",
                    "cr-701-17a",
                ),
                "required_capabilities": CORAM_PERMISSION_CAPS,
                "reason": (
                    "Coram, the Undertaker requires per-turn permission to play a land "
                    "and cast a spell from graveyards put there from libraries this turn."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Angelic Aberration"}),
        compile_fn=compile_angelic_aberration_faces,
        source="p2_wire_sa_63",
        required_capabilities=ANGELIC_ABERRATION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Aurora Shifter"}),
        compile_fn=compile_aurora_shifter_faces,
        source="p2_wire_sa_63",
        required_capabilities=AURORA_SHIFTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Benthic Anomaly"}),
        compile_fn=compile_benthic_anomaly_faces,
        source="p2_wire_sa_63",
        required_capabilities=BENTHIC_ANOMALY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Bismuth Mindrender"}),
        compile_fn=compile_bismuth_mindrender_faces,
        source="p2_wire_sa_63",
        required_capabilities=BISMUTH_MINDRENDER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Blaster Hulk"}),
        compile_fn=compile_blaster_hulk_faces,
        source="p2_wire_sa_63",
        required_capabilities=BLASTER_HULK_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Coram, the Undertaker"}),
        compile_fn=compile_coram_faces,
        source="p2_wire_sa_63",
        required_capabilities=CORAM_ALL_CAPS,
    ),
)

__all__ = [
    "ANGELIC_ABERRATION_CAPS",
    "ANGELIC_ABERRATION_DEPS",
    "AURORA_SHIFTER_CAPS",
    "AURORA_SHIFTER_DEPS",
    "BENTHIC_ANOMALY_CAPS",
    "BENTHIC_ANOMALY_DEPS",
    "BISMUTH_MINDRENDER_CAPS",
    "BISMUTH_MINDRENDER_DEPS",
    "BLASTER_HULK_ALL_CAPS",
    "BLASTER_HULK_ATTACK_CAPS",
    "BLASTER_HULK_ATTACK_DEPS",
    "BLASTER_HULK_COST_CAPS",
    "BLASTER_HULK_COST_DEPS",
    "CORAM_ALL_CAPS",
    "CORAM_PERMISSION_CAPS",
    "CORAM_PERMISSION_DEPS",
    "CORAM_PT_CAPS",
    "CORAM_PT_DEPS",
    "P2_FACE_HANDLERS",
    "compile_angelic_aberration_faces",
    "compile_aurora_shifter_faces",
    "compile_benthic_anomaly_faces",
    "compile_bismuth_mindrender_faces",
    "compile_blaster_hulk_faces",
    "compile_coram_faces",
]
