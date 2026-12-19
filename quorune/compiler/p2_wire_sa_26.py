"""P2 face-handler wiring for Stage A ``sa-26`` (6 newest Commander precon cards).

Preserves every already-exact node untouched:
- Namor, Atlantean King (``front:n3`` residual wired; ``front:n1`` Flying and ``front:n2`` token trigger preserved)
- Negative Zone Portal (``front:n1`` and ``front:n2`` residuals wired)
- Nova Flame (``front:n1`` residual wired)
- Okoye, Mighty and Adored (``front:n2`` residual wired; ``front:n1`` ETB monarch preserved)
- Panther Habit (``front:n1`` residual wired; ``front:n2`` Equip {2} preserved)
- Power Pack (``front:n2`` residual wired; ``front:n1`` keyword line preserved)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from .p2_face_registry import P2FaceHandler

NAMOR_ATTACK_CAPABILITY = (
    "trigger.attack_player_more_life.other_attackers_same_player_plus2_0"
)
NEGATIVE_ZONE_EXILE_CAPABILITY = (
    "activated.exile_opponent_graveyard_creature_draw"
)
NEGATIVE_ZONE_UPKEEP_CAPABILITY = (
    "trigger.upkeep.four_exiled_creatures_coin_flip_sac_return_random"
)
NOVA_FLAME_CAPABILITY = (
    "spell.put_x_plus1_counters_then_bite_each_other_creature"
)
OKOYE_COMBAT_CAPABILITY = (
    "trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample"
)
PANTHER_HABIT_CAPABILITY = (
    "static.equipped_creature_prevent_damage_plus1_counters"
)
POWER_PACK_CAPABILITY = (
    "trigger.combat_damage_player.exile_random_gy_spell_cast_next_upkeep_free"
)

NAMOR_ATTACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NAMOR_ATTACK_CAPABILITY,
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

NEGATIVE_ZONE_EXILE_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEGATIVE_ZONE_EXILE_CAPABILITY,
            "state_query.public_zone.condition",
            "zone.change.destination_replacement",
        }
    )
)

NEGATIVE_ZONE_UPKEEP_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NEGATIVE_ZONE_UPKEEP_CAPABILITY,
            "state_query.public_zone.condition",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

NEGATIVE_ZONE_ALL_CAPS: tuple[str, ...] = tuple(
    sorted(set(NEGATIVE_ZONE_EXILE_CAPS) | set(NEGATIVE_ZONE_UPKEEP_CAPS))
)

NOVA_FLAME_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            NOVA_FLAME_CAPABILITY,
            "counter.placement.mixed_controlled_recipients_plus_one",
        }
    )
)

OKOYE_COMBAT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            OKOYE_COMBAT_CAPABILITY,
            "combat.damage.assignment.trample",
            "trigger.event.normalized_monarch_change",
            "trigger.placement.apnap",
        }
    )
)

PANTHER_HABIT_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            PANTHER_HABIT_CAPABILITY,
            "damage.prevention.attached_recipient",
            "damage.prevention.order",
        }
    )
)

POWER_PACK_CAPS: tuple[str, ...] = tuple(
    sorted(
        {
            POWER_PACK_CAPABILITY,
            "casting.resolution.random_own_graveyard_exile",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

_MARKER_FIELD = "p2_sa_26_version"

_NAMOR_ATTACK_TEXT = (
    "Whenever Namor attacks a player who has more life than you, other creatures "
    "you control attacking that player get +2/+0 until end of turn."
)
_NEGATIVE_ZONE_EXILE_TEXT = (
    "{2}, {T}: Exile target card from an opponent's graveyard. "
    "If it's a creature card, draw a card."
)
_NEGATIVE_ZONE_UPKEEP_TEXT = (
    "At the beginning of your upkeep, if there are four or more creature cards "
    "exiled with this artifact, flip a coin. If you lose the flip, sacrifice this "
    "artifact and return a card exiled with it at random to its owner's hand."
)
_NOVA_FLAME_TEXT = (
    "Put X +1/+1 counters on target creature you control. "
    "It deals damage equal to its power to each other creature."
)
_OKOYE_COMBAT_TEXT = (
    "At the beginning of combat on your turn, put a +1/+1 counter on target creature. "
    "Whenever that creature attacks the monarch this turn, it gains double strike "
    "and trample until end of turn."
)
_PANTHER_HABIT_TEXT = (
    "If equipped creature would be dealt damage, prevent that damage and put "
    "that many +1/+1 counters on it."
)
_POWER_PACK_TEXT = (
    "Whenever Power Pack deals combat damage to a player, exile target instant or "
    "sorcery card from your graveyard chosen at random. At the beginning of your "
    "next upkeep, you may cast that card without paying its mana cost. If that "
    "spell would be put into your graveyard, exile it instead."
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


def compile_namor_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Namor, Atlantean King",
        node_id="front:n3",
        expected_text=_NAMOR_ATTACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NAMOR_ATTACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="creature.attacks",
        template_id="p2-sa-26-namor-attack-more-life-pump-v1",
        op_name="p2_sa_26_namor_attack_more_life_pump",
        mechanics=("attack-trigger", "life-comparison", "other-attackers-pump"),
        reason=(
            "Namor, Atlantean King requires an attack trigger that gives other "
            "creatures attacking the same higher-life player +2/+0 until end of turn."
        ),
    )


def compile_negative_zone_portal_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    faces = _replace_single_node(
        faces,
        face_name="Negative Zone Portal",
        node_id="front:n1",
        expected_text=_NEGATIVE_ZONE_EXILE_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NEGATIVE_ZONE_EXILE_CAPS,
        kind="activated_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-26-negative-zone-exile-draw-v1",
        op_name="p2_sa_26_negative_zone_exile_draw",
        mechanics=("linked-exile", "opponent-graveyard", "conditional-draw"),
        reason=(
            "Negative Zone Portal requires an activated ability that exiles a target "
            "card from an opponent's graveyard and draws a card if it is a creature card."
        ),
    )
    return _replace_single_node(
        faces,
        face_name="Negative Zone Portal",
        node_id="front:n2",
        expected_text=_NEGATIVE_ZONE_UPKEEP_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NEGATIVE_ZONE_UPKEEP_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.upkeep",
        template_id="p2-sa-26-negative-zone-upkeep-flip-v1",
        op_name="p2_sa_26_negative_zone_upkeep_flip",
        mechanics=("intervening-if", "linked-exile", "coin-flip", "return-random"),
        reason=(
            "Negative Zone Portal requires an upkeep intervening-if trigger checking "
            "four or more exiled creature cards, flipping a coin, and sacrificing to "
            "return a random exiled card on a loss."
        ),
    )


def compile_nova_flame_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Nova Flame",
        node_id="front:n1",
        expected_text=_NOVA_FLAME_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=NOVA_FLAME_CAPS,
        kind="spell_ability",
        active_zone="stack",
        event=None,
        template_id="p2-sa-26-nova-flame-x-counters-damage-v1",
        op_name="p2_sa_26_nova_flame_x_counters_damage",
        mechanics=("x-counters", "sequential-damage", "power-based-damage"),
        reason=(
            "Nova Flame requires putting X +1/+1 counters on target controlled "
            "creature and then having it deal damage equal to its updated power to "
            "each other creature."
        ),
    )


def compile_okoye_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Okoye, Mighty and Adored",
        node_id="front:n2",
        expected_text=_OKOYE_COMBAT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=OKOYE_COMBAT_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="step.begin_combat",
        template_id="p2-sa-26-okoye-combat-delayed-monarch-v1",
        op_name="p2_sa_26_okoye_combat_delayed_monarch",
        mechanics=("delayed-trigger", "monarch", "double-strike-trample"),
        reason=(
            "Okoye, Mighty and Adored requires a beginning-of-combat trigger placing "
            "a +1/+1 counter and creating a delayed trigger that grants double strike "
            "and trample when that creature attacks the monarch this turn."
        ),
    )


def compile_panther_habit_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Panther Habit",
        node_id="front:n1",
        expected_text=_PANTHER_HABIT_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=PANTHER_HABIT_CAPS,
        kind="static_ability",
        active_zone="battlefield",
        event=None,
        template_id="p2-sa-26-panther-habit-prevent-counters-v1",
        op_name="p2_sa_26_panther_habit_prevent_counters",
        mechanics=("damage-prevention", "replacement-effect", "plus-one-counters"),
        reason=(
            "Panther Habit requires a static prevention replacement effect preventing "
            "damage to equipped creature and placing that many +1/+1 counters on it."
        ),
    )


def compile_power_pack_faces(
    faces: Sequence[OracleFaceIR],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    return _replace_single_node(
        faces,
        face_name="Power Pack",
        node_id="front:n2",
        expected_text=_POWER_PACK_TEXT,
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        capabilities=POWER_PACK_CAPS,
        kind="triggered_ability",
        active_zone="battlefield",
        event="combat_damage.player",
        template_id="p2-sa-26-power-pack-random-spell-upkeep-v1",
        op_name="p2_sa_26_power_pack_random_spell_upkeep",
        mechanics=("combat-damage-trigger", "random-graveyard-exile", "free-cast-exile-rider"),
        reason=(
            "Power Pack requires a combat-damage-to-player trigger exiling a random "
            "instant or sorcery from the graveyard with a delayed free-cast trigger "
            "at the next upkeep and a graveyard-to-exile replacement rider."
        ),
    )


P2_FACE_HANDLERS: tuple[P2FaceHandler, ...] = (
    P2FaceHandler(
        face_names=frozenset({"Namor, Atlantean King"}),
        compile_fn=compile_namor_faces,
        source="p2_wire_sa_26",
        required_capabilities=NAMOR_ATTACK_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Negative Zone Portal"}),
        compile_fn=compile_negative_zone_portal_faces,
        source="p2_wire_sa_26",
        required_capabilities=NEGATIVE_ZONE_ALL_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Nova Flame"}),
        compile_fn=compile_nova_flame_faces,
        source="p2_wire_sa_26",
        required_capabilities=NOVA_FLAME_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Okoye, Mighty and Adored"}),
        compile_fn=compile_okoye_faces,
        source="p2_wire_sa_26",
        required_capabilities=OKOYE_COMBAT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Panther Habit"}),
        compile_fn=compile_panther_habit_faces,
        source="p2_wire_sa_26",
        required_capabilities=PANTHER_HABIT_CAPS,
    ),
    P2FaceHandler(
        face_names=frozenset({"Power Pack"}),
        compile_fn=compile_power_pack_faces,
        source="p2_wire_sa_26",
        required_capabilities=POWER_PACK_CAPS,
    ),
)
