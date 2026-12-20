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

from .ir_model import OracleFaceIR
from .p2_face_registry import P2FaceHandler
from .p2_wire_helpers import NodeWireSpec, build_face_handler, rewrite_residual_nodes

FATESPINNER_CAPABILITY = "trigger.upkeep.opponent_choose_skip_phase_or_step"
INNIAZ_CAPABILITY = "trigger.attack_three_flyers.directional_nonland_control_rotation"
MASTER_OF_PREDICAMENTS_CAPABILITY = "trigger.combat_damage.secret_hand_mv_guess_free_cast"
PLANESWALKERS_MISCHIEF_CAPABILITY = "activated.sorcery.random_opponent_hand_exile_free_cast_return"
PSYCHIC_BATTLE_CAPABILITY = "trigger.targets_chosen.clash_greatest_mv_change_targets"
SHARED_FATE_CAPABILITY = "replacement.draw.exile_opponent_top_face_down_linked_play"

FATESPINNER_CAPS: tuple[str, ...] = tuple(
    sorted({FATESPINNER_CAPABILITY, "trigger.event.normalized_public_action", "trigger.placement.apnap", "turn.boundary.scheduled_skip", "turn.step.static_skip"})
)
INNIAZ_PUMP_CAPS: tuple[str, ...] = tuple(sorted({INNIAZ_CAPABILITY, "activation.mana_cost.fixed_complex", "combat.block.flying"}))
INNIAZ_ROTATE_CAPS: tuple[str, ...] = tuple(
    sorted({INNIAZ_CAPABILITY, "combat.block.flying", "continuous.control.directional_nonland_rotation", "continuous.control.permanent_exchange", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
INNIAZ_CAPS: tuple[str, ...] = tuple(sorted(set(INNIAZ_PUMP_CAPS) | set(INNIAZ_ROTATE_CAPS)))
MASTER_OF_PREDICAMENTS_CAPS: tuple[str, ...] = tuple(
    sorted({MASTER_OF_PREDICAMENTS_CAPABILITY, "casting.resolution.own_hand_after_source_combat_damage", "combat.block.flying", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
PLANESWALKERS_MISCHIEF_CAPS: tuple[str, ...] = tuple(
    sorted({PLANESWALKERS_MISCHIEF_CAPABILITY, "activation.permission.public_battlefield", "hand.look.random_target_player", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
PSYCHIC_BATTLE_CAPS: tuple[str, ...] = tuple(
    sorted({PSYCHIC_BATTLE_CAPABILITY, "stack.retarget.mana_value_life_loss", "trigger.event.normalized_public_action", "trigger.placement.apnap"})
)
SHARED_FATE_CAPS: tuple[str, ...] = tuple(
    sorted({SHARED_FATE_CAPABILITY, "zone.draw.replacement.linked_exile_turn_play", "zone.exile.linked_library_face_down"})
)

_PRESERVE = frozenset({"event_condition"})

_FATESPINNER_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="step.upkeep.begins",
    template_id="p2-sa-16-fatespinner-v1",
    effects=({"op": "p2_sa_16_fatespinner", "p2_sa_16_version": 1},),
    capability_deps=FATESPINNER_CAPS,
    mechanics=("upkeep-trigger", "skip-chosen-phase-or-step", "cr-614-10-skip"),
    reason="Fatespinner requires an opponent upkeep trigger that skips all instances of the opponent's chosen step or phase this turn.",
    node_id="front:n1",
    exact_text=(
        "At the beginning of each opponent's upkeep, that player chooses draw step, "
        "main phase, or combat phase. The player skips each instance of the chosen "
        "step or phase this turn."
    ),
    preserve_fields=_PRESERVE,
)

_INNIAZ_SPECS = (
    NodeWireSpec(
        kind="activated_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-16-inniaz-pump-v1",
        effects=({"op": "p2_sa_16_inniaz_pump", "p2_sa_16_version": 1},),
        capability_deps=INNIAZ_PUMP_CAPS,
        mechanics=("activated-ability", "hybrid-mana", "flying-attackers-pump"),
        reason="Inniaz, the Gale Force requires a hybrid-cost activated ability giving attacking creatures with flying +1/+1 until end of turn.",
        node_id="front:n2",
        exact_text="{2}{W/U}: Attacking creatures with flying get +1/+1 until end of turn. ({W/U} can be paid with either {W} or {U}.)",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="triggered_ability", active_zone="battlefield", event="combat.attackers_declared",
        template_id="p2-sa-16-inniaz-rotate-v1",
        effects=({"op": "p2_sa_16_inniaz_rotate", "p2_sa_16_version": 1},),
        capability_deps=INNIAZ_ROTATE_CAPS,
        mechanics=("attack-threshold-trigger", "directional-control-rotation", "cr-613-1b-control"),
        reason="Inniaz, the Gale Force requires a 3+ flying attackers trigger rotating control of chosen nonland permanents from each seat's right.",
        node_id="front:n3",
        exact_text=(
            "Whenever three or more creatures you control with flying attack, each player "
            "gains control of a nonland permanent of your choice controlled by the player "
            "to their right."
        ),
        preserve_fields=_PRESERVE,
    ),
)

_MASTER_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="combat_damage.player",
    template_id="p2-sa-16-master-of-predicaments-v1",
    effects=({"op": "p2_sa_16_master_of_predicaments", "p2_sa_16_version": 1},),
    capability_deps=MASTER_OF_PREDICAMENTS_CAPS,
    mechanics=("combat-damage-trigger", "secret-hand-guess", "free-cast-without-mana-cost"),
    reason="Master of Predicaments requires a combat-damage trigger with a hidden hand choice, mana-value > 4 guess, and optional free cast.",
    node_id="front:n2",
    exact_text=(
        "Whenever this creature deals combat damage to a player, choose a card in your "
        "hand. That player guesses whether the card's mana value is greater than 4. "
        "If the player guessed wrong, you may cast the card without paying its mana cost."
    ),
    preserve_fields=_PRESERVE,
)

_MISCHIEF_SPEC = NodeWireSpec(
    kind="activated_ability", active_zone="battlefield", event=None,
    template_id="p2-sa-16-planeswalkers-mischief-v1",
    effects=({"op": "p2_sa_16_planeswalkers_mischief", "p2_sa_16_version": 1},),
    capability_deps=PLANESWALKERS_MISCHIEF_CAPS,
    mechanics=("sorcery-activation", "random-hand-reveal", "delayed-end-step-return"),
    reason="Planeswalker's Mischief requires a sorcery-speed random opponent hand reveal that exiles instants/sorceries for free casting with an end-step return.",
    node_id="front:n1",
    exact_text=(
        "{3}{U}: Target opponent reveals a card at random from their hand. If it's an "
        "instant or sorcery card, exile it. You may cast it without paying its mana cost "
        "for as long as it remains exiled. At the beginning of the next end step, if you "
        "haven't cast it, return it to its owner's hand. Activate only as a sorcery."
    ),
    preserve_fields=_PRESERVE,
)

_PSYCHIC_BATTLE_SPEC = NodeWireSpec(
    kind="triggered_ability", active_zone="battlefield", event="targets.chosen",
    template_id="p2-sa-16-psychic-battle-v1",
    effects=({"op": "p2_sa_16_psychic_battle", "p2_sa_16_version": 1},),
    capability_deps=PSYCHIC_BATTLE_CAPS,
    mechanics=("targets-chosen-trigger", "reveal-top-clash", "change-targets"),
    reason="Psychic Battle requires a targets-chosen trigger revealing top cards so the unique greatest mana value may change targets without self-retriggering.",
    node_id="front:n1",
    exact_text=(
        "Whenever a player chooses one or more targets, each player reveals the top card "
        "of their library. The player who reveals the card with the greatest mana value "
        "may change the target or targets. If two or more cards are tied for greatest, "
        "the target or targets remain unchanged. Changing targets this way doesn't trigger "
        "abilities of permanents named Psychic Battle."
    ),
    preserve_fields=_PRESERVE,
)

_SHARED_FATE_SPECS = (
    NodeWireSpec(
        kind="replacement_effect", active_zone="battlefield", event="player.draw_card",
        template_id="p2-sa-16-shared-fate-draw-v1",
        effects=({"op": "p2_sa_16_shared_fate_draw", "p2_sa_16_version": 1},),
        capability_deps=SHARED_FATE_CAPS,
        mechanics=("mandatory-draw-replacement", "exile-opponent-top-face-down", "cr-614-1a-replacement"),
        reason="Shared Fate requires a mandatory draw replacement exiling the top card of a chosen opponent's library face down.",
        node_id="front:n1",
        exact_text="If a player would draw a card, that player exiles the top card of one of their opponents' libraries face down instead.",
        preserve_fields=_PRESERVE,
    ),
    NodeWireSpec(
        kind="static_ability", active_zone="battlefield", event=None,
        template_id="p2-sa-16-shared-fate-play-v1",
        effects=({"op": "p2_sa_16_shared_fate_play", "p2_sa_16_version": 1},),
        capability_deps=SHARED_FATE_CAPS,
        mechanics=("linked-exile-permission", "play-lands-and-cast-spells", "cr-406-3a-face-down"),
        reason="Shared Fate requires a linked static permission letting each player look at, play lands, and cast spells from cards they exiled with it.",
        node_id="front:n2",
        exact_text="Each player may look at cards they exiled with this enchantment, and they may play lands and cast spells from among those cards.",
        preserve_fields=_PRESERVE,
    ),
)


def compile_fatespinner_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Fatespinner", node_specs=(_FATESPINNER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_inniaz_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Inniaz, the Gale Force", node_specs=_INNIAZ_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_master_of_predicaments_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Master of Predicaments", node_specs=(_MASTER_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_planeswalkers_mischief_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Planeswalker's Mischief", node_specs=(_MISCHIEF_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_psychic_battle_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Psychic Battle", node_specs=(_PSYCHIC_BATTLE_SPEC,),
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def compile_shared_fate_faces(
    faces: Sequence[OracleFaceIR], *, material_line_for: Any, capability_registry: Any, capability_profile: str
) -> tuple[OracleFaceIR, ...]:
    return rewrite_residual_nodes(
        faces, face_name="Shared Fate", node_specs=_SHARED_FATE_SPECS,
        material_line_for=material_line_for, capability_registry=capability_registry, capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    build_face_handler("Fatespinner", (_FATESPINNER_SPEC,), source="p2_wire_sa_16"),
    build_face_handler("Inniaz, the Gale Force", _INNIAZ_SPECS, source="p2_wire_sa_16"),
    build_face_handler("Master of Predicaments", (_MASTER_SPEC,), source="p2_wire_sa_16"),
    build_face_handler("Planeswalker's Mischief", (_MISCHIEF_SPEC,), source="p2_wire_sa_16"),
    build_face_handler("Psychic Battle", (_PSYCHIC_BATTLE_SPEC,), source="p2_wire_sa_16"),
    build_face_handler("Shared Fate", _SHARED_FATE_SPECS, source="p2_wire_sa_16"),
)
