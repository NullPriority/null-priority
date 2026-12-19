"""P2 face-handler wiring for Stage A ``sa-25`` (6 newest Commander precon cards).

Preserves every already-exact node and card untouched:
- M'Baku, Jabari Chieftain (front:n1 and front:n2 residuals wired)
- Mister Fantastic (front:n3 residual wired; front:n1 Reach/vigilance and front:n2 combat draw preserved)
- Molecule Man (front:n1 residual wired)
- Moonstone, Harsh Mistress (front:n2 residual wired; front:n1 Flying preserved)
- N'Yami-Class Mother Ship (front:n2 residual wired; front:n1 keywords and front:n3 Crew 3 preserved)
- Nakia, Wakandan Operative (already 100% exact in oracle_ir; NO handler registered)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

MBAKU_END_STEP_CAPABILITY = (
    "trigger.end_step.if_no_monarch_target_opponent_becomes_monarch"
)
MBAKU_ATTACK_MONARCH_CAPABILITY = (
    "trigger.attack_opponent.if_monarch_pump_plus1_trample"
)
MISTER_FANTASTIC_CAPABILITY = "activated.copy_target_triggered_ability_twice"
MOLECULE_MAN_CAPABILITY = "static.hand_nonland_cards_have_miracle_zero"
MOONSTONE_CAPABILITY = (
    "trigger.discard.may_exile_from_graveyard_play_until_next_turn"
)
NYAMI_MOTHER_SHIP_CAPABILITY = (
    "trigger.combat_damage_player.look_top_permanent_to_bf_or_hand"
)

MBAKU_END_STEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MBAKU_END_STEP_CAPABILITY,
            "monarch.become_controller",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)

MBAKU_ATTACK_MONARCH_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MBAKU_ATTACK_MONARCH_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)

MBAKU_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(MBAKU_END_STEP_CAPS) | set(MBAKU_ATTACK_MONARCH_CAPS))
)

MISTER_FANTASTIC_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MISTER_FANTASTIC_CAPABILITY,
            "stack.copy.announced_controlled_abilities",
        }
    )
)

MOLECULE_MAN_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MOLECULE_MAN_CAPABILITY,
            "casting.miracle.fixed_mana",
        }
    )
)

MOONSTONE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MOONSTONE_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.impulse_access.declared_count",
        }
    )
)

NYAMI_MOTHER_SHIP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NYAMI_MOTHER_SHIP_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_25_version"

_MBAKU_END_STEP_TEXT = (
    "At the beginning of your end step, if there is no monarch, "
    "target opponent becomes the monarch."
)
_MBAKU_ATTACK_TEXT = (
    "Whenever a creature attacks one of your opponents, if that player is "
    "the monarch, that creature gets +1/+1 and gains trample until end of turn."
)
_MISTER_FANTASTIC_TEXT = (
    "{R}{G}{W}{U}, {T}: Copy target triggered ability you control twice. "
    "You may choose new targets for the copies."
)
_MOLECULE_MAN_TEXT = (
    "Nonland cards in your hand have miracle {0}. (You may cast a card for "
    "its miracle cost when you draw it if it's the first card you drew this turn.)"
)
_MOONSTONE_TEXT = (
    "Whenever you discard a card, you may exile that card from your graveyard. "
    "If you do, until the end of your next turn, you may play that card."
)
_NYAMI_TEXT = (
    "Whenever this Vehicle deals combat damage to a player, look at the top "
    "card of your library. If it's a permanent card, you may put it onto the "
    "battlefield. If you don't put it onto the battlefield, put it into your hand."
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


def compile_mbaku_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="M'Baku, Jabari Chieftain",
        node_id="front:n1",
        expected_text=_MBAKU_END_STEP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MBAKU_END_STEP_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.end",
        template_id="p2-sa-25-mbaku-end-step-monarch-v1",
        op_name="p2_sa_25_mbaku_end_step_monarch",
        mechanics=("intervening-if", "monarch", "cr-726-monarch"),
        reason=(
            "M'Baku, Jabari Chieftain requires an end-step intervening-if trigger "
            "that makes target opponent the monarch when there is no monarch."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="M'Baku, Jabari Chieftain",
        node_id="front:n2",
        expected_text=_MBAKU_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MBAKU_ATTACK_MONARCH_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-25-mbaku-attack-monarch-pump-v1",
        op_name="p2_sa_25_mbaku_attack_monarch_pump",
        mechanics=("intervening-if", "monarch", "combat-pump-trample"),
        reason=(
            "M'Baku, Jabari Chieftain requires an attack trigger granting +1/+1 "
            "and trample until end of turn when a creature attacks an opponent who is the monarch."
        ),
    )


def compile_mister_fantastic_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Mister Fantastic",
        node_id="front:n3",
        expected_text=_MISTER_FANTASTIC_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MISTER_FANTASTIC_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-25-mister-fantastic-copy-twice-v1",
        op_name="p2_sa_25_mister_fantastic_copy_twice",
        mechanics=("copy-triggered-ability", "retarget-copies", "cr-707-10-copying-stack"),
        reason=(
            "Mister Fantastic requires an activated ability that copies target "
            "triggered ability you control twice with optional new targets."
        ),
    )


def compile_molecule_man_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Molecule Man",
        node_id="front:n1",
        expected_text=_MOLECULE_MAN_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MOLECULE_MAN_CAPS,
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-25-molecule-man-miracle-zero-v1",
        op_name="p2_sa_25_molecule_man_miracle_zero",
        mechanics=("static-hand-grant", "miracle-zero", "cr-702-94-miracle"),
        reason=(
            "Molecule Man requires a static ability granting miracle {0} to "
            "nonland cards in its controller's hand."
        ),
    )


def compile_moonstone_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Moonstone, Harsh Mistress",
        node_id="front:n2",
        expected_text=_MOONSTONE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=MOONSTONE_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="player.discard",
        template_id="p2-sa-25-moonstone-discard-impulse-v1",
        op_name="p2_sa_25_moonstone_discard_impulse",
        mechanics=("discard-trigger", "exile-from-graveyard", "impulse-play-next-turn"),
        reason=(
            "Moonstone, Harsh Mistress requires a discard trigger that may exile "
            "the discarded card from the graveyard and grant play permission until "
            "the end of the controller's next turn."
        ),
    )


def compile_nyami_mother_ship_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="N'Yami-Class Mother Ship",
        node_id="front:n2",
        expected_text=_NYAMI_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NYAMI_MOTHER_SHIP_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage.player",
        template_id="p2-sa-25-nyami-combat-look-top-v1",
        op_name="p2_sa_25_nyami_combat_look_top",
        mechanics=("combat-damage-trigger", "look-top-card", "permanent-to-bf-or-hand"),
        reason=(
            "N'Yami-Class Mother Ship requires a combat-damage-to-player trigger "
            "that looks at the top card and optionally puts a permanent card onto "
            "the battlefield, otherwise into the controller's hand."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"M'Baku, Jabari Chieftain"}),
        compile_fn=compile_mbaku_faces,
        source="p2_wire_sa_25",
        required_capabilities=MBAKU_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Mister Fantastic"}),
        compile_fn=compile_mister_fantastic_faces,
        source="p2_wire_sa_25",
        required_capabilities=MISTER_FANTASTIC_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Molecule Man"}),
        compile_fn=compile_molecule_man_faces,
        source="p2_wire_sa_25",
        required_capabilities=MOLECULE_MAN_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Moonstone, Harsh Mistress"}),
        compile_fn=compile_moonstone_faces,
        source="p2_wire_sa_25",
        required_capabilities=MOONSTONE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"N'Yami-Class Mother Ship"}),
        compile_fn=compile_nyami_mother_ship_faces,
        source="p2_wire_sa_25",
        required_capabilities=NYAMI_MOTHER_SHIP_CAPS,
    ),
)
