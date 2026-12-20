"""P2 face-handler wiring for the ``p2-b43`` card batch.

Covers all 7 cards in ``quorune/rules/p2_b43.py``:
- Stick Together (front:n1)
- Stitcher Geralf (front:n1)
- Stolen Goods (front:n1)
- Stolen Strategy (front:n1)
- Stoneshock Giant (front:n2; preserves exact ``front:n1`` ``keyword-action-monstrosity-fixed-v1`` untouched)
- Storm of Souls (front:n1)
- Strago and Relm (front:n1)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

STICK_TOGETHER_CAPABILITY = "spell.sacrifice.each_player_chooses_party_rest"
STITCHER_GERALF_CAPABILITY = "activation.mill.each_player_three_exile_two_creatures_zombie_x"
STOLEN_GOODS_CAPABILITY = "spell.exile.opponent_top_until_nonland_free_cast_eot"
STOLEN_STRATEGY_CAPABILITY = "trigger.upkeep.exile_each_opponent_top_cast_any_color_eot"
STONESHOCK_GIANT_CAPABILITY = "trigger.monstrous.opponents_nonflyers_cant_block_this_turn"
STORM_OF_SOULS_CAPABILITY = "spell.reanimate.all_creatures_1_1_spirit_flying_exile_self"
STRAGO_AND_RELM_CAPABILITY = "activation.exile.opponent_top_until_isc_free_cast_creature_haste_sac"

STICK_TOGETHER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STICK_TOGETHER_CAPABILITY,
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

STITCHER_GERALF_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STITCHER_GERALF_CAPABILITY,
            "card.exile.public_graveyard",
            "token.creation.fixed_definition",
            "zone.change.destination_replacement",
        }
    )
)

STOLEN_GOODS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STOLEN_GOODS_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "zone.change.destination_replacement",
        }
    )
)

STOLEN_STRATEGY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STOLEN_STRATEGY_CAPABILITY,
            "mana.spending.as_though",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STONESHOCK_GIANT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STONESHOCK_GIANT_CAPABILITY,
            "combat.block.flying",
            "permanent.designation.monstrous",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STORM_OF_SOULS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STORM_OF_SOULS_CAPABILITY,
            "combat.block.flying",
            "zone.change.destination_replacement",
            "zone.change.self_graveyard_exile",
        }
    )
)

STRAGO_AND_RELM_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STRAGO_AND_RELM_CAPABILITY,
            "casting.permission.one_shot_exile_without_mana",
            "combat.attack.haste",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

_MARKER_FIELD = "p2_b43_version"

_STICK_TOGETHER_TEXT = (
    "Each player chooses a party from among creatures they control, then sacrifices the rest. "
    "(To choose a party, choose up to one each of Cleric, Rogue, Warrior, and Wizard.)"
)
_STITCHER_GERALF_TEXT = (
    "{2}{U}, {T}: Each player mills three cards. Exile up to two creature cards put into "
    "graveyards this way. Create an X/X blue Zombie creature token, where X is the total power "
    "of the cards exiled this way."
)
_STOLEN_GOODS_TEXT = (
    "Target opponent exiles cards from the top of their library until they exile a nonland card. "
    "Until end of turn, you may cast that card without paying its mana cost."
)
_STOLEN_STRATEGY_TEXT = (
    "At the beginning of your upkeep, exile the top card of each opponent's library. "
    "Until end of turn, you may cast spells from among those exiled cards, and you may spend mana "
    "as though it were mana of any color to cast those spells."
)
_STONESHOCK_GIANT_TRIGGER_TEXT = (
    "When this creature becomes monstrous, creatures without flying your opponents control "
    "can't block this turn."
)
_STORM_OF_SOULS_TEXT = (
    "Return all creature cards from your graveyard to the battlefield. "
    "Each of them is a 1/1 Spirit with flying in addition to its other types. "
    "Exile Storm of Souls."
)
_STRAGO_AND_RELM_TEXT = (
    "Sketch and Lore — {2}{R}, {T}: Target opponent exiles cards from the top of their library "
    "until they exile an instant, sorcery, or creature card. You may cast that card without paying "
    "its mana cost. If you cast a creature spell this way, it gains haste and "
    '"At the beginning of the end step, sacrifice this creature." Activate only as a sorcery.'
)


def _norm_text(text: str) -> str:
    return normalize_line(text)


def _matches_node(
    node: OracleNode,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    line = material_line_for(node.text)
    target = _norm_text(expected_text)
    return _norm_text(line) == target or _norm_text(node.text) == target


def _matches_single_node(
    face: OracleFaceIR,
    *,
    face_name: str,
    expected_text: str,
    material_line_for: Any,
) -> bool:
    if face.face_name != face_name or len(face.nodes) != 1:
        return False
    return _matches_node(face.nodes[0], expected_text, material_line_for)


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


def compile_stick_together_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Stick Together's APNAP party choice and simultaneous sacrifice."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Stick Together",
            expected_text=_STICK_TOGETHER_TEXT,
            material_line_for=material_line_for,
        ):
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
            template_id="p2-b43-stick-together-party-sacrifice-v1",
            operation="p2_b43_stick_together_resolve",
            mechanics=(
                "p2-b43-apnap-party-choice-simultaneous-sacrifice",
                "cr-700-8-party",
                "cr-701-17-sacrifice",
            ),
            required_capabilities=STICK_TOGETHER_CAPS,
            reason=(
                "Stick Together requires APNAP party choice (Cleric, Rogue, Warrior, Wizard) "
                "followed by simultaneous sacrifice of all non-chosen creatures."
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


def compile_stitcher_geralf_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Stitcher Geralf's mill-3 each, exile up to 2 milled creatures, X/X Zombie token."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Stitcher Geralf",
            expected_text=_STITCHER_GERALF_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-b43-stitcher-geralf-mill-exile-zombie-v1",
            operation="p2_b43_stitcher_geralf_activate",
            mechanics=(
                "p2-b43-mill-each-exile-milled-creatures-zombie-token",
                "cr-701-13-mill",
                "cr-111-1-token-creation",
            ),
            required_capabilities=STITCHER_GERALF_CAPS,
            reason=(
                "Stitcher Geralf requires each player milling three cards, tracking cards actually "
                "put into graveyards (respecting replacement effects), exiling up to two creature "
                "cards milled this way, and creating an X/X blue Zombie token."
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


def compile_stolen_goods_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Stolen Goods' exile-until-nonland and until-EOT free-cast window."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Stolen Goods",
            expected_text=_STOLEN_GOODS_TEXT,
            material_line_for=material_line_for,
        ):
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
            template_id="p2-b43-stolen-goods-exile-free-cast-v1",
            operation="p2_b43_stolen_goods_resolve",
            mechanics=(
                "p2-b43-exile-until-nonland-free-cast-eot",
                "cr-118-9-without-paying-mana-cost",
                "cr-406-exile",
            ),
            required_capabilities=STOLEN_GOODS_CAPS,
            reason=(
                "Stolen Goods requires exiling from target opponent's library until a nonland card "
                "and granting an until-end-of-turn free-cast permission following normal timing."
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


def compile_stolen_strategy_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Stolen Strategy's upkeep exile and until-EOT any-color cast window."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Stolen Strategy",
            expected_text=_STOLEN_STRATEGY_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="triggered_ability",
            event="beginning_of_upkeep",
            active_zone="battlefield",
            template_id="p2-b43-stolen-strategy-upkeep-exile-cast-v1",
            operation="p2_b43_stolen_strategy_trigger",
            mechanics=(
                "p2-b43-upkeep-exile-opponents-top-any-color-cast",
                "cr-603-2-triggered-ability",
                "cr-609-4-spend-mana-as-any-color",
            ),
            required_capabilities=STOLEN_STRATEGY_CAPS,
            reason=(
                "Stolen Strategy requires an upkeep trigger that exiles the top card of each "
                "opponent's library and grants until-end-of-turn cast permission spending mana "
                "as any color."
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


def compile_stoneshock_giant_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Stoneshock Giant's monstrous trigger while preserving exact ``front:n1``."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != "Stoneshock Giant" or len(face.nodes) != 2:
            updated.append(face)
            continue
        monstrosity_node, trigger_node = face.nodes
        if not monstrosity_node.exact or not _matches_node(
            trigger_node,
            _STONESHOCK_GIANT_TRIGGER_TEXT,
            material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired_trigger = _wired_node(
            face=face,
            node=trigger_node,
            residuals=residuals,
            kind="triggered_ability",
            event="becomes_monstrous",
            active_zone="battlefield",
            template_id="p2-b43-stoneshock-giant-monstrous-block-restriction-v1",
            operation="p2_b43_stoneshock_giant_trigger",
            mechanics=(
                "p2-b43-monstrous-opponents-nonflyers-cant-block",
                "cr-701-31-monstrosity",
                "cr-509-1b-blocking-restrictions",
            ),
            required_capabilities=STONESHOCK_GIANT_CAPS,
            reason=(
                "Stoneshock Giant's becomes-monstrous trigger requires a turn-scoped blocking "
                "restriction preventing opponents' nonflying creatures from blocking."
            ),
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(monstrosity_node, wired_trigger),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_storm_of_souls_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Storm of Souls' mass creature reanimation as 1/1 flying Spirits plus self-exile."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Storm of Souls",
            expected_text=_STORM_OF_SOULS_TEXT,
            material_line_for=material_line_for,
        ):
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
            template_id="p2-b43-storm-of-souls-reanimate-spirits-v1",
            operation="p2_b43_storm_of_souls_resolve",
            mechanics=(
                "p2-b43-mass-reanimate-1-1-spirit-flying-exile-self",
                "cr-613-1d-layer-4-type",
                "cr-613-1f-layer-6-ability",
                "cr-613-4b-layer-7b-base-pt",
            ),
            required_capabilities=STORM_OF_SOULS_CAPS,
            reason=(
                "Storm of Souls requires returning all creature cards from your graveyard as "
                "1/1 Spirits with flying in addition to their other types, then exiling itself."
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


def compile_strago_and_relm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Strago and Relm's sorcery-speed Sketch and Lore activated ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if not _matches_single_node(
            face,
            face_name="Strago and Relm",
            expected_text=_STRAGO_AND_RELM_TEXT,
            material_line_for=material_line_for,
        ):
            updated.append(face)
            continue
        residuals: list[Any] = []
        wired = _wired_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id="p2-b43-strago-and-relm-sketch-and-lore-v1",
            operation="p2_b43_strago_and_relm_activate",
            mechanics=(
                "p2-b43-sorcery-speed-exile-until-isc-immediate-free-cast",
                "cr-118-9-without-paying-mana-cost",
                "cr-702-10-haste",
                "cr-603-7-delayed-triggered-ability",
            ),
            required_capabilities=STRAGO_AND_RELM_CAPS,
            reason=(
                "Strago and Relm requires sorcery-speed activation, exiling until an instant, "
                "sorcery, or creature card, immediate free cast ignoring type timing, and granting "
                "haste plus an end-step sacrifice trigger to creature spells cast this way."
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
        frozenset({"Stick Together"}),
        compile_stick_together_faces,
        required_capabilities=STICK_TOGETHER_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Stitcher Geralf"}),
        compile_stitcher_geralf_faces,
        required_capabilities=STITCHER_GERALF_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Stolen Goods"}),
        compile_stolen_goods_faces,
        required_capabilities=STOLEN_GOODS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Stolen Strategy"}),
        compile_stolen_strategy_faces,
        required_capabilities=STOLEN_STRATEGY_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Stoneshock Giant"}),
        compile_stoneshock_giant_faces,
        required_capabilities=STONESHOCK_GIANT_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Storm of Souls"}),
        compile_storm_of_souls_faces,
        required_capabilities=STORM_OF_SOULS_CAPS,
    ),
    P2FaceHandler(
        frozenset({"Strago and Relm"}),
        compile_strago_and_relm_faces,
        required_capabilities=STRAGO_AND_RELM_CAPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "STICK_TOGETHER_CAPABILITY",
    "STICK_TOGETHER_CAPS",
    "STITCHER_GERALF_CAPABILITY",
    "STITCHER_GERALF_CAPS",
    "STOLEN_GOODS_CAPABILITY",
    "STOLEN_GOODS_CAPS",
    "STOLEN_STRATEGY_CAPABILITY",
    "STOLEN_STRATEGY_CAPS",
    "STONESHOCK_GIANT_CAPABILITY",
    "STONESHOCK_GIANT_CAPS",
    "STORM_OF_SOULS_CAPABILITY",
    "STORM_OF_SOULS_CAPS",
    "STRAGO_AND_RELM_CAPABILITY",
    "STRAGO_AND_RELM_CAPS",
    "compile_stick_together_faces",
    "compile_stitcher_geralf_faces",
    "compile_stolen_goods_faces",
    "compile_stolen_strategy_faces",
    "compile_stoneshock_giant_faces",
    "compile_storm_of_souls_faces",
    "compile_strago_and_relm_faces",
]
