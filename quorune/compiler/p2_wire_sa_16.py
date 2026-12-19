"""P2 face-handler wiring for Stage A ``sa-16`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Fatespinner (front:n1 residual)
- Inniaz, the Gale Force (front:n2 and front:n3 residuals; front:n1 Flying preserved)
- Master of Predicaments (front:n2 residual; front:n1 Flying preserved)
- Planeswalker's Mischief (front:n1 residual)
- Psychic Battle (front:n1 residual)
- Shared Fate (front:n1 and front:n2 residuals)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

FATESPINNER_CAPABILITY = "trigger.upkeep.opponent_choose_skip_phase_or_step"
INNIAZ_CAPABILITY = "trigger.attack_three_flyers.directional_nonland_control_rotation"
MASTER_OF_PREDICAMENTS_CAPABILITY = "trigger.combat_damage.secret_hand_mv_guess_free_cast"
PLANESWALKERS_MISCHIEF_CAPABILITY = (
    "activated.sorcery.random_opponent_hand_exile_free_cast_return"
)
PSYCHIC_BATTLE_CAPABILITY = "trigger.targets_chosen.clash_greatest_mv_change_targets"
SHARED_FATE_CAPABILITY = "replacement.draw.exile_opponent_top_face_down_linked_play"

FATESPINNER_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            FATESPINNER_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "turn.boundary.scheduled_skip",
            "turn.step.static_skip",
        }
    )
)

INNIAZ_PUMP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INNIAZ_CAPABILITY,
            "activation.mana_cost.fixed_complex",
            "combat.block.flying",
        }
    )
)

INNIAZ_ROTATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            INNIAZ_CAPABILITY,
            "combat.block.flying",
            "continuous.control.directional_nonland_rotation",
            "continuous.control.permanent_exchange",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

INNIAZ_CAPS: tuple[str, ...] = tuple(sorted(set(INNIAZ_PUMP_CAPS) | set(INNIAZ_ROTATE_CAPS)))

MASTER_OF_PREDICAMENTS_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            MASTER_OF_PREDICAMENTS_CAPABILITY,
            "casting.resolution.own_hand_after_source_combat_damage",
            "combat.block.flying",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

PLANESWALKERS_MISCHIEF_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PLANESWALKERS_MISCHIEF_CAPABILITY,
            "activation.permission.public_battlefield",
            "hand.look.random_target_player",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

PSYCHIC_BATTLE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PSYCHIC_BATTLE_CAPABILITY,
            "stack.retarget.mana_value_life_loss",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

SHARED_FATE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            SHARED_FATE_CAPABILITY,
            "zone.draw.replacement.linked_exile_turn_play",
            "zone.exile.linked_library_face_down",
        }
    )
)

_MARKER_FIELD = "p2_sa_16_version"

_FATESPINNER_TEXT = (
    "At the beginning of each opponent's upkeep, that player chooses draw step, "
    "main phase, or combat phase. The player skips each instance of the chosen "
    "step or phase this turn."
)
_INNIAZ_PUMP_TEXT = (
    "{2}{W/U}: Attacking creatures with flying get +1/+1 until end of turn. "
    "({W/U} can be paid with either {W} or {U}.)"
)
_INNIAZ_ROTATE_TEXT = (
    "Whenever three or more creatures you control with flying attack, each player "
    "gains control of a nonland permanent of your choice controlled by the player "
    "to their right."
)
_MASTER_TEXT = (
    "Whenever this creature deals combat damage to a player, choose a card in your "
    "hand. That player guesses whether the card's mana value is greater than 4. "
    "If the player guessed wrong, you may cast the card without paying its mana cost."
)
_MISCHIEF_TEXT = (
    "{3}{U}: Target opponent reveals a card at random from their hand. If it's an "
    "instant or sorcery card, exile it. You may cast it without paying its mana cost "
    "for as long as it remains exiled. At the beginning of the next end step, if you "
    "haven't cast it, return it to its owner's hand. Activate only as a sorcery."
)
_PSYCHIC_BATTLE_TEXT = (
    "Whenever a player chooses one or more targets, each player reveals the top card "
    "of their library. The player who reveals the card with the greatest mana value "
    "may change the target or targets. If two or more cards are tied for greatest, "
    "the target or targets remain unchanged. Changing targets this way doesn't trigger "
    "abilities of permanents named Psychic Battle."
)
_SHARED_FATE_REPLACEMENT_TEXT = (
    "If a player would draw a card, that player exiles the top card of one of their "
    "opponents' libraries face down instead."
)
_SHARED_FATE_STATIC_TEXT = (
    "Each player may look at cards they exiled with this enchantment, and they may "
    "play lands and cast spells from among those cards."
)


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _replace_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    replacements: Sequence[dict[str, Any]],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        new_nodes = list(face.nodes)
        kept_residuals = list(face.residuals)
        changed = False
        for spec in replacements:
            node_id = spec["node_id"]
            expected_text = spec["expected_text"]
            target_idx = next(
                (idx for idx, node in enumerate(new_nodes) if node.node_id == node_id),
                None,
            )
            if target_idx is None:
                continue
            target = new_nodes[target_idx]
            line_text = material_line_for(target.text)
            if (
                _normalize(line_text) != _normalize(expected_text)
                and _normalize(target.text) != _normalize(expected_text)
            ):
                continue

            target_residuals = set(target.residual_ids)
            kept_residuals = [
                res for res in kept_residuals if res.residual_id not in target_residuals
            ]
            gate = explicit_capabilities_gate(
                spec["capabilities"],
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
                        reason=spec["reason"],
                        blockers=gate.blockers,
                    ),
                )
                if gate.blockers
                else ()
            )
            new_nodes[target_idx] = OracleNode(
                node_id=target.node_id,
                kind=spec["kind"],
                text=text,
                span=span,
                active_zone=spec["active_zone"],
                event=spec["event"],
                event_condition=target.event_condition,
                lowerable=False,
                exact=not blocked,
                template_id=spec["template_id"],
                effects=({"op": spec["op_name"], _MARKER_FIELD: 1},),
                mechanics=spec["mechanics"],
                residual_ids=blocked,
                capability_dependencies=gate.capabilities,
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
            )
            changed = True
        if changed:
            updated.append(
                OracleFaceIR(
                    face_id=face.face_id,
                    face_name=face.face_name,
                    oracle_text=face.oracle_text,
                    nodes=tuple(new_nodes),
                    residuals=tuple(kept_residuals),
                )
            )
        else:
            updated.append(face)
    return tuple(updated)


def compile_fatespinner_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Fatespinner",
        replacements=(
            {
                "node_id": "front:n1",
                "expected_text": _FATESPINNER_TEXT,
                "capabilities": FATESPINNER_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "step.upkeep.begins",
                "template_id": "p2-sa-16-fatespinner-v1",
                "op_name": "p2_sa_16_fatespinner",
                "mechanics": ("upkeep-trigger", "skip-chosen-phase-or-step", "cr-614-10-skip"),
                "reason": (
                    "Fatespinner requires an opponent upkeep trigger that skips all "
                    "instances of the opponent's chosen step or phase this turn."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_inniaz_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Inniaz, the Gale Force",
        replacements=(
            {
                "node_id": "front:n2",
                "expected_text": _INNIAZ_PUMP_TEXT,
                "capabilities": INNIAZ_PUMP_CAPS,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-16-inniaz-pump-v1",
                "op_name": "p2_sa_16_inniaz_pump",
                "mechanics": ("activated-ability", "hybrid-mana", "flying-attackers-pump"),
                "reason": (
                    "Inniaz, the Gale Force requires a hybrid-cost activated ability "
                    "giving attacking creatures with flying +1/+1 until end of turn."
                ),
            },
            {
                "node_id": "front:n3",
                "expected_text": _INNIAZ_ROTATE_TEXT,
                "capabilities": INNIAZ_ROTATE_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "combat.attackers_declared",
                "template_id": "p2-sa-16-inniaz-rotate-v1",
                "op_name": "p2_sa_16_inniaz_rotate",
                "mechanics": ("attack-threshold-trigger", "directional-control-rotation", "cr-613-1b-control"),
                "reason": (
                    "Inniaz, the Gale Force requires a 3+ flying attackers trigger "
                    "rotating control of chosen nonland permanents from each seat's right."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_master_of_predicaments_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Master of Predicaments",
        replacements=(
            {
                "node_id": "front:n2",
                "expected_text": _MASTER_TEXT,
                "capabilities": MASTER_OF_PREDICAMENTS_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "combat_damage.player",
                "template_id": "p2-sa-16-master-of-predicaments-v1",
                "op_name": "p2_sa_16_master_of_predicaments",
                "mechanics": ("combat-damage-trigger", "secret-hand-guess", "free-cast-without-mana-cost"),
                "reason": (
                    "Master of Predicaments requires a combat-damage trigger with a "
                    "hidden hand choice, mana-value > 4 guess, and optional free cast."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_planeswalkers_mischief_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Planeswalker's Mischief",
        replacements=(
            {
                "node_id": "front:n1",
                "expected_text": _MISCHIEF_TEXT,
                "capabilities": PLANESWALKERS_MISCHIEF_CAPS,
                "kind": "activated_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-16-planeswalkers-mischief-v1",
                "op_name": "p2_sa_16_planeswalkers_mischief",
                "mechanics": ("sorcery-activation", "random-hand-reveal", "delayed-end-step-return"),
                "reason": (
                    "Planeswalker's Mischief requires a sorcery-speed random opponent "
                    "hand reveal that exiles instants/sorceries for free casting with an end-step return."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_psychic_battle_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Psychic Battle",
        replacements=(
            {
                "node_id": "front:n1",
                "expected_text": _PSYCHIC_BATTLE_TEXT,
                "capabilities": PSYCHIC_BATTLE_CAPS,
                "kind": "triggered_ability",
                "active_zone": "battlefield",
                "event": "targets.chosen",
                "template_id": "p2-sa-16-psychic-battle-v1",
                "op_name": "p2_sa_16_psychic_battle",
                "mechanics": ("targets-chosen-trigger", "reveal-top-clash", "change-targets"),
                "reason": (
                    "Psychic Battle requires a targets-chosen trigger revealing top cards "
                    "so the unique greatest mana value may change targets without self-retriggering."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_shared_fate_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_nodes(
        faces,
        face_name="Shared Fate",
        replacements=(
            {
                "node_id": "front:n1",
                "expected_text": _SHARED_FATE_REPLACEMENT_TEXT,
                "capabilities": SHARED_FATE_CAPS,
                "kind": "replacement_effect",
                "active_zone": "battlefield",
                "event": "player.draw_card",
                "template_id": "p2-sa-16-shared-fate-draw-v1",
                "op_name": "p2_sa_16_shared_fate_draw",
                "mechanics": ("mandatory-draw-replacement", "exile-opponent-top-face-down", "cr-614-1a-replacement"),
                "reason": (
                    "Shared Fate requires a mandatory draw replacement exiling the top card "
                    "of a chosen opponent's library face down."
                ),
            },
            {
                "node_id": "front:n2",
                "expected_text": _SHARED_FATE_STATIC_TEXT,
                "capabilities": SHARED_FATE_CAPS,
                "kind": "static_ability",
                "active_zone": "battlefield",
                "event": None,
                "template_id": "p2-sa-16-shared-fate-play-v1",
                "op_name": "p2_sa_16_shared_fate_play",
                "mechanics": ("linked-exile-permission", "play-lands-and-cast-spells", "cr-406-3a-face-down"),
                "reason": (
                    "Shared Fate requires a linked static permission letting each player "
                    "look at, play lands, and cast spells from cards they exiled with it."
                ),
            },
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Fatespinner"}),
        compile_fn=compile_fatespinner_faces,
        source="p2_wire_sa_16",
        required_capabilities=FATESPINNER_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Inniaz, the Gale Force"}),
        compile_fn=compile_inniaz_faces,
        source="p2_wire_sa_16",
        required_capabilities=INNIAZ_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Master of Predicaments"}),
        compile_fn=compile_master_of_predicaments_faces,
        source="p2_wire_sa_16",
        required_capabilities=MASTER_OF_PREDICAMENTS_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Planeswalker's Mischief"}),
        compile_fn=compile_planeswalkers_mischief_faces,
        source="p2_wire_sa_16",
        required_capabilities=PLANESWALKERS_MISCHIEF_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Psychic Battle"}),
        compile_fn=compile_psychic_battle_faces,
        source="p2_wire_sa_16",
        required_capabilities=PSYCHIC_BATTLE_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Shared Fate"}),
        compile_fn=compile_shared_fate_faces,
        source="p2_wire_sa_16",
        required_capabilities=SHARED_FATE_CAPS,
    ),
)
