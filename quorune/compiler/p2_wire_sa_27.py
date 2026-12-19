"""P2 face-handler wiring for Stage A ``sa-27`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- Puppet Master, String Puller (front:n2 residual wired; front:n1 attack/goad preserved)
- Recurring Insight (already 100% exact in oracle_ir; NO handler registered)
- Rescue, Pepper Potts (front:n3 residual wired; front:n1:flash and front:n2 Flying preserved)
- Scarlet Witch, Chaotic Avenger (front:n2 residual wired; front:n1 Flying preserved)
- Shang-Chi and the Ten Rings (front:n2 and front:n3 residuals wired; front:n1 First strike preserved)
- She-Hulk, Wallbreaker (front:n3 residual wired; front:n1 Trample and front:n2 grant preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

PUPPET_MASTER_CAPABILITY = (
    "trigger.combat_damage_opponent.one_or_more_goaded_create_treasure"
)
RESCUE_PEPPER_POTTS_CAPABILITY = (
    "trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact"
)
SCARLET_WITCH_CAPABILITY = (
    "trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free"
)
SHANG_CHI_DRAW_COUNTER_CAPABILITY = "trigger.draw.put_plus1_counter_on_self"
SHANG_CHI_TENTH_COUNTER_CAPABILITY = "trigger.tenth_plus1_counter.draw_five_gain_five"
SHE_HULK_BLOCKED_CAPABILITY = (
    "trigger.hero_becomes_blocked.plus1_counters_per_blocker"
)

PUPPET_MASTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PUPPET_MASTER_CAPABILITY,
            "combat.goad.fixed_instruction",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

RESCUE_PEPPER_POTTS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            RESCUE_PEPPER_POTTS_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SCARLET_WITCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SCARLET_WITCH_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.exile.linked_library_face_down",
        }
    )
)

SHANG_CHI_DRAW_COUNTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHANG_CHI_DRAW_COUNTER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SHANG_CHI_TENTH_COUNTER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHANG_CHI_TENTH_COUNTER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SHANG_CHI_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(SHANG_CHI_DRAW_COUNTER_CAPS) | set(SHANG_CHI_TENTH_COUNTER_CAPS))
)

SHE_HULK_BLOCKED_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHE_HULK_BLOCKED_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_27_version"

_PUPPET_MASTER_TEXT = (
    "Whenever one or more goaded creatures deal combat damage to one of your "
    "opponents, create a Treasure token."
)
_RESCUE_TEXT = (
    "When Rescue enters, return up to one other target artifact or creature you "
    "control to its owner's hand. If it was an artifact, put a +1/+1 counter on Rescue."
)
_SCARLET_WITCH_TEXT = (
    "Whenever Scarlet Witch deals combat damage to a player, look at the top two "
    "cards of your library, then exile them face down. Then you may cast a Hero or "
    "noncreature spell from among cards exiled with Scarlet Witch without paying its mana cost."
)
_SHANG_CHI_DRAW_TEXT = (
    "Whenever you draw a card, put a +1/+1 counter on Shang-Chi."
)
_SHANG_CHI_TENTH_TEXT = (
    "When the tenth +1/+1 counter is put on Shang-Chi, you draw five cards and gain 5 life."
)
_SHE_HULK_TEXT = (
    "Whenever a Hero you control becomes blocked, put a +1/+1 counter on that Hero "
    "for each creature blocking it."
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


def compile_puppet_master_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Puppet Master, String Puller",
        node_id="front:n2",
        expected_text=_PUPPET_MASTER_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PUPPET_MASTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage.opponent.goaded_batch",
        template_id="p2-sa-27-puppet-master-goaded-treasure-v1",
        op_name="p2_sa_27_puppet_master_goaded_treasure",
        mechanics=("batch-combat-damage-trigger", "goad", "treasure-token"),
        reason=(
            "Puppet Master, String Puller requires a batch combat-damage trigger "
            "creating a Treasure token when one or more goaded creatures deal combat "
            "damage to an opponent."
        ),
    )


def compile_rescue_pepper_potts_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Rescue, Pepper Potts",
        node_id="front:n3",
        expected_text=_RESCUE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=RESCUE_PEPPER_POTTS_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        template_id="p2-sa-27-rescue-etb-bounce-counter-v1",
        op_name="p2_sa_27_rescue_etb_bounce_counter",
        mechanics=("etb-trigger", "up-to-one-target", "bounce-and-conditional-counter"),
        reason=(
            "Rescue, Pepper Potts requires an ETB trigger returning up to one other "
            "target artifact or creature you control to its owner's hand, adding a "
            "+1/+1 counter if it was an artifact."
        ),
    )


def compile_scarlet_witch_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Scarlet Witch, Chaotic Avenger",
        node_id="front:n2",
        expected_text=_SCARLET_WITCH_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SCARLET_WITCH_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="damage.dealt.self",
        template_id="p2-sa-27-scarlet-witch-exile-free-cast-v1",
        op_name="p2_sa_27_scarlet_witch_exile_free_cast",
        mechanics=("combat-damage-trigger", "linked-face-down-exile", "free-cast"),
        reason=(
            "Scarlet Witch, Chaotic Avenger requires a combat-damage trigger that "
            "exiles the top two cards face down and allows casting a Hero or "
            "noncreature spell from among linked exiled cards without paying its mana cost."
        ),
    )


def compile_shang_chi_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Shang-Chi and the Ten Rings",
        node_id="front:n2",
        expected_text=_SHANG_CHI_DRAW_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SHANG_CHI_DRAW_COUNTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="card.drawn",
        template_id="p2-sa-27-shang-chi-draw-counter-v1",
        op_name="p2_sa_27_shang_chi_draw_counter",
        mechanics=("card-draw-trigger", "plus1-counter-self"),
        reason=(
            "Shang-Chi and the Ten Rings requires a draw trigger that puts a "
            "+1/+1 counter on itself whenever its controller draws a card."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Shang-Chi and the Ten Rings",
        node_id="front:n3",
        expected_text=_SHANG_CHI_TENTH_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SHANG_CHI_TENTH_COUNTER_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="counter.tenth_plus1_added",
        template_id="p2-sa-27-shang-chi-tenth-counter-v1",
        op_name="p2_sa_27_shang_chi_tenth_counter",
        mechanics=("counter-threshold-trigger", "draw-five", "gain-five-life"),
        reason=(
            "Shang-Chi and the Ten Rings requires a trigger when the tenth +1/+1 "
            "counter is put on it to draw five cards and gain 5 life."
        ),
    )


def compile_she_hulk_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="She-Hulk, Wallbreaker",
        node_id="front:n3",
        expected_text=_SHE_HULK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=SHE_HULK_BLOCKED_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.becomes_blocked.hero",
        template_id="p2-sa-27-she-hulk-hero-blocked-counters-v1",
        op_name="p2_sa_27_she_hulk_hero_blocked_counters",
        mechanics=("becomes-blocked-trigger", "hero-tribal", "counters-per-blocker"),
        reason=(
            "She-Hulk, Wallbreaker requires a trigger whenever a Hero you control "
            "becomes blocked to put a +1/+1 counter on that Hero for each blocking creature."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Puppet Master, String Puller"}),
        compile_fn=compile_puppet_master_faces,
        source="p2_wire_sa_27",
        required_capabilities=PUPPET_MASTER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Rescue, Pepper Potts"}),
        compile_fn=compile_rescue_pepper_potts_faces,
        source="p2_wire_sa_27",
        required_capabilities=RESCUE_PEPPER_POTTS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Scarlet Witch, Chaotic Avenger"}),
        compile_fn=compile_scarlet_witch_faces,
        source="p2_wire_sa_27",
        required_capabilities=SCARLET_WITCH_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Shang-Chi and the Ten Rings"}),
        compile_fn=compile_shang_chi_faces,
        source="p2_wire_sa_27",
        required_capabilities=SHANG_CHI_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"She-Hulk, Wallbreaker"}),
        compile_fn=compile_she_hulk_faces,
        source="p2_wire_sa_27",
        required_capabilities=SHE_HULK_BLOCKED_CAPS,
    ),
)
