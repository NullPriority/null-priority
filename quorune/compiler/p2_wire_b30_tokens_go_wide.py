"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b30_tokens_go_wide.py`` cards.

Covers all 6 cards in family ``p2-b30-tokens-go-wide``:
- Decree of Justice
- Blinkmoth Urn
- Folk Hero
- Gahiji, Honored One
- Druid of Purification
- Druidic Satchel

Each handler preserves already-exact nodes (such as Decree of Justice's Angel token spell
effect and ordinary Cycling ``{2}{W}`` activation) and replaces only the residual nodes
with typed, capability-gated ``OracleNode`` entries (``lowerable=False`` because the
helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card names
DECREE_OF_JUSTICE_NAME = "Decree of Justice"
BLINKMOTH_URN_NAME = "Blinkmoth Urn"
FOLK_HERO_NAME = "Folk Hero"
GAHIJI_HONORED_ONE_NAME = "Gahiji, Honored One"
DRUID_OF_PURIFICATION_NAME = "Druid of Purification"
DRUIDIC_SATCHEL_NAME = "Druidic Satchel"

# Oracle IDs (pinned catalog)
DECREE_OF_JUSTICE_ORACLE_ID = "67a98359-6f02-4556-ad47-c01b643686d6"
BLINKMOTH_URN_ORACLE_ID = "08497e8f-3521-48e4-a1e7-c192b485d891"
FOLK_HERO_ORACLE_ID = "c5126d6e-969c-4034-98e3-f8653163346f"
GAHIJI_HONORED_ONE_ORACLE_ID = "110d5d45-7174-4d1b-9e9c-e1ccd950ee3b"
DRUID_OF_PURIFICATION_ORACLE_ID = "5bb32efd-9e58-4021-bbda-4ffccfa1d601"
DRUIDIC_SATCHEL_ORACLE_ID = "75a4ddf5-1b3c-4dde-a6e4-4346e46cebf1"

P2_B30_TOKENS_GO_WIDE_ORACLE_IDS: dict[str, str] = {
    DECREE_OF_JUSTICE_NAME: DECREE_OF_JUSTICE_ORACLE_ID,
    BLINKMOTH_URN_NAME: BLINKMOTH_URN_ORACLE_ID,
    FOLK_HERO_NAME: FOLK_HERO_ORACLE_ID,
    GAHIJI_HONORED_ONE_NAME: GAHIJI_HONORED_ONE_ORACLE_ID,
    DRUID_OF_PURIFICATION_NAME: DRUID_OF_PURIFICATION_ORACLE_ID,
    DRUIDIC_SATCHEL_NAME: DRUIDIC_SATCHEL_ORACLE_ID,
}

# Capability IDs
DECREE_OF_JUSTICE_CAPABILITY = "trigger.cycle.optional_pay_x_create_soldier_tokens"
BLINKMOTH_URN_CAPABILITY = "trigger.step.first_main_untapped_artifact_count_colorless_mana"
FOLK_HERO_CAPABILITY = "static.background.owned_commanders_shared_creature_type_cast_draw_opt"
GAHIJI_HONORED_ONE_CAPABILITY = "trigger.attack.opponent_or_pw_power_pump"
DRUID_OF_PURIFICATION_CAPABILITY = "trigger.etb.apnap_optional_nontarget_artifact_enchantment_destroy"
DRUIDIC_SATCHEL_CAPABILITY = "activated.reveal_top.creature_token_land_battlefield_else_life"

P2_B30_TOKENS_GO_WIDE_CAPABILITIES: dict[str, str] = {
    DECREE_OF_JUSTICE_NAME: DECREE_OF_JUSTICE_CAPABILITY,
    BLINKMOTH_URN_NAME: BLINKMOTH_URN_CAPABILITY,
    FOLK_HERO_NAME: FOLK_HERO_CAPABILITY,
    GAHIJI_HONORED_ONE_NAME: GAHIJI_HONORED_ONE_CAPABILITY,
    DRUID_OF_PURIFICATION_NAME: DRUID_OF_PURIFICATION_CAPABILITY,
    DRUIDIC_SATCHEL_NAME: DRUIDIC_SATCHEL_CAPABILITY,
}

# Required capability tuples
DECREE_OF_JUSTICE_DEPENDENCIES: tuple[str, ...] = (DECREE_OF_JUSTICE_CAPABILITY,)
BLINKMOTH_URN_DEPENDENCIES: tuple[str, ...] = (BLINKMOTH_URN_CAPABILITY,)
FOLK_HERO_DEPENDENCIES: tuple[str, ...] = (FOLK_HERO_CAPABILITY,)
GAHIJI_HONORED_ONE_DEPENDENCIES: tuple[str, ...] = (GAHIJI_HONORED_ONE_CAPABILITY,)
DRUID_OF_PURIFICATION_DEPENDENCIES: tuple[str, ...] = (DRUID_OF_PURIFICATION_CAPABILITY,)
DRUIDIC_SATCHEL_DEPENDENCIES: tuple[str, ...] = (DRUIDIC_SATCHEL_CAPABILITY,)

# Canonical oracle clause texts (normalized whitespace) for exact matching.
_DECREE_CYCLING_TRIGGER_TEXT = (
    "When you cycle this card, you may pay {X}. If you do, create X 1/1 white Soldier creature tokens."
)
_BLINKMOTH_URN_TEXT = (
    "At the beginning of each player's first main phase, if this artifact is untapped, "
    "that player adds {C} for each artifact they control."
)
_FOLK_HERO_TEXT = (
    'Commander creatures you own have "Whenever you cast a spell that shares a creature type '
    'with this creature, draw a card. This ability triggers only once each turn."'
)
_GAHIJI_TEXT = (
    "Whenever a creature attacks one of your opponents or a planeswalker an opponent controls, "
    "that creature gets +2/+0 until end of turn."
)
_DRUID_OF_PURIFICATION_TEXT = (
    "When this creature enters, starting with you, each player may choose an artifact or "
    "enchantment you don't control. Destroy each permanent chosen this way."
)
_DRUIDIC_SATCHEL_TEXT = (
    "{2}, {T}: Reveal the top card of your library. If it's a creature card, create a 1/1 green "
    "Saproling creature token. If it's a land card, put that card onto the battlefield under your "
    "control. If it's a noncreature, nonland card, you gain 2 life."
)

# Template IDs
DECREE_CYCLING_TRIGGER_TEMPLATE_ID = "decree-of-justice-cycling-trigger-v1"
BLINKMOTH_URN_TEMPLATE_ID = "blinkmoth-urn-first-main-mana-v1"
FOLK_HERO_TEMPLATE_ID = "folk-hero-background-cast-draw-v1"
GAHIJI_TEMPLATE_ID = "gahiji-honored-one-attack-pump-v1"
DRUID_OF_PURIFICATION_TEMPLATE_ID = "druid-of-purification-etb-apnap-destroy-v1"
DRUIDIC_SATCHEL_TEMPLATE_ID = "druidic-satchel-reveal-top-v1"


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
    active_zone: str = "battlefield",
    event_condition: dict[str, Any] | None = None,
) -> OracleNode:
    spec = NodeWireSpec(
        kind=kind,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        template_id=template_id,
        effects=({"op": effect_op, "schema_version": 1},),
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


def compile_decree_of_justice_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Decree of Justice's cycling triggered ability while keeping nodes 0 & 1 intact."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != DECREE_OF_JUSTICE_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if not face.nodes[0].exact or not face.nodes[1].exact:
            updated.append(face)
            continue
        if _norm(face.nodes[2].text, material_line_for) != _norm(_DECREE_CYCLING_TRIGGER_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {2})
        node2 = _wire_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            capability=DECREE_OF_JUSTICE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="card.cycled.self",
            active_zone=face.nodes[2].active_zone or "hand",
            template_id=DECREE_CYCLING_TRIGGER_TEMPLATE_ID,
            effect_op="decree_of_justice_cycling_trigger",
            mechanics=(
                "decree-of-justice-cycling-trigger",
                "cr-702-29-cycling",
                "cr-603-2-triggered-abilities",
            ),
            reason=(
                "Decree of Justice requires a cycling-triggered optional {X} payment that "
                "creates X 1/1 white Soldier tokens independently of the cycling draw."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(face.nodes[0], face.nodes[1], node2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_blinkmoth_urn_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Blinkmoth Urn's first-main-phase intervening-if artifact-count mana trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != BLINKMOTH_URN_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_BLINKMOTH_URN_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=BLINKMOTH_URN_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"phase": "precombat_main", "is_first_main_phase": True, "source_untapped": True},
            template_id=BLINKMOTH_URN_TEMPLATE_ID,
            effect_op="blinkmoth_urn_first_main_mana",
            mechanics=(
                "blinkmoth-urn-first-main-mana",
                "cr-505-1-main-phase",
                "cr-603-4-intervening-if",
            ),
            reason=(
                "Blinkmoth Urn requires a precombat-main intervening-if untapped trigger "
                "adding {C} per artifact the active player controls."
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


def compile_folk_hero_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Folk Hero's Background static grant of once-per-turn shared-type cast draw."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FOLK_HERO_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_FOLK_HERO_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=FOLK_HERO_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=FOLK_HERO_TEMPLATE_ID,
            effect_op="folk_hero_background_cast_draw",
            mechanics=(
                "folk-hero-background-cast-draw",
                "cr-613-1f-ability-granting",
                "cr-603-2-triggered-abilities",
                "cr-903-3-commander",
            ),
            reason=(
                "Folk Hero requires granting owned commander creatures a once-per-turn "
                "shared-creature-type cast draw trigger."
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


def compile_gahiji_honored_one_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Gahiji, Honored One's opponent/planeswalker attack +2/+0 trigger."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GAHIJI_HONORED_ONE_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_GAHIJI_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=GAHIJI_HONORED_ONE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.attacks",
            event_condition={"defender": "opponent_or_opponent_planeswalker"},
            template_id=GAHIJI_TEMPLATE_ID,
            effect_op="gahiji_honored_one_attack_pump",
            mechanics=(
                "gahiji-honored-one-attack-pump",
                "cr-508-1-declare-attackers",
                "cr-603-2-triggered-abilities",
            ),
            reason=(
                "Gahiji, Honored One requires triggering +2/+0 until end of turn whenever "
                "any creature attacks an opponent or an opponent's planeswalker."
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


def compile_druid_of_purification_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Druid of Purification's ETB non-target APNAP optional simultaneous destroy."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != DRUID_OF_PURIFICATION_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_DRUID_OF_PURIFICATION_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=DRUID_OF_PURIFICATION_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="permanent.enter.self",
            template_id=DRUID_OF_PURIFICATION_TEMPLATE_ID,
            effect_op="druid_of_purification_etb_destroy",
            mechanics=(
                "druid-of-purification-etb-destroy",
                "cr-101-4-apnap-order",
                "cr-603-2-triggered-abilities",
                "cr-701-7-destroy",
            ),
            reason=(
                "Druid of Purification requires sequential visible APNAP non-target choices "
                "of artifacts/enchantments you don't control followed by simultaneous destruction."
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


def compile_druidic_satchel_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    """Wire Druidic Satchel's {2}, {T} top-card reveal ability."""
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != DRUIDIC_SATCHEL_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_DRUIDIC_SATCHEL_TEXT, material_line_for):
            updated.append(face)
            continue

        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=DRUIDIC_SATCHEL_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=DRUIDIC_SATCHEL_TEMPLATE_ID,
            effect_op="druidic_satchel_reveal_top",
            mechanics=(
                "druidic-satchel-reveal-top",
                "cr-602-activating-activated-abilities",
                "cr-701-16-reveal",
            ),
            reason=(
                "Druidic Satchel requires revealing the top library card with non-exclusive "
                "creature (Saproling token) and land (battlefield) branches or +2 life."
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({DECREE_OF_JUSTICE_NAME}),
        compile_fn=compile_decree_of_justice_faces,
        required_capabilities=DECREE_OF_JUSTICE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({BLINKMOTH_URN_NAME}),
        compile_fn=compile_blinkmoth_urn_faces,
        required_capabilities=BLINKMOTH_URN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FOLK_HERO_NAME}),
        compile_fn=compile_folk_hero_faces,
        required_capabilities=FOLK_HERO_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GAHIJI_HONORED_ONE_NAME}),
        compile_fn=compile_gahiji_honored_one_faces,
        required_capabilities=GAHIJI_HONORED_ONE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DRUID_OF_PURIFICATION_NAME}),
        compile_fn=compile_druid_of_purification_faces,
        required_capabilities=DRUID_OF_PURIFICATION_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DRUIDIC_SATCHEL_NAME}),
        compile_fn=compile_druidic_satchel_faces,
        required_capabilities=DRUIDIC_SATCHEL_DEPENDENCIES,
    ),
)

__all__ = [
    "BLINKMOTH_URN_CAPABILITY",
    "BLINKMOTH_URN_DEPENDENCIES",
    "BLINKMOTH_URN_NAME",
    "BLINKMOTH_URN_ORACLE_ID",
    "BLINKMOTH_URN_TEMPLATE_ID",
    "DECREE_CYCLING_TRIGGER_TEMPLATE_ID",
    "DECREE_OF_JUSTICE_CAPABILITY",
    "DECREE_OF_JUSTICE_DEPENDENCIES",
    "DECREE_OF_JUSTICE_NAME",
    "DECREE_OF_JUSTICE_ORACLE_ID",
    "DRUIDIC_SATCHEL_CAPABILITY",
    "DRUIDIC_SATCHEL_DEPENDENCIES",
    "DRUIDIC_SATCHEL_NAME",
    "DRUIDIC_SATCHEL_ORACLE_ID",
    "DRUIDIC_SATCHEL_TEMPLATE_ID",
    "DRUID_OF_PURIFICATION_CAPABILITY",
    "DRUID_OF_PURIFICATION_DEPENDENCIES",
    "DRUID_OF_PURIFICATION_NAME",
    "DRUID_OF_PURIFICATION_ORACLE_ID",
    "DRUID_OF_PURIFICATION_TEMPLATE_ID",
    "FOLK_HERO_CAPABILITY",
    "FOLK_HERO_DEPENDENCIES",
    "FOLK_HERO_NAME",
    "FOLK_HERO_ORACLE_ID",
    "FOLK_HERO_TEMPLATE_ID",
    "GAHIJI_HONORED_ONE_CAPABILITY",
    "GAHIJI_HONORED_ONE_DEPENDENCIES",
    "GAHIJI_HONORED_ONE_NAME",
    "GAHIJI_HONORED_ONE_ORACLE_ID",
    "GAHIJI_TEMPLATE_ID",
    "P2_B30_TOKENS_GO_WIDE_CAPABILITIES",
    "P2_B30_TOKENS_GO_WIDE_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "compile_blinkmoth_urn_faces",
    "compile_decree_of_justice_faces",
    "compile_druid_of_purification_faces",
    "compile_druidic_satchel_faces",
    "compile_folk_hero_faces",
    "compile_gahiji_honored_one_faces",
]
