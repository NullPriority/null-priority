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
from .p2_wire_helpers import NodeWireSpec, build_face_handler, normalize_line, rewrite_residual_nodes

THEATER_OF_HORRORS_NAME = "Theater of Horrors"
WILDFIRE_DEVILS_NAME = "Wildfire Devils"
BITTER_FEUD_NAME = "Bitter Feud"
ENCHANTERS_BANE_NAME = "Enchanter's Bane"
EVERLASTING_TORMENT_NAME = "Everlasting Torment"
FLAMEBLAST_DRAGON_NAME = "Flameblast Dragon"

THEATER_OF_HORRORS_ORACLE_ID = "b391a4ce-52ce-4a8c-bbe5-6053951ee1d4"
WILDFIRE_DEVILS_ORACLE_ID = "b446b485-c10b-4175-bb49-16ac2f9e7718"
BITTER_FEUD_ORACLE_ID = "e4add901-3f2b-4f92-bb26-7f599e288802"
ENCHANTERS_BANE_ORACLE_ID = "1f0548f8-5dec-44b5-b5a9-e55fa4366e08"
EVERLASTING_TORMENT_ORACLE_ID = "de41081e-713c-4005-90f7-65d9426208f1"
FLAMEBLAST_DRAGON_ORACLE_ID = "3180ee4f-66d7-4b73-bc10-9ee0c790ec18"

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

THEATER_UPKEEP_TEMPLATE_ID = "theater-of-horrors-upkeep-exile-top-v1"
THEATER_PLAY_TEMPLATE_ID = "theater-of-horrors-play-if-opponent-lost-life-v1"
WILDFIRE_DEVILS_TEMPLATE_ID = "wildfire-devils-random-exile-copy-free-cast-v1"
BITTER_FEUD_CHOOSE_TEMPLATE_ID = "bitter-feud-as-enters-choose-two-players-v1"
BITTER_FEUD_DOUBLE_TEMPLATE_ID = "bitter-feud-symmetric-damage-double-v1"
ENCHANTERS_BANE_TEMPLATE_ID = "enchanters-bane-end-step-damage-or-sac-v1"
EVERLASTING_TORMENT_WITHER_TEMPLATE_ID = "everlasting-torment-all-damage-wither-v1"
FLAMEBLAST_DRAGON_TEMPLATE_ID = "flameblast-dragon-attack-pay-xr-damage-v1"

THEATER_OF_HORRORS_DEPENDENCIES: tuple[str, ...] = (THEATER_OF_HORRORS_CAPABILITY,)
WILDFIRE_DEVILS_DEPENDENCIES: tuple[str, ...] = (WILDFIRE_DEVILS_CAPABILITY,)
BITTER_FEUD_DEPENDENCIES: tuple[str, ...] = (BITTER_FEUD_CAPABILITY,)
ENCHANTERS_BANE_DEPENDENCIES: tuple[str, ...] = (ENCHANTERS_BANE_CAPABILITY,)
EVERLASTING_TORMENT_DEPENDENCIES: tuple[str, ...] = (EVERLASTING_TORMENT_CAPABILITY,)
FLAMEBLAST_DRAGON_DEPENDENCIES: tuple[str, ...] = (FLAMEBLAST_DRAGON_CAPABILITY,)

_THEATER_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "upkeep"},
        node_index=0,
        exact_material="At the beginning of your upkeep, exile the top card of your library.",
        template_id=THEATER_UPKEEP_TEMPLATE_ID,
        effects=({"op": "theater_of_horrors_upkeep_exile_top", "version": 1},),
        mechanics=("theater-of-horrors-upkeep-exile", "cr-603-handling-triggered-abilities"),
        capability_deps=THEATER_OF_HORRORS_DEPENDENCIES,
        reason=(
            "Theater of Horrors requires upkeep top-card exile linked to conditional "
            "play permission when an opponent lost life this turn."
        ),
    ),
    NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        node_index=1,
        exact_material=(
            "During your turn, if an opponent lost life this turn, you may play lands "
            "and cast spells from among cards exiled with this enchantment."
        ),
        template_id=THEATER_PLAY_TEMPLATE_ID,
        effects=({"op": "theater_of_horrors_play_from_exile", "version": 1},),
        mechanics=(
            "theater-of-horrors-play-permission",
            "cr-601-casting-spells",
            "cr-305-playing-lands",
        ),
        capability_deps=THEATER_OF_HORRORS_DEPENDENCIES,
        reason=(
            "Theater of Horrors requires turn-scoped opponent life-loss tracking "
            "(persisting if the opponent leaves the game) and normal-timing play from exile."
        ),
    ),
)

_WILDFIRE_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="etb_or_upkeep",
        node_index=0,
        exact_material=(
            "When this creature enters and at the beginning of your upkeep, choose a player "
            "at random. That player exiles an instant or sorcery card from their graveyard. "
            "Copy that card. You may cast the copy without paying its mana cost."
        ),
        template_id=WILDFIRE_DEVILS_TEMPLATE_ID,
        effects=({"op": "wildfire_devils_random_exile_copy_free_cast", "version": 1},),
        mechanics=(
            "wildfire-devils-trigger",
            "cr-603-handling-triggered-abilities",
            "cr-707-12-copy-card-cast",
            "cr-118-9-without-paying-mana-cost",
        ),
        capability_deps=WILDFIRE_DEVILS_DEPENDENCIES,
        reason=(
            "Wildfire Devils requires ETB/upkeep trigger choosing a random player to exile "
            "an instant/sorcery from graveyard, creating a copy in exile, and casting it free."
        ),
    ),
)

_BITTER_FEUD_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="replacement_effect",
        active_zone="battlefield",
        event="etb.choose_players",
        node_index=0,
        exact_material="As this enchantment enters, choose two players.",
        template_id=BITTER_FEUD_CHOOSE_TEMPLATE_ID,
        effects=({"op": "bitter_feud_choose_two_players", "version": 1},),
        mechanics=("bitter-feud-entry-choice", "cr-614-12-as-enters"),
        capability_deps=BITTER_FEUD_DEPENDENCIES,
        reason="Bitter Feud requires an as-enters replacement choosing two distinct players.",
    ),
    NodeWireSpec(
        kind="replacement_effect",
        active_zone="battlefield",
        event="damage.replace",
        node_index=1,
        exact_material=(
            "If a source controlled by one of the chosen players would deal damage to the "
            "other chosen player or a permanent that player controls, that source deals double "
            "that damage to that player or permanent instead."
        ),
        template_id=BITTER_FEUD_DOUBLE_TEMPLATE_ID,
        effects=({"op": "bitter_feud_double_damage", "version": 1},),
        mechanics=(
            "bitter-feud-damage-doubling",
            "cr-614-replacement-effects",
            "cr-616-interaction-of-replacement-effects",
        ),
        capability_deps=BITTER_FEUD_DEPENDENCIES,
        reason=(
            "Bitter Feud requires symmetric damage doubling between the two chosen players "
            "with affected-player-ordered replacement stacking."
        ),
    ),
)

_ENCHANTERS_BANE_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "end"},
        node_index=0,
        exact_material=(
            "At the beginning of your end step, target enchantment deals damage equal to its "
            "mana value to its controller unless that player sacrifices it."
        ),
        template_id=ENCHANTERS_BANE_TEMPLATE_ID,
        effects=({"op": "enchanters_bane_damage_or_sacrifice", "version": 1},),
        mechanics=(
            "enchanters-bane-end-step-trigger",
            "cr-603-handling-triggered-abilities",
            "cr-202-3-mana-value",
        ),
        capability_deps=ENCHANTERS_BANE_DEPENDENCIES,
        reason=(
            "Enchanter's Bane requires an end-step trigger targeting any enchantment "
            "(including itself) to deal its mana value in damage to its controller unless sacrificed."
        ),
    ),
)

_EVERLASTING_TORMENT_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        node_index=2,
        exact_material="All damage is dealt as though its source had wither.",
        template_id=EVERLASTING_TORMENT_WITHER_TEMPLATE_ID,
        effects=({"op": "everlasting_torment_all_damage_wither", "version": 1},),
        mechanics=(
            "everlasting-torment-global-wither",
            "cr-702-80-wither",
            "cr-120-3d-damage-wither",
        ),
        capability_deps=EVERLASTING_TORMENT_DEPENDENCIES,
        reason=(
            "Everlasting Torment requires a static effect causing all damage from any source "
            "(including off-battlefield) to be dealt as though its source had wither."
        ),
    ),
)

_FLAMEBLAST_DRAGON_SPECS: tuple[NodeWireSpec, ...] = (
    NodeWireSpec(
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        node_index=1,
        exact_material=(
            "Whenever this creature attacks, you may pay {X}{R}. If you do, it deals X damage "
            "to any target."
        ),
        template_id=FLAMEBLAST_DRAGON_TEMPLATE_ID,
        effects=({"op": "flameblast_dragon_attack_pay_xr", "version": 1},),
        mechanics=(
            "flameblast-dragon-attack-trigger",
            "cr-603-handling-triggered-abilities",
            "cr-107-3-x-mana",
        ),
        capability_deps=FLAMEBLAST_DRAGON_DEPENDENCIES,
        reason=(
            "Flameblast Dragon requires an attack trigger choosing any target on trigger "
            "and deciding X / paying {X}{R} on resolution with no response window."
        ),
    ),
)


def compile_theater_of_horrors_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    # Preserve native exact lowerable linked-exile-play nodes for Theater of Horrors
    # so live upkeep exile and gated play/cast continue working end to end.
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != THEATER_OF_HORRORS_NAME or len(face.nodes) != 3:
            updated.append(face)
            continue
        if all(face.nodes[idx].exact and face.nodes[idx].lowerable for idx in (0, 1)):
            updated.append(face)
            continue
        if capability_registry is not None:
            from dataclasses import replace as _replace
            from ..rules.linked_exile_play import LINKED_EXILE_PLAY_CAPABILITY

            native_gate = explicit_capabilities_gate(
                (LINKED_EXILE_PLAY_CAPABILITY,),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            if native_gate.blockers:
                residuals_fb = list(face.residuals)
                node0 = face.nodes[0]
                span0 = SourceSpan(node0.span.start, node0.span.end, node0.span.line)
                rid = append_residual(
                    residuals_fb,
                    kind="dependency_contract",
                    text=face.oracle_text[span0.start : span0.end],
                    span=span0,
                    reason=_THEATER_SPECS[0].reason,
                    blockers=native_gate.blockers,
                )
                updated.append(
                    OracleFaceIR(
                        face_id=face.face_id,
                        face_name=face.face_name,
                        oracle_text=face.oracle_text,
                        nodes=(
                            _replace(
                                node0,
                                exact=False,
                                lowerable=False,
                                residual_ids=(*node0.residual_ids, rid),
                                capability_dependencies=native_gate.capabilities,
                            ),
                            face.nodes[1],
                            face.nodes[2],
                        ),
                        residuals=tuple(residuals_fb),
                    )
                )
                continue
        if any(
            normalize_line(material_line_for(face.nodes[idx].text))
            != normalize_line(material_line_for(spec.exact_material or ""))
            for idx, spec in enumerate(_THEATER_SPECS)
        ):
            updated.append(face)
            continue
        removed_ids = {
            rid
            for idx in (0, 1)
            for rid in face.nodes[idx].residual_ids
        }
        residuals: list[Any] = [r for r in face.residuals if r.residual_id not in removed_ids]
        wired: list[OracleNode] = []
        for idx, spec in enumerate(_THEATER_SPECS):
            node = face.nodes[idx]
            gate = explicit_capabilities_gate(
                spec.capability_deps,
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
                        reason=spec.reason,
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            wired.append(
                OracleNode(
                    node_id=node.node_id,
                    kind=spec.kind,
                    text=text,
                    span=span,
                    active_zone=spec.active_zone,
                    event=spec.event,
                    event_condition=dict(spec.event_condition) if spec.event_condition is not None else None,
                    lowerable=spec.lowerable,
                    exact=not blocked,
                    template_id=spec.template_id,
                    effects=tuple(dict(e) for e in spec.effects),
                    mechanics=spec.mechanics,
                    residual_ids=blocked,
                    capability_dependencies=gate.capabilities,
                    capability_closure=closure.reachable if closure else (),
                    capability_profile=closure.profile if closure else None,
                    capability_fingerprint=closure.fingerprint if closure else None,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(wired[0], wired[1], face.nodes[2]),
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
    return rewrite_residual_nodes(
        faces,
        face_name=WILDFIRE_DEVILS_NAME,
        node_specs=_WILDFIRE_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
    )


def compile_bitter_feud_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=BITTER_FEUD_NAME,
        node_specs=_BITTER_FEUD_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
    )


def compile_enchanters_bane_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=ENCHANTERS_BANE_NAME,
        node_specs=_ENCHANTERS_BANE_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=1,
    )


def compile_everlasting_torment_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=EVERLASTING_TORMENT_NAME,
        node_specs=_EVERLASTING_TORMENT_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=3,
    )


def compile_flameblast_dragon_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces,
        face_name=FLAMEBLAST_DRAGON_NAME,
        node_specs=_FLAMEBLAST_DRAGON_SPECS,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        expected_node_count=2,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({THEATER_OF_HORRORS_NAME}),
        compile_fn=compile_theater_of_horrors_faces,
        required_capabilities=THEATER_OF_HORRORS_DEPENDENCIES,
    ),
    build_face_handler(WILDFIRE_DEVILS_NAME, _WILDFIRE_SPECS, expected_node_count=1),
    build_face_handler(BITTER_FEUD_NAME, _BITTER_FEUD_SPECS, expected_node_count=2),
    build_face_handler(ENCHANTERS_BANE_NAME, _ENCHANTERS_BANE_SPECS, expected_node_count=1),
    build_face_handler(EVERLASTING_TORMENT_NAME, _EVERLASTING_TORMENT_SPECS, expected_node_count=3),
    build_face_handler(FLAMEBLAST_DRAGON_NAME, _FLAMEBLAST_DRAGON_SPECS, expected_node_count=2),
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
