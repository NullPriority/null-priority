"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b37.py`` cards.

Covers all 7 cards in family ``p2-b37``:
- Magma Opus (preserves already-exact ``create-fixed-treasure-token-v1`` discard ability)
- Mana-Charged Dragon (preserves already-exact ``printed-keyword-list-v1`` Flying, trample)
- Manaform Hellkite (preserves already-exact ``printed-keyword-list-v1`` Flying)
- Manifold Insights
- Marshland Bloodcaster (preserves already-exact ``printed-keyword-list-v1`` Flying)
- Marvo, Deep Operative
- Melek, Izzet Paragon (already 100% exact in base compiler; left completely untouched)

Each handler preserves already-exact nodes untouched and replaces only the card's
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
MAGMA_OPUS_NAME = "Magma Opus"
MANA_CHARGED_DRAGON_NAME = "Mana-Charged Dragon"
MANAFORM_HELLKITE_NAME = "Manaform Hellkite"
MANIFOLD_INSIGHTS_NAME = "Manifold Insights"
MARSHLAND_BLOODCASTER_NAME = "Marshland Bloodcaster"
MARVO_DEEP_OPERATIVE_NAME = "Marvo, Deep Operative"
MELEK_IZZET_PARAGON_NAME = "Melek, Izzet Paragon"

# Capability IDs (6 newly wired cards; Melek is already exact in base compiler)
MAGMA_OPUS_CAPABILITY = "spell.mixed.magma_opus_damage_tap_elemental_draw"
MANA_CHARGED_DRAGON_CAPABILITY = "trigger.join_forces.mana_charged_dragon_attack_block_pump"
MANAFORM_HELLKITE_CAPABILITY = "trigger.spell_cast.manaform_hellkite_mana_spent_dragon_illusion"
MANIFOLD_INSIGHTS_CAPABILITY = "spell.library_reveal.manifold_insights_opponent_nonland_pick"
MARSHLAND_BLOODCASTER_CAPABILITY = "activation.alt_cost.marshland_bloodcaster_next_spell_life"
MARVO_DEEP_OPERATIVE_CAPABILITY = "trigger.attack.marvo_clash_and_win_free_cast"

P2_B37_CAPABILITIES: dict[str, str] = {
    MAGMA_OPUS_NAME: MAGMA_OPUS_CAPABILITY,
    MANA_CHARGED_DRAGON_NAME: MANA_CHARGED_DRAGON_CAPABILITY,
    MANAFORM_HELLKITE_NAME: MANAFORM_HELLKITE_CAPABILITY,
    MANIFOLD_INSIGHTS_NAME: MANIFOLD_INSIGHTS_CAPABILITY,
    MARSHLAND_BLOODCASTER_NAME: MARSHLAND_BLOODCASTER_CAPABILITY,
    MARVO_DEEP_OPERATIVE_NAME: MARVO_DEEP_OPERATIVE_CAPABILITY,
}

P2_B37_ORACLE_IDS: dict[str, str] = {
    MAGMA_OPUS_NAME: "985f9dd7-e693-48ff-9dd6-a1a3cbaa236b",
    MANA_CHARGED_DRAGON_NAME: "87354a7b-01be-419e-b383-4c28e12a2f2b",
    MANAFORM_HELLKITE_NAME: "f426aa1a-e1dc-4563-b450-2e23d6bd980b",
    MANIFOLD_INSIGHTS_NAME: "9c793037-6ba8-400a-b24d-6032141e8dae",
    MARSHLAND_BLOODCASTER_NAME: "5ecf35b1-0bfd-4c60-a791-5a3b918dd630",
    MARVO_DEEP_OPERATIVE_NAME: "317ab0b3-1163-4893-a881-4c397feb213d",
    MELEK_IZZET_PARAGON_NAME: "095d9719-0db6-43de-8e4f-a0035a4c65ed",
}

# Dependency tuples
MAGMA_OPUS_DEPENDENCIES: tuple[str, ...] = (MAGMA_OPUS_CAPABILITY,)
MANA_CHARGED_DRAGON_DEPENDENCIES: tuple[str, ...] = (MANA_CHARGED_DRAGON_CAPABILITY,)
MANAFORM_HELLKITE_DEPENDENCIES: tuple[str, ...] = (MANAFORM_HELLKITE_CAPABILITY,)
MANIFOLD_INSIGHTS_DEPENDENCIES: tuple[str, ...] = (MANIFOLD_INSIGHTS_CAPABILITY,)
MARSHLAND_BLOODCASTER_DEPENDENCIES: tuple[str, ...] = (MARSHLAND_BLOODCASTER_CAPABILITY,)
MARVO_DEEP_OPERATIVE_DEPENDENCIES: tuple[str, ...] = (MARVO_DEEP_OPERATIVE_CAPABILITY,)

# Template IDs
MAGMA_OPUS_TEMPLATE_ID = "magma-opus-divided-damage-tap-token-draw-v1"
MANA_CHARGED_DRAGON_TEMPLATE_ID = "mana-charged-dragon-join-forces-pump-v1"
MANAFORM_HELLKITE_TEMPLATE_ID = "manaform-hellkite-noncreature-illusion-token-v1"
MANIFOLD_INSIGHTS_TEMPLATE_ID = "manifold-insights-opponent-nonland-pick-v1"
MARSHLAND_BLOODCASTER_TEMPLATE_ID = "marshland-bloodcaster-next-spell-life-v1"
MARVO_CLASH_TEMPLATE_ID = "marvo-deep-operative-attack-clash-v1"
MARVO_WIN_CLASH_TEMPLATE_ID = "marvo-deep-operative-win-clash-free-cast-v1"

# Canonical oracle clause texts (normalized whitespace)
_MAGMA_OPUS_SPELL_TEXT = (
    "Magma Opus deals 4 damage divided as you choose among any number of targets. "
    "Tap two target permanents. Create a 4/4 blue and red Elemental creature token. "
    "Draw two cards."
)
_MANA_CHARGED_DRAGON_TRIGGER_TEXT = (
    "Join forces — Whenever this creature attacks or blocks, each player starting with you "
    "may pay any amount of mana. This creature gets +X/+0 until end of turn, where X is the "
    "total amount of mana paid this way."
)
_MANAFORM_HELLKITE_TRIGGER_TEXT = (
    "Whenever you cast a noncreature spell, create an X/X red Dragon Illusion creature token "
    "with flying and haste, where X is the amount of mana spent to cast that spell. "
    "Exile that token at the beginning of the next end step."
)
_MANIFOLD_INSIGHTS_TEXT = (
    "Reveal the top ten cards of your library. Starting with the next opponent in turn order, "
    "each opponent chooses a different nonland card from among them. Put the chosen cards into "
    "your hand and the rest on the bottom of your library in a random order."
)
_MARSHLAND_BLOODCASTER_ACT_TEXT = (
    "{1}{B}, {T}: Rather than pay the mana cost of the next spell you cast this turn, "
    "you may pay life equal to that spell's mana value."
)
_MARVO_ATTACK_TEXT = (
    "Whenever Marvo attacks, clash with defending player. (Each clashing player reveals the "
    "top card of their library, then puts that card on their choice of the top or bottom. "
    "A player wins if their card had a greater mana value.)"
)
_MARVO_WIN_CLASH_TEXT = (
    "Whenever you win a clash, draw a card. Then you may cast a spell from your hand with "
    "mana value 8 or less without paying its mana cost."
)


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


def compile_magma_opus_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MAGMA_OPUS_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_MAGMA_OPUS_SPELL_TEXT, material_line_for):
            updated.append(face)
            continue
        # Preserve already-exact Treasure discard activated ability (face.nodes[1]) untouched.
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=MAGMA_OPUS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=MAGMA_OPUS_TEMPLATE_ID,
            effect_op="magma_opus_divided_damage_tap_token_draw",
            mechanics=(
                "magma-opus-divided-damage",
                "cr-601-2d-divided-damage",
                "cr-608-2b-illegal-targets",
            ),
            reason=(
                "Magma Opus requires cast-time divided 4 damage across 1-4 targets, "
                "2 distinct target permanents to tap, full-fizzle check, 4/4 U/R Elemental "
                "token creation, and drawing two cards."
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


def compile_mana_charged_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MANA_CHARGED_DRAGON_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(
            _MANA_CHARGED_DRAGON_TRIGGER_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        # Preserve already-exact Flying, trample keyword node (face.nodes[0]) untouched.
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=MANA_CHARGED_DRAGON_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.attacks_or_blocks",
            active_zone="battlefield",
            template_id=MANA_CHARGED_DRAGON_TEMPLATE_ID,
            effect_op="mana_charged_dragon_join_forces_pump",
            mechanics=(
                "mana-charged-dragon-join-forces",
                "cr-101-4-apnap-order",
                "cr-207-2c-ability-word-join-forces",
            ),
            reason=(
                "Mana-Charged Dragon requires Join forces APNAP mana payments on attack "
                "or block granting +X/+0 until end of turn."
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
    return tuple(updated)


def compile_manaform_hellkite_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MANAFORM_HELLKITE_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(
            _MANAFORM_HELLKITE_TRIGGER_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        # Preserve already-exact Flying keyword node (face.nodes[0]) untouched.
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=MANAFORM_HELLKITE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="spell.cast",
            active_zone="battlefield",
            template_id=MANAFORM_HELLKITE_TEMPLATE_ID,
            effect_op="manaform_hellkite_noncreature_illusion_token",
            mechanics=(
                "manaform-hellkite-mana-spent-token",
                "cr-601-2h-mana-spent",
                "cr-603-7-delayed-trigger",
            ),
            reason=(
                "Manaform Hellkite requires tracking actual mana spent on a noncreature "
                "spell cast to create an X/X flying haste Dragon Illusion token and exile "
                "it at the beginning of the next end step."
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
    return tuple(updated)


def compile_manifold_insights_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MANIFOLD_INSIGHTS_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(
            _MANIFOLD_INSIGHTS_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=MANIFOLD_INSIGHTS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="resolve",
            template_id=MANIFOLD_INSIGHTS_TEMPLATE_ID,
            effect_op="manifold_insights_opponent_nonland_pick",
            mechanics=(
                "manifold-insights-reveal-pick",
                "cr-101-4-turn-order",
                "cr-701-16-reveal",
            ),
            reason=(
                "Manifold Insights requires revealing the top ten cards, turn-order "
                "distinct nonland opponent choices (with shortage auto-hand rule), and "
                "random-order bottom placement atomically."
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


def compile_marshland_bloodcaster_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MARSHLAND_BLOODCASTER_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(
            _MARSHLAND_BLOODCASTER_ACT_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        # Preserve already-exact Flying keyword node (face.nodes[0]) untouched.
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=MARSHLAND_BLOODCASTER_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            active_zone="battlefield",
            template_id=MARSHLAND_BLOODCASTER_TEMPLATE_ID,
            effect_op="marshland_bloodcaster_next_spell_life",
            mechanics=(
                "marshland-bloodcaster-life-alt-cost",
                "cr-118-9-alternative-costs",
                "cr-107-3b-x-zero-alternative",
            ),
            reason=(
                "Marshland Bloodcaster requires a one-shot next-spell alternative cost "
                "allowing life equal to mana value (forcing X=0, incompatible with other "
                "alternative costs, consumed even if declined)."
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
    return tuple(updated)


def compile_marvo_deep_operative_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MARVO_DEEP_OPERATIVE_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if (
            _norm(face.nodes[0].text, material_line_for) != _norm(_MARVO_ATTACK_TEXT, material_line_for)
            or _norm(face.nodes[1].text, material_line_for) != _norm(_MARVO_WIN_CLASH_TEXT, material_line_for)
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=MARVO_DEEP_OPERATIVE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.attacks",
            active_zone="battlefield",
            template_id=MARVO_CLASH_TEMPLATE_ID,
            effect_op="marvo_attack_clash",
            mechanics=(
                "marvo-attack-clash",
                "cr-701-30-clash",
            ),
            reason=(
                "Marvo, Deep Operative requires clash resolution with the defending player "
                "on attack (top-card reveal, optional top/bottom placement, MV comparison)."
            ),
        )
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=MARVO_DEEP_OPERATIVE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="clash.won",
            active_zone="battlefield",
            template_id=MARVO_WIN_CLASH_TEMPLATE_ID,
            effect_op="marvo_win_clash_draw_free_cast",
            mechanics=(
                "marvo-win-clash-free-cast",
                "cr-701-30-clash",
                "cr-118-9-without-paying-mana-cost",
            ),
            reason=(
                "Marvo, Deep Operative requires drawing a card on winning a clash and "
                "optionally casting a spell from hand with mana value 8 or less without "
                "paying its mana cost."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0, node1),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({MAGMA_OPUS_NAME}),
        compile_fn=compile_magma_opus_faces,
        required_capabilities=MAGMA_OPUS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MANA_CHARGED_DRAGON_NAME}),
        compile_fn=compile_mana_charged_dragon_faces,
        required_capabilities=MANA_CHARGED_DRAGON_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MANAFORM_HELLKITE_NAME}),
        compile_fn=compile_manaform_hellkite_faces,
        required_capabilities=MANAFORM_HELLKITE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MANIFOLD_INSIGHTS_NAME}),
        compile_fn=compile_manifold_insights_faces,
        required_capabilities=MANIFOLD_INSIGHTS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MARSHLAND_BLOODCASTER_NAME}),
        compile_fn=compile_marshland_bloodcaster_faces,
        required_capabilities=MARSHLAND_BLOODCASTER_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MARVO_DEEP_OPERATIVE_NAME}),
        compile_fn=compile_marvo_deep_operative_faces,
        required_capabilities=MARVO_DEEP_OPERATIVE_DEPENDENCIES,
    ),
)

__all__ = [
    "MAGMA_OPUS_CAPABILITY",
    "MAGMA_OPUS_DEPENDENCIES",
    "MAGMA_OPUS_NAME",
    "MAGMA_OPUS_TEMPLATE_ID",
    "MANAFORM_HELLKITE_CAPABILITY",
    "MANAFORM_HELLKITE_DEPENDENCIES",
    "MANAFORM_HELLKITE_NAME",
    "MANAFORM_HELLKITE_TEMPLATE_ID",
    "MANA_CHARGED_DRAGON_CAPABILITY",
    "MANA_CHARGED_DRAGON_DEPENDENCIES",
    "MANA_CHARGED_DRAGON_NAME",
    "MANA_CHARGED_DRAGON_TEMPLATE_ID",
    "MANIFOLD_INSIGHTS_CAPABILITY",
    "MANIFOLD_INSIGHTS_DEPENDENCIES",
    "MANIFOLD_INSIGHTS_NAME",
    "MANIFOLD_INSIGHTS_TEMPLATE_ID",
    "MARSHLAND_BLOODCASTER_CAPABILITY",
    "MARSHLAND_BLOODCASTER_DEPENDENCIES",
    "MARSHLAND_BLOODCASTER_NAME",
    "MARSHLAND_BLOODCASTER_TEMPLATE_ID",
    "MARVO_CLASH_TEMPLATE_ID",
    "MARVO_DEEP_OPERATIVE_CAPABILITY",
    "MARVO_DEEP_OPERATIVE_DEPENDENCIES",
    "MARVO_DEEP_OPERATIVE_NAME",
    "MARVO_WIN_CLASH_TEMPLATE_ID",
    "MELEK_IZZET_PARAGON_NAME",
    "P2_B37_CAPABILITIES",
    "P2_B37_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "compile_magma_opus_faces",
    "compile_mana_charged_dragon_faces",
    "compile_manaform_hellkite_faces",
    "compile_manifold_insights_faces",
    "compile_marshland_bloodcaster_faces",
    "compile_marvo_deep_operative_faces",
]
