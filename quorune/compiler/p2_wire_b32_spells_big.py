"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b32_spells_big.py`` cards.

Covers all 7 cards in family ``p2-b32-spells-big``:
- Clan Defiance
- Cleansing Beam
- Cloud's Limit Break
- Collective Voyage
- Commander's Insight
- Divine Reckoning
- Heaven // Earth

Each handler preserves already-exact nodes (such as ``Flashback {5}{W}{W}`` on
Divine Reckoning under ``ordinary-fixed-mana-flashback-v1`` and ``Aftermath`` on
Earth under ``fixed-public-cast-lifecycle-v1``) and replaces only the card's
residual nodes with typed, capability-gated ``OracleNode`` entries
(``lowerable=False`` because the helpers execute outside generic
``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card / face names
CLAN_DEFIANCE_NAME = "Clan Defiance"
CLEANSING_BEAM_NAME = "Cleansing Beam"
CLOUDS_LIMIT_BREAK_NAME = "Cloud's Limit Break"
COLLECTIVE_VOYAGE_NAME = "Collective Voyage"
COMMANDERS_INSIGHT_NAME = "Commander's Insight"
DIVINE_RECKONING_NAME = "Divine Reckoning"
HEAVEN_NAME = "Heaven"
EARTH_NAME = "Earth"
HEAVEN_EARTH_NAME = "Heaven // Earth"

# Capability IDs
CLAN_DEFIANCE_CAPABILITY = "spell.modal.clan_defiance_shared_x_damage"
CLEANSING_BEAM_CAPABILITY = "spell.radiance.cleansing_beam_two_damage"
CLOUDS_LIMIT_BREAK_CAPABILITY = "spell.tiered.clouds_limit_break_destroy_tapped"
COLLECTIVE_VOYAGE_CAPABILITY = "spell.join_forces.collective_voyage_basic_ramp"
COMMANDERS_INSIGHT_CAPABILITY = "spell.draw.commanders_insight_x_plus_casts"
DIVINE_RECKONING_CAPABILITY = "spell.wipe.divine_reckoning_apnap_keep_one"
HEAVEN_EARTH_CAPABILITY = "spell.aftermath.heaven_earth_split_x_damage"

P2_B32_SPELLS_BIG_CAPABILITIES: dict[str, str] = {
    CLAN_DEFIANCE_NAME: CLAN_DEFIANCE_CAPABILITY,
    CLEANSING_BEAM_NAME: CLEANSING_BEAM_CAPABILITY,
    CLOUDS_LIMIT_BREAK_NAME: CLOUDS_LIMIT_BREAK_CAPABILITY,
    COLLECTIVE_VOYAGE_NAME: COLLECTIVE_VOYAGE_CAPABILITY,
    COMMANDERS_INSIGHT_NAME: COMMANDERS_INSIGHT_CAPABILITY,
    DIVINE_RECKONING_NAME: DIVINE_RECKONING_CAPABILITY,
    HEAVEN_EARTH_NAME: HEAVEN_EARTH_CAPABILITY,
}

P2_B32_SPELLS_BIG_ORACLE_IDS: dict[str, str] = {
    CLAN_DEFIANCE_NAME: "abcf5e77-88fc-4b76-a1e8-907a5b27d612",
    CLEANSING_BEAM_NAME: "5c208258-f987-4d41-8eee-62e188d47ffb",
    CLOUDS_LIMIT_BREAK_NAME: "93df61b5-6abe-4603-9a6e-cba90a834173",
    COLLECTIVE_VOYAGE_NAME: "00f82f84-81a5-45e5-9c35-9d627a180950",
    COMMANDERS_INSIGHT_NAME: "54d7d7f8-22cd-4859-b203-924d248b422b",
    DIVINE_RECKONING_NAME: "15d8b339-7520-43c9-b2dc-4a936357042b",
    HEAVEN_EARTH_NAME: "03d3fee8-f7de-4152-8c18-6d279cc6c125",
}

# Dependency tuples
CLAN_DEFIANCE_DEPENDENCIES: tuple[str, ...] = (CLAN_DEFIANCE_CAPABILITY,)
CLEANSING_BEAM_DEPENDENCIES: tuple[str, ...] = (CLEANSING_BEAM_CAPABILITY,)
CLOUDS_LIMIT_BREAK_DEPENDENCIES: tuple[str, ...] = (CLOUDS_LIMIT_BREAK_CAPABILITY,)
COLLECTIVE_VOYAGE_DEPENDENCIES: tuple[str, ...] = (COLLECTIVE_VOYAGE_CAPABILITY,)
COMMANDERS_INSIGHT_DEPENDENCIES: tuple[str, ...] = (COMMANDERS_INSIGHT_CAPABILITY,)
DIVINE_RECKONING_DEPENDENCIES: tuple[str, ...] = (DIVINE_RECKONING_CAPABILITY,)
HEAVEN_EARTH_DEPENDENCIES: tuple[str, ...] = (HEAVEN_EARTH_CAPABILITY,)

# Template IDs
CLAN_DEFIANCE_HEADER_TEMPLATE_ID = "clan-defiance-modal-header-v1"
CLAN_DEFIANCE_MODE_FLYING_TEMPLATE_ID = "clan-defiance-mode-flying-v1"
CLAN_DEFIANCE_MODE_NONFLYING_TEMPLATE_ID = "clan-defiance-mode-nonflying-v1"
CLAN_DEFIANCE_MODE_PLAYER_PW_TEMPLATE_ID = "clan-defiance-mode-player-pw-v1"
CLEANSING_BEAM_TEMPLATE_ID = "cleansing-beam-radiance-damage-v1"
CLOUDS_LIMIT_BREAK_TIERED_TEMPLATE_ID = "clouds-limit-break-tiered-keyword-v1"
CLOUDS_LIMIT_BREAK_CROSS_SLASH_TEMPLATE_ID = "clouds-limit-break-cross-slash-v1"
CLOUDS_LIMIT_BREAK_BLADE_BEAM_TEMPLATE_ID = "clouds-limit-break-blade-beam-v1"
CLOUDS_LIMIT_BREAK_OMNISLASH_TEMPLATE_ID = "clouds-limit-break-omnislash-v1"
COLLECTIVE_VOYAGE_TEMPLATE_ID = "collective-voyage-join-forces-ramp-v1"
COMMANDERS_INSIGHT_TEMPLATE_ID = "commanders-insight-x-plus-casts-draw-v1"
DIVINE_RECKONING_TEMPLATE_ID = "divine-reckoning-apnap-keep-one-wipe-v1"
HEAVEN_TEMPLATE_ID = "heaven-split-flying-x-damage-v1"
EARTH_TEMPLATE_ID = "earth-aftermath-nonflying-x-damage-v1"

# Canonical oracle clause texts (normalized whitespace)
_CLAN_DEFIANCE_LINES = (
    "Choose one or more —",
    "• Clan Defiance deals X damage to target creature with flying.",
    "• Clan Defiance deals X damage to target creature without flying.",
    "• Clan Defiance deals X damage to target player or planeswalker.",
)
_CLEANSING_BEAM_TEXT = (
    "Radiance — Cleansing Beam deals 2 damage to target creature and each other "
    "creature that shares a color with it."
)
_CLOUDS_LIMIT_BREAK_LINES = (
    "Tiered (Choose one additional cost.)",
    "• Cross-Slash — {0} — Destroy target tapped creature.",
    "• Blade Beam — {1} — Destroy any number of target tapped creatures with different controllers.",
    "• Omnislash — {3}{W} — Destroy all tapped creatures.",
)
_COLLECTIVE_VOYAGE_TEXT = (
    "Join forces — Starting with you, each player may pay any amount of mana. Each player "
    "searches their library for up to X basic land cards, where X is the total amount of mana "
    "paid this way, puts them onto the battlefield tapped, then shuffles."
)
_COMMANDERS_INSIGHT_TEXT = (
    "Target player draws X cards plus an additional card for each time they've cast a "
    "commander from the command zone this game."
)
_DIVINE_RECKONING_WIPE_TEXT = "Each player chooses a creature they control. Destroy the rest."
_HEAVEN_TEXT = "Heaven deals X damage to each creature with flying."
_EARTH_DAMAGE_TEXT = "Earth deals X damage to each creature without flying."


def _norm(text: str, material_line_for: Any) -> str:
    return normalize_line(material_line_for(text))


def _kept_residuals_for_nodes(face: OracleFaceIR, replaced_indices: set[int]) -> list[Any]:
    removed_ids = {
        rid
        for idx, node in enumerate(face.nodes)
        if idx in replaced_indices
        for rid in node.residual_ids
    }
    return [r for r in face.residuals if r.residual_id not in removed_ids]


def _wire_node(
    *,
    face: OracleFaceIR,
    node: OracleNode,
    residuals: list[Any],
    capability: str,
    capability_registry: Any,
    capability_profile: str,
    kind: str,
    event: str,
    template_id: str,
    effect_op: str,
    mechanics: tuple[str, ...],
    reason: str,
    active_zone: str = "stack",
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        template_id=template_id,
        effects=({"op": effect_op, "version": 1},),
        capability_deps=(capability,),
        reason=reason,
        mechanics=mechanics,
        node_id=node.node_id,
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


def compile_clan_defiance_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    specs = (
        (CLAN_DEFIANCE_HEADER_TEMPLATE_ID, "clan_defiance_modal_header"),
        (CLAN_DEFIANCE_MODE_FLYING_TEMPLATE_ID, "clan_defiance_damage_flying"),
        (CLAN_DEFIANCE_MODE_NONFLYING_TEMPLATE_ID, "clan_defiance_damage_nonflying"),
        (CLAN_DEFIANCE_MODE_PLAYER_PW_TEMPLATE_ID, "clan_defiance_damage_player_or_pw"),
    )
    for face in faces:
        if face.face_name != CLAN_DEFIANCE_NAME or len(face.nodes) != len(_CLAN_DEFIANCE_LINES):
            updated.append(face)
            continue
        if any(
            _norm(node.text, material_line_for) != _norm(expected, material_line_for)
            for node, expected in zip(face.nodes, _CLAN_DEFIANCE_LINES)
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1, 2, 3})
        new_nodes = tuple(
            _wire_node(
                face=face,
                node=node,
                residuals=residuals,
                capability=CLAN_DEFIANCE_CAPABILITY,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                kind="spell_ability",
                event="resolve",
                template_id=tmpl_id,
                effect_op=eff_op,
                mechanics=(
                    "clan-defiance-modal-x-damage",
                    "cr-700-2-modal-spells",
                    "cr-107-3-x-costs",
                ),
                reason=(
                    "Clan Defiance requires choose-one-or-more modal X damage sharing a single X "
                    "across chosen modes with partial-fizzle preservation."
                ),
            )
            for node, (tmpl_id, eff_op) in zip(face.nodes, specs)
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


def compile_cleansing_beam_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != CLEANSING_BEAM_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_CLEANSING_BEAM_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=CLEANSING_BEAM_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=CLEANSING_BEAM_TEMPLATE_ID,
            effect_op="cleansing_beam_radiance_damage",
            mechanics=(
                "cleansing-beam-radiance",
                "cr-105-4-sharing-colors",
                "cr-608-2b-illegal-targets",
            ),
            reason=(
                "Cleansing Beam requires Radiance 2 damage to a single targeted creature and "
                "all other creatures sharing a color with it on resolution."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_clouds_limit_break_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    specs = (
        ("keyword_ability", "cast", CLOUDS_LIMIT_BREAK_TIERED_TEMPLATE_ID, "clouds_limit_break_tiered_cost"),
        ("spell_ability", "resolve", CLOUDS_LIMIT_BREAK_CROSS_SLASH_TEMPLATE_ID, "clouds_limit_break_cross_slash"),
        ("spell_ability", "resolve", CLOUDS_LIMIT_BREAK_BLADE_BEAM_TEMPLATE_ID, "clouds_limit_break_blade_beam"),
        ("spell_ability", "resolve", CLOUDS_LIMIT_BREAK_OMNISLASH_TEMPLATE_ID, "clouds_limit_break_omnislash"),
    )
    for face in faces:
        if face.face_name != CLOUDS_LIMIT_BREAK_NAME or len(face.nodes) != len(_CLOUDS_LIMIT_BREAK_LINES):
            updated.append(face)
            continue
        if any(
            _norm(node.text, material_line_for) != _norm(expected, material_line_for)
            for node, expected in zip(face.nodes, _CLOUDS_LIMIT_BREAK_LINES)
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1, 2, 3})
        new_nodes = tuple(
            _wire_node(
                face=face,
                node=node,
                residuals=residuals,
                capability=CLOUDS_LIMIT_BREAK_CAPABILITY,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                kind=kind,
                event=event,
                template_id=tmpl_id,
                effect_op=eff_op,
                mechanics=(
                    "clouds-limit-break-tiered",
                    "cr-702-183a-tiered",
                    "cr-700-2-modal-spells",
                ),
                reason=(
                    "Cloud's Limit Break requires Tiered additional-cost modal selection "
                    "and tapped-creature destruction modes."
                ),
            )
            for node, (kind, event, tmpl_id, eff_op) in zip(face.nodes, specs)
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


def compile_collective_voyage_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != COLLECTIVE_VOYAGE_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_COLLECTIVE_VOYAGE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=COLLECTIVE_VOYAGE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=COLLECTIVE_VOYAGE_TEMPLATE_ID,
            effect_op="collective_voyage_join_forces_ramp",
            mechanics=(
                "collective-voyage-join-forces",
                "cr-701-19-search",
                "cr-101-4-apnap-order",
            ),
            reason=(
                "Collective Voyage requires Join forces mana contribution starting with the "
                "caster and mandatory basic-land library search/shuffle for every player."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_commanders_insight_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != COMMANDERS_INSIGHT_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_COMMANDERS_INSIGHT_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=COMMANDERS_INSIGHT_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=COMMANDERS_INSIGHT_TEMPLATE_ID,
            effect_op="commanders_insight_x_plus_casts_draw",
            mechanics=(
                "commanders-insight-draw",
                "cr-121-drawing-a-card",
                "cr-903-commander-format",
            ),
            reason=(
                "Commander's Insight requires drawing X plus the target player's own "
                "commander-from-command-zone cast count."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0,),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_divine_reckoning_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != DIVINE_RECKONING_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_DIVINE_RECKONING_WIPE_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact Flashback node (face.nodes[1]) untouched.
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=DIVINE_RECKONING_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=DIVINE_RECKONING_TEMPLATE_ID,
            effect_op="divine_reckoning_apnap_keep_one_wipe",
            mechanics=(
                "divine-reckoning-apnap-wipe",
                "cr-101-4-apnap-order",
                "cr-701-7-destroy",
            ),
            reason=(
                "Divine Reckoning requires APNAP creature selection where players see prior "
                "choices and all unchosen non-indestructible creatures are destroyed."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0, face.nodes[1]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_heaven_earth_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name == HEAVEN_NAME and len(face.nodes) == 1:
            if _norm(face.nodes[0].text, material_line_for) != _norm(_HEAVEN_TEXT, material_line_for):
                updated.append(face)
                continue
            residuals = _kept_residuals_for_nodes(face, {0})
            node0 = _wire_node(
                face=face,
                node=face.nodes[0],
                residuals=residuals,
                capability=HEAVEN_EARTH_CAPABILITY,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                kind="spell_ability",
                event="resolve",
                template_id=HEAVEN_TEMPLATE_ID,
                effect_op="heaven_damage_creatures_with_flying",
                mechanics=(
                    "heaven-earth-aftermath-split",
                    "cr-702-127a-aftermath",
                    "cr-709-split-cards",
                ),
                reason=(
                    "Heaven // Earth requires split Aftermath characteristics and X damage "
                    "to creatures with flying on the Heaven half."
                ),
            )
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=(node0,),
                    residuals=tuple(residuals),
                )
            )
            continue

        if face.face_name == EARTH_NAME and len(face.nodes) == 2:
            if _norm(face.nodes[1].text, material_line_for) != _norm(_EARTH_DAMAGE_TEXT, material_line_for):
                updated.append(face)
                continue
            # Preserve already-exact Aftermath node (face.nodes[0]) untouched.
            residuals = _kept_residuals_for_nodes(face, {1})
            node1 = _wire_node(
                face=face,
                node=face.nodes[1],
                residuals=residuals,
                capability=HEAVEN_EARTH_CAPABILITY,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                kind="spell_ability",
                event="resolve",
                template_id=EARTH_TEMPLATE_ID,
                effect_op="earth_damage_creatures_without_flying",
                mechanics=(
                    "heaven-earth-aftermath-split",
                    "cr-702-127a-aftermath",
                    "cr-709-split-cards",
                ),
                reason=(
                    "Heaven // Earth requires split Aftermath characteristics and X damage "
                    "to creatures without flying on the Earth half."
                ),
            )
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=(face.nodes[0], node1),
                    residuals=tuple(residuals),
                )
            )
            continue

        updated.append(face)
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({CLAN_DEFIANCE_NAME}),
        compile_fn=compile_clan_defiance_faces,
        required_capabilities=CLAN_DEFIANCE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({CLEANSING_BEAM_NAME}),
        compile_fn=compile_cleansing_beam_faces,
        required_capabilities=CLEANSING_BEAM_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({CLOUDS_LIMIT_BREAK_NAME}),
        compile_fn=compile_clouds_limit_break_faces,
        required_capabilities=CLOUDS_LIMIT_BREAK_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({COLLECTIVE_VOYAGE_NAME}),
        compile_fn=compile_collective_voyage_faces,
        required_capabilities=COLLECTIVE_VOYAGE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({COMMANDERS_INSIGHT_NAME}),
        compile_fn=compile_commanders_insight_faces,
        required_capabilities=COMMANDERS_INSIGHT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DIVINE_RECKONING_NAME}),
        compile_fn=compile_divine_reckoning_faces,
        required_capabilities=DIVINE_RECKONING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({HEAVEN_NAME, EARTH_NAME}),
        compile_fn=compile_heaven_earth_faces,
        required_capabilities=HEAVEN_EARTH_DEPENDENCIES,
    ),
)

__all__ = [
    "CLAN_DEFIANCE_CAPABILITY",
    "CLAN_DEFIANCE_DEPENDENCIES",
    "CLAN_DEFIANCE_HEADER_TEMPLATE_ID",
    "CLAN_DEFIANCE_MODE_FLYING_TEMPLATE_ID",
    "CLAN_DEFIANCE_MODE_NONFLYING_TEMPLATE_ID",
    "CLAN_DEFIANCE_MODE_PLAYER_PW_TEMPLATE_ID",
    "CLAN_DEFIANCE_NAME",
    "CLEANSING_BEAM_CAPABILITY",
    "CLEANSING_BEAM_DEPENDENCIES",
    "CLEANSING_BEAM_NAME",
    "CLEANSING_BEAM_TEMPLATE_ID",
    "CLOUDS_LIMIT_BREAK_BLADE_BEAM_TEMPLATE_ID",
    "CLOUDS_LIMIT_BREAK_CAPABILITY",
    "CLOUDS_LIMIT_BREAK_CROSS_SLASH_TEMPLATE_ID",
    "CLOUDS_LIMIT_BREAK_DEPENDENCIES",
    "CLOUDS_LIMIT_BREAK_NAME",
    "CLOUDS_LIMIT_BREAK_OMNISLASH_TEMPLATE_ID",
    "CLOUDS_LIMIT_BREAK_TIERED_TEMPLATE_ID",
    "COLLECTIVE_VOYAGE_CAPABILITY",
    "COLLECTIVE_VOYAGE_DEPENDENCIES",
    "COLLECTIVE_VOYAGE_NAME",
    "COLLECTIVE_VOYAGE_TEMPLATE_ID",
    "COMMANDERS_INSIGHT_CAPABILITY",
    "COMMANDERS_INSIGHT_DEPENDENCIES",
    "COMMANDERS_INSIGHT_NAME",
    "COMMANDERS_INSIGHT_TEMPLATE_ID",
    "DIVINE_RECKONING_CAPABILITY",
    "DIVINE_RECKONING_DEPENDENCIES",
    "DIVINE_RECKONING_NAME",
    "DIVINE_RECKONING_TEMPLATE_ID",
    "EARTH_NAME",
    "EARTH_TEMPLATE_ID",
    "HEAVEN_EARTH_CAPABILITY",
    "HEAVEN_EARTH_DEPENDENCIES",
    "HEAVEN_EARTH_NAME",
    "HEAVEN_NAME",
    "HEAVEN_TEMPLATE_ID",
    "P2_B32_SPELLS_BIG_CAPABILITIES",
    "P2_B32_SPELLS_BIG_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "compile_clan_defiance_faces",
    "compile_cleansing_beam_faces",
    "compile_clouds_limit_break_faces",
    "compile_collective_voyage_faces",
    "compile_commanders_insight_faces",
    "compile_divine_reckoning_faces",
    "compile_heaven_earth_faces",
]
