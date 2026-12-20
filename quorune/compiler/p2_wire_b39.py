"""P2 face-handler wiring for the ``p2-b39`` card family.

Covers the 6 cards with baseline compiler residuals in ``quorune/rules/p2_b39.py``:
- Oona, Queen of the Fae (front:n2; preserves exact front:n1 Flying)
- Oros, the Avenger (front:n2; preserves exact front:n1 Flying)
- Parapet Thrasher (front:n2..front:n5; preserves exact front:n1 Flying)
- Parting Thoughts (front:n1)
- Praetor's Counsel (front:n1)
- Predators' Hour (front:n1)

``Patron of the Nezumi`` is already ``status="exact"`` (``front:n1`` via
``creature-subtype-offering-v1`` and ``front:n2`` via
``fixed-typed-effect-public-zone-trigger-v1``) under the default compiler and is
intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

OONA_CAPABILITY = "activation.x_hybrid.choose_color_exile_top_faerie_tokens"
OROS_CAPABILITY = "trigger.combat_damage.optional_pay_nonwhite_creature_sweep"
PARAPET_THRASHER_CAPABILITY = "trigger.combat_damage.dragon_modal_once_per_turn_three_modes"
PARTING_THOUGHTS_CAPABILITY = "spell.destroy_creature.draw_and_lose_life_per_counter"
PRAETORS_COUNSEL_CAPABILITY = "spell.return_all_graveyard.exile_self_no_max_hand_size"
PREDATORS_HOUR_CAPABILITY = "spell.grant_menace_and_face_down_impulse_any_color_eot"

OONA_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OONA_CAPABILITY,
            "activation.mana_cost.announced_x",
            "token.creation.fixed_definition",
            "zone.change.destination_replacement",
        }
    )
)

OROS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OROS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

PARAPET_THRASHER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PARAPET_THRASHER_CAPABILITY,
            "permanent.destroy.effect",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

PARTING_THOUGHTS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PARTING_THOUGHTS_CAPABILITY,
            "library.draw.current_turn_settlement",
            "life.change.effect",
            "permanent.destroy.effect",
        }
    )
)

PRAETORS_COUNSEL_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PRAETORS_COUNSEL_CAPABILITY,
            "hand.cleanup.no_maximum_for_game",
            "zone.change.destination_replacement",
            "zone.return.own_graveyard_choice",
        }
    )
)

PREDATORS_HOUR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PREDATORS_HOUR_CAPABILITY,
            "combat.block.menace",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_b39_version"

_OONA_ACTIVATED_TEXT = (
    "{X}{U/B}: Choose a color. Target opponent exiles the top X cards of their library. "
    "For each card of the chosen color exiled this way, create a 1/1 blue and black "
    "Faerie Rogue creature token with flying."
)
_OROS_TRIGGER_TEXT = (
    "Whenever Oros deals combat damage to a player, you may pay {2}{W}. "
    "If you do, Oros deals 3 damage to each nonwhite creature."
)
_PARAPET_HEADER_TEXT = (
    "Whenever one or more Dragons you control deal combat damage to an opponent, "
    "choose one that hasn't been chosen this turn —"
)
_PARAPET_MODE_1_TEXT = "• Destroy target artifact that opponent controls."
_PARAPET_MODE_2_TEXT = "• This creature deals 4 damage to each other opponent."
_PARAPET_MODE_3_TEXT = "• Exile the top card of your library. You may play it this turn."
_PARTING_THOUGHTS_TEXT = (
    "Destroy target creature. You draw X cards and you lose X life, "
    "where X is the number of counters on that creature."
)
_PRAETORS_COUNSEL_TEXT = (
    "Return all cards from your graveyard to your hand. Exile Praetor's Counsel. "
    "You have no maximum hand size for the rest of the game."
)
_PREDATORS_HOUR_TEXT = (
    "Until end of turn, creatures you control gain menace and "
    "\"Whenever this creature deals combat damage to a player, exile the top card "
    "of that player's library face down. You may look at and play that card for as "
    "long as it remains exiled, and you may spend mana as though it were mana of "
    "any color to cast that spell.\""
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _matches_node_text(node: OracleNode, expected_text: str, material_line_for: Any) -> bool:
    norm_expected = _norm_text(expected_text)
    return _norm_text(material_line_for(node.text)) == norm_expected or _norm_text(node.text) == norm_expected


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


def _kept_residuals_for_preserved_nodes(face: OracleFaceIR, preserved_ids: set[str]) -> list[Any]:
    return [r for r in face.residuals if any(r.residual_id in n.residual_ids for n in face.nodes if n.node_id in preserved_ids)]


def compile_oona_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Oona, Queen of the Fae's {X}{U/B} activated ability while preserving Flying."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Oona, Queen of the Fae":
            updated.append(face)
            continue
        if not any(not n.exact and _matches_node_text(n, _OONA_ACTIVATED_TEXT, material_line_for) for n in face.nodes):
            updated.append(face)
            continue
        preserved_ids = {n.node_id for n in face.nodes if n.exact}
        residuals = _kept_residuals_for_preserved_nodes(face, preserved_ids)
        nodes: list[OracleNode] = []
        for node in face.nodes:
            if node.exact or not _matches_node_text(node, _OONA_ACTIVATED_TEXT, material_line_for):
                nodes.append(node)
                continue
            nodes.append(
                _wired_node(
                    face=face,
                    node=node,
                    residuals=residuals,
                    kind="activated_ability",
                    event="activate",
                    active_zone="battlefield",
                    template_id="p2-b39-oona-queen-of-the-fae-v1",
                    operation="p2_b39_oona_activate",
                    mechanics=(
                        "p2-b39-oona-x-hybrid-exile-tokens",
                        "cr-107-3a-announced-x",
                        "cr-602-2-activate-ability",
                        "cr-608-2d-resolution-color-choice",
                    ),
                    required_capabilities=OONA_CAPS,
                    reason=(
                        "Oona, Queen of the Fae requires an {X}{U/B} activated ability targeting "
                        "an opponent, choosing a color on resolution, exiling top X cards, and "
                        "creating 1/1 blue and black Faerie Rogue tokens with flying."
                    ),
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_oros_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Oros, the Avenger's combat-damage trigger while preserving Flying."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Oros, the Avenger":
            updated.append(face)
            continue
        if not any(not n.exact and _matches_node_text(n, _OROS_TRIGGER_TEXT, material_line_for) for n in face.nodes):
            updated.append(face)
            continue
        preserved_ids = {n.node_id for n in face.nodes if n.exact}
        residuals = _kept_residuals_for_preserved_nodes(face, preserved_ids)
        nodes: list[OracleNode] = []
        for node in face.nodes:
            if node.exact or not _matches_node_text(node, _OROS_TRIGGER_TEXT, material_line_for):
                nodes.append(node)
                continue
            nodes.append(
                _wired_node(
                    face=face,
                    node=node,
                    residuals=residuals,
                    kind="triggered_ability",
                    event="damage.dealt.self",
                    active_zone="battlefield",
                    template_id="p2-b39-oros-the-avenger-v1",
                    operation="p2_b39_oros_trigger",
                    mechanics=(
                        "p2-b39-oros-combat-damage-optional-sweep",
                        "cr-120-3-damage",
                        "cr-603-2-triggered-ability",
                        "cr-603-5-optional-cost-on-resolution",
                    ),
                    required_capabilities=OROS_CAPS,
                    reason=(
                        "Oros, the Avenger requires a combat-damage-to-player trigger with an "
                        "optional {2}{W} payment dealing 3 damage to each nonwhite creature."
                    ),
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_parapet_thrasher_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Parapet Thrasher's modal Dragon combat-damage trigger while preserving Flying."""
    mode_specs = (
        (_PARAPET_HEADER_TEXT, "triggered_ability", "damage.dealt", "battlefield", "p2-b39-parapet-thrasher-modal-v1", "p2_b39_parapet_thrasher_trigger"),
        (_PARAPET_MODE_1_TEXT, "modal_choice", "modal.mode", "stack", "p2-b39-parapet-thrasher-mode-1-v1", "p2_b39_parapet_thrasher_mode_destroy_artifact"),
        (_PARAPET_MODE_2_TEXT, "modal_choice", "modal.mode", "stack", "p2-b39-parapet-thrasher-mode-2-v1", "p2_b39_parapet_thrasher_mode_damage_other_opponents"),
        (_PARAPET_MODE_3_TEXT, "modal_choice", "modal.mode", "stack", "p2-b39-parapet-thrasher-mode-3-v1", "p2_b39_parapet_thrasher_mode_impulse_exile"),
    )
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Parapet Thrasher":
            updated.append(face)
            continue
        matched_any = any(
            not n.exact and any(_matches_node_text(n, spec[0], material_line_for) for spec in mode_specs)
            for n in face.nodes
        )
        if not matched_any:
            updated.append(face)
            continue
        preserved_ids = {n.node_id for n in face.nodes if n.exact}
        residuals = _kept_residuals_for_preserved_nodes(face, preserved_ids)
        nodes: list[OracleNode] = []
        for node in face.nodes:
            if node.exact:
                nodes.append(node)
                continue
            matched_spec = next((spec for spec in mode_specs if _matches_node_text(node, spec[0], material_line_for)), None)
            if matched_spec is None:
                nodes.append(node)
                continue
            _, kind, event, active_zone, template_id, operation = matched_spec
            nodes.append(
                _wired_node(
                    face=face,
                    node=node,
                    residuals=residuals,
                    kind=kind,
                    event=event,
                    active_zone=active_zone,
                    template_id=template_id,
                    operation=operation,
                    mechanics=(
                        "p2-b39-parapet-thrasher-unique-turn-modal",
                        "cr-603-2-triggered-ability",
                        "cr-700-2-modal-abilities",
                        "cr-700-2d-choose-not-chosen-this-turn",
                    ),
                    required_capabilities=PARAPET_THRASHER_CAPS,
                    reason=(
                        "Parapet Thrasher requires a Dragon combat-damage modal trigger with "
                        "per-turn unique mode tracking across three modes."
                    ),
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_parting_thoughts_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Parting Thoughts' destroy + post-SBA counter count draw/life-loss spell."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Parting Thoughts" or len(face.nodes) != 1:
            updated.append(face)
            continue
        if face.nodes[0].exact or not _matches_node_text(face.nodes[0], _PARTING_THOUGHTS_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b39-parting-thoughts-v1",
            operation="p2_b39_parting_thoughts_resolve",
            mechanics=(
                "p2-b39-parting-thoughts-counter-draw-life",
                "cr-122-1-counters",
                "cr-701-7-destroy",
                "cr-704-5q-plus-minus-counter-cancellation",
            ),
            required_capabilities=PARTING_THOUGHTS_CAPS,
            reason=(
                "Parting Thoughts requires destroying a target creature and counting all "
                "counters after +1/+1 and -1/-1 SBA cancellation to draw X and lose X life."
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


def compile_praetors_counsel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Praetor's Counsel's graveyard return, self-exile, and no-max-hand-size modifier."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Praetor's Counsel" or len(face.nodes) != 1:
            updated.append(face)
            continue
        if face.nodes[0].exact or not _matches_node_text(face.nodes[0], _PRAETORS_COUNSEL_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b39-praetors-counsel-v1",
            operation="p2_b39_praetors_counsel_resolve",
            mechanics=(
                "p2-b39-praetors-counsel-return-all-no-max-hand",
                "cr-402-2-maximum-hand-size",
                "cr-608-2-resolve-spell",
                "cr-613-7-timestamp-order",
            ),
            required_capabilities=PRAETORS_COUNSEL_CAPS,
            reason=(
                "Praetor's Counsel requires returning all cards from your graveyard to hand, "
                "exiling itself, and applying a timestamped no-maximum-hand-size modifier."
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


def compile_predators_hour_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Predators' Hour's EOT menace and face-down impulse exile grant."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Predators' Hour" or len(face.nodes) != 1:
            updated.append(face)
            continue
        if face.nodes[0].exact or not _matches_node_text(face.nodes[0], _PREDATORS_HOUR_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="spell_ability",
            event="resolve",
            active_zone="stack",
            template_id="p2-b39-predators-hour-v1",
            operation="p2_b39_predators_hour_resolve",
            mechanics=(
                "p2-b39-predators-hour-menace-face-down-impulse",
                "cr-406-3-face-down-exile",
                "cr-608-2-resolve-spell",
                "cr-702-111-menace",
            ),
            required_capabilities=PREDATORS_HOUR_CAPS,
            reason=(
                "Predators' Hour requires snapshotting controlled creatures at resolution to "
                "grant menace and a face-down impulse exile combat-damage trigger."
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        frozenset({"Oona, Queen of the Fae"}),
        compile_oona_faces,
        required_capabilities=OONA_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Oros, the Avenger"}),
        compile_oros_faces,
        required_capabilities=OROS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Parapet Thrasher"}),
        compile_parapet_thrasher_faces,
        required_capabilities=PARAPET_THRASHER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Parting Thoughts"}),
        compile_parting_thoughts_faces,
        required_capabilities=PARTING_THOUGHTS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Praetor's Counsel"}),
        compile_praetors_counsel_faces,
        required_capabilities=PRAETORS_COUNSEL_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Predators' Hour"}),
        compile_predators_hour_faces,
        required_capabilities=PREDATORS_HOUR_CAPS,
    ),
)

__all__ = [
    "OONA_CAPABILITY",
    "OONA_CAPS",
    "OROS_CAPABILITY",
    "OROS_CAPS",
    "P2_FACE_HANDLERS",
    "PARAPET_THRASHER_CAPABILITY",
    "PARAPET_THRASHER_CAPS",
    "PARTING_THOUGHTS_CAPABILITY",
    "PARTING_THOUGHTS_CAPS",
    "PRAETORS_COUNSEL_CAPABILITY",
    "PRAETORS_COUNSEL_CAPS",
    "PREDATORS_HOUR_CAPABILITY",
    "PREDATORS_HOUR_CAPS",
    "compile_oona_faces",
    "compile_oros_faces",
    "compile_parapet_thrasher_faces",
    "compile_parting_thoughts_faces",
    "compile_praetors_counsel_faces",
    "compile_predators_hour_faces",
]
