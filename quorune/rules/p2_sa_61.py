"""Typed Stage A ``sa-61`` rule helpers for 6 newest Commander precon cards.

Cards:
1. Ms. Bumbleflower — spell-cast trigger: target opponent draws, +1/+1 counter + flying EOT
   on target creature, draw two on second resolution this turn (resolves before the spell,
   even if the spell is countered).
2. Octomancer — ALREADY ``exact`` in baseline IR (skipped in ``P2_FACE_HANDLERS``).
3. Pyreswipe Hawk — expend 6 trigger: gain control of up to one target artifact for as long
   as you control Pyreswipe Hawk (counts only actual mana spent, includes pre-entry mana,
   triggers at most once per turn, no control change if source left the battlefield).
4. Rapid Augmenter — (a) another creature entering with base power 1 gains haste EOT;
   (b) another creature entering if it wasn't cast puts a +1/+1 counter on Rapid Augmenter
   and makes it unblockable this turn (base power accounts for CDAs, ignores non-setting buffs).
5. Skyfisher Spider — dies trigger: optional gain 1 life per creature card in graveyard;
   if you do, exile Skyfisher Spider from your graveyard.
6. Sword of the Squeak — static equipment pump: equipped creature gets +1/+1 for each
   creature you control with base power or toughness 1 (base P/T accounts for CDAs and
   layer-7b setting effects, ignores non-setting buffs).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

# Canonical card names
MS_BUMBLEFLOWER_NAME = "Ms. Bumbleflower"
OCTOMANCER_NAME = "Octomancer"
PYRESWIPE_HAWK_NAME = "Pyreswipe Hawk"
RAPID_AUGMENTER_NAME = "Rapid Augmenter"
SKYFISHER_SPIDER_NAME = "Skyfisher Spider"
SWORD_OF_THE_SQUEAK_NAME = "Sword of the Squeak"

# Capability IDs (one per residual node across the 5 non-exact cards; Octomancer skipped)
CAPABILITY_MS_BUMBLEFLOWER_SPELL_CAST = (
    "trigger.spell_cast.opponent_draw_counter_flying_second_draw_two"
)
CAPABILITY_PYRESWIPE_HAWK_EXPEND = (
    "trigger.expend_6.gain_control_artifact_while_controlled"
)
CAPABILITY_RAPID_AUGMENTER_BASE_POWER_HASTE = (
    "trigger.etb.other_base_power_1_creature_gains_haste_eot"
)
CAPABILITY_RAPID_AUGMENTER_UNCAST_ENTRY = (
    "trigger.etb.other_uncast_creature_counter_and_unblockable_eot"
)
CAPABILITY_SKYFISHER_SPIDER_DIES = (
    "trigger.dies.optional_gain_life_per_graveyard_creature_exile_self"
)
CAPABILITY_SWORD_OF_THE_SQUEAK_STATIC = (
    "static.equipment.pump_per_base_power_or_toughness_1_creature"
)

# Trusted base dependencies (verified in pr616-unified capability-registry.json)
MS_BUMBLEFLOWER_DEPS = (
    CAPABILITY_MS_BUMBLEFLOWER_SPELL_CAST,
    "combat.block.flying",
    "continuous.ability.fixed_query_keyword_grant",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
PYRESWIPE_HAWK_DEPS = (
    CAPABILITY_PYRESWIPE_HAWK_EXPEND,
    "trigger.event.expend",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
RAPID_AUGMENTER_BASE_POWER_DEPS = (
    CAPABILITY_RAPID_AUGMENTER_BASE_POWER_HASTE,
    "combat.attack.haste",
    "continuous.resolution.derived_base_power_toughness",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
RAPID_AUGMENTER_UNCAST_DEPS = (
    CAPABILITY_RAPID_AUGMENTER_UNCAST_ENTRY,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SKYFISHER_SPIDER_DEPS = (
    CAPABILITY_SKYFISHER_SPIDER_DIES,
    "life.gain.fixed_public_scope",
    "permanent.exile.effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SWORD_OF_THE_SQUEAK_DEPS = (
    CAPABILITY_SWORD_OF_THE_SQUEAK_STATIC,
    "attachment.equip.fixed_mana",
    "continuous.resolution.derived_base_power_toughness",
)


@dataclass(frozen=True, slots=True)
class CreaturePTCharacteristics:
    """Snapshot of a creature's printed/token, CDA, and layer-7b-set power and toughness.

    Non-setting modifiers (such as +1/+1 counters or Giant Growth) are intentionally
    excluded from base power/toughness checks per CR 208.1 / 208.2 / 613.4b.
    """

    object_id: str
    printed_power: int
    printed_toughness: int
    cda_power: int | None = None
    cda_toughness: int | None = None
    set_base_power: int | None = None
    set_base_toughness: int | None = None
    non_setting_power_bonus: int = 0
    non_setting_toughness_bonus: int = 0
    is_token: bool = False


def compute_base_power_and_toughness(creature: CreaturePTCharacteristics) -> tuple[int, int]:
    """Return ``(base_power, base_toughness)`` per Rapid Augmenter / Sword of the Squeak rulings.

    Precedence:
    1. Layer-7b setting effect (``set_base_power`` / ``set_base_toughness``) if present.
    2. Characteristic-defining ability (``cda_power`` / ``cda_toughness``) if present.
    3. Printed power/toughness (or token creation power/toughness).
    Non-setting bonuses (counters, static +X/+Y) never alter base P/T.
    """
    base_power = (
        creature.set_base_power
        if creature.set_base_power is not None
        else (creature.cda_power if creature.cda_power is not None else creature.printed_power)
    )
    base_toughness = (
        creature.set_base_toughness
        if creature.set_base_toughness is not None
        else (
            creature.cda_toughness
            if creature.cda_toughness is not None
            else creature.printed_toughness
        )
    )
    return base_power, base_toughness


def resolve_ms_bumbleflower_spell_trigger(
    *,
    resolutions_this_turn_before: int,
    trigger_spell_countered: bool,
    target_opponent_id: str,
    target_creature_id: str,
) -> dict[str, Any]:
    """Resolve Ms. Bumbleflower's spell-cast trigger.

    Ruling (2024-07-26): The trigger resolves before the spell that caused it to trigger,
    and resolves even if that spell is countered. On the second resolution in a turn,
    the controller draws two cards.
    """
    resolution_number = resolutions_this_turn_before + 1
    controller_draws = 2 if resolution_number == 2 else 0
    return {
        "resolves_before_trigger_spell": True,
        "resolved_despite_countered_spell": bool(trigger_spell_countered),
        "target_opponent_draws": 1,
        "target_opponent_id": target_opponent_id,
        "target_creature_id": target_creature_id,
        "plus_one_counters_added": 1,
        "granted_keyword_eot": "flying",
        "resolution_number_this_turn": resolution_number,
        "controller_draws": controller_draws,
    }


def check_pyreswipe_hawk_expend_6(
    *,
    mana_spent_before_spell: int,
    actual_mana_spent_on_spell: int,
    already_triggered_this_turn: bool,
    threshold: int = 6,
) -> tuple[bool, int]:
    """Determine whether ``expend N`` triggers when spending mana to cast a spell.

    Rulings (2024-07-26):
    - Only actual mana spent counts (after cost increases/reductions/alternatives).
    - Includes mana spent earlier in the turn before the permanent entered.
    - Triggers only once per turn, when crossing from ``< threshold`` to ``>= threshold``.
    """
    total_after = mana_spent_before_spell + max(0, actual_mana_spent_on_spell)
    triggers = (
        not already_triggered_this_turn
        and mana_spent_before_spell < threshold
        and total_after >= threshold
    )
    return triggers, total_after


def resolve_pyreswipe_hawk_gain_control(
    *,
    hawk_still_controlled_on_battlefield: bool,
    target_artifact_id: str | None,
    controller_id: str,
) -> dict[str, Any]:
    """Resolve Pyreswipe Hawk's expend 6 gain-control effect.

    Ruling (2024-07-26): If Pyreswipe Hawk leaves the battlefield (or is no longer
    controlled by the trigger's controller) before the ability resolves, control of
    the target artifact does not change at all.
    """
    if target_artifact_id is None:
        return {
            "control_changed": False,
            "target_artifact_id": None,
            "new_controller_id": None,
            "reason": "no_target_chosen",
        }
    if not hawk_still_controlled_on_battlefield:
        return {
            "control_changed": False,
            "target_artifact_id": target_artifact_id,
            "new_controller_id": None,
            "reason": "source_left_control_before_resolution",
        }
    return {
        "control_changed": True,
        "target_artifact_id": target_artifact_id,
        "new_controller_id": controller_id,
        "duration": "while_source_controlled",
    }


def resolve_rapid_augmenter_base_power_trigger(
    *,
    source_id: str,
    entering_creature: CreaturePTCharacteristics,
    entering_controller_id: str,
    source_controller_id: str,
) -> dict[str, Any]:
    """Resolve Rapid Augmenter's base-power-1 ETB haste grant."""
    if entering_creature.object_id == source_id or entering_controller_id != source_controller_id:
        return {"triggered": False, "granted_haste_eot": False, "target_id": None}
    base_power, _ = compute_base_power_and_toughness(entering_creature)
    triggered = base_power == 1
    return {
        "triggered": triggered,
        "base_power": base_power,
        "granted_haste_eot": triggered,
        "target_id": entering_creature.object_id if triggered else None,
    }


def resolve_rapid_augmenter_uncast_trigger(
    *,
    source_id: str,
    entering_creature_id: str,
    entering_controller_id: str,
    source_controller_id: str,
    was_cast: bool,
) -> dict[str, Any]:
    """Resolve Rapid Augmenter's non-cast creature ETB trigger."""
    triggered = (
        entering_creature_id != source_id
        and entering_controller_id == source_controller_id
        and not was_cast
    )
    return {
        "triggered": triggered,
        "plus_one_counters_on_source": 1 if triggered else 0,
        "source_cant_be_blocked_this_turn": triggered,
    }


def resolve_skyfisher_spider_dies_trigger(
    *,
    choose_to_gain_life: bool,
    graveyard_cards: Iterable[Mapping[str, Any]],
    source_in_graveyard: bool = True,
) -> dict[str, Any]:
    """Resolve Skyfisher Spider's dies trigger.

    Counts creature cards in the controller's graveyard. If the controller chooses
    to gain life, gains that much life and exiles Skyfisher Spider if it is still
    in the graveyard.
    """
    creature_count = sum(
        1 for card in graveyard_cards if "Creature" in card.get("card_types", ())
    )
    if not choose_to_gain_life:
        return {
            "life_gained": 0,
            "exiled_source_from_graveyard": False,
            "creature_cards_in_graveyard": creature_count,
        }
    return {
        "life_gained": creature_count,
        "exiled_source_from_graveyard": bool(source_in_graveyard),
        "creature_cards_in_graveyard": creature_count,
    }


def compute_sword_of_the_squeak_bonus(
    controlled_creatures: Iterable[CreaturePTCharacteristics],
) -> tuple[int, int]:
    """Compute the ``(+X, +X)`` bonus granted by Sword of the Squeak.

    Counts each creature you control whose base power is 1 OR base toughness is 1
    (a 1/1 counts only once). Uses ``compute_base_power_and_toughness`` so CDAs
    and layer-7b setting effects count while non-setting buffs are ignored.
    """
    count = 0
    for creature in controlled_creatures:
        base_power, base_toughness = compute_base_power_and_toughness(creature)
        if base_power == 1 or base_toughness == 1:
            count += 1
    return count, count


__all__ = [
    "CAPABILITY_MS_BUMBLEFLOWER_SPELL_CAST",
    "CAPABILITY_PYRESWIPE_HAWK_EXPEND",
    "CAPABILITY_RAPID_AUGMENTER_BASE_POWER_HASTE",
    "CAPABILITY_RAPID_AUGMENTER_UNCAST_ENTRY",
    "CAPABILITY_SKYFISHER_SPIDER_DIES",
    "CAPABILITY_SWORD_OF_THE_SQUEAK_STATIC",
    "CreaturePTCharacteristics",
    "MS_BUMBLEFLOWER_DEPS",
    "MS_BUMBLEFLOWER_NAME",
    "OCTOMANCER_NAME",
    "PYRESWIPE_HAWK_DEPS",
    "PYRESWIPE_HAWK_NAME",
    "RAPID_AUGMENTER_BASE_POWER_DEPS",
    "RAPID_AUGMENTER_NAME",
    "RAPID_AUGMENTER_UNCAST_DEPS",
    "SKYFISHER_SPIDER_DEPS",
    "SKYFISHER_SPIDER_NAME",
    "SWORD_OF_THE_SQUEAK_DEPS",
    "SWORD_OF_THE_SQUEAK_NAME",
    "check_pyreswipe_hawk_expend_6",
    "compute_base_power_and_toughness",
    "compute_sword_of_the_squeak_bonus",
    "resolve_ms_bumbleflower_spell_trigger",
    "resolve_pyreswipe_hawk_gain_control",
    "resolve_rapid_augmenter_base_power_trigger",
    "resolve_rapid_augmenter_uncast_trigger",
    "resolve_skyfisher_spider_dies_trigger",
]
