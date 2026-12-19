"""P2 face-handler wiring for Stage A ``sa-46`` (6 Commander precon cards).

Leaves ``Tazri, Beacon of Unity`` completely untouched (already ``exact=True`` in baseline)
and preserves every already-exact baseline node:
- ``The Bears of Littjara`` ``front:n1`` (Chapter I Shapeshifter token with changeling)
- ``Adaptive Training Post`` ``front:n2`` (Remove 3 charge counters delayed copy activation)
- ``Afterlife from the Loam`` ``front:n1:delve`` (Delve keyword)
- ``Baldin, Century Herdmaster`` ``front:n1`` (Toughness-as-power combat damage static)
- ``Baral and Kari Zev`` ``front:n1`` (First strike, menace keywords)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_46 import (
    CAPABILITY_ADAPTIVE_TRAINING_POST,
    CAPABILITY_AFTERLIFE_FROM_THE_LOAM,
    CAPABILITY_BALDIN_ATTACK,
    CAPABILITY_BARAL_AND_KARI_ZEV,
    CAPABILITY_BEARS_CH2,
    CAPABILITY_BEARS_CH3,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_46_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
BEARS_CH2_DEPS: tuple[str, ...] = (
    "continuous.characteristics.changeling",
    "continuous.resolution.derived_base_power_toughness",
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)
BEARS_CH3_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "damage.creature_power.fixed_multiple",
    "damage.result.creature_mark",
    "damage.result.planeswalker_loyalty",
    "state_based.saga_final_chapter",
    "trigger.placement.apnap",
)
ADAPTIVE_TRAINING_POST_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
AFTERLIFE_FROM_THE_LOAM_DEPS: tuple[str, ...] = (
    "zone.reanimate.each_graveyard_choice",
    "zone.reanimate.fixed_entry_subtype",
    "zone.reanimate.fixed_target_set",
)
BALDIN_ATTACK_DEPS: tuple[str, ...] = (
    "continuous.power_toughness.live_quantity",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)
BARAL_AND_KARI_ZEV_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.qualified_spell_ordinal",
    "trigger.placement.apnap",
)

BEARS_CH2_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_BEARS_CH2, *BEARS_CH2_DEPS}))
BEARS_CH3_CAPS: tuple[str, ...] = tuple(sorted({CAPABILITY_BEARS_CH3, *BEARS_CH3_DEPS}))
BEARS_ALL_CAPS: tuple[str, ...] = tuple(sorted({*BEARS_CH2_CAPS, *BEARS_CH3_CAPS}))
ADAPTIVE_TRAINING_POST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_ADAPTIVE_TRAINING_POST, *ADAPTIVE_TRAINING_POST_DEPS})
)
AFTERLIFE_FROM_THE_LOAM_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_AFTERLIFE_FROM_THE_LOAM, *AFTERLIFE_FROM_THE_LOAM_DEPS})
)
BALDIN_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BALDIN_ATTACK, *BALDIN_ATTACK_DEPS})
)
BARAL_AND_KARI_ZEV_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_BARAL_AND_KARI_ZEV, *BARAL_AND_KARI_ZEV_DEPS})
)

_BEARS_CH2_TEXT = (
    "II — Any number of target Shapeshifter creatures you control have base power "
    "and toughness 4/4."
)
_BEARS_CH3_TEXT = (
    "III — Choose up to one target creature or planeswalker. Each creature with power "
    "4 or greater you control deals damage equal to its power to that permanent."
)
_ADAPTIVE_TRAINING_POST_TEXT = (
    "Whenever you cast an instant or sorcery spell, if this artifact has fewer than "
    "three charge counters on it, put a charge counter on it."
)
_AFTERLIFE_FROM_THE_LOAM_TEXT = (
    "For each player, choose up to one target creature card in that player's graveyard. "
    "Put those cards onto the battlefield under your control. They're Zombies in addition "
    "to their other types."
)
_BALDIN_ATTACK_TEXT = (
    "Whenever Baldin attacks, up to one hundred target creatures each get +0/+X until "
    "end of turn, where X is the number of cards in your hand."
)
_BARAL_AND_KARI_ZEV_TEXT = (
    "Whenever you cast your first instant or sorcery spell each turn, you may cast a "
    "spell with lesser mana value that shares a card type with it from your hand without "
    "paying its mana cost. If you don't, create First Mate Ragavan, a legendary 2/1 red "
    "Monkey Pirate creature token. It gains haste until end of turn."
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


def compile_bears_of_littjara_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "The Bears of Littjara":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(node, _BEARS_CH2_TEXT, material_line_for):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="counter.saga_chapter",
                        template_id="p2-sa-46-bears-ch2-v1",
                        operation="p2_sa_46_bears_ch2",
                        mechanics=("p2-sa-46-saga-base-pt-4-4", "cr-714-2b", "cr-613-4b"),
                        required_capabilities=BEARS_CH2_CAPS,
                        reason=(
                            "The Bears of Littjara chapter II requires indefinite Layer 7b "
                            "base P/T 4/4 for any number of target Shapeshifter creatures."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            elif not node.exact and _node_matches(node, _BEARS_CH3_TEXT, material_line_for):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="counter.saga_chapter",
                        template_id="p2-sa-46-bears-ch3-v1",
                        operation="p2_sa_46_bears_ch3",
                        mechanics=("p2-sa-46-saga-power-four-bite", "cr-714-3", "cr-120-3"),
                        required_capabilities=BEARS_CH3_CAPS,
                        reason=(
                            "The Bears of Littjara chapter III requires up-to-one target "
                            "creature or planeswalker bite from creatures with power >= 4."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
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


def compile_adaptive_training_post_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Adaptive Training Post":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _ADAPTIVE_TRAINING_POST_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="spell.cast",
                        template_id="p2-sa-46-adaptive-training-post-v1",
                        operation="p2_sa_46_adaptive_training_post",
                        mechanics=(
                            "p2-sa-46-intervening-if-charge-cap",
                            "cr-603-2",
                            "cr-603-4",
                        ),
                        required_capabilities=ADAPTIVE_TRAINING_POST_CAPS,
                        reason=(
                            "Adaptive Training Post requires intervening-if spell-cast "
                            "trigger checking fewer than three charge counters."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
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


def compile_afterlife_from_the_loam_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Afterlife from the Loam":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _AFTERLIFE_FROM_THE_LOAM_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="spell_ability",
                        active_zone="stack",
                        event=None,
                        template_id="p2-sa-46-afterlife-from-the-loam-v1",
                        operation="p2_sa_46_afterlife_from_the_loam",
                        mechanics=(
                            "p2-sa-46-each-player-reanimate-zombie",
                            "cr-608-2b",
                            "cr-613-1d",
                        ),
                        required_capabilities=AFTERLIFE_FROM_THE_LOAM_CAPS,
                        reason=(
                            "Afterlife from the Loam requires per-player up-to-one "
                            "graveyard creature target reanimated as Zombie."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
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


def compile_baldin_attack_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Baldin, Century Herdmaster":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _BALDIN_ATTACK_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="creature.attacks",
                        template_id="p2-sa-46-baldin-attack-v1",
                        operation="p2_sa_46_baldin_attack",
                        mechanics=(
                            "p2-sa-46-up-to-hundred-toughness-pump",
                            "cr-508-1",
                            "cr-613-4c",
                        ),
                        required_capabilities=BALDIN_ATTACK_CAPS,
                        reason=(
                            "Baldin, Century Herdmaster requires up to 100 target "
                            "creatures gaining +0/+X where X is hand size until EOT."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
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


def compile_baral_and_kari_zev_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Baral and Kari Zev":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(
                node, _BARAL_AND_KARI_ZEV_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="spell.cast",
                        template_id="p2-sa-46-baral-and-kari-zev-v1",
                        operation="p2_sa_46_baral_and_kari_zev",
                        mechanics=(
                            "p2-sa-46-first-spell-free-cast-or-ragavan",
                            "cr-118-9",
                            "cr-111-1",
                        ),
                        required_capabilities=BARAL_AND_KARI_ZEV_CAPS,
                        reason=(
                            "Baral and Kari Zev requires first instant/sorcery spell "
                            "trigger with optional lesser-MV shared-type free cast from "
                            "hand or First Mate Ragavan hasty token."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            else:
                new_nodes.append(node)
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"The Bears of Littjara"}),
        compile_fn=compile_bears_of_littjara_faces,
        source="p2_wire_sa_46",
        required_capabilities=BEARS_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Adaptive Training Post"}),
        compile_fn=compile_adaptive_training_post_faces,
        source="p2_wire_sa_46",
        required_capabilities=ADAPTIVE_TRAINING_POST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Afterlife from the Loam"}),
        compile_fn=compile_afterlife_from_the_loam_faces,
        source="p2_wire_sa_46",
        required_capabilities=AFTERLIFE_FROM_THE_LOAM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Baldin, Century Herdmaster"}),
        compile_fn=compile_baldin_attack_faces,
        source="p2_wire_sa_46",
        required_capabilities=BALDIN_ATTACK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Baral and Kari Zev"}),
        compile_fn=compile_baral_and_kari_zev_faces,
        source="p2_wire_sa_46",
        required_capabilities=BARAL_AND_KARI_ZEV_CAPS,
    ),
)

__all__ = [
    "ADAPTIVE_TRAINING_POST_CAPS",
    "ADAPTIVE_TRAINING_POST_DEPS",
    "AFTERLIFE_FROM_THE_LOAM_CAPS",
    "AFTERLIFE_FROM_THE_LOAM_DEPS",
    "BALDIN_ATTACK_CAPS",
    "BALDIN_ATTACK_DEPS",
    "BARAL_AND_KARI_ZEV_CAPS",
    "BARAL_AND_KARI_ZEV_DEPS",
    "BEARS_ALL_CAPS",
    "BEARS_CH2_CAPS",
    "BEARS_CH2_DEPS",
    "BEARS_CH3_CAPS",
    "BEARS_CH3_DEPS",
    "P2_FACE_HANDLERS",
    "compile_adaptive_training_post_faces",
    "compile_afterlife_from_the_loam_faces",
    "compile_baldin_attack_faces",
    "compile_baral_and_kari_zev_faces",
    "compile_bears_of_littjara_faces",
]
