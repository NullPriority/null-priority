"""P2 auto-discovered face handlers wiring ``quorune/rules/p2_b25_burn_dmg.py`` cards.

Covers the 6 residual cards in family ``p2-b25-burn-dmg``:
- Theater of Horrors (preserves exact ``damage-opponent-or-planeswalker-v1`` node[2])
- Wildfire Devils
- Bitter Feud
- Enchanter's Bane
- Everlasting Torment (preserves exact ``static-life-gain-prohibition-any-v1`` node[0]
  and ``static-unpreventable-damage-global-v1`` node[1])
- Flameblast Dragon (preserves exact ``printed-keyword-list-v1`` Flying node[0])

Note: ``Terra Ravager`` already compiles natively to ``status="exact"`` via
``fixed-typed-effect-source-attacks-trigger-v1`` and is left untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

# Card names
THEATER_OF_HORRORS_NAME = "Theater of Horrors"
WILDFIRE_DEVILS_NAME = "Wildfire Devils"
BITTER_FEUD_NAME = "Bitter Feud"
ENCHANTERS_BANE_NAME = "Enchanter's Bane"
EVERLASTING_TORMENT_NAME = "Everlasting Torment"
FLAMEBLAST_DRAGON_NAME = "Flameblast Dragon"

# Oracle IDs (pinned candidate287 catalog)
THEATER_OF_HORRORS_ORACLE_ID = "b391a4ce-52ce-4a8c-bbe5-6053951ee1d4"
WILDFIRE_DEVILS_ORACLE_ID = "b446b485-c10b-4175-bb49-16ac2f9e7718"
BITTER_FEUD_ORACLE_ID = "e4add901-3f2b-4f92-bb26-7f599e288802"
ENCHANTERS_BANE_ORACLE_ID = "1f0548f8-5dec-44b5-b5a9-e55fa4366e08"
EVERLASTING_TORMENT_ORACLE_ID = "de41081e-713c-4005-90f7-65d9426208f1"
FLAMEBLAST_DRAGON_ORACLE_ID = "3180ee4f-66d7-4b73-bc10-9ee0c790ec18"

# Capability IDs
THEATER_OF_HORRORS_CAPABILITY = "zone.exile.upkeep_top_play_if_opponent_lost_life"
WILDFIRE_DEVILS_CAPABILITY = "trigger.etb_upkeep.random_player_exile_copy_free_cast"
BITTER_FEUD_CAPABILITY = "replacement.damage.chosen_two_players_double"
ENCHANTERS_BANE_CAPABILITY = "trigger.end_step.target_enchantment_damage_unless_sacrifice"
EVERLASTING_TORMENT_CAPABILITY = "damage.static.all_damage_as_wither"
FLAMEBLAST_DRAGON_CAPABILITY = "trigger.attack.optional_pay_xr_damage_any_target"

P2_B25_BURN_DMG_WIRED_ORACLE_IDS: dict[str, str] = {
    THEATER_OF_HORRORS_NAME: THEATER_OF_HORRORS_ORACLE_ID,
    WILDFIRE_DEVILS_NAME: WILDFIRE_DEVILS_ORACLE_ID,
    BITTER_FEUD_NAME: BITTER_FEUD_ORACLE_ID,
    ENCHANTERS_BANE_NAME: ENCHANTERS_BANE_ORACLE_ID,
    EVERLASTING_TORMENT_NAME: EVERLASTING_TORMENT_ORACLE_ID,
    FLAMEBLAST_DRAGON_NAME: FLAMEBLAST_DRAGON_ORACLE_ID,
}

P2_B25_BURN_DMG_CAPABILITIES: dict[str, str] = {
    THEATER_OF_HORRORS_NAME: THEATER_OF_HORRORS_CAPABILITY,
    WILDFIRE_DEVILS_NAME: WILDFIRE_DEVILS_CAPABILITY,
    BITTER_FEUD_NAME: BITTER_FEUD_CAPABILITY,
    ENCHANTERS_BANE_NAME: ENCHANTERS_BANE_CAPABILITY,
    EVERLASTING_TORMENT_NAME: EVERLASTING_TORMENT_CAPABILITY,
    FLAMEBLAST_DRAGON_NAME: FLAMEBLAST_DRAGON_CAPABILITY,
}

# Canonical oracle clause text (normalized whitespace) for exact matching.
_THEATER_UPKEEP_TEXT = (
    "At the beginning of your upkeep, exile the top card of your library."
)
_THEATER_PLAY_TEXT = (
    "During your turn, if an opponent lost life this turn, you may play lands "
    "and cast spells from among cards exiled with this enchantment."
)
_WILDFIRE_DEVILS_TEXT = (
    "When this creature enters and at the beginning of your upkeep, choose a player "
    "at random. That player exiles an instant or sorcery card from their graveyard. "
    "Copy that card. You may cast the copy without paying its mana cost."
)
_BITTER_FEUD_CHOOSE_TEXT = (
    "As this enchantment enters, choose two players."
)
_BITTER_FEUD_DOUBLE_TEXT = (
    "If a source controlled by one of the chosen players would deal damage to the "
    "other chosen player or a permanent that player controls, that source deals double "
    "that damage to that player or permanent instead."
)
_ENCHANTERS_BANE_TEXT = (
    "At the beginning of your end step, target enchantment deals damage equal to its "
    "mana value to its controller unless that player sacrifices it."
)
_EVERLASTING_TORMENT_WITHER_TEXT = (
    "All damage is dealt as though its source had wither. (A source with wither deals "
    "damage to creatures in the form of -1/-1 counters.)"
)
_FLAMEBLAST_DRAGON_ATTACK_TEXT = (
    "Whenever this creature attacks, you may pay {X}{R}. If you do, it deals X damage "
    "to any target."
)

# Template IDs
THEATER_UPKEEP_TEMPLATE_ID = "theater-of-horrors-upkeep-exile-top-v1"
THEATER_PLAY_TEMPLATE_ID = "theater-of-horrors-play-if-opponent-lost-life-v1"
WILDFIRE_DEVILS_TEMPLATE_ID = "wildfire-devils-random-exile-copy-free-cast-v1"
BITTER_FEUD_CHOOSE_TEMPLATE_ID = "bitter-feud-as-enters-choose-two-players-v1"
BITTER_FEUD_DOUBLE_TEMPLATE_ID = "bitter-feud-symmetric-damage-double-v1"
ENCHANTERS_BANE_TEMPLATE_ID = "enchanters-bane-end-step-damage-or-sac-v1"
EVERLASTING_TORMENT_WITHER_TEMPLATE_ID = "everlasting-torment-all-damage-wither-v1"
FLAMEBLAST_DRAGON_TEMPLATE_ID = "flameblast-dragon-attack-pay-xr-damage-v1"

# Dependency tuples
THEATER_OF_HORRORS_DEPENDENCIES: tuple[str, ...] = (THEATER_OF_HORRORS_CAPABILITY,)
WILDFIRE_DEVILS_DEPENDENCIES: tuple[str, ...] = (WILDFIRE_DEVILS_CAPABILITY,)
BITTER_FEUD_DEPENDENCIES: tuple[str, ...] = (BITTER_FEUD_CAPABILITY,)
ENCHANTERS_BANE_DEPENDENCIES: tuple[str, ...] = (ENCHANTERS_BANE_CAPABILITY,)
EVERLASTING_TORMENT_DEPENDENCIES: tuple[str, ...] = (EVERLASTING_TORMENT_CAPABILITY,)
FLAMEBLAST_DRAGON_DEPENDENCIES: tuple[str, ...] = (FLAMEBLAST_DRAGON_CAPABILITY,)


def _norm(text: str, material_line_for: Any) -> str:
    return " ".join(material_line_for(text).split()).casefold()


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
    gate = explicit_capabilities_gate(
        (capability,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    closure = gate.closure
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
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
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=False,
        exact=not blocked,
        template_id=template_id,
        effects=({"op": effect_op, "version": 1},),
        mechanics=mechanics,
        residual_ids=blocked,
        capability_dependencies=tuple(sorted(gate.capabilities)),
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def compile_theater_of_horrors_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != THEATER_OF_HORRORS_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_THEATER_UPKEEP_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_THEATER_PLAY_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=THEATER_OF_HORRORS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "upkeep"},
            template_id=THEATER_UPKEEP_TEMPLATE_ID,
            effect_op="theater_of_horrors_upkeep_exile_top",
            mechanics=(
                "theater-of-horrors-upkeep-exile",
                "cr-603-handling-triggered-abilities",
            ),
            reason=(
                "Theater of Horrors requires upkeep top-card exile linked to conditional "
                "play permission when an opponent lost life this turn."
            ),
        )
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=THEATER_OF_HORRORS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=THEATER_PLAY_TEMPLATE_ID,
            effect_op="theater_of_horrors_play_from_exile",
            mechanics=(
                "theater-of-horrors-play-permission",
                "cr-601-casting-spells",
                "cr-305-playing-lands",
            ),
            reason=(
                "Theater of Horrors requires turn-scoped opponent life-loss tracking "
                "(persisting if the opponent leaves the game) and normal-timing play from exile."
            ),
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(node0, node1, face.nodes[2]),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_wildfire_devils_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != WILDFIRE_DEVILS_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_WILDFIRE_DEVILS_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=WILDFIRE_DEVILS_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="etb_or_upkeep",
            template_id=WILDFIRE_DEVILS_TEMPLATE_ID,
            effect_op="wildfire_devils_random_exile_copy_free_cast",
            mechanics=(
                "wildfire-devils-trigger",
                "cr-603-handling-triggered-abilities",
                "cr-707-12-copy-card-cast",
                "cr-118-9-without-paying-mana-cost",
            ),
            reason=(
                "Wildfire Devils requires ETB/upkeep trigger choosing a random player to exile "
                "an instant/sorcery from graveyard, creating a copy in exile, and casting it free."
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


def compile_bitter_feud_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != BITTER_FEUD_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_BITTER_FEUD_CHOOSE_TEXT, material_line_for):
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(_BITTER_FEUD_DOUBLE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0, 1})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=BITTER_FEUD_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="replacement_effect",
            event="etb.choose_players",
            template_id=BITTER_FEUD_CHOOSE_TEMPLATE_ID,
            effect_op="bitter_feud_choose_two_players",
            mechanics=(
                "bitter-feud-entry-choice",
                "cr-614-12-as-enters",
            ),
            reason=(
                "Bitter Feud requires an as-enters replacement choosing two distinct players."
            ),
        )
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=BITTER_FEUD_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="replacement_effect",
            event="damage.replace",
            template_id=BITTER_FEUD_DOUBLE_TEMPLATE_ID,
            effect_op="bitter_feud_double_damage",
            mechanics=(
                "bitter-feud-damage-doubling",
                "cr-614-replacement-effects",
                "cr-616-interaction-of-replacement-effects",
            ),
            reason=(
                "Bitter Feud requires symmetric damage doubling between the two chosen players "
                "with affected-player-ordered replacement stacking."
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


def compile_enchanters_bane_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != ENCHANTERS_BANE_NAME or len(face.nodes) != 1:
            updated.append(face)
            continue
        if _norm(face.nodes[0].text, material_line_for) != _norm(_ENCHANTERS_BANE_TEXT, material_line_for):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {0})
        node0 = _wire_node(
            face=face,
            node=face.nodes[0],
            residuals=residuals,
            capability=ENCHANTERS_BANE_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "end"},
            template_id=ENCHANTERS_BANE_TEMPLATE_ID,
            effect_op="enchanters_bane_damage_or_sacrifice",
            mechanics=(
                "enchanters-bane-end-step-trigger",
                "cr-603-handling-triggered-abilities",
                "cr-202-3-mana-value",
            ),
            reason=(
                "Enchanter's Bane requires an end-step trigger targeting any enchantment "
                "(including itself) to deal its mana value in damage to its controller unless sacrificed."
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


def compile_everlasting_torment_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != EVERLASTING_TORMENT_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if _norm(face.nodes[2].text, material_line_for) != _norm(
            _EVERLASTING_TORMENT_WITHER_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {2})
        node2 = _wire_node(
            face=face,
            node=face.nodes[2],
            residuals=residuals,
            capability=EVERLASTING_TORMENT_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="static_ability",
            event="continuous",
            template_id=EVERLASTING_TORMENT_WITHER_TEMPLATE_ID,
            effect_op="everlasting_torment_all_damage_wither",
            mechanics=(
                "everlasting-torment-global-wither",
                "cr-702-80-wither",
                "cr-120-3d-damage-wither",
            ),
            reason=(
                "Everlasting Torment requires a static effect causing all damage from any source "
                "(including off-battlefield) to be dealt as though its source had wither."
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


def compile_flameblast_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != FLAMEBLAST_DRAGON_NAME or len(face.nodes) != 2:
            updated.append(face)
            continue
        if _norm(face.nodes[1].text, material_line_for) != _norm(
            _FLAMEBLAST_DRAGON_ATTACK_TEXT, material_line_for
        ):
            updated.append(face)
            continue
        residuals = _kept_residuals_for_nodes(face, {1})
        node1 = _wire_node(
            face=face,
            node=face.nodes[1],
            residuals=residuals,
            capability=FLAMEBLAST_DRAGON_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            kind="triggered_ability",
            event="creature.attacks",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            template_id=FLAMEBLAST_DRAGON_TEMPLATE_ID,
            effect_op="flameblast_dragon_attack_pay_xr",
            mechanics=(
                "flameblast-dragon-attack-trigger",
                "cr-603-handling-triggered-abilities",
                "cr-107-3-x-mana",
            ),
            reason=(
                "Flameblast Dragon requires an attack trigger choosing any target on trigger "
                "and deciding X / paying {X}{R} on resolution with no response window."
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


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({THEATER_OF_HORRORS_NAME}),
        compile_fn=compile_theater_of_horrors_faces,
        required_capabilities=THEATER_OF_HORRORS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({WILDFIRE_DEVILS_NAME}),
        compile_fn=compile_wildfire_devils_faces,
        required_capabilities=WILDFIRE_DEVILS_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({BITTER_FEUD_NAME}),
        compile_fn=compile_bitter_feud_faces,
        required_capabilities=BITTER_FEUD_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({ENCHANTERS_BANE_NAME}),
        compile_fn=compile_enchanters_bane_faces,
        required_capabilities=ENCHANTERS_BANE_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({EVERLASTING_TORMENT_NAME}),
        compile_fn=compile_everlasting_torment_faces,
        required_capabilities=EVERLASTING_TORMENT_DEPENDENCIES,
    ),
    P2FaceHandler(
        face_names=frozenset({FLAMEBLAST_DRAGON_NAME}),
        compile_fn=compile_flameblast_dragon_faces,
        required_capabilities=FLAMEBLAST_DRAGON_DEPENDENCIES,
    ),
)

__all__ = [
    "BITTER_FEUD_CAPABILITY",
    "BITTER_FEUD_CHOOSE_TEMPLATE_ID",
    "BITTER_FEUD_DEPENDENCIES",
    "BITTER_FEUD_DOUBLE_TEMPLATE_ID",
    "BITTER_FEUD_NAME",
    "BITTER_FEUD_ORACLE_ID",
    "ENCHANTERS_BANE_CAPABILITY",
    "ENCHANTERS_BANE_DEPENDENCIES",
    "ENCHANTERS_BANE_NAME",
    "ENCHANTERS_BANE_ORACLE_ID",
    "ENCHANTERS_BANE_TEMPLATE_ID",
    "EVERLASTING_TORMENT_CAPABILITY",
    "EVERLASTING_TORMENT_DEPENDENCIES",
    "EVERLASTING_TORMENT_NAME",
    "EVERLASTING_TORMENT_ORACLE_ID",
    "EVERLASTING_TORMENT_WITHER_TEMPLATE_ID",
    "FLAMEBLAST_DRAGON_CAPABILITY",
    "FLAMEBLAST_DRAGON_DEPENDENCIES",
    "FLAMEBLAST_DRAGON_NAME",
    "FLAMEBLAST_DRAGON_ORACLE_ID",
    "FLAMEBLAST_DRAGON_TEMPLATE_ID",
    "P2_B25_BURN_DMG_CAPABILITIES",
    "P2_B25_BURN_DMG_WIRED_ORACLE_IDS",
    "P2_FACE_HANDLERS",
    "THEATER_OF_HORRORS_CAPABILITY",
    "THEATER_OF_HORRORS_DEPENDENCIES",
    "THEATER_OF_HORRORS_NAME",
    "THEATER_OF_HORRORS_ORACLE_ID",
    "THEATER_PLAY_TEMPLATE_ID",
    "THEATER_UPKEEP_TEMPLATE_ID",
    "WILDFIRE_DEVILS_CAPABILITY",
    "WILDFIRE_DEVILS_DEPENDENCIES",
    "WILDFIRE_DEVILS_NAME",
    "WILDFIRE_DEVILS_ORACLE_ID",
    "WILDFIRE_DEVILS_TEMPLATE_ID",
    "compile_bitter_feud_faces",
    "compile_enchanters_bane_faces",
    "compile_everlasting_torment_faces",
    "compile_flameblast_dragon_faces",
    "compile_theater_of_horrors_faces",
    "compile_wildfire_devils_faces",
]
