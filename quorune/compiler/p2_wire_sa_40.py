"""P2 face-handler wiring for Stage A ``sa-40`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Shellshock (front:n1 residual wired)
- Shredder, Shadow Master (front:n1 residual wired; front:n2 combat-damage half-life preserved)
- Special Move (front:n1..front:n4 residuals wired)
- Swift Demise (front:n1 residual wired)
- Burning Curiosity (front:n1 residuals r1/r2 wired)
- Cavalier of Thorns (front:n2 ETB & front:n3 dies wired; front:n1 Reach preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SHELLSHOCK_CAPABILITY = "spell.x_damage_per_opponent_creature_mutagen_tokens"
SHREDDER_ATTACK_COPY_CAPABILITY = (
    "trigger.attack_player.myriad_nonlegendary_self_copy_end_combat_sac"
)
SPECIAL_MOVE_CAPABILITY = "spell.modal_two_jump_kick_dash_attack_foot_toss"
SWIFT_DEMISE_CAPABILITY = (
    "spell.damage_one_then_destroy_damaged_opponents_creatures"
)
BURNING_CURIOSITY_CAPABILITY = (
    "spell.optional_blight_impulse_exile_play_until_next_turn"
)
CAVALIER_ETB_CAPABILITY = (
    "trigger.etb.reveal_top_five_land_to_bf_rest_graveyard"
)
CAVALIER_DIES_CAPABILITY = (
    "trigger.dies.may_exile_self_other_graveyard_card_to_top"
)

SHELLSHOCK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHELLSHOCK_CAPABILITY,
            "token.ability.fixed_mutagen",
        }
    )
)

SHREDDER_ATTACK_COPY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHREDDER_ATTACK_COPY_CAPABILITY,
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        }
    )
)

SPECIAL_MOVE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SPECIAL_MOVE_CAPABILITY,
            "choice.modal.fixed_nonrepeating",
            "counter.producer.fixed_effect",
            "permanent.sacrifice.fixed_source",
        }
    )
)

SWIFT_DEMISE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SWIFT_DEMISE_CAPABILITY,
            "trigger.event.normalized_damage",
        }
    )
)

BURNING_CURIOSITY_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            BURNING_CURIOSITY_CAPABILITY,
            "casting.additional_cost.fixed_blight",
            "keyword_action.blight.fixed",
            "zone.impulse_access.declared_count",
        }
    )
)

CAVALIER_ETB_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAVALIER_ETB_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

CAVALIER_DIES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            CAVALIER_DIES_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        }
    )
)

CAVALIER_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(CAVALIER_ETB_CAPS) | set(CAVALIER_DIES_CAPS))
)

_MARKER_FIELD = "p2_sa_40_version"

_SHELLSHOCK_TEXT = (
    "For each opponent, choose up to one target creature that player controls. "
    "Shellshock deals X damage to each of those creatures. You create a Mutagen token "
    "for each creature dealt damage this way. (They're artifacts with \"{1}, {T}, "
    "Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.\")"
)
_SHREDDER_ATTACK_TEXT = (
    "Whenever Shredder attacks a player, for each other opponent, create a token "
    "that's a copy of Shredder tapped and attacking that player, except it isn't "
    "legendary. Sacrifice those tokens at end of combat."
)
_SPECIAL_MOVE_HEADER = "Choose two —"
_SPECIAL_MOVE_JUMP_KICK = "• Jump Kick — Destroy target artifact."
_SPECIAL_MOVE_DASH_ATTACK = (
    "• Dash Attack — Put two +1/+1 counters on target attacking or blocking creature you control."
)
_SPECIAL_MOVE_FOOT_TOSS = (
    "• Foot Toss — Target creature you control deals damage equal to its power to any other target. Then sacrifice it."
)
_SWIFT_DEMISE_TEXT = (
    "Swift Demise deals 1 damage to target creature. Then destroy each creature you don't "
    "control that was dealt damage this turn."
)
_BURNING_CURIOSITY_TEXT = (
    "As an additional cost to cast this spell, you may blight 1. (You may put a -1/-1 counter "
    "on a creature you control.)\n"
    "Exile the top two cards of your library. If this spell's additional cost was paid, exile "
    "the top three cards instead. Until the end of your next turn, you may play those cards."
)
_CAVALIER_ETB_TEXT = (
    "When this creature enters, reveal the top five cards of your library. Put a land card "
    "from among them onto the battlefield and the rest into your graveyard."
)
_CAVALIER_DIES_TEXT = (
    "When this creature dies, you may exile it. If you do, put another target card from your "
    "graveyard on top of your library."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_single_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_id: str,
    expected_text: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    capabilities: tuple[str, ...],
    kind: str,
    active_zone: str,
    event: str | None,
    template_id: str,
    op_name: str,
    mechanics: tuple[str, ...],
    reason: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        target_idx = next(
            (idx for idx, node in enumerate(face.nodes) if node.node_id == node_id),
            None,
        )
        if target_idx is None:
            updated.append(face)
            continue
        target = face.nodes[target_idx]
        line_text = material_line_for(target.text)
        if (
            _normalize(line_text) != _normalize(expected_text)
            and _normalize(target.text) != _normalize(expected_text)
        ):
            updated.append(face)
            continue

        target_residuals = set(target.residual_ids)
        kept_residuals = [
            res for res in face.residuals if res.residual_id not in target_residuals
        ]
        gate = explicit_capabilities_gate(
            capabilities,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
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
        new_node = OracleNode(
            node_id=target.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=target.event_condition,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=({"op": op_name, _MARKER_FIELD: 1},),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        new_nodes = list(face.nodes)
        new_nodes[target_idx] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_shellshock_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Shellshock",
        node_id="front:n1",
        expected_text=_SHELLSHOCK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SHELLSHOCK_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-40-shellshock-x-damage-mutagen-v1",
        op_name="p2_sa_40_shellshock_x_damage_mutagen",
        mechanics=("x-damage", "mutagen-token", "cr-111-10-predefined-tokens"),
        reason=(
            "Shellshock requires per-opponent optional creature targeting, X damage, "
            "and creating a Mutagen token per creature dealt damage."
        ),
    )


def compile_shredder_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Shredder, Shadow Master",
        node_id="front:n1",
        expected_text=_SHREDDER_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SHREDDER_ATTACK_COPY_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-40-shredder-attack-copy-v1",
        op_name="p2_sa_40_shredder_attack_copy",
        mechanics=("myriad-copy", "nonlegendary-token-copy", "end-of-combat-sacrifice"),
        reason=(
            "Shredder, Shadow Master requires an attack-a-player trigger creating "
            "tapped and attacking nonlegendary token copies for each other opponent, "
            "sacrificed at end of combat."
        ),
    )


def compile_special_move_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    expected = (
        ("front:n1", _SPECIAL_MOVE_HEADER, "p2_sa_40_special_move_header"),
        ("front:n2", _SPECIAL_MOVE_JUMP_KICK, "p2_sa_40_special_move_jump_kick"),
        ("front:n3", _SPECIAL_MOVE_DASH_ATTACK, "p2_sa_40_special_move_dash_attack"),
        ("front:n4", _SPECIAL_MOVE_FOOT_TOSS, "p2_sa_40_special_move_foot_toss"),
    )
    for face in faces:
        if face.face_name != "Special Move" or len(face.nodes) != 4:
            updated.append(face)
            continue
        matched = all(
            face.nodes[idx].node_id == node_id
            and (
                _normalize(material_line_for(face.nodes[idx].text)) == _normalize(exp_text)
                or _normalize(face.nodes[idx].text) == _normalize(exp_text)
            )
            for idx, (node_id, exp_text, _) in enumerate(expected)
        )
        if not matched:
            updated.append(face)
            continue

        gate = explicit_capabilities_gate(
            SPECIAL_MOVE_CAPS,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        residuals: list[Any] = []
        new_nodes: list[OracleNode] = []
        for idx, (_, _, op_name) in enumerate(expected):
            target = face.nodes[idx]
            span = SourceSpan(target.span.start, target.span.end, target.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                (
                    append_residual(
                        residuals,
                        kind="dependency_contract",
                        text=text,
                        span=span,
                        reason=(
                            "Special Move requires a choose-two modal spell supporting "
                            "Jump Kick, Dash Attack, and Foot Toss."
                        ),
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes.append(
                OracleNode(
                    node_id=target.node_id,
                    kind="spell_ability",
                    text=text,
                    span=span,
                    active_zone="stack",
                    event="resolve",
                    event_condition=target.event_condition,
                    lowerable=False,
                    exact=not blocked,
                    template_id=f"p2-sa-40-special-move-n{idx + 1}-v1",
                    effects=({"op": op_name, _MARKER_FIELD: 1},),
                    mechanics=("modal-choose-two", "destroy-artifact", "bite-then-sacrifice"),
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
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def compile_swift_demise_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Swift Demise",
        node_id="front:n1",
        expected_text=_SWIFT_DEMISE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SWIFT_DEMISE_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-40-swift-demise-v1",
        op_name="p2_sa_40_swift_demise",
        mechanics=("damage-then-destroy", "damage-history-this-turn"),
        reason=(
            "Swift Demise requires dealing 1 damage to a target creature and then "
            "destroying each creature you don't control that was dealt damage this turn."
        ),
    )


def compile_burning_curiosity_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Burning Curiosity",
        node_id="front:n1",
        expected_text=_BURNING_CURIOSITY_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=BURNING_CURIOSITY_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event="resolve",
        template_id="p2-sa-40-burning-curiosity-blight-impulse-v1",
        op_name="p2_sa_40_burning_curiosity_blight_impulse",
        mechanics=("optional-blight", "impulse-exile", "play-until-next-turn"),
        reason=(
            "Burning Curiosity requires an optional blight 1 additional cost and "
            "exiling top 2 (or 3 if paid) cards with play permission until end of next turn."
        ),
    )


def compile_cavalier_of_thorns_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Cavalier of Thorns",
        node_id="front:n2",
        expected_text=_CAVALIER_ETB_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CAVALIER_ETB_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        template_id="p2-sa-40-cavalier-etb-reveal-land-v1",
        op_name="p2_sa_40_cavalier_etb_reveal_land",
        mechanics=("etb-reveal-top-five", "land-to-battlefield", "rest-to-graveyard"),
        reason=(
            "Cavalier of Thorns requires an ETB trigger revealing the top five cards, "
            "putting a land onto the battlefield and the rest into the graveyard."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Cavalier of Thorns",
        node_id="front:n3",
        expected_text=_CAVALIER_DIES_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=CAVALIER_DIES_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.dies.self",
        template_id="p2-sa-40-cavalier-dies-exile-top-v1",
        op_name="p2_sa_40_cavalier_dies_exile_top",
        mechanics=("dies-optional-exile", "graveyard-to-library-top"),
        reason=(
            "Cavalier of Thorns requires a dies trigger that may exile itself to put "
            "another target card from the controller's graveyard on top of their library."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Shellshock"}),
        compile_fn=compile_shellshock_faces,
        source="p2_wire_sa_40",
        required_capabilities=SHELLSHOCK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Shredder, Shadow Master"}),
        compile_fn=compile_shredder_faces,
        source="p2_wire_sa_40",
        required_capabilities=SHREDDER_ATTACK_COPY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Special Move"}),
        compile_fn=compile_special_move_faces,
        source="p2_wire_sa_40",
        required_capabilities=SPECIAL_MOVE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Swift Demise"}),
        compile_fn=compile_swift_demise_faces,
        source="p2_wire_sa_40",
        required_capabilities=SWIFT_DEMISE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Burning Curiosity"}),
        compile_fn=compile_burning_curiosity_faces,
        source="p2_wire_sa_40",
        required_capabilities=BURNING_CURIOSITY_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Cavalier of Thorns"}),
        compile_fn=compile_cavalier_of_thorns_faces,
        source="p2_wire_sa_40",
        required_capabilities=CAVALIER_ALL_CAPS,
    ),
)
