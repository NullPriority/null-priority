"""P2 face-handler wiring for Stage A ``sa-28`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Shuri, the Black Panther (already 100% exact in oracle_ir; NO handler registered)
- Silver Surfer, Galactus's Herald (front:n3 residual wired; front:n1 Flying and front:n2 ETB search preserved)
- Stilt-Man, Towering Terror (front:n2 residual wired; front:n1 Reach preserved)
- Storm, Queen of Wakanda (front:n2 and front:n3 residuals wired; front:n1 Flying preserved)
- Superior Foes of Spider-Man (front:n2 residual wired; front:n1 Trample preserved)
- The Fantasticar (front:n2 residual wired; front:n1 Flying and front:n3 fourth-spell token trigger preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY = (
    "trigger.combat_damage_player.force_target_attack_player_until_next_turn"
)
STILT_MAN_VILLAIN_STEAL_CAPABILITY = (
    "trigger.villain_combat_damage_player.steal_noncreature_nonland_no_sac_until_next_turn"
)
STORM_ATTACK_FLYING_PUMP_CAPABILITY = (
    "trigger.attack.another_attacker_flying_and_power_pump"
)
STORM_DEFEND_FLYING_DAMAGE_CAPABILITY = (
    "trigger.flying_attacks_you.source_deals_power_damage_to_attacker"
)
SUPERIOR_FOES_IMPULSE_CAPABILITY = (
    "trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile"
)
FANTASTICAR_ANIMATE_CAPABILITY = (
    "trigger.cast_noncreature.optional_vehicle_become_artifact_creature_eot"
)

SILVER_SURFER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STILT_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STILT_MAN_VILLAIN_STEAL_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STORM_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STORM_ATTACK_FLYING_PUMP_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STORM_DEFEND_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            STORM_DEFEND_FLYING_DAMAGE_CAPABILITY,
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

STORM_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(STORM_ATTACK_CAPS) | set(STORM_DEFEND_CAPS))
)

SUPERIOR_FOES_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SUPERIOR_FOES_IMPULSE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)

FANTASTICAR_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FANTASTICAR_ANIMATE_CAPABILITY,
            "continuous.resolution.target_vehicle_animation",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_28_version"

_SILVER_SURFER_TEXT = (
    "Whenever Silver Surfer deals combat damage to a player, until the end of your "
    "next turn, target creature attacks that player each combat if able."
)
_STILT_MAN_TEXT = (
    "Whenever one or more Villains you control deal combat damage to a player, gain "
    "control of target noncreature, nonland permanent that player controls until the "
    'end of your next turn. It gains "This permanent can\'t be sacrificed" until the '
    "end of your next turn."
)
_STORM_ATTACK_TEXT = (
    "Whenever Storm attacks, until end of turn, another target attacking creature "
    "gains flying and gets +X/+0, where X is Storm's power."
)
_STORM_DEFEND_TEXT = (
    "Whenever a creature with flying attacks you, Storm deals damage equal to her "
    "power to that creature."
)
_SUPERIOR_FOES_TEXT = (
    "Whenever you cast a spell with mana value 4 or greater, you may exile the top "
    "card of your library. If you do, you may play that card until you exile another "
    "card with this creature."
)
_FANTASTICAR_TEXT = (
    "Whenever you cast a noncreature spell, you may have The Fantasticar become an "
    "artifact creature until end of turn."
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


def compile_silver_surfer_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Silver Surfer, Galactus's Herald",
        node_id="front:n3",
        expected_text=_SILVER_SURFER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SILVER_SURFER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-28-silver-surfer-force-attack-v1",
        op_name="p2_sa_28_silver_surfer_force_attack",
        mechanics=("combat-damage-trigger", "forced-attack-requirement", "cr-508-1d"),
        reason=(
            "Silver Surfer, Galactus's Herald requires a combat-damage-to-player trigger "
            "forcing target creature to attack that player each combat if able until the "
            "end of the controller's next turn."
        ),
    )


def compile_stilt_man_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Stilt-Man, Towering Terror",
        node_id="front:n2",
        expected_text=_STILT_MAN_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=STILT_MAN_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt",
        template_id="p2-sa-28-stilt-man-villain-steal-v1",
        op_name="p2_sa_28_stilt_man_villain_steal",
        mechanics=("villain-batch-combat-damage", "temporary-control-change", "sacrifice-prohibition"),
        reason=(
            "Stilt-Man, Towering Terror requires a Villain batch combat-damage trigger "
            "that gains control of target noncreature, nonland permanent and prevents it "
            "from being sacrificed until the end of the controller's next turn."
        ),
    )


def compile_storm_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Storm, Queen of Wakanda",
        node_id="front:n2",
        expected_text=_STORM_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=STORM_ATTACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-28-storm-attack-flying-pump-v1",
        op_name="p2_sa_28_storm_attack_flying_pump",
        mechanics=("attack-trigger", "grant-flying", "power-scaled-pump"),
        reason=(
            "Storm, Queen of Wakanda requires an attack trigger granting flying and +X/+0 "
            "until end of turn to another target attacking creature, where X is Storm's power."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Storm, Queen of Wakanda",
        node_id="front:n3",
        expected_text=_STORM_DEFEND_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=STORM_DEFEND_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-28-storm-defend-flying-damage-v1",
        op_name="p2_sa_28_storm_defend_flying_damage",
        mechanics=("attacked-by-flying-trigger", "power-scaled-damage", "cr-508-2"),
        reason=(
            "Storm, Queen of Wakanda requires a defensive trigger dealing damage equal "
            "to her power to a creature with flying that attacks her controller."
        ),
    )


def compile_superior_foes_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Superior Foes of Spider-Man",
        node_id="front:n2",
        expected_text=_SUPERIOR_FOES_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SUPERIOR_FOES_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-28-superior-foes-impulse-v1",
        op_name="p2_sa_28_superior_foes_impulse",
        mechanics=("mana-value-4-cast-trigger", "linked-impulse-exile", "normal-timing-rules"),
        reason=(
            "Superior Foes of Spider-Man requires a mana-value-4-or-greater cast trigger "
            "that optionally exiles the top card and allows playing it until another card "
            "is exiled with the creature."
        ),
    )


def compile_fantasticar_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="The Fantasticar",
        node_id="front:n2",
        expected_text=_FANTASTICAR_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=FANTASTICAR_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="spell.cast",
        template_id="p2-sa-28-fantasticar-animate-v1",
        op_name="p2_sa_28_fantasticar_animate",
        mechanics=("noncreature-cast-trigger", "optional-vehicle-animation", "cr-301-7b"),
        reason=(
            "The Fantasticar requires a noncreature spell cast trigger that optionally "
            "animates it into an artifact creature until end of turn."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Silver Surfer, Galactus's Herald"}),
        compile_fn=compile_silver_surfer_faces,
        source="p2_wire_sa_28",
        required_capabilities=SILVER_SURFER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Stilt-Man, Towering Terror"}),
        compile_fn=compile_stilt_man_faces,
        source="p2_wire_sa_28",
        required_capabilities=STILT_MAN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Storm, Queen of Wakanda"}),
        compile_fn=compile_storm_faces,
        source="p2_wire_sa_28",
        required_capabilities=STORM_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Superior Foes of Spider-Man"}),
        compile_fn=compile_superior_foes_faces,
        source="p2_wire_sa_28",
        required_capabilities=SUPERIOR_FOES_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"The Fantasticar"}),
        compile_fn=compile_fantasticar_faces,
        source="p2_wire_sa_28",
        required_capabilities=FANTASTICAR_CAPS,
    ),
)
