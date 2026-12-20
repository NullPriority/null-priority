"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_aura_flicker.py`` cards.

Covers all 5 cards in family ``p2-aura-flick``:
- Flickerform
- Shifting Shadow
- Songbirds' Blessing
- Rite of the Raging Storm
- Mimic Vat

Each handler preserves already-exact nodes (such as ``Enchant creature`` under
``attachment.aura.simple_object``) and replaces only the card's residual nodes
with typed, capability-gated ``OracleNode`` entries (``lowerable=False`` because
the helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.p2_aura_flicker import (
    FLICKERFORM_CAPABILITY,
    FLICKERFORM_NAME,
    MIMIC_VAT_CAPABILITY,
    MIMIC_VAT_NAME,
    RITE_OF_THE_RAGING_STORM_CAPABILITY,
    RITE_OF_THE_RAGING_STORM_NAME,
    SHIFTING_SHADOW_CAPABILITY,
    SHIFTING_SHADOW_NAME,
    SONGBIRDS_BLESSING_CAPABILITY,
    SONGBIRDS_BLESSING_NAME,
)
from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Canonical oracle clause text (normalized whitespace) for exact matching.
_FLICKERFORM_ABILITY_TEXT = (
    "{2}{W}{W}: Exile enchanted creature and all Auras attached to it. At the beginning of the "
    "next end step, return that card to the battlefield under its owner's control. If you do, "
    "return the other cards exiled this way to the battlefield under their owners' control "
    "attached to that creature."
)
_SHIFTING_SHADOW_ABILITY_TEXT = (
    'Enchanted creature has haste and "At the beginning of your upkeep, destroy this creature. '
    "Reveal cards from the top of your library until you reveal a creature card. Put that card "
    "onto the battlefield and attach Shifting Shadow to it, then put all other cards revealed "
    'this way on the bottom of your library in a random order."'
)
_SONGBIRDS_BLESSING_ABILITY_TEXT = (
    "Whenever enchanted creature attacks, reveal cards from the top of your library until you "
    "reveal an Aura card. You may put that card onto the battlefield. If you don't, put it into "
    "your hand. Put the rest on the bottom of your library in a random order."
)
_RITE_RESTRICTION_TEXT = (
    "Creatures named Lightning Rager can't attack you or planeswalkers you control."
)
_RITE_UPKEEP_TEXT = (
    "At the beginning of each player's upkeep, that player creates a 5/1 red Elemental creature "
    'token named Lightning Rager. It has trample, haste, and "At the beginning of the end step, '
    'sacrifice this token."'
)
_MIMIC_VAT_IMPRINT_TEXT = (
    "Imprint — Whenever a nontoken creature dies, you may exile that card. If you do, return "
    "each other card exiled with this artifact to its owner's graveyard."
)
_MIMIC_VAT_ACTIVATE_TEXT = (
    "{3}, {T}: Create a token that's a copy of a card exiled with this artifact. It gains haste. "
    "Exile it at the beginning of the next end step."
)

# Template IDs
FLICKERFORM_TEMPLATE_ID = "flickerform-exile-auras-return-v1"
SHIFTING_SHADOW_TEMPLATE_ID = "shifting-shadow-grant-haste-upkeep-v1"
SONGBIRDS_BLESSING_TEMPLATE_ID = "songbirds-blessing-attack-reveal-aura-v1"
RITE_RESTRICTION_TEMPLATE_ID = "rite-raging-storm-attack-restriction-v1"
RITE_UPKEEP_TEMPLATE_ID = "rite-raging-storm-each-upkeep-token-v1"
MIMIC_VAT_IMPRINT_TEMPLATE_ID = "mimic-vat-imprint-death-swap-v1"
MIMIC_VAT_ACTIVATE_TEMPLATE_ID = "mimic-vat-token-copy-delayed-exile-v1"

# Capability dependency tuples (sorted)
FLICKERFORM_DEPENDENCIES: tuple[str, ...] = (FLICKERFORM_CAPABILITY,)
SHIFTING_SHADOW_DEPENDENCIES: tuple[str, ...] = (SHIFTING_SHADOW_CAPABILITY,)
SONGBIRDS_BLESSING_DEPENDENCIES: tuple[str, ...] = (SONGBIRDS_BLESSING_CAPABILITY,)
RITE_OF_THE_RAGING_STORM_DEPENDENCIES: tuple[str, ...] = (RITE_OF_THE_RAGING_STORM_CAPABILITY,)
MIMIC_VAT_DEPENDENCIES: tuple[str, ...] = (MIMIC_VAT_CAPABILITY,)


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


def compile_flickerform_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FLICKERFORM_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_FLICKERFORM_ABILITY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=FLICKERFORM_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=FLICKERFORM_TEMPLATE_ID,
            effect_op="flickerform_exile_auras_delayed_return",
            mechanics=(
                "flickerform-aura-flicker",
                "cr-303-auras",
                "cr-602-activating-activated-abilities",
                "cr-603-7-delayed-triggered-abilities",
            ),
            reason=(
                "Flickerform requires typed exile of enchanted creature and attached Auras "
                "with delayed next-end-step return."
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


def compile_shifting_shadow_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SHIFTING_SHADOW_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_SHIFTING_SHADOW_ABILITY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=SHIFTING_SHADOW_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=SHIFTING_SHADOW_TEMPLATE_ID,
            effect_op="shifting_shadow_grant_haste_and_upkeep",
            mechanics=(
                "shifting-shadow-aura-grant",
                "cr-303-auras",
                "cr-603-handling-triggered-abilities",
                "cr-613-interaction-of-continuous-effects",
            ),
            reason=(
                "Shifting Shadow requires granting haste and an upkeep destroy/reveal/reattach "
                "trigger to the enchanted creature."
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


def compile_songbirds_blessing_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != SONGBIRDS_BLESSING_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_SONGBIRDS_BLESSING_ABILITY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=SONGBIRDS_BLESSING_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.attacks",
            event_condition={"field": "card", "op": "eq", "value": "$source.attached_to"},
            template_id=SONGBIRDS_BLESSING_TEMPLATE_ID,
            effect_op="songbirds_blessing_attack_reveal_aura",
            mechanics=(
                "songbirds-blessing-attack-reveal",
                "cr-303-4f-aura-put-onto-battlefield",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Songbirds' Blessing requires an attack trigger revealing until an Aura card "
                "with optional non-targeting battlefield attachment or hand fallback."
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


def compile_rite_of_the_raging_storm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != RITE_OF_THE_RAGING_STORM_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_RITE_RESTRICTION_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_RITE_UPKEEP_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=RITE_OF_THE_RAGING_STORM_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=RITE_RESTRICTION_TEMPLATE_ID,
            effect_op="rite_raging_storm_attack_restriction",
            mechanics=(
                "rite-raging-storm-attack-restriction",
                "cr-508-1c-attack-restrictions",
            ),
            reason=(
                "Rite of the Raging Storm requires a named-creature attack restriction "
                "protecting its controller and planeswalkers they control."
            ),
        )
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=RITE_OF_THE_RAGING_STORM_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "upkeep"},
            template_id=RITE_UPKEEP_TEMPLATE_ID,
            effect_op="rite_raging_storm_create_lightning_rager",
            mechanics=(
                "rite-raging-storm-upkeep-token",
                "cr-111-tokens",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Rite of the Raging Storm requires each-player upkeep creation of a 5/1 red "
                "Elemental token named Lightning Rager with trample, haste, and end-step sacrifice."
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


def compile_mimic_vat_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != MIMIC_VAT_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_MIMIC_VAT_IMPRINT_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_MIMIC_VAT_ACTIVATE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=MIMIC_VAT_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.dies",
            event_condition={"field": "is_token", "op": "eq", "value": False},
            template_id=MIMIC_VAT_IMPRINT_TEMPLATE_ID,
            effect_op="mimic_vat_imprint_death_swap",
            mechanics=(
                "mimic-vat-imprint",
                "cr-603-handling-triggered-abilities",
                "cr-607-linked-abilities",
            ),
            reason=(
                "Mimic Vat requires optional nontoken creature death imprint swapping "
                "prior exiled cards back to their owners' graveyards."
            ),
        )
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=MIMIC_VAT_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=MIMIC_VAT_ACTIVATE_TEMPLATE_ID,
            effect_op="mimic_vat_token_copy_delayed_exile",
            mechanics=(
                "mimic-vat-token-copy",
                "cr-602-activating-activated-abilities",
                "cr-603-7-delayed-triggered-abilities",
                "cr-707-copying-objects",
            ),
            reason=(
                "Mimic Vat requires creating a haste token copy of an imprinted permanent card "
                "with a delayed next-end-step exile trigger."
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
        face_names=frozenset({FLICKERFORM_NAME}),
        compile_fn=compile_flickerform_faces,
        required_capabilities=FLICKERFORM_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SHIFTING_SHADOW_NAME}),
        compile_fn=compile_shifting_shadow_faces,
        required_capabilities=SHIFTING_SHADOW_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({SONGBIRDS_BLESSING_NAME}),
        compile_fn=compile_songbirds_blessing_faces,
        required_capabilities=SONGBIRDS_BLESSING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({RITE_OF_THE_RAGING_STORM_NAME}),
        compile_fn=compile_rite_of_the_raging_storm_faces,
        required_capabilities=RITE_OF_THE_RAGING_STORM_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({MIMIC_VAT_NAME}),
        compile_fn=compile_mimic_vat_faces,
        required_capabilities=MIMIC_VAT_DEPENDENCIES,
    ),
)

__all__ = [
    "FLICKERFORM_DEPENDENCIES",
    "FLICKERFORM_TEMPLATE_ID",
    "MIMIC_VAT_ACTIVATE_TEMPLATE_ID",
    "MIMIC_VAT_DEPENDENCIES",
    "MIMIC_VAT_IMPRINT_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "RITE_OF_THE_RAGING_STORM_DEPENDENCIES",
    "RITE_RESTRICTION_TEMPLATE_ID",
    "RITE_UPKEEP_TEMPLATE_ID",
    "SHIFTING_SHADOW_DEPENDENCIES",
    "SHIFTING_SHADOW_TEMPLATE_ID",
    "SONGBIRDS_BLESSING_DEPENDENCIES",
    "SONGBIRDS_BLESSING_TEMPLATE_ID",
    "compile_flickerform_faces",
    "compile_mimic_vat_faces",
    "compile_rite_of_the_raging_storm_faces",
    "compile_shifting_shadow_faces",
    "compile_songbirds_blessing_faces",
]
