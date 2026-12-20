"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b31_chaos_wheel.py`` cards.

Covers all 6 cards in family ``p2-b31-chaos-wheel``:
- Boompile
- Dance with Calamity
- Extract Brain
- Fight Rigging
- Furious Rise
- Gogo, Mysterious Mime

Each handler preserves already-exact nodes (such as Fight Rigging's
``hideaway-private-nonland-5-v1`` node) and replaces only the card's residual
nodes with typed, capability-gated ``OracleNode`` entries (``lowerable=False``
because the helpers execute outside generic ``SemanticProgram`` ops).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .ir_model import OracleFaceIR, OracleNode
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, normalize_line, rewrite_residual_nodes

# Card names
BOOMPILE_NAME = "Boompile"
DANCE_WITH_CALAMITY_NAME = "Dance with Calamity"
EXTRACT_BRAIN_NAME = "Extract Brain"
FIGHT_RIGGING_NAME = "Fight Rigging"
FURIOUS_RISE_NAME = "Furious Rise"
GOGO_MYSTERIOUS_MIME_NAME = "Gogo, Mysterious Mime"

# Canonical oracle IDs (verified against pinned cards.sqlite3)
P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS: dict[str, str] = {
    BOOMPILE_NAME: "85b8902f-2515-4ded-b28a-a83334f089f1",
    DANCE_WITH_CALAMITY_NAME: "615b4189-e800-408b-99e0-71ae7089b937",
    EXTRACT_BRAIN_NAME: "bb0eb9c2-c26d-452d-9e02-fc0bec2655c4",
    FIGHT_RIGGING_NAME: "117d89b2-b4c0-4421-a631-37810c0e0969",
    FURIOUS_RISE_NAME: "52b3a979-3b93-4441-9237-0c8a754e5523",
    GOGO_MYSTERIOUS_MIME_NAME: "6fdcb563-9279-4365-8a78-26e75fbfd917",
}

# Capability IDs
BOOMPILE_CAPABILITY = "activation.coin_flip.destroy_all_nonland_permanents"
DANCE_WITH_CALAMITY_CAPABILITY = "spell.library.shuffle_exile_push_luck_free_cast_batch"
EXTRACT_BRAIN_CAPABILITY = "spell.hand.opponent_choose_x_look_free_cast_one"
FIGHT_RIGGING_CAPABILITY = "trigger.combat.counter_power_threshold_linked_hideaway_play"
FURIOUS_RISE_CAPABILITY = "trigger.end_step.intervening_if_power_exile_until_next"
GOGO_MYSTERIOUS_MIME_CAPABILITY = (
    "trigger.combat.temporary_self_copy_name_exception_pump_haste_attack"
)

P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES: dict[str, str] = {
    BOOMPILE_NAME: BOOMPILE_CAPABILITY,
    DANCE_WITH_CALAMITY_NAME: DANCE_WITH_CALAMITY_CAPABILITY,
    EXTRACT_BRAIN_NAME: EXTRACT_BRAIN_CAPABILITY,
    FIGHT_RIGGING_NAME: FIGHT_RIGGING_CAPABILITY,
    FURIOUS_RISE_NAME: FURIOUS_RISE_CAPABILITY,
    GOGO_MYSTERIOUS_MIME_NAME: GOGO_MYSTERIOUS_MIME_CAPABILITY,
}

# Capability dependency tuples (sorted)
BOOMPILE_DEPENDENCIES: tuple[str, ...] = (BOOMPILE_CAPABILITY,)
DANCE_WITH_CALAMITY_DEPENDENCIES: tuple[str, ...] = (DANCE_WITH_CALAMITY_CAPABILITY,)
EXTRACT_BRAIN_DEPENDENCIES: tuple[str, ...] = (EXTRACT_BRAIN_CAPABILITY,)
FIGHT_RIGGING_DEPENDENCIES: tuple[str, ...] = (FIGHT_RIGGING_CAPABILITY,)
FURIOUS_RISE_DEPENDENCIES: tuple[str, ...] = (FURIOUS_RISE_CAPABILITY,)
GOGO_MYSTERIOUS_MIME_DEPENDENCIES: tuple[str, ...] = (GOGO_MYSTERIOUS_MIME_CAPABILITY,)

# Template IDs
BOOMPILE_TEMPLATE_ID = "boompile-coin-flip-destroy-nonland-v1"
DANCE_WITH_CALAMITY_TEMPLATE_ID = "dance-with-calamity-push-luck-free-cast-v1"
EXTRACT_BRAIN_TEMPLATE_ID = "extract-brain-opponent-choose-x-cast-v1"
FIGHT_RIGGING_COMBAT_TEMPLATE_ID = "fight-rigging-combat-counter-hideaway-play-v1"
FURIOUS_RISE_TEMPLATE_ID = "furious-rise-end-step-power4-impulse-v1"
GOGO_MYSTERIOUS_MIME_TEMPLATE_ID = "gogo-mysterious-mime-combat-copy-pump-haste-v1"

# Canonical oracle clause text (normalized whitespace) for exact matching.
_BOOMPILE_TEXT = "{T}: Flip a coin. If you win the flip, destroy all nonland permanents."
_DANCE_WITH_CALAMITY_TEXT = (
    "Shuffle your library. As many times as you choose, you may exile the top card of your "
    "library. If the total mana value of the cards exiled this way is 13 or less, you may cast "
    "any number of spells from among those cards without paying their mana costs."
)
_EXTRACT_BRAIN_TEXT = (
    "Target opponent chooses X cards from their hand. Look at those cards. You may cast a spell "
    "from among them without paying its mana cost."
)
_FIGHT_RIGGING_COMBAT_TEXT = (
    "At the beginning of combat on your turn, put a +1/+1 counter on target creature you control. "
    "Then if you control a creature with power 7 or greater, you may play the exiled card without "
    "paying its mana cost."
)
_FURIOUS_RISE_TEXT = (
    "At the beginning of your end step, if you control a creature with power 4 or greater, exile "
    "the top card of your library. You may play that card until you exile another card with this "
    "enchantment."
)
_GOGO_MYSTERIOUS_MIME_TEXT = (
    "At the beginning of combat on your turn, you may have Gogo become a copy of another target "
    "creature you control until end of turn, except its name is Gogo, Mysterious Mime. If you do, "
    "Gogo and that creature each get +2/+0 and gain haste until end of turn and attack this turn "
    "if able."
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
    event: str | None,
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


def compile_boompile_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != BOOMPILE_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_BOOMPILE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=BOOMPILE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="activated_ability",
            event="activate",
            template_id=BOOMPILE_TEMPLATE_ID,
            effect_op="boompile_coin_flip_destroy_all_nonland",
            mechanics=(
                "boompile-coin-sweep",
                "cr-602-activating-activated-abilities",
                "cr-705-flipping-a-coin",
            ),
            reason=(
                "Boompile requires an activated coin flip that simultaneously destroys all "
                "nonland permanents including itself when won."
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


def compile_dance_with_calamity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != DANCE_WITH_CALAMITY_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_DANCE_WITH_CALAMITY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=DANCE_WITH_CALAMITY_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="spell.resolve",
            active_zone="stack",
            template_id=DANCE_WITH_CALAMITY_TEMPLATE_ID,
            effect_op="dance_with_calamity_push_luck_free_cast_batch",
            mechanics=(
                "dance-with-calamity-push-luck",
                "cr-118-9-without-paying-mana-cost",
                "cr-608-resolving-spells",
                "cr-701-20-shuffle",
            ),
            reason=(
                "Dance with Calamity requires shuffling, repeatable top-card exile with a "
                "total mana value <= 13 check, and batch free-casting during resolution."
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


def compile_extract_brain_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != EXTRACT_BRAIN_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_EXTRACT_BRAIN_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=EXTRACT_BRAIN_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="spell_ability",
            event="spell.resolve",
            active_zone="stack",
            template_id=EXTRACT_BRAIN_TEMPLATE_ID,
            effect_op="extract_brain_opponent_choose_x_free_cast_one",
            mechanics=(
                "extract-brain-hand-choose",
                "cr-118-9-without-paying-mana-cost",
                "cr-608-resolving-spells",
            ),
            reason=(
                "Extract Brain requires a target opponent choosing X cards from hand, private "
                "look by caster, and optional free cast of up to one spell among them."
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


def compile_fight_rigging_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FIGHT_RIGGING_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_FIGHT_RIGGING_COMBAT_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=FIGHT_RIGGING_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "beginning_of_combat"},
            template_id=FIGHT_RIGGING_COMBAT_TEMPLATE_ID,
            effect_op="fight_rigging_combat_counter_hideaway_play",
            mechanics=(
                "fight-rigging-hideaway-payoff",
                "cr-603-handling-triggered-abilities",
                "cr-607-linked-abilities",
                "cr-702-75-hideaway",
            ),
            reason=(
                "Fight Rigging requires beginning-of-combat +1/+1 counter placement followed by "
                "a power >= 7 check to play the linked hideaway exiled card without paying mana."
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


def compile_furious_rise_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FURIOUS_RISE_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_FURIOUS_RISE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=FURIOUS_RISE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "end_step"},
            template_id=FURIOUS_RISE_TEMPLATE_ID,
            effect_op="furious_rise_end_step_impulse_exile",
            mechanics=(
                "furious-rise-impulse-exile",
                "cr-603-4-intervening-if",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Furious Rise requires an intervening-if end-step trigger (power >= 4) exiling "
                "the top card with play permission lasting until another card is exiled by it."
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


def compile_gogo_mysterious_mime_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != GOGO_MYSTERIOUS_MIME_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_GOGO_MYSTERIOUS_MIME_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=GOGO_MYSTERIOUS_MIME_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "beginning_of_combat"},
            template_id=GOGO_MYSTERIOUS_MIME_TEMPLATE_ID,
            effect_op="gogo_temporary_self_copy_pump_haste_attack",
            mechanics=(
                "gogo-temporary-self-copy",
                "cr-508-1d-attack-requirements",
                "cr-603-handling-triggered-abilities",
                "cr-707-copying-objects",
            ),
            reason=(
                "Gogo, Mysterious Mime requires optional beginning-of-combat temporary self-copy "
                "with name exception, granting +2/+0, haste, and attack requirement to both."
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
        face_names=frozenset({BOOMPILE_NAME}),
        compile_fn=compile_boompile_faces,
        required_capabilities=BOOMPILE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({DANCE_WITH_CALAMITY_NAME}),
        compile_fn=compile_dance_with_calamity_faces,
        required_capabilities=DANCE_WITH_CALAMITY_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({EXTRACT_BRAIN_NAME}),
        compile_fn=compile_extract_brain_faces,
        required_capabilities=EXTRACT_BRAIN_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FIGHT_RIGGING_NAME}),
        compile_fn=compile_fight_rigging_faces,
        required_capabilities=FIGHT_RIGGING_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FURIOUS_RISE_NAME}),
        compile_fn=compile_furious_rise_faces,
        required_capabilities=FURIOUS_RISE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({GOGO_MYSTERIOUS_MIME_NAME}),
        compile_fn=compile_gogo_mysterious_mime_faces,
        required_capabilities=GOGO_MYSTERIOUS_MIME_DEPENDENCIES,
    ),
)

__all__ = [
    "BOOMPILE_CAPABILITY",
    "BOOMPILE_DEPENDENCIES",
    "BOOMPILE_NAME",
    "BOOMPILE_TEMPLATE_ID",
    "DANCE_WITH_CALAMITY_CAPABILITY",
    "DANCE_WITH_CALAMITY_DEPENDENCIES",
    "DANCE_WITH_CALAMITY_NAME",
    "DANCE_WITH_CALAMITY_TEMPLATE_ID",
    "EXTRACT_BRAIN_CAPABILITY",
    "EXTRACT_BRAIN_DEPENDENCIES",
    "EXTRACT_BRAIN_NAME",
    "EXTRACT_BRAIN_TEMPLATE_ID",
    "FIGHT_RIGGING_CAPABILITY",
    "FIGHT_RIGGING_COMBAT_TEMPLATE_ID",
    "FIGHT_RIGGING_DEPENDENCIES",
    "FIGHT_RIGGING_NAME",
    "FURIOUS_RISE_CAPABILITY",
    "FURIOUS_RISE_DEPENDENCIES",
    "FURIOUS_RISE_NAME",
    "FURIOUS_RISE_TEMPLATE_ID",
    "GOGO_MYSTERIOUS_MIME_CAPABILITY",
    "GOGO_MYSTERIOUS_MIME_DEPENDENCIES",
    "GOGO_MYSTERIOUS_MIME_NAME",
    "GOGO_MYSTERIOUS_MIME_TEMPLATE_ID",
    "P2_FACE_HANDLERS",
    "P2_WIRE_B31_CHAOS_WHEEL_CAPABILITIES",
    "P2_WIRE_B31_CHAOS_WHEEL_ORACLE_IDS",
    "compile_boompile_faces",
    "compile_dance_with_calamity_faces",
    "compile_extract_brain_faces",
    "compile_fight_rigging_faces",
    "compile_furious_rise_faces",
    "compile_gogo_mysterious_mime_faces",
]
