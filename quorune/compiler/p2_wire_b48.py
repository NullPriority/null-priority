"""P2 face-handler wiring for the ``p2-b48`` family.

Covers the 6 cards with baseline compiler residuals in ``quorune/rules/p2_b48.py``:
- Wreck and Rebuild (front:n1, front:n2, front:n3; preserves exact front:n4 Flashback)
- Xyris, the Writhing Storm (front:n2, front:n3; preserves exact front:n1 Flying)
- Yuffie, Materia Hunter (front:n2; preserves exact front:n1 Ninjutsu)
- Yuna, Grand Summoner (front:n1, front:n2)
- Zimone's Hypothesis (front:n1)
- Prison Term (front:n3; preserves exact front:n1 Enchant creature & front:n2 static lock)

``Court Hussar`` is already ``status="exact"`` (all 3 nodes) under the default compiler
and capability registry and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

WRECK_AND_REBUILD_CAPABILITY = (
    "spell.modal.destroy_artifact_enchantment_or_mill_five_return_land"
)
XYRIS_EXTRA_DRAW_CAPABILITY = "trigger.opponent_draw.extra_snake_token"
XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY = "trigger.combat_damage.mutual_draw_damage"
YUFFIE_ETB_CAPABILITY = "trigger.etb.steal_noncreature_artifact_optional_equip"
YUNA_GRAND_SUMMON_CAPABILITY = (
    "mana.activated.any_color_next_creature_two_counters"
)
YUNA_DEATH_TRANSFER_CAPABILITY = "trigger.death.transfer_all_counters_as_plus_one"
ZIMONES_HYPOTHESIS_CAPABILITY = "spell.bounce.optional_counter_then_power_parity"
PRISON_TERM_ETB_MOVE_CAPABILITY = "trigger.etb.opponent_creature_optional_aura_move"

WRECK_AND_REBUILD_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            WRECK_AND_REBUILD_CAPABILITY,
            "casting.flashback.fixed_mana",
            "permanent.destroy.effect",
            "zone.return.own_graveyard_tapped_land_choice",
        }
    )
)

XYRIS_EXTRA_DRAW_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            XYRIS_EXTRA_DRAW_CAPABILITY,
            "token.creation.fixed_definition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

XYRIS_COMBAT_DAMAGE_DRAW_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        }
    )
)

YUFFIE_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            YUFFIE_ETB_CAPABILITY,
            "attachment.action.optional_equipment_set",
            "continuous.control.fixed_resolution",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

YUNA_GRAND_SUMMON_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            YUNA_GRAND_SUMMON_CAPABILITY,
            "counter.producer.fixed_effect",
            "mana.activated.fixed_output",
        }
    )
)

YUNA_DEATH_TRANSFER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            YUNA_DEATH_TRANSFER_CAPABILITY,
            "counter.producer.departure_snapshot_transfer",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

ZIMONES_HYPOTHESIS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            ZIMONES_HYPOTHESIS_CAPABILITY,
            "counter.producer.fixed_effect",
            "zone.move.private_hand_collection",
        }
    )
)

PRISON_TERM_ETB_MOVE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PRISON_TERM_ETB_MOVE_CAPABILITY,
            "attachment.action.optional_entry_aura_reattachment",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_b48_version"

_WRECK_N1 = "Choose one —"
_WRECK_N2 = "• Destroy target artifact or enchantment."
_WRECK_N3 = "• Mill five cards, then you may put a land card from your graveyard onto the battlefield tapped."
_XYRIS_N2 = (
    "Whenever an opponent draws a card except the first one they draw in each of their draw steps, "
    "create a 1/1 green Snake creature token."
)
_XYRIS_N3 = (
    "Whenever Xyris deals combat damage to a player, you and that player each draw that many cards."
)
_YUFFIE_N2 = (
    "When Yuffie enters, gain control of target noncreature artifact for as long as you control "
    "Yuffie. Then you may attach an Equipment you control to Yuffie."
)
_YUNA_N1 = (
    "Grand Summon — {T}: Add one mana of any color. When you next cast a creature spell this turn, "
    "that creature enters with two additional +1/+1 counters on it."
)
_YUNA_N2 = (
    "Whenever another permanent you control is put into a graveyard from the battlefield, if it had "
    "one or more counters on it, you may put that number of +1/+1 counters on target creature."
)
_ZIMONE_N1 = (
    "You may put a +1/+1 counter on a creature. Then choose odd or even. Return each creature with "
    "power of the chosen quality to its owner's hand. (Zero is even.)"
)
_PRISON_TERM_N3 = (
    "Whenever a creature an opponent controls enters, you may attach this Aura to that creature."
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _node_matches_text(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _drop_residuals_for_nodes(
    face: OracleFaceIR,
    replaced_node_ids: set[str],
) -> list[Any]:
    replaced_res_ids = {
        rid
        for node in face.nodes
        if node.node_id in replaced_node_ids
        for rid in node.residual_ids
    }
    replaced_spans = {
        (node.span.start, node.span.end, node.span.line)
        for node in face.nodes
        if node.node_id in replaced_node_ids
    }
    kept: list[Any] = []
    for res in face.residuals:
        span_key = (res.span.start, res.span.end, res.span.line)
        if res.residual_id in replaced_res_ids or span_key in replaced_spans:
            continue
        kept.append(res)
    return kept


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
    cost: dict[str, Any] | None = None,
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
        cost=cost,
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


def compile_wreck_and_rebuild_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Wreck and Rebuild's modal spell clauses while preserving exact Flashback."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Wreck and Rebuild" or len(face.nodes) != 4:
            updated.append(face)
            continue
        n1, n2, n3, n4 = face.nodes
        if not (
            _node_matches_text(n1, _WRECK_N1, material_line_for)
            and _node_matches_text(n2, _WRECK_N2, material_line_for)
            and _node_matches_text(n3, _WRECK_N3, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n1.node_id, n2.node_id, n3.node_id})
        w1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b48-wreck-and-rebuild-modal-header-v1",
            operation="p2_b48_wreck_and_rebuild_choose_one",
            mechanics=("p2-b48-modal-spell", "cr-700-2-modal-spells"),
            required_capabilities=WRECK_AND_REBUILD_CAPS,
            reason="Wreck and Rebuild modal header requires trusted p2-b48 modal capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b48-wreck-and-rebuild-destroy-mode-v1",
            operation="p2_b48_wreck_and_rebuild_destroy",
            mechanics=("p2-b48-modal-spell", "cr-701-7-destroy"),
            required_capabilities=WRECK_AND_REBUILD_CAPS,
            reason="Wreck and Rebuild destroy mode requires trusted p2-b48 modal capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w3 = _wired_node(
            face=face,
            node=n3,
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b48-wreck-and-rebuild-mill-land-mode-v1",
            operation="p2_b48_wreck_and_rebuild_mill_return_land",
            mechanics=("p2-b48-modal-spell", "cr-701-13-mill", "cr-608-2-resolution"),
            required_capabilities=WRECK_AND_REBUILD_CAPS,
            reason="Wreck and Rebuild mill/land mode requires trusted p2-b48 modal capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w1, w2, w3, n4),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_xyris_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Xyris's draw-Snake and combat-damage mutual draw triggers; preserve exact Flying."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Xyris, the Writhing Storm" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n1, n2, n3 = face.nodes
        if not (
            _node_matches_text(n2, _XYRIS_N2, material_line_for)
            and _node_matches_text(n3, _XYRIS_N3, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n2.node_id, n3.node_id})
        w2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="player.draws_card",
            active_zone="battlefield",
            template_id="p2-b48-xyris-extra-draw-snake-v1",
            operation="p2_b48_xyris_extra_draw_snake",
            mechanics=("p2-b48-extra-draw-token", "cr-121-draw-card", "cr-111-tokens"),
            required_capabilities=XYRIS_EXTRA_DRAW_CAPS,
            reason="Xyris extra-draw Snake trigger requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w3 = _wired_node(
            face=face,
            node=n3,
            residuals=residuals,
            kind="triggered_ability",
            event="source.deals_combat_damage_to_player",
            active_zone="battlefield",
            template_id="p2-b48-xyris-combat-damage-draw-v1",
            operation="p2_b48_xyris_combat_damage_draw",
            mechanics=("p2-b48-combat-damage-mutual-draw", "cr-704-5b-empty-library-draw", "cr-121-draw-card"),
            required_capabilities=XYRIS_COMBAT_DAMAGE_DRAW_CAPS,
            reason="Xyris combat-damage mutual draw trigger requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, w2, w3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_yuffie_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Yuffie's ETB artifact theft + optional Equipment attach; preserve exact Ninjutsu."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Yuffie, Materia Hunter" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not _node_matches_text(n2, _YUFFIE_N2, material_line_for):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n2.node_id})
        w2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="source.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-b48-yuffie-etb-steal-equip-v1",
            operation="p2_b48_yuffie_etb_steal_equip",
            mechanics=("p2-b48-control-steal-equip", "cr-613-1b-layer-2-control", "cr-301-5-equipment"),
            required_capabilities=YUFFIE_ETB_CAPS,
            reason="Yuffie ETB artifact theft + optional attach requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_yuna_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Yuna's Grand Summon mana ability and counter-transfer death trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Yuna, Grand Summoner" or len(face.nodes) != 2:
            updated.append(face)
            continue
        n1, n2 = face.nodes
        if not (
            _node_matches_text(n1, _YUNA_N1, material_line_for)
            and _node_matches_text(n2, _YUNA_N2, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n1.node_id, n2.node_id})
        w1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="mana_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-b48-yuna-grand-summon-mana-v1",
            operation="p2_b48_yuna_grand_summon",
            mechanics=("p2-b48-grand-summon-mana", "cr-605-mana-abilities", "cr-603-7-delayed-triggered-abilities"),
            required_capabilities=YUNA_GRAND_SUMMON_CAPS,
            reason="Yuna Grand Summon mana ability requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        w2 = _wired_node(
            face=face,
            node=n2,
            residuals=residuals,
            kind="triggered_ability",
            event="permanent.dies",
            active_zone="battlefield",
            template_id="p2-b48-yuna-death-counter-transfer-v1",
            operation="p2_b48_yuna_death_counter_transfer",
            mechanics=("p2-b48-death-counter-transfer", "cr-603-10a-leaves-battlefield", "cr-122-counters"),
            required_capabilities=YUNA_DEATH_TRANSFER_CAPS,
            reason="Yuna death counter-transfer trigger requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w1, w2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_zimones_hypothesis_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Zimone's Hypothesis non-targeting counter + parity bounce."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Zimone's Hypothesis" or len(face.nodes) != 1:
            updated.append(face)
            continue
        n1 = face.nodes[0]
        if not _node_matches_text(n1, _ZIMONE_N1, material_line_for):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n1.node_id})
        w1 = _wired_node(
            face=face,
            node=n1,
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b48-zimones-hypothesis-parity-bounce-v1",
            operation="p2_b48_zimones_hypothesis_resolve",
            mechanics=("p2-b48-parity-bounce", "cr-608-2d-choice-on-resolution", "cr-107-1c-zero-even"),
            required_capabilities=ZIMONES_HYPOTHESIS_CAPS,
            reason="Zimone's Hypothesis requires trusted p2-b48 parity bounce capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(w1,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_prison_term_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Prison Term's optional Aura-move ETB trigger; preserve exact Enchant & static lock."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Prison Term" or len(face.nodes) != 3:
            updated.append(face)
            continue
        n1, n2, n3 = face.nodes
        if not _node_matches_text(n3, _PRISON_TERM_N3, material_line_for):
            updated.append(face)
            continue
        residuals = _drop_residuals_for_nodes(face, {n3.node_id})
        w3 = _wired_node(
            face=face,
            node=n3,
            residuals=residuals,
            kind="triggered_ability",
            event="opponent_creature.enters_battlefield",
            active_zone="battlefield",
            template_id="p2-b48-prison-term-etb-move-v1",
            operation="p2_b48_prison_term_etb_move",
            mechanics=("p2-b48-aura-etb-reattach", "cr-303-4f-non-targeting-attach", "cr-603-2-trigger"),
            required_capabilities=PRISON_TERM_ETB_MOVE_CAPS,
            reason="Prison Term ETB Aura-move trigger requires trusted p2-b48 capability.",
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n1, n2, w3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Wreck and Rebuild"}),
        compile_wreck_and_rebuild_faces,
        required_capabilities=WRECK_AND_REBUILD_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Xyris, the Writhing Storm"}),
        compile_xyris_faces,
        required_capabilities=tuple(sorted(set(XYRIS_EXTRA_DRAW_CAPS) | set(XYRIS_COMBAT_DAMAGE_DRAW_CAPS))),
    ),
    P2FaceHandler(
        frozenset({"Yuffie, Materia Hunter"}),
        compile_yuffie_faces,
        required_capabilities=YUFFIE_ETB_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Yuna, Grand Summoner"}),
        compile_yuna_faces,
        required_capabilities=tuple(sorted(set(YUNA_GRAND_SUMMON_CAPS) | set(YUNA_DEATH_TRANSFER_CAPS))),
    ),
    P2FaceHandler(
        frozenset({"Zimone's Hypothesis"}),
        compile_zimones_hypothesis_faces,
        required_capabilities=ZIMONES_HYPOTHESIS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Prison Term"}),
        compile_prison_term_faces,
        required_capabilities=PRISON_TERM_ETB_MOVE_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "PRISON_TERM_ETB_MOVE_CAPABILITY",
    "PRISON_TERM_ETB_MOVE_CAPS",
    "WRECK_AND_REBUILD_CAPABILITY",
    "WRECK_AND_REBUILD_CAPS",
    "XYRIS_COMBAT_DAMAGE_DRAW_CAPABILITY",
    "XYRIS_COMBAT_DAMAGE_DRAW_CAPS",
    "XYRIS_EXTRA_DRAW_CAPABILITY",
    "XYRIS_EXTRA_DRAW_CAPS",
    "YUFFIE_ETB_CAPABILITY",
    "YUFFIE_ETB_CAPS",
    "YUNA_DEATH_TRANSFER_CAPABILITY",
    "YUNA_DEATH_TRANSFER_CAPS",
    "YUNA_GRAND_SUMMON_CAPABILITY",
    "YUNA_GRAND_SUMMON_CAPS",
    "ZIMONES_HYPOTHESIS_CAPABILITY",
    "ZIMONES_HYPOTHESIS_CAPS",
    "compile_prison_term_faces",
    "compile_wreck_and_rebuild_faces",
    "compile_xyris_faces",
    "compile_yuffie_faces",
    "compile_yuna_faces",
    "compile_zimones_hypothesis_faces",
]
