"""Compiler auto-discovery wiring for Stage A ``sa-44`` (6 newest Commander precon cards).

Wires the residual faces/nodes under fail-closed ``explicit_capabilities_gate`` while
leaving every already-exact node untouched:
- Lux Artillery: nodes 0 and 1 (artifact creature sunburst cast trigger; end-step >= 30 counters deal 10).
- Moxite Refinery: nodes 0, 1, and 2 (sorcery-speed remove-X modal charge / +1/+1 counter ability).
- Planetary Annihilation: node 0 (each player keeps 6 lands and sacrifices rest; 6 damage to each creature).
- Solar Array: node 0 (tap for any color mana; next artifact spell this turn gains sunburst).
- Soul of Windgrace: node 0 ONLY (ETB/attack optional land from graveyard tapped). Nodes 1-3 untouched.
- Tekuthal, Inquiry Dominus: nodes 1 and 2 ONLY (proliferate twice; {1}{U/P}{U/P} remove 3 -> indestructible counter). Node 0 (Flying) untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_sa_44 import (
    LUX_ARTILLERY_CAPABILITY,
    LUX_ARTILLERY_DEPS,
    LUX_ARTILLERY_NAME,
    MOXITE_REFINERY_CAPABILITY,
    MOXITE_REFINERY_DEPS,
    MOXITE_REFINERY_NAME,
    PLANETARY_ANNIHILATION_CAPABILITY,
    PLANETARY_ANNIHILATION_DEPS,
    PLANETARY_ANNIHILATION_NAME,
    SOLAR_ARRAY_CAPABILITY,
    SOLAR_ARRAY_DEPS,
    SOLAR_ARRAY_NAME,
    SOUL_OF_WINDGRACE_CAPABILITY,
    SOUL_OF_WINDGRACE_DEPS,
    SOUL_OF_WINDGRACE_NAME,
    TEKUTHAL_CAPABILITY,
    TEKUTHAL_DEPS,
    TEKUTHAL_NAME,
    WIRED_CAPABILITIES,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

MARKER_FIELD = "p2_sa_44_version"

_LUX_NODE0 = (
    "Whenever you cast an artifact creature spell, it gains sunburst."
)
_LUX_NODE1 = (
    "At the beginning of your end step, if there are thirty or more counters among artifacts "
    "and creatures you control, this artifact deals 10 damage to each opponent."
)

_MOXITE_NODE0 = (
    "{2}, {T}, Remove X counters from an artifact or creature you control: Choose one. "
    "Activate only as a sorcery."
)
_MOXITE_NODE1 = "• Put X charge counters on target artifact."
_MOXITE_NODE2 = "• Put X +1/+1 counters on target creature."

_PLANETARY_NODE0 = (
    "Each player chooses six lands they control, then sacrifices the rest. "
    "Planetary Annihilation deals 6 damage to each creature."
)

_SOLAR_NODE0 = (
    "{T}: Add one mana of any color. When you next cast an artifact spell this turn, "
    "that spell gains sunburst."
)

_SOUL_NODE0 = (
    "Whenever Soul of Windgrace enters or attacks, you may put a land card from a graveyard "
    "onto the battlefield tapped under your control."
)

_TEKUTHAL_NODE1 = "If you would proliferate, proliferate twice instead."
_TEKUTHAL_NODE2 = (
    "{1}{U/P}{U/P}, Remove three counters from among other artifacts, creatures, and planeswalkers "
    "you control: Put an indestructible counter on Tekuthal."
)


def _norm(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).split()).casefold()


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    residuals: list[Any],
    capability_registry: Any,
    capability_profile: str,
    dependencies: tuple[str, ...],
    template_id: str,
    event: str,
    event_condition: dict[str, Any] | None,
    effect: dict[str, Any],
    mechanics: tuple[str, ...],
    reason: str,
    kind: str | None = None,
    active_zone: str | None = None,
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
    return OracleNode(
        node_id=node.node_id,
        kind=node.kind if kind is None else kind,
        text=text,
        span=span,
        active_zone=node.active_zone if active_zone is None else active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=(effect,),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_lux_artillery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != LUX_ARTILLERY_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm(material_line_for, nodes[0].text) != _norm(material_line_for, _LUX_NODE0)
            or _norm(material_line_for, nodes[1].text) != _norm(material_line_for, _LUX_NODE1)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=LUX_ARTILLERY_DEPS,
            template_id="lux-artillery-artifact-creature-sunburst-trigger-v1",
            event="spell.cast",
            event_condition={"controller": "$source.controller", "spell_types": ["artifact", "creature"]},
            effect={"op": "grant_sunburst_to_spell", MARKER_FIELD: 1},
            mechanics=("sunburst", "cr-603-handling-triggered-abilities", "cr-702-44-sunburst"),
            reason="Lux Artillery requires artifact-creature cast sunburst grant trigger.",
            active_zone="battlefield",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=LUX_ARTILLERY_DEPS,
            template_id="lux-artillery-end-step-thirty-counters-damage-v1",
            event="step.end.begin",
            event_condition={"controller": "$source.controller", "min_counters": 30},
            effect={"op": "deal_damage_each_opponent", "amount": 10, MARKER_FIELD: 1},
            mechanics=("intervening-if", "cr-603-4-intervening-if", "cr-120-damage"),
            reason="Lux Artillery requires intervening-if end-step 30-counter 10-damage trigger.",
            active_zone="battlefield",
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


def compile_moxite_refinery_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != MOXITE_REFINERY_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            _norm(material_line_for, nodes[0].text) != _norm(material_line_for, _MOXITE_NODE0)
            or _norm(material_line_for, nodes[1].text) != _norm(material_line_for, _MOXITE_NODE1)
            or _norm(material_line_for, nodes[2].text) != _norm(material_line_for, _MOXITE_NODE2)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=MOXITE_REFINERY_DEPS,
            template_id="moxite-refinery-remove-x-modal-header-v1",
            event="activate",
            event_condition={"timing": "sorcery", "cost_remove_x_counters": True},
            effect={"op": "moxite_refinery_choose_one", MARKER_FIELD: 1},
            mechanics=("modal-activated-ability", "cr-307-5-sorcery-timing", "cr-700-2-modal"),
            reason="Moxite Refinery requires sorcery-speed remove-X-counters modal activation.",
            active_zone="battlefield",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=MOXITE_REFINERY_DEPS,
            template_id="moxite-refinery-mode-charge-counters-v1",
            event="activate",
            event_condition={"mode": "charge"},
            effect={"op": "put_x_charge_counters_target_artifact", MARKER_FIELD: 1},
            mechanics=("modal-mode", "charge-counters", "cr-122-counters"),
            reason="Moxite Refinery mode 1 puts X charge counters on target artifact.",
            kind="activated_ability",
            active_zone="battlefield",
        )
        n2 = _wire_node(
            face,
            nodes[2],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=MOXITE_REFINERY_DEPS,
            template_id="moxite-refinery-mode-plus-one-counters-v1",
            event="activate",
            event_condition={"mode": "plus_one"},
            effect={"op": "put_x_plus_one_counters_target_creature", MARKER_FIELD: 1},
            mechanics=("modal-mode", "plus-one-counters", "cr-122-counters"),
            reason="Moxite Refinery mode 2 puts X +1/+1 counters on target creature.",
            kind="activated_ability",
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_planetary_annihilation_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != PLANETARY_ANNIHILATION_NAME or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for, nodes[0].text) != _norm(material_line_for, _PLANETARY_NODE0):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=PLANETARY_ANNIHILATION_DEPS,
            template_id="planetary-annihilation-keep-six-lands-damage-v1",
            event="resolve",
            event_condition=None,
            effect={"op": "each_player_keep_six_lands_sacrifice_rest_and_deal_6_each_creature", MARKER_FIELD: 1},
            mechanics=("apnap-choice-sacrifice", "cr-101-4-apnap", "cr-701-21-sacrifice", "cr-120-damage"),
            reason="Planetary Annihilation requires each-player keep-6-lands sacrifice and 6 damage to each creature.",
            active_zone="stack",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_solar_array_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != SOLAR_ARRAY_NAME or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm(material_line_for, nodes[0].text) != _norm(material_line_for, _SOLAR_NODE0):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=SOLAR_ARRAY_DEPS,
            template_id="solar-array-mana-next-artifact-sunburst-v1",
            event="activate",
            event_condition={"cost_tap": True},
            effect={"op": "add_any_color_and_grant_next_artifact_sunburst", MARKER_FIELD: 1},
            mechanics=("mana-ability", "delayed-trigger", "sunburst", "cr-605-mana-abilities", "cr-702-44-sunburst"),
            reason="Solar Array requires any-color mana ability with next-artifact-spell sunburst grant.",
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_soul_of_windgrace_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != SOUL_OF_WINDGRACE_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        if _norm(material_line_for, nodes[0].text) != _norm(material_line_for, _SOUL_NODE0):
            updated.append(face)
            continue
        # Leave already-exact nodes 1, 2, 3 untouched.
        if nodes[1].residual_ids or nodes[2].residual_ids or nodes[3].residual_ids:
            updated.append(face)
            continue
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=SOUL_OF_WINDGRACE_DEPS,
            template_id="soul-of-windgrace-etb-or-attack-land-return-v1",
            event="permanent.enter_or_attack",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            effect={"op": "optional_graveyard_land_to_battlefield_tapped", MARKER_FIELD: 1},
            mechanics=("etb-or-attack-trigger", "cr-603-6a-enters", "cr-508-4-enters-attacking"),
            reason="Soul of Windgrace requires ETB-or-attack optional land return from any graveyard tapped.",
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, nodes[1], nodes[2], nodes[3]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_tekuthal_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != TEKUTHAL_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        # Leave already-exact node 0 (Flying) untouched.
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        if (
            _norm(material_line_for, nodes[1].text) != _norm(material_line_for, _TEKUTHAL_NODE1)
            or _norm(material_line_for, nodes[2].text) != _norm(material_line_for, _TEKUTHAL_NODE2)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=TEKUTHAL_DEPS,
            template_id="tekuthal-proliferate-twice-replacement-v1",
            event="replace",
            event_condition={"action": "proliferate", "player": "$source.controller"},
            effect={"op": "proliferate_multiplier", "multiplier": 2, MARKER_FIELD: 1},
            mechanics=("proliferate-replacement", "cr-614-5-replacement-once", "cr-701-34-proliferate"),
            reason="Tekuthal requires proliferate-twice replacement effect.",
            active_zone="battlefield",
        )
        n2 = _wire_node(
            face,
            nodes[2],
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependencies=TEKUTHAL_DEPS,
            template_id="tekuthal-phyrexian-remove-three-indestructible-v1",
            event="activate",
            event_condition={"cost_phyrexian_blue": 2, "cost_remove_three_counters_other_acpw": True},
            effect={"op": "put_indestructible_counter_self", MARKER_FIELD: 1},
            mechanics=("phyrexian-mana", "indestructible-counter", "cr-107-4f-phyrexian", "cr-122-1b-keyword-counter"),
            reason="Tekuthal requires {1}{U/P}{U/P} + remove 3 other counters -> indestructible counter activation.",
            active_zone="battlefield",
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({LUX_ARTILLERY_NAME}),
        compile_fn=compile_lux_artillery_faces,
        source="p2_wire_sa_44",
        required_capabilities=(LUX_ARTILLERY_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({MOXITE_REFINERY_NAME}),
        compile_fn=compile_moxite_refinery_faces,
        source="p2_wire_sa_44",
        required_capabilities=(MOXITE_REFINERY_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({PLANETARY_ANNIHILATION_NAME}),
        compile_fn=compile_planetary_annihilation_faces,
        source="p2_wire_sa_44",
        required_capabilities=(PLANETARY_ANNIHILATION_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({SOLAR_ARRAY_NAME}),
        compile_fn=compile_solar_array_faces,
        source="p2_wire_sa_44",
        required_capabilities=(SOLAR_ARRAY_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({SOUL_OF_WINDGRACE_NAME}),
        compile_fn=compile_soul_of_windgrace_faces,
        source="p2_wire_sa_44",
        required_capabilities=(SOUL_OF_WINDGRACE_CAPABILITY,),
    ),
    P2FaceHandler(
        face_names=frozenset({TEKUTHAL_NAME}),
        compile_fn=compile_tekuthal_faces,
        source="p2_wire_sa_44",
        required_capabilities=(TEKUTHAL_CAPABILITY,),
    ),
)

__all__ = [
    "MARKER_FIELD",
    "P2_FACE_HANDLERS",
    "WIRED_CAPABILITIES",
    "compile_lux_artillery_faces",
    "compile_moxite_refinery_faces",
    "compile_planetary_annihilation_faces",
    "compile_solar_array_faces",
    "compile_soul_of_windgrace_faces",
    "compile_tekuthal_faces",
]
