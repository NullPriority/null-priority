"""Auto-discovered P2 face handlers for the ``p2-haste-atk`` family.

Wires all 7 cards from ``quorune/rules/p2_haste_combat.py`` into Oracle IR compilation:
  - Territorial Hellkite
  - Chaos Dragon
  - Cloud, Ex-SOLDIER
  - Garna, the Bloodflame
  - Hostility
  - Lightning Runner
  - Skullbriar, the Walking Grave

Every handler leaves already-exact nodes untouched and replaces only the single
residual node per card under strict fail-closed capability gating
(``explicit_capabilities_gate``). All wired nodes use ``lowerable=False`` so
``generated_programs(...)`` continues to emit only generic SemanticProgram nodes
without introducing invalid generic ops.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

# ---------------------------------------------------------------------------
# Capability IDs (fragment: P2_wire_haste_combat_capabilities.json)
# ---------------------------------------------------------------------------

CAP_TERRITORIAL_HELLKITE = "trigger.combat_begin.random_unattacked_opponent_must_attack_or_tap"
CAP_CHAOS_DRAGON = "trigger.combat_begin.each_player_d20_highest_opponent_cant_attack"
CAP_CLOUD_EX_SOLDIER = "trigger.attack.draw_per_equipped_attacker_power_threshold_treasures"
CAP_GARNA = "trigger.etb.return_graveyard_creatures_put_this_turn_to_hand"
CAP_HOSTILITY = "replacement.damage.prevent_spell_to_opponent_create_elemental_shaman_tokens"
CAP_LIGHTNING_RUNNER = "trigger.attack.energy_gain_optional_pay_eight_untap_extra_combat"
CAP_SKULLBRIAR = "static.zone_change.retain_counters_except_hand_library"

# Sorted capability dependency tuples (each includes its own new cap + trusted existing deps).
TERRITORIAL_HELLKITE_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_TERRITORIAL_HELLKITE,
    "combat.declaration.typed_components",
    "trigger.placement.apnap",
)))
CHAOS_DRAGON_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_CHAOS_DRAGON,
    "combat.declaration.typed_components",
    "trigger.placement.apnap",
)))
CLOUD_EX_SOLDIER_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_CLOUD_EX_SOLDIER,
    "attachment.action.targeted_equipment",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)))
GARNA_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_GARNA,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.move.current_turn_graveyard_arrivals",
)))
HOSTILITY_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_HOSTILITY,
    "combat.attack.haste",
    "damage.prevention.aftermath.token_creation",
)))
LIGHTNING_RUNNER_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_LIGHTNING_RUNNER,
    "cost.energy.fixed_resolution_payment",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "turn.phase.extra_combat_after_current",
)))
SKULLBRIAR_DEPS: tuple[str, ...] = tuple(sorted((
    CAP_SKULLBRIAR,
    "counter.producer.fixed_effect",
    "trigger.event.normalized_zone_change",
)))

# ---------------------------------------------------------------------------
# Template IDs & exact Oracle text signatures
# ---------------------------------------------------------------------------

TERRITORIAL_HELLKITE_NAME = "Territorial Hellkite"
TERRITORIAL_HELLKITE_TEMPLATE = "p2-territorial-hellkite-begin-combat-v1"
TERRITORIAL_HELLKITE_TEXT = (
    "At the beginning of combat on your turn, choose an opponent at random that this creature "
    "didn't attack during your last combat. This creature attacks that player this combat if "
    "able. If you can't choose an opponent this way, tap this creature."
)

CHAOS_DRAGON_NAME = "Chaos Dragon"
CHAOS_DRAGON_TEMPLATE = "p2-chaos-dragon-begin-combat-d20-v1"
CHAOS_DRAGON_TEXT = (
    "At the beginning of combat on your turn, each player rolls a d20. If one or more opponents "
    "had the highest result, this creature can't attack those players or planeswalkers they "
    "control this combat."
)

CLOUD_EX_SOLDIER_NAME = "Cloud, Ex-SOLDIER"
CLOUD_EX_SOLDIER_TEMPLATE = "p2-cloud-ex-soldier-attack-trigger-v1"
CLOUD_EX_SOLDIER_TEXT = (
    "Whenever Cloud attacks, draw a card for each equipped attacking creature you control. "
    "Then if Cloud has power 7 or greater, create two Treasure tokens."
)

GARNA_NAME = "Garna, the Bloodflame"
GARNA_TEMPLATE = "p2-garna-etb-graveyard-return-v1"
GARNA_TEXT = (
    "When Garna enters, return to your hand all creature cards in your graveyard that were "
    "put there from anywhere this turn."
)

HOSTILITY_NAME = "Hostility"
HOSTILITY_TEMPLATE = "p2-hostility-spell-damage-prevention-tokens-v1"
HOSTILITY_TEXT = (
    "If a spell you control would deal damage to an opponent, prevent that damage. "
    "Create a 3/1 red Elemental Shaman creature token with haste for each 1 damage prevented this way."
)

LIGHTNING_RUNNER_NAME = "Lightning Runner"
LIGHTNING_RUNNER_TEMPLATE = "p2-lightning-runner-attack-energy-extra-combat-v1"
LIGHTNING_RUNNER_TEXT = (
    "Whenever this creature attacks, you get {E}{E}, then you may pay "
    "eight {E}. If you pay, untap all creatures you control, and after this phase, there is an "
    "additional combat phase."
)

SKULLBRIAR_NAME = "Skullbriar, the Walking Grave"
SKULLBRIAR_TEMPLATE = "p2-skullbriar-retain-counters-zone-change-v1"
SKULLBRIAR_TEXT = (
    "Counters remain on Skullbriar as it moves to any zone other than a player's hand or library."
)

# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------


def _normalize_line(material_line_for: Any, text: str) -> str:
    return " ".join(material_line_for(text).split()).replace(" ,", ",")


def _wire_single_residual_node(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    expected_node_count: int,
    target_index: int,
    expected_text: str,
    template_id: str,
    dependencies: tuple[str, ...],
    effect_spec: dict[str, Any],
    mechanics: tuple[str, ...],
    blocked_reason: str,
    kind: str,
    active_zone: str,
    event: str,
    event_condition: dict[str, Any] | None,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    updated: list[OracleFaceIR] = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        target_node = nodes[target_index]
        if _normalize_line(material_line_for, target_node.text).casefold() != expected_text.casefold():
            updated.append(face)
            continue
        if any(nodes[i].residual_ids for i in range(len(nodes)) if i != target_index):
            updated.append(face)
            continue

        # Preserve any residuals belonging to other nodes (none expected).
        target_res_ids = set(target_node.residual_ids)
        residuals = [r for r in face.residuals if r.residual_id not in target_res_ids]

        gate = explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target_node.span.start, target_node.span.end, target_node.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=blocked_reason,
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        new_node = OracleNode(
            node_id=target_node.node_id,
            kind=kind,
            text=text,
            span=span,
            active_zone=active_zone,
            event=event,
            event_condition=event_condition,
            # Dedicated P2 wire handler; op is not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=(effect_spec,),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        nodes[target_index] = new_node
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


# ---------------------------------------------------------------------------
# Per-card compile functions
# ---------------------------------------------------------------------------


def _compile_territorial_hellkite(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=TERRITORIAL_HELLKITE_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=TERRITORIAL_HELLKITE_TEXT,
        template_id=TERRITORIAL_HELLKITE_TEMPLATE,
        dependencies=TERRITORIAL_HELLKITE_DEPS,
        effect_spec={"op": "p2_territorial_hellkite_begin_combat", "version": 1},
        mechanics=(
            "territorial-hellkite-random-opponent-attack",
            "cr-508-declaring-attackers",
            "cr-603-handling-triggered-abilities",
        ),
        blocked_reason=(
            "Territorial Hellkite requires random unattacked opponent selection, "
            "CR 508.1d attack requirement targeting the chosen player directly, and tap fallback."
        ),
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "begin_combat"},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_chaos_dragon(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=CHAOS_DRAGON_NAME,
        expected_node_count=3,
        target_index=2,
        expected_text=CHAOS_DRAGON_TEXT,
        template_id=CHAOS_DRAGON_TEMPLATE,
        dependencies=CHAOS_DRAGON_DEPS,
        effect_spec={"op": "p2_chaos_dragon_begin_combat_d20", "version": 1},
        mechanics=(
            "chaos-dragon-d20-attack-prohibition",
            "cr-508-declaring-attackers",
            "cr-603-handling-triggered-abilities",
            "cr-706-rolling-a-die",
        ),
        blocked_reason=(
            "Chaos Dragon requires per-player d20 rolls with tie-aware opponent and "
            "planeswalker attack prohibitions for the current combat phase."
        ),
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin",
        event_condition={"field": "step", "op": "eq", "value": "begin_combat"},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_cloud_ex_soldier(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=CLOUD_EX_SOLDIER_NAME,
        expected_node_count=3,
        target_index=2,
        expected_text=CLOUD_EX_SOLDIER_TEXT,
        template_id=CLOUD_EX_SOLDIER_TEMPLATE,
        dependencies=CLOUD_EX_SOLDIER_DEPS,
        effect_spec={"op": "p2_cloud_ex_soldier_attack_trigger", "version": 1},
        mechanics=(
            "cloud-ex-soldier-equipped-attack-draw",
            "cloud-ex-soldier-power-7-treasures",
            "cr-603-handling-triggered-abilities",
        ),
        blocked_reason=(
            "Cloud, Ex-SOLDIER requires equipped-attacking-creature draw counting "
            "and a power >= 7 two-Treasure creation clause."
        ),
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_garna_the_bloodflame(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=GARNA_NAME,
        expected_node_count=3,
        target_index=1,
        expected_text=GARNA_TEXT,
        template_id=GARNA_TEMPLATE,
        dependencies=GARNA_DEPS,
        effect_spec={"op": "p2_garna_etb_graveyard_return", "version": 1},
        mechanics=(
            "garna-turn-history-graveyard-return",
            "cr-603-handling-triggered-abilities",
        ),
        blocked_reason=(
            "Garna, the Bloodflame requires turn-history tracking for creature cards "
            "put into the owner's graveyard from anywhere this turn, evaluated at resolution."
        ),
        kind="triggered_ability",
        active_zone="battlefield",
        event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_hostility(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=HOSTILITY_NAME,
        expected_node_count=3,
        target_index=1,
        expected_text=HOSTILITY_TEXT,
        template_id=HOSTILITY_TEMPLATE,
        dependencies=HOSTILITY_DEPS,
        effect_spec={"op": "p2_hostility_spell_damage_prevention", "version": 1},
        mechanics=(
            "hostility-spell-damage-prevention-tokens",
            "cr-614-replacement-effects",
            "cr-615-prevention-effects",
        ),
        blocked_reason=(
            "Hostility requires preventing spell damage to opponents and creating one "
            "3/1 red Elemental Shaman creature token with haste per 1 damage prevented."
        ),
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        event_condition=None,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_lightning_runner(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=LIGHTNING_RUNNER_NAME,
        expected_node_count=2,
        target_index=1,
        expected_text=LIGHTNING_RUNNER_TEXT,
        template_id=LIGHTNING_RUNNER_TEMPLATE,
        dependencies=LIGHTNING_RUNNER_DEPS,
        effect_spec={"op": "p2_lightning_runner_attack_energy_extra_combat", "version": 1},
        mechanics=(
            "lightning-runner-energy-extra-combat",
            "cr-500-extra-combat-phases",
            "cr-603-handling-triggered-abilities",
        ),
        blocked_reason=(
            "Lightning Runner requires gaining {E}{E} on attack and optionally paying "
            "eight {E} once to untap all controlled creatures and add an extra combat phase."
        ),
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def _compile_skullbriar(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _wire_single_residual_node(
        faces,
        face_name=SKULLBRIAR_NAME,
        expected_node_count=3,
        target_index=2,
        expected_text=SKULLBRIAR_TEXT,
        template_id=SKULLBRIAR_TEMPLATE,
        dependencies=SKULLBRIAR_DEPS,
        effect_spec={"op": "p2_skullbriar_retain_counters_zone_change", "version": 1},
        mechanics=(
            "skullbriar-cross-zone-counter-retention",
            "cr-122-counters",
        ),
        blocked_reason=(
            "Skullbriar, the Walking Grave requires retaining all counters across moves "
            "to any zone other than a player's hand or library without treating them as placed."
        ),
        kind="static_ability",
        active_zone="battlefield",
        event="continuous",
        event_condition=None,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({TERRITORIAL_HELLKITE_NAME}),
        compile_fn=_compile_territorial_hellkite,
        required_capabilities=TERRITORIAL_HELLKITE_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CHAOS_DRAGON_NAME}),
        compile_fn=_compile_chaos_dragon,
        required_capabilities=CHAOS_DRAGON_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({CLOUD_EX_SOLDIER_NAME}),
        compile_fn=_compile_cloud_ex_soldier,
        required_capabilities=CLOUD_EX_SOLDIER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({GARNA_NAME}),
        compile_fn=_compile_garna_the_bloodflame,
        required_capabilities=GARNA_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({HOSTILITY_NAME}),
        compile_fn=_compile_hostility,
        required_capabilities=HOSTILITY_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({LIGHTNING_RUNNER_NAME}),
        compile_fn=_compile_lightning_runner,
        required_capabilities=LIGHTNING_RUNNER_DEPS,
    ),
    P2FaceHandler(
        face_names=frozenset({SKULLBRIAR_NAME}),
        compile_fn=_compile_skullbriar,
        required_capabilities=SKULLBRIAR_DEPS,
    ),
)

__all__ = [
    "P2_FACE_HANDLERS",
    "CAP_TERRITORIAL_HELLKITE",
    "CAP_CHAOS_DRAGON",
    "CAP_CLOUD_EX_SOLDIER",
    "CAP_GARNA",
    "CAP_HOSTILITY",
    "CAP_LIGHTNING_RUNNER",
    "CAP_SKULLBRIAR",
    "TERRITORIAL_HELLKITE_DEPS",
    "CHAOS_DRAGON_DEPS",
    "CLOUD_EX_SOLDIER_DEPS",
    "GARNA_DEPS",
    "HOSTILITY_DEPS",
    "LIGHTNING_RUNNER_DEPS",
    "SKULLBRIAR_DEPS",
    "TERRITORIAL_HELLKITE_TEMPLATE",
    "CHAOS_DRAGON_TEMPLATE",
    "CLOUD_EX_SOLDIER_TEMPLATE",
    "GARNA_TEMPLATE",
    "HOSTILITY_TEMPLATE",
    "LIGHTNING_RUNNER_TEMPLATE",
    "SKULLBRIAR_TEMPLATE",
]
