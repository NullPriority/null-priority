"""Auto-discovered P2 compiler wiring for ``quorune/rules/p2_gy_command.py``.

Covers six reusable Comprehensive Rules families across six cards (keeping
already-exact nodes untouched and failing closed whenever a required capability
is missing or untrusted for the active registry/profile):

1. ``Profane Command`` — shared-X choose-two modal spell (CR 107.3a, 608.2b/c, 700.2, 702.36).
2. ``Champion of Stray Souls`` — variable-sacrifice reanimation & graveyard-to-library-top
   self-return (CR 302.6, 400.7, 601.2c/h, 602.2b).
3. ``Nezumi Graverobber`` (face 0 only; ``Nighteyes the Desecrator`` is already exact) —
   opponent-graveyard exile with conditional source flip (CR 115, 608.2b, 710.1/4).
4. ``Leadership Vacuum`` (node 0 only; ``Draw a card.`` is already exact) —
   targeted-player commander return to command zone without incrementing tax
   (CR 115.10a, 400.3, 903.3, 903.8).
5. ``Mazemind Tome`` — counter-cost activated scry/draw & state-triggered threshold exile
   with conditional life gain (CR 400.7, 602.2b, 603.8, 701.18).
6. ``Unfinished Business`` — sequential creature + attached Aura/Equipment graveyard
   reanimation (CR 301.5c, 303.4f/g, 608.2b/c, 701.3).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import normalize_line

CAP_SHARED_X_MODAL = "spell.modal.shared_x_multi_effect"
CAP_SACRIFICE_X_AND_SELF_TOP = "activation.graveyard.sacrifice_x_reanimate_and_self_top"
CAP_GY_EXILE_CONDITIONAL_FLIP = "activation.graveyard.exile_opponent_conditional_flip"
CAP_PLAYER_COMMANDER_RETURN = "zone.command.player_return_controlled_commanders"
CAP_COUNTER_COST_THRESHOLD_EXILE = "artifact.counter_cost.scry_draw_threshold_exile"
CAP_ATTACHED_GY_REANIMATE = "zone.reanimate.creature_with_attached_aura_equipment"

# Exact printed face names
FACE_PROFANE_COMMAND = "Profane Command"
FACE_CHAMPION_OF_STRAY_SOULS = "Champion of Stray Souls"
FACE_NEZUMI_GRAVEROBBER = "Nezumi Graverobber"
FACE_LEADERSHIP_VACUUM = "Leadership Vacuum"
FACE_MAZEMIND_TOME = "Mazemind Tome"
FACE_UNFINISHED_BUSINESS = "Unfinished Business"

# Exact normalized oracle lines
_PROFANE_COMMAND_LINES = (
    "Choose two —",
    "• Target player loses X life.",
    "• Return target creature card with mana value X or less from your graveyard to the battlefield.",
    "• Target creature gets -X/-X until end of turn.",
    "• Up to X target creatures gain fear until end of turn.",
)
_CHAMPION_LINES = (
    "{3}{B}{B}, {T}, Sacrifice X other creatures: Return X target creature cards from your graveyard to the battlefield.",
    "{5}{B}{B}: Put this card from your graveyard on top of your library.",
)
_NEZUMI_LINE = (
    "{1}{B}: Exile target card from an opponent's graveyard. "
    "If no cards are in that graveyard, flip this creature."
)
_LEADERSHIP_VACUUM_LINE = (
    "Target player returns each commander they control from the battlefield to the command zone."
)
_MAZEMIND_TOME_LINES = (
    "{T}, Put a page counter on this artifact: Scry 1.",
    "{2}, {T}, Put a page counter on this artifact: Draw a card.",
    "When there are four or more page counters on this artifact, exile it. If you do, you gain 4 life.",
)
_UNFINISHED_BUSINESS_LINE = (
    "Return target creature card from your graveyard to the battlefield, then return up to two "
    "target Aura and/or Equipment cards from your graveyard to the battlefield attached to that "
    "creature."
)


def _norm_line(material_line_for: Any, text: str) -> str:
    return normalize_line(material_line_for(text))


def _wire_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    residuals: list[Any],
    gate: Any,
    kind: str,
    template_id: str,
    effects: tuple[dict[str, Any], ...],
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str | None = None,
    event: str | None = None,
    event_condition: dict[str, str] | None = None,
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
    return OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone if active_zone is not None else node.active_zone,
        event=event if event is not None else node.event,
        event_condition=event_condition if event_condition is not None else node.event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=effects,
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_profane_command_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Profane Command's five shared-X modal spell nodes under strict capability gating."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_PROFANE_COMMAND or len(nodes) != len(_PROFANE_COMMAND_LINES):
            updated.append(face)
            continue
        if any(
            _norm_line(material_line_for, n.text).casefold() != expected.casefold()
            for n, expected in zip(nodes, _PROFANE_COMMAND_LINES)
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_SHARED_X_MODAL,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        mode_specs = (
            ("p2-shared-x-modal-header-v1", "shared_x_modal_choose_two"),
            ("p2-shared-x-modal-lose-life-v1", "shared_x_modal_lose_life"),
            ("p2-shared-x-modal-reanimate-v1", "shared_x_modal_reanimate_mv_le_x"),
            ("p2-shared-x-modal-shrink-v1", "shared_x_modal_modify_stats_eot"),
            ("p2-shared-x-modal-fear-v1", "shared_x_modal_grant_fear_eot"),
        )
        reason = (
            "Profane Command requires shared-X choose-two modal resolution "
            "(CR 107.3a, 608.2b/c, 700.2, 702.36)."
        )
        new_nodes = tuple(
            _wire_node(
                face,
                node,
                residuals=residuals,
                gate=gate,
                kind="spell_ability",
                template_id=template_id,
                effects=({"op": op, "shared_x_modal_version": 1},),
                mechanics=(
                    "shared-x-modal",
                    "cr-107-3a-x-values",
                    "cr-700-2-modal-spells",
                    "cr-702-36-fear",
                ),
                reason=reason,
            )
            for node, (template_id, op) in zip(nodes, mode_specs)
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=new_nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_champion_of_stray_souls_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Champion of Stray Souls' two activated abilities under strict capability gating."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_CHAMPION_OF_STRAY_SOULS or len(nodes) != len(_CHAMPION_LINES):
            updated.append(face)
            continue
        if any(
            _norm_line(material_line_for, n.text).casefold() != expected.casefold()
            for n, expected in zip(nodes, _CHAMPION_LINES)
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_SACRIFICE_X_AND_SELF_TOP,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-sacrifice-x-reanimate-v1",
            effects=({"op": "sacrifice_x_other_creatures_reanimate", "p2_gy_command_version": 1},),
            mechanics=(
                "sacrifice-x-reanimate",
                "cr-601-2c-target-before-cost",
                "cr-602-2b-activated-abilities",
            ),
            reason=(
                "Champion of Stray Souls requires target-first variable-sacrifice reanimation "
                "(CR 302.6, 601.2c/h, 602.2b)."
            ),
            active_zone="battlefield",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-graveyard-self-to-library-top-v1",
            effects=({"op": "graveyard_self_to_library_top", "p2_gy_command_version": 1},),
            mechanics=(
                "graveyard-self-to-library-top",
                "cr-400-7-new-object",
                "cr-602-2b-activated-abilities",
            ),
            reason=(
                "Champion of Stray Souls requires graveyard-only self-return to top of library "
                "(CR 400.7, 602.2b)."
            ),
            active_zone="graveyard",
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


def compile_nezumi_graverobber_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Nezumi Graverobber's front face; leave Nighteyes the Desecrator untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_NEZUMI_GRAVEROBBER or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _NEZUMI_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_GY_EXILE_CONDITIONAL_FLIP,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-graveyard-exile-conditional-flip-v1",
            effects=({"op": "graveyard_exile_conditional_flip", "p2_gy_command_version": 1},),
            mechanics=(
                "graveyard-exile-conditional-flip",
                "cr-608-2b-target-revalidation",
                "cr-710-flip-cards",
            ),
            reason=(
                "Nezumi Graverobber requires opponent-graveyard exile with conditional source flip "
                "(CR 115, 608.2b, 710.1/4)."
            ),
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


def compile_leadership_vacuum_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Leadership Vacuum's commander-return node; leave already-exact Draw node untouched."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_LEADERSHIP_VACUUM or len(nodes) != 2:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _LEADERSHIP_VACUUM_LINE.casefold():
            updated.append(face)
            continue
        if nodes[1].residual_ids or not nodes[1].exact:
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_PLAYER_COMMANDER_RETURN,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="spell_ability",
            template_id="p2-player-commander-return-v1",
            effects=({"op": "player_commander_return_command_zone", "p2_gy_command_version": 1},),
            mechanics=(
                "player-commander-return",
                "cr-400-3-owner-command-zone",
                "cr-903-commander-tax-unchanged",
            ),
            reason=(
                "Leadership Vacuum requires targeted-player commander return to owner's command "
                "zone without incrementing commander tax (CR 115.10a, 400.3, 903.3, 903.8)."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(n0, nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_mazemind_tome_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Mazemind Tome's two counter-cost abilities and state-triggered exile/gain."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_MAZEMIND_TOME or len(nodes) != len(_MAZEMIND_TOME_LINES):
            updated.append(face)
            continue
        if any(
            _norm_line(material_line_for, n.text).casefold() != expected.casefold()
            for n, expected in zip(nodes, _MAZEMIND_TOME_LINES)
        ):
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_COUNTER_COST_THRESHOLD_EXILE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-counter-cost-scry-v1",
            effects=({"op": "counter_cost_scry", "counter": "page", "count": 1, "p2_gy_command_version": 1},),
            mechanics=("counter-cost-scry", "cr-602-2b-activated-abilities", "cr-701-18-scry"),
            reason=(
                "Mazemind Tome requires tap+page-counter cost scry activation "
                "(CR 602.2b, 701.18)."
            ),
            active_zone="battlefield",
        )
        n1 = _wire_node(
            face,
            nodes[1],
            residuals=residuals,
            gate=gate,
            kind="activated_ability",
            template_id="p2-counter-cost-draw-v1",
            effects=({"op": "counter_cost_draw", "counter": "page", "count": 1, "p2_gy_command_version": 1},),
            mechanics=("counter-cost-draw", "cr-602-2b-activated-abilities"),
            reason=(
                "Mazemind Tome requires mana+tap+page-counter cost draw activation (CR 602.2b)."
            ),
            active_zone="battlefield",
        )
        n2 = _wire_node(
            face,
            nodes[2],
            residuals=residuals,
            gate=gate,
            kind="triggered_ability",
            template_id="p2-counter-threshold-exile-life-v1",
            effects=(
                {
                    "op": "counter_threshold_exile_and_gain_life",
                    "counter": "page",
                    "threshold": 4,
                    "life_gain": 4,
                    "p2_gy_command_version": 1,
                },
            ),
            mechanics=(
                "counter-threshold-state-trigger",
                "cr-400-7-new-object",
                "cr-603-8-state-triggered-abilities",
            ),
            reason=(
                "Mazemind Tome requires CR 603.8 state-triggered threshold self-exile with "
                "conditional life gain (CR 400.7, 603.8)."
            ),
            active_zone="battlefield",
            event="permanent.state_counter_threshold",
            event_condition={"field": "page", "op": "gte", "value": "4"},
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


def compile_unfinished_business_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Lower Unfinished Business's sequential creature + Aura/Equipment reanimation."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FACE_UNFINISHED_BUSINESS or len(nodes) != 1:
            updated.append(face)
            continue
        if _norm_line(material_line_for, nodes[0].text).casefold() != _UNFINISHED_BUSINESS_LINE.casefold():
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            (CAP_ATTACHED_GY_REANIMATE,),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residuals: list[Any] = []
        n0 = _wire_node(
            face,
            nodes[0],
            residuals=residuals,
            gate=gate,
            kind="spell_ability",
            template_id="p2-attached-graveyard-reanimate-v1",
            effects=(
                {
                    "op": "attached_graveyard_reanimate",
                    "max_attachments": 2,
                    "p2_gy_command_version": 1,
                },
            ),
            mechanics=(
                "attached-graveyard-reanimate",
                "cr-301-5c-equipment-attach",
                "cr-303-4-aura-attach",
                "cr-608-2b-target-revalidation",
            ),
            reason=(
                "Unfinished Business requires sequential creature + up to two Aura/Equipment "
                "graveyard reanimation with Aura-remains / Equipment-unattached legality "
                "(CR 301.5c, 303.4f/g, 608.2b/c, 701.3)."
            ),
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({FACE_PROFANE_COMMAND}),
        compile_fn=compile_profane_command_faces,
        required_capabilities=(CAP_SHARED_X_MODAL,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_CHAMPION_OF_STRAY_SOULS}),
        compile_fn=compile_champion_of_stray_souls_faces,
        required_capabilities=(CAP_SACRIFICE_X_AND_SELF_TOP,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_NEZUMI_GRAVEROBBER}),
        compile_fn=compile_nezumi_graverobber_faces,
        required_capabilities=(CAP_GY_EXILE_CONDITIONAL_FLIP,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_LEADERSHIP_VACUUM}),
        compile_fn=compile_leadership_vacuum_faces,
        required_capabilities=(CAP_PLAYER_COMMANDER_RETURN,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_MAZEMIND_TOME}),
        compile_fn=compile_mazemind_tome_faces,
        required_capabilities=(CAP_COUNTER_COST_THRESHOLD_EXILE,),
    ),
    P2FaceHandler(
        face_names=frozenset({FACE_UNFINISHED_BUSINESS}),
        compile_fn=compile_unfinished_business_faces,
        required_capabilities=(CAP_ATTACHED_GY_REANIMATE,),
    ),
)

__all__ = [
    "CAP_ATTACHED_GY_REANIMATE",
    "CAP_COUNTER_COST_THRESHOLD_EXILE",
    "CAP_GY_EXILE_CONDITIONAL_FLIP",
    "CAP_PLAYER_COMMANDER_RETURN",
    "CAP_SACRIFICE_X_AND_SELF_TOP",
    "CAP_SHARED_X_MODAL",
    "P2_FACE_HANDLERS",
    "compile_champion_of_stray_souls_faces",
    "compile_leadership_vacuum_faces",
    "compile_mazemind_tome_faces",
    "compile_nezumi_graverobber_faces",
    "compile_profane_command_faces",
    "compile_unfinished_business_faces",
]
