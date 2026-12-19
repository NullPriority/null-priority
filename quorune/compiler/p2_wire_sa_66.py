"""P2 face-handler wiring for Stage A ``sa-66`` (6 Commander precon cards).

Preserves every already-exact baseline node:
- ``Jolted Awake`` ``front:n2`` (Cycling {2})
- ``Kozilek's Return`` ``front:n1:devoid`` (Devoid) and ``front:n2`` (2 damage to each creature)
- ``Localized Destruction`` ``front:n2`` (Destroy all creatures.)
- ``March from Velis Vel`` ``front:n2`` (Flashback {4}{U})
- ``Mutated Cultist`` ``front:n1:devoid`` (Devoid) and ``front:n3`` (Deathtouch)

Wires only residual nodes as typed, fail-closed ``OracleNode`` entries with
``lowerable=False`` gated via ``explicit_capabilities_gate``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_66 import (
    CAPABILITY_JOLTED_AWAKE,
    CAPABILITY_KOZILEKS_RETURN,
    CAPABILITY_LOCALIZED_DESTRUCTION,
    CAPABILITY_MARCH_FROM_VELIS_VEL,
    CAPABILITY_MUTATED_CULTIST,
    CAPABILITY_OMO_CREATURE_STATIC,
    CAPABILITY_OMO_LAND_STATIC,
    CAPABILITY_OMO_TRIGGER,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

_MARKER_FIELD = "p2_sa_66_version"

# Verified trusted dependencies from quorune/rules/capability-registry.json
JOLTED_AWAKE_DEPS: tuple[str, ...] = (
    "cost.energy.fixed_resolution_payment",
    "zone.reanimate.fixed_target",
)
KOZILEKS_RETURN_DEPS: tuple[str, ...] = (
    "cost.exile.owned_graveyard_resolution",
    "damage.amount.positive",
    "damage.batch.fixed_set",
    "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
LOCALIZED_DESTRUCTION_DEPS: tuple[str, ...] = (
    "cost.energy.fixed_resolution_payment",
    "permanent.indestructible.ordinary",
)
MARCH_FROM_VELIS_VEL_DEPS: tuple[str, ...] = (
    "combat.attack.haste",
    "continuous.characteristics.all_nonbasic_land_types",
    "continuous.resolution.temporary_creature_copy_set",
)
MUTATED_CULTIST_DEPS: tuple[str, ...] = (
    "casting.cost.next_eligible_spell_reduction",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
OMO_TRIGGER_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.event.normalized_self_attack",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
OMO_LAND_STATIC_DEPS: tuple[str, ...] = (
    "continuous.basic_land_type.add_all_lands",
    "continuous.characteristics.all_nonbasic_land_types",
)
OMO_CREATURE_STATIC_DEPS: tuple[str, ...] = (
    "continuous.characteristics.changeling",
    "continuous.characteristics.cross_zone_all_creature_types",
)

JOLTED_AWAKE_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_JOLTED_AWAKE, *JOLTED_AWAKE_DEPS})
)
KOZILEKS_RETURN_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_KOZILEKS_RETURN, *KOZILEKS_RETURN_DEPS})
)
LOCALIZED_DESTRUCTION_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_LOCALIZED_DESTRUCTION, *LOCALIZED_DESTRUCTION_DEPS})
)
MARCH_FROM_VELIS_VEL_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_MARCH_FROM_VELIS_VEL, *MARCH_FROM_VELIS_VEL_DEPS})
)
MUTATED_CULTIST_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_MUTATED_CULTIST, *MUTATED_CULTIST_DEPS})
)
OMO_TRIGGER_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_OMO_TRIGGER, *OMO_TRIGGER_DEPS})
)
OMO_LAND_STATIC_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_OMO_LAND_STATIC, *OMO_LAND_STATIC_DEPS})
)
OMO_CREATURE_STATIC_CAPS: tuple[str, ...] = tuple(
    sorted({CAPABILITY_OMO_CREATURE_STATIC, *OMO_CREATURE_STATIC_DEPS})
)
OMO_ALL_CAPS: tuple[str, ...] = tuple(
    sorted({*OMO_TRIGGER_CAPS, *OMO_LAND_STATIC_CAPS, *OMO_CREATURE_STATIC_CAPS})
)

_JOLTED_AWAKE_TEXT = (
    "Choose up to one target artifact or creature card in your graveyard. "
    "You get {E}{E} (two energy counters). Then you may pay an amount of {E} "
    "equal to that card's mana value. If you do, return it from your graveyard "
    "to the battlefield."
)
_KOZILEKS_RETURN_TEXT = (
    "Whenever you cast an Eldrazi creature spell with mana value 7 or greater, "
    "you may exile this card from your graveyard. If you do, this card deals 5 "
    "damage to each creature."
)
_LOCALIZED_DESTRUCTION_TEXT = (
    "You get {E} (an energy counter), then you may pay one or more {E}. If you do, "
    "each creature you control with power equal to the amount of {E} paid this way "
    "gains indestructible until end of turn."
)
_MARCH_FROM_VELIS_VEL_TEXT = (
    "Choose a nonbasic land type. Each land you control of that type becomes a copy "
    "of target creature you control until end of turn and gains haste until end of turn."
)
_MUTATED_CULTIST_TEXT = (
    "When you cast this spell, remove all counters from up to one target permanent or "
    "opponent. The next spell you cast this turn costs {1} less to cast for each "
    "counter removed this way."
)
_OMO_TRIGGER_TEXT = (
    "Whenever Omo enters or attacks, put an everything counter on each of up to one "
    "target land and up to one target creature."
)
_OMO_LAND_STATIC_TEXT = (
    "Each land with an everything counter on it is every land type in addition to its "
    "other types."
)
_OMO_CREATURE_STATIC_TEXT = (
    "Each nonland creature with an everything counter on it is every creature type."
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


def _wire_single_node_face(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_text: str,
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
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
            if not node.exact and _node_matches(node, expected_text, material_line_for):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind=kind,
                        active_zone=active_zone,
                        event=event,
                        template_id=template_id,
                        operation=operation,
                        mechanics=mechanics,
                        required_capabilities=required_capabilities,
                        reason=reason,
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


def compile_jolted_awake_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Jolted Awake",
        expected_text=_JOLTED_AWAKE_TEXT,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-66-jolted-awake-v1",
        operation="p2_sa_66_jolted_awake",
        mechanics=("p2-sa-66-energy-pay-mv-reanimate", "cr-118-12", "cr-122-1", "cr-202-3e"),
        required_capabilities=JOLTED_AWAKE_CAPS,
        reason=(
            "Jolted Awake requires up to one target artifact/creature in graveyard, "
            "gain two energy counters, and optional payment equal to target mana value "
            "to return it to the battlefield."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_kozileks_return_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Kozilek's Return",
        expected_text=_KOZILEKS_RETURN_TEXT,
        kind="triggered_ability",
        active_zone="graveyard",
        event="spell.cast",
        template_id="p2-sa-66-kozileks-return-v1",
        operation="p2_sa_66_kozileks_return",
        mechanics=("p2-sa-66-graveyard-eldrazi-exile-sweep", "cr-603-2", "cr-120-3"),
        required_capabilities=KOZILEKS_RETURN_CAPS,
        reason=(
            "Kozilek's Return requires a graveyard trigger on casting an Eldrazi creature "
            "spell with mana value 7 or greater to optionally exile it and deal 5 damage "
            "to each creature."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_localized_destruction_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Localized Destruction",
        expected_text=_LOCALIZED_DESTRUCTION_TEXT,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-66-localized-destruction-v1",
        operation="p2_sa_66_localized_destruction",
        mechanics=("p2-sa-66-energy-power-indestructible", "cr-118-12", "cr-122-1", "cr-702-12b"),
        required_capabilities=LOCALIZED_DESTRUCTION_CAPS,
        reason=(
            "Localized Destruction requires gaining one energy counter and optionally "
            "paying one or more energy to grant indestructible until end of turn to "
            "controlled creatures with power equal to the amount paid."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_march_from_velis_vel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="March from Velis Vel",
        expected_text=_MARCH_FROM_VELIS_VEL_TEXT,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-66-march-from-velis-vel-v1",
        operation="p2_sa_66_march_from_velis_vel",
        mechanics=("p2-sa-66-nonbasic-land-copy-haste", "cr-205-3i", "cr-707-2", "cr-702-10a"),
        required_capabilities=MARCH_FROM_VELIS_VEL_CAPS,
        reason=(
            "March from Velis Vel requires choosing a nonbasic land type so each "
            "controlled land of that type becomes a copy of a target controlled creature "
            "and gains haste until end of turn."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_mutated_cultist_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_node_face(
        faces,
        face_name="Mutated Cultist",
        expected_text=_MUTATED_CULTIST_TEXT,
        kind="triggered_ability",
        active_zone="stack",
        event="spell.cast",
        template_id="p2-sa-66-mutated-cultist-v1",
        operation="p2_sa_66_mutated_cultist",
        mechanics=("p2-sa-66-remove-all-counters-cost-reduction", "cr-122-1", "cr-601-2f"),
        required_capabilities=MUTATED_CULTIST_CAPS,
        reason=(
            "Mutated Cultist requires a cast trigger that removes all counters from up to "
            "one target permanent or opponent and reduces the next spell cast this turn "
            "by {1} for each counter removed."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_omo_queen_of_vesuva_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Omo, Queen of Vesuva":
            updated.append(face)
            continue
        new_nodes: list[OracleNode] = []
        residuals: list[Any] = []
        replaced = False
        for node in face.nodes:
            if not node.exact and _node_matches(node, _OMO_TRIGGER_TEXT, material_line_for):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="triggered_ability",
                        active_zone="battlefield",
                        event="permanent.enter_or_attack",
                        template_id="p2-sa-66-omo-trigger-v1",
                        operation="p2_sa_66_omo_trigger",
                        mechanics=("p2-sa-66-omo-everything-counter", "cr-603-2", "cr-122-1"),
                        required_capabilities=OMO_TRIGGER_CAPS,
                        reason=(
                            "Omo, Queen of Vesuva enters/attacks trigger requires placing "
                            "an everything counter on up to one target land and up to one "
                            "target creature."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            elif not node.exact and _node_matches(
                node, _OMO_LAND_STATIC_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="static_ability",
                        active_zone="battlefield",
                        event=None,
                        template_id="p2-sa-66-omo-land-static-v1",
                        operation="p2_sa_66_omo_land_static",
                        mechanics=("p2-sa-66-omo-all-land-types", "cr-205-3i", "cr-613-1d"),
                        required_capabilities=OMO_LAND_STATIC_CAPS,
                        reason=(
                            "Omo, Queen of Vesuva static ability grants every basic and "
                            "nonbasic land type to lands with everything counters."
                        ),
                        capability_registry=capability_registry,
                        capability_profile=capability_profile,
                    )
                )
                replaced = True
            elif not node.exact and _node_matches(
                node, _OMO_CREATURE_STATIC_TEXT, material_line_for
            ):
                new_nodes.append(
                    _wire_node(
                        face=face,
                        node=node,
                        residuals=residuals,
                        kind="static_ability",
                        active_zone="battlefield",
                        event=None,
                        template_id="p2-sa-66-omo-creature-static-v1",
                        operation="p2_sa_66_omo_creature_static",
                        mechanics=("p2-sa-66-omo-all-creature-types", "cr-205-3m", "cr-613-1d"),
                        required_capabilities=OMO_CREATURE_STATIC_CAPS,
                        reason=(
                            "Omo, Queen of Vesuva static ability grants every creature "
                            "type to nonland creatures with everything counters."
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
        face_names=frozenset({"Jolted Awake"}),
        compile_fn=compile_jolted_awake_faces,
        source="p2_wire_sa_66",
        required_capabilities=JOLTED_AWAKE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Kozilek's Return"}),
        compile_fn=compile_kozileks_return_faces,
        source="p2_wire_sa_66",
        required_capabilities=KOZILEKS_RETURN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Localized Destruction"}),
        compile_fn=compile_localized_destruction_faces,
        source="p2_wire_sa_66",
        required_capabilities=LOCALIZED_DESTRUCTION_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"March from Velis Vel"}),
        compile_fn=compile_march_from_velis_vel_faces,
        source="p2_wire_sa_66",
        required_capabilities=MARCH_FROM_VELIS_VEL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Mutated Cultist"}),
        compile_fn=compile_mutated_cultist_faces,
        source="p2_wire_sa_66",
        required_capabilities=MUTATED_CULTIST_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Omo, Queen of Vesuva"}),
        compile_fn=compile_omo_queen_of_vesuva_faces,
        source="p2_wire_sa_66",
        required_capabilities=OMO_ALL_CAPS,
    ),
)

__all__ = [
    "JOLTED_AWAKE_CAPS",
    "JOLTED_AWAKE_DEPS",
    "KOZILEKS_RETURN_CAPS",
    "KOZILEKS_RETURN_DEPS",
    "LOCALIZED_DESTRUCTION_CAPS",
    "LOCALIZED_DESTRUCTION_DEPS",
    "MARCH_FROM_VELIS_VEL_CAPS",
    "MARCH_FROM_VELIS_VEL_DEPS",
    "MUTATED_CULTIST_CAPS",
    "MUTATED_CULTIST_DEPS",
    "OMO_ALL_CAPS",
    "OMO_CREATURE_STATIC_CAPS",
    "OMO_CREATURE_STATIC_DEPS",
    "OMO_LAND_STATIC_CAPS",
    "OMO_LAND_STATIC_DEPS",
    "OMO_TRIGGER_CAPS",
    "OMO_TRIGGER_DEPS",
    "P2_FACE_HANDLERS",
    "compile_jolted_awake_faces",
    "compile_kozileks_return_faces",
    "compile_localized_destruction_faces",
    "compile_march_from_velis_vel_faces",
    "compile_mutated_cultist_faces",
    "compile_omo_queen_of_vesuva_faces",
]
