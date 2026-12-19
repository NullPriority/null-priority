"""P2 face-handler wiring for the ``p2-b42`` Commander staple batch.

Covers all 7 cards in ``quorune/rules/p2_b42.py``:
- Shared Trauma (front:n1)
- Shield Broker (front:n1)
- Silkguard (front:n1, front:n2)
- Silverquill Lecturer (front:n1)
- Slippery Bogbonder (front:n3; preserves already-exact front:n1:flash and front:n2)
- SOLDIER Military Program (front:n1, front:n2, front:n3)
- Spectacular Showdown (front:n1, front:n2)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

SHARED_TRAUMA_CAPABILITY = "spell.join_forces.each_player_pay_mana_mill_total"
SHIELD_BROKER_CAPABILITY = "trigger.etb.noncommander_shield_counter_control_duration"
SILKGUARD_CAPABILITY = "spell.counters_x.modified_auras_equipment_hexproof_eot"
SILVERQUILL_LECTURER_CAPABILITY = "static.spell_grant.controlled_creatures_demonstrate"
SLIPPERY_BOGBONDER_CAPABILITY = "trigger.etb.hexproof_counter_move_counters_from_controlled"
SOLDIER_MILITARY_PROGRAM_CAPABILITY = "trigger.begin_combat.modal_commander_both_soldier_token_or_buff"
SPECTACULAR_SHOWDOWN_CAPABILITY = "spell.overload.double_strike_counter_then_goad_added"

SHARED_TRAUMA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHARED_TRAUMA_CAPABILITY,
            "zone.mill.fixed",
        }
    )
)

SHIELD_BROKER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHIELD_BROKER_CAPABILITY,
            "continuous.control.fixed_owner_restoration",
            "continuous.control.fixed_resolution",
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SILKGUARD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SILKGUARD_CAPABILITY,
            "counter.producer.fixed_permanent_target_set_effect",
            "target.protection.hexproof_permanent",
        }
    )
)

SILVERQUILL_LECTURER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SILVERQUILL_LECTURER_CAPABILITY,
            "keyword.demonstrate.intrinsic",
            "token.creation.fixed_copy",
            "trigger.placement.apnap",
        }
    )
)

SLIPPERY_BOGBONDER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SLIPPERY_BOGBONDER_CAPABILITY,
            "counter.producer.chosen_movement",
            "counter.producer.fixed_effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SOLDIER_MILITARY_PROGRAM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SOLDIER_MILITARY_PROGRAM_CAPABILITY,
            "choice.modal.commander_cast_both",
            "counter.producer.fixed_permanent_target_set_effect",
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SPECTACULAR_SHOWDOWN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPECTACULAR_SHOWDOWN_CAPABILITY,
            "casting.alternative_cost.overload_fixed_mana",
            "combat.goad.fixed_instruction",
            "counter.producer.fixed_effect",
        }
    )
)

_MARKER_FIELD = "p2_b42_version"

_SHARED_TRAUMA_TEXT = (
    "Join forces — Starting with you, each player may pay any amount of mana. "
    "Each player mills X cards, where X is the total amount of mana paid this way."
)
_SHIELD_BROKER_TEXT = (
    "When this creature enters, put a shield counter on target noncommander creature "
    "you don't control. You gain control of that creature for as long as it has a "
    "shield counter on it. (If it would be dealt damage or destroyed, remove a shield "
    "counter from it instead.)"
)
_SILKGUARD_TEXT_1 = "Put a +1/+1 counter on each of up to X target creatures you control."
_SILKGUARD_TEXT_2 = (
    "Auras, Equipment, and modified creatures you control gain hexproof until end of turn. "
    "(Equipment, Auras you control, and counters are modifications.)"
)
_SILVERQUILL_LECTURER_TEXT = (
    "Creature spells you cast have demonstrate. (Whenever you cast a creature spell, "
    "you may copy it. If you do, choose an opponent to also copy it. Each copy becomes a token.)"
)
_SLIPPERY_BOGBONDER_TEXT = (
    "When this creature enters, put a hexproof counter on target creature. "
    "Then move any number of counters from among creatures you control onto that creature."
)
_SOLDIER_TEXT_1 = (
    "At the beginning of combat on your turn, choose one. "
    "If you control a commander, you may choose both instead."
)
_SOLDIER_TEXT_2 = "• Create a 1/1 white Soldier creature token."
_SOLDIER_TEXT_3 = "• Put a +1/+1 counter on each of up to two Soldiers you control."
_SPECTACULAR_TEXT_1 = (
    "Put a double strike counter on target creature, then goad each creature that had a "
    "double strike counter put on it this way. (Until your next turn, those creatures "
    "attack each combat if able and attack a player other than you if able.)"
)
_SPECTACULAR_TEXT_2 = (
    'Overload {4}{R}{R}{R} (You may cast this spell for its overload cost. '
    'If you do, change "target" in its text to "each.")'
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _matches_line(material_line_for: Any, actual: str, expected: str) -> bool:
    return _norm_text(material_line_for(actual)) == _norm_text(material_line_for(expected))


def _wired_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    kind: str,
    event: str,
    active_zone: str,
    template_id: str,
    operation: str,
    mechanics: tuple[str, ...],
    required_capabilities: tuple[str, ...],
    reason: str,
    capability_registry: Any,
    capability_profile: str,
    target_schema: dict[str, Any] | None = None,
    event_condition: dict[str, Any] | None = None,
    effect_extra: dict[str, Any] | None = None,
) -> OracleNode:
    effect_payload: dict[str, Any] = {"op": operation, _MARKER_FIELD: 1}
    if effect_extra:
        effect_payload.update(effect_extra)
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        template_id=template_id,
        effects=(effect_payload,),
        capability_deps=required_capabilities,
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
        target_schema=target_schema,
        event_condition=event_condition,
        preserve_fields=frozenset({"cost", "target_schema", "event_condition"}),
        matcher=lambda _n, _mlf: True,
    )
    existing_ids = {r.residual_id for r in residuals}
    sentinel = OracleNode(
        node_id="__preserve__",
        kind="keyword",
        text="",
        span=node.span,
        active_zone=node.active_zone,
        event=None,
        lowerable=False,
        exact=True,
        residual_ids=tuple(sorted(existing_ids)),
    )
    target = node if not (node.exact and not node.residual_ids) else OracleNode(
        node_id=node.node_id,
        kind=node.kind,
        text=node.text,
        span=node.span,
        active_zone=node.active_zone,
        event=node.event,
        lowerable=node.lowerable,
        exact=False,
        cost=node.cost,
        target_schema=node.target_schema,
        event_condition=node.event_condition,
        residual_ids=node.residual_ids,
    )
    temp_face = OracleFaceIR(
        face_id=face.face_id,
        face_name=face.face_name,
        oracle_text=face.oracle_text,
        nodes=(target, sentinel),
        residuals=tuple(residuals),
    )
    rewritten = rewrite_residual_nodes(
        (temp_face,),
        face_name=face.face_name,
        node_specs=(spec,),
        material_line_for=lambda t: t,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )[0]
    for res in rewritten.residuals:
        if res.residual_id not in existing_ids:
            residuals.append(res)
    return rewritten.nodes[0]


def _compile_shared_trauma(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Shared Trauma" or len(nodes) != 1:
            updated.append(face)
            continue
        if not _matches_line(material_line_for, nodes[0].text, _SHARED_TRAUMA_TEXT):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolves",
            active_zone="stack",
            template_id="p2-b42-shared-trauma-v1",
            operation="shared_trauma_join_forces_mill",
            mechanics=(
                "p2-b42-shared-trauma",
                "cr-101-4-apnap-order",
                "cr-701-13-mill",
            ),
            required_capabilities=SHARED_TRAUMA_CAPS,
            reason=(
                "Shared Trauma requires join forces mana payment in seating order "
                "followed by each player milling the total mana paid."
            ),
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


def _compile_shield_broker(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Shield Broker" or len(nodes) != 1:
            updated.append(face)
            continue
        if not _matches_line(material_line_for, nodes[0].text, _SHIELD_BROKER_TEXT):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-b42-shield-broker-v1",
            operation="shield_broker_etb_control",
            mechanics=(
                "p2-b42-shield-broker",
                "cr-122-1c-shield-counter",
                "cr-603-handling-triggered-abilities",
                "cr-613-1b-control-changing-effects",
            ),
            required_capabilities=SHIELD_BROKER_CAPS,
            reason=(
                "Shield Broker requires a shield counter ETB trigger with continuous control "
                "lasting for as long as the target noncommander creature has a shield counter."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            target_schema={
                "zone": "battlefield",
                "types": ["creature"],
                "noncommander": True,
                "not_controller": "self",
                "count": 1,
            },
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


def _compile_silkguard(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Silkguard" or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            not _matches_line(material_line_for, nodes[0].text, _SILKGUARD_TEXT_1)
            or not _matches_line(material_line_for, nodes[1].text, _SILKGUARD_TEXT_2)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolves",
            active_zone="stack",
            template_id="p2-b42-silkguard-counters-v1",
            operation="silkguard_plus_one_counters",
            mechanics=(
                "p2-b42-silkguard",
                "cr-107-3a-x-value",
                "cr-608-2-resolving-spells",
            ),
            required_capabilities=SILKGUARD_CAPS,
            reason=(
                "Silkguard requires putting +1/+1 counters on up to X target creatures "
                "you control before evaluating modified creatures."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            target_schema={
                "zone": "battlefield",
                "types": ["creature"],
                "controller": "self",
                "up_to_x": True,
            },
        )
        n2 = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolves",
            active_zone="stack",
            template_id="p2-b42-silkguard-hexproof-v1",
            operation="silkguard_modified_hexproof",
            mechanics=(
                "p2-b42-silkguard",
                "cr-700-9-modified",
                "cr-702-11b-hexproof",
            ),
            required_capabilities=SILKGUARD_CAPS,
            reason=(
                "Silkguard requires granting hexproof until end of turn to Auras, "
                "Equipment, and modified creatures you control."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_silverquill_lecturer(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Silverquill Lecturer" or len(nodes) != 1:
            updated.append(face)
            continue
        if not _matches_line(material_line_for, nodes[0].text, _SILVERQUILL_LECTURER_TEXT):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="static_ability",
            event="static.continuous",
            active_zone="battlefield",
            template_id="p2-b42-silverquill-lecturer-v1",
            operation="silverquill_lecturer_grant_demonstrate",
            mechanics=(
                "p2-b42-silverquill-lecturer",
                "cr-613-1f-ability-grants",
                "cr-702-144a-demonstrate",
            ),
            required_capabilities=SILVERQUILL_LECTURER_CAPS,
            reason=(
                "Silverquill Lecturer requires granting demonstrate to creature spells "
                "you cast with token-copy resolution order."
            ),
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


def _compile_slippery_bogbonder(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Slippery Bogbonder" or len(nodes) != 3:
            updated.append(face)
            continue
        if nodes[0].residual_ids or nodes[1].residual_ids:
            updated.append(face)
            continue
        if not _matches_line(material_line_for, nodes[2].text, _SLIPPERY_BOGBONDER_TEXT):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n3 = _wired_node(
            face=face,
            node=nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-b42-slippery-bogbonder-etb-v1",
            operation="slippery_bogbonder_hexproof_and_move_counters",
            mechanics=(
                "p2-b42-slippery-bogbonder",
                "cr-122-1b-keyword-counter",
                "cr-122-5-move-counters",
                "cr-603-handling-triggered-abilities",
            ),
            required_capabilities=SLIPPERY_BOGBONDER_CAPS,
            reason=(
                "Slippery Bogbonder requires putting a hexproof counter on target creature "
                "and moving any number of counters from other creatures you control onto it."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            target_schema={
                "zone": "battlefield",
                "types": ["creature"],
                "count": 1,
            },
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_soldier_military_program(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "SOLDIER Military Program" or len(nodes) != 3:
            updated.append(face)
            continue
        if (
            not _matches_line(material_line_for, nodes[0].text, _SOLDIER_TEXT_1)
            or not _matches_line(material_line_for, nodes[1].text, _SOLDIER_TEXT_2)
            or not _matches_line(material_line_for, nodes[2].text, _SOLDIER_TEXT_3)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="step.beginning_of_combat",
            active_zone="battlefield",
            template_id="p2-b42-soldier-military-program-v1",
            operation="soldier_military_program_modal_trigger",
            mechanics=(
                "p2-b42-soldier-military-program",
                "cr-507-beginning-of-combat",
                "cr-700-2-modal-abilities",
                "cr-903-3-commander",
            ),
            required_capabilities=SOLDIER_MILITARY_PROGRAM_CAPS,
            reason=(
                "SOLDIER Military Program requires a beginning-of-combat modal trigger "
                "allowing both modes while you control a commander."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            event_condition={"field": "active_seat", "op": "eq", "value": "$controller"},
        )
        n2 = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="triggered_ability",
            event="step.beginning_of_combat",
            active_zone="battlefield",
            template_id="p2-b42-soldier-military-program-mode-token-v1",
            operation="soldier_military_program_create_token",
            mechanics=(
                "p2-b42-soldier-military-program",
                "cr-700-2-modal-abilities",
            ),
            required_capabilities=SOLDIER_MILITARY_PROGRAM_CAPS,
            reason="SOLDIER Military Program mode 1 creates a 1/1 white Soldier token.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            effect_extra={"mode_index": 0},
        )
        n3 = _wired_node(
            face=face,
            node=nodes[2],
            residuals=residuals,
            kind="triggered_ability",
            event="step.beginning_of_combat",
            active_zone="battlefield",
            template_id="p2-b42-soldier-military-program-mode-buff-v1",
            operation="soldier_military_program_buff_soldiers",
            mechanics=(
                "p2-b42-soldier-military-program",
                "cr-700-2-modal-abilities",
            ),
            required_capabilities=SOLDIER_MILITARY_PROGRAM_CAPS,
            reason="SOLDIER Military Program mode 2 buffs up to two Soldiers you control.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            effect_extra={"mode_index": 1},
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2, n3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def _compile_spectacular_showdown(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != "Spectacular Showdown" or len(nodes) != 2:
            updated.append(face)
            continue
        if (
            not _matches_line(material_line_for, nodes[0].text, _SPECTACULAR_TEXT_1)
            or not _matches_line(material_line_for, nodes[1].text, _SPECTACULAR_TEXT_2)
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        n1 = _wired_node(
            face=face,
            node=nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolves",
            active_zone="stack",
            template_id="p2-b42-spectacular-showdown-effect-v1",
            operation="spectacular_showdown_counter_and_goad",
            mechanics=(
                "p2-b42-spectacular-showdown",
                "cr-122-1b-keyword-counter",
                "cr-701-38a-goad",
            ),
            required_capabilities=SPECTACULAR_SHOWDOWN_CAPS,
            reason=(
                "Spectacular Showdown requires placing a double strike counter and goading "
                "each creature that actually received one."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        n2 = _wired_node(
            face=face,
            node=nodes[1],
            residuals=residuals,
            kind="spell_ability",
            event="spell.resolves",
            active_zone="stack",
            template_id="p2-b42-spectacular-showdown-overload-v1",
            operation="spectacular_showdown_overload",
            mechanics=(
                "p2-b42-spectacular-showdown",
                "cr-702-96a-overload",
            ),
            required_capabilities=SPECTACULAR_SHOWDOWN_CAPS,
            reason=(
                "Spectacular Showdown requires overload alternative cost {4}{R}{R}{R} "
                "replacing 'target' with 'each'."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Shared Trauma"}),
        compile_fn=_compile_shared_trauma,
        source="p2_wire_b42",
        required_capabilities=SHARED_TRAUMA_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Shield Broker"}),
        compile_fn=_compile_shield_broker,
        source="p2_wire_b42",
        required_capabilities=SHIELD_BROKER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Silkguard"}),
        compile_fn=_compile_silkguard,
        source="p2_wire_b42",
        required_capabilities=SILKGUARD_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Silverquill Lecturer"}),
        compile_fn=_compile_silverquill_lecturer,
        source="p2_wire_b42",
        required_capabilities=SILVERQUILL_LECTURER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Slippery Bogbonder"}),
        compile_fn=_compile_slippery_bogbonder,
        source="p2_wire_b42",
        required_capabilities=SLIPPERY_BOGBONDER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"SOLDIER Military Program"}),
        compile_fn=_compile_soldier_military_program,
        source="p2_wire_b42",
        required_capabilities=SOLDIER_MILITARY_PROGRAM_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Spectacular Showdown"}),
        compile_fn=_compile_spectacular_showdown,
        source="p2_wire_b42",
        required_capabilities=SPECTACULAR_SHOWDOWN_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "SHARED_TRAUMA_CAPABILITY",
    "SHARED_TRAUMA_CAPS",
    "SHIELD_BROKER_CAPABILITY",
    "SHIELD_BROKER_CAPS",
    "SILKGUARD_CAPABILITY",
    "SILKGUARD_CAPS",
    "SILVERQUILL_LECTURER_CAPABILITY",
    "SILVERQUILL_LECTURER_CAPS",
    "SLIPPERY_BOGBONDER_CAPABILITY",
    "SLIPPERY_BOGBONDER_CAPS",
    "SOLDIER_MILITARY_PROGRAM_CAPABILITY",
    "SOLDIER_MILITARY_PROGRAM_CAPS",
    "SPECTACULAR_SHOWDOWN_CAPABILITY",
    "SPECTACULAR_SHOWDOWN_CAPS",
]
