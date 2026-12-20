"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-65``.

Cards covered:
1. Garruk, Apex Predator — −8 loyalty gives target opponent an emblem that
   triggers whenever a creature attacks that player (not a planeswalker), giving
   the attacking creature +5/+5 and trample until end of turn.
2. Gluttonous Hellkite — Cast trigger makes each player sacrifice X creatures,
   and Hellkite enters with two +1/+1 counters per creature actually sacrificed
   this way (resolves even if Hellkite leaves the stack).
3. Hideous Taskmaster — Cast trigger gains control of up to one target creature
   per opponent until end of turn, untaps them, and grants trample, haste, and
   annihilator 1 until end of turn (resolves even if Taskmaster leaves the stack).
4. Hourglass of the Lost — Tap mana ability adds {W} and puts a time counter on
   itself; sorcery-only activated ability removes X time counters and exiles
   itself to return each nonland permanent card with mana value X ({X}=0 in
   graveyard) from your graveyard to the battlefield.
5. Infested Thrinax — ETB creates a delayed trigger until end of turn: whenever
   a nontoken creature you control dies, create 1/1 green Saproling tokens equal
   to that creature's last-known power on the battlefield.
6. Izzet Generatorium — Replacement effect adds +1 {E} whenever you would get
   one or more {E} (additive across multiple copies); tap ability draws a card
   only if you've paid or lost four or more {E} this turn.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Capability IDs
CAP_GARRUK_EMBLEM = "activation.loyalty.opponent_emblem_attack_pump_trample"
CAP_HELLKITE_CAST = "trigger.cast.each_player_sacrifice_x_etb_counters"
CAP_TASKMASTER_CAST = "trigger.cast.each_opponent_threaten_trample_haste_annihilator"
CAP_HOURGLASS_MANA = "activation.mana.add_white_put_time_counter"
CAP_HOURGLASS_REANIMATE = "activation.cost.remove_x_time_exile_reanimate_mv_x"
CAP_THRINAX_ETB = "trigger.etb.delayed_nontoken_death_saprolings_by_power"
CAP_GENERATORIUM_REPLACE = "replacement.energy.get_plus_one"
CAP_GENERATORIUM_DRAW = "activation.energy.draw_if_four_paid_or_lost_this_turn"

GARRUK_EMBLEM_DEPS = (
    CAP_GARRUK_EMBLEM,
    "continuous.ability.fixed_query_keyword_grant",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
HELLKITE_CAST_DEPS = (
    CAP_HELLKITE_CAST,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
TASKMASTER_CAST_DEPS = (
    CAP_TASKMASTER_CAST,
    "continuous.ability.fixed_query_keyword_grant",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
HOURGLASS_MANA_DEPS = (
    CAP_HOURGLASS_MANA,
    "counter.producer.fixed_permanent_set_effect",
    "permanent.class.fixed_lifecycle",
)
HOURGLASS_REANIMATE_DEPS = (
    CAP_HOURGLASS_REANIMATE,
    "zone.move.fixed_public_set",
    "counter.producer.fixed_permanent_set_effect",
    "permanent.class.fixed_lifecycle",
)
THRINAX_ETB_DEPS = (
    CAP_THRINAX_ETB,
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
GENERATORIUM_REPLACE_DEPS = (
    CAP_GENERATORIUM_REPLACE,
    "counter.producer.fixed_permanent_set_effect",
    "permanent.class.fixed_lifecycle",
)
GENERATORIUM_DRAW_DEPS = (
    CAP_GENERATORIUM_DRAW,
    "activation.energy.fixed_payment",
    "zone.draw.library_to_hand",
)

GARRUK_EMBLEM_ABILITY_TEXT = (
    "Whenever a creature attacks you, it gets +5/+5 and gains trample until end of turn."
)


# ---------------------------------------------------------------------------
# 1. Garruk, Apex Predator
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GarrukEmblemSpec:
    """Emblem owned and controlled by the target opponent (survives Garruk's owner leaving)."""

    owner: str
    controller: str
    ability_text: str = GARRUK_EMBLEM_ABILITY_TEXT
    power_bonus: int = 5
    toughness_bonus: int = 5
    granted_keywords: tuple[str, ...] = ("trample",)


def create_garruk_opponent_emblem(
    source_controller: str,
    target_opponent: str,
) -> GarrukEmblemSpec:
    """Create Garruk's -8 emblem owned and controlled by ``target_opponent``."""
    if not source_controller or not target_opponent:
        raise ValueError("Players must be non-empty strings")
    if target_opponent == source_controller:
        raise ValueError("Garruk's -8 emblem must target an opponent")
    return GarrukEmblemSpec(owner=target_opponent, controller=target_opponent)


def resolve_garruk_emblem_attack_trigger(
    emblem: GarrukEmblemSpec,
    *,
    defending_target_kind: str,
    defending_player: str,
    attacker_id: str,
) -> dict[str, Any] | None:
    """Return the +5/+5 and trample pump payload if the creature attacks the emblem's controller.

    Ruling (2014-07-18): does NOT trigger when a creature attacks a planeswalker.
    """
    if defending_target_kind != "player" or defending_player != emblem.controller:
        return None
    return {
        "attacker_id": attacker_id,
        "power_bonus": emblem.power_bonus,
        "toughness_bonus": emblem.toughness_bonus,
        "granted_keywords": emblem.granted_keywords,
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# 2. Gluttonous Hellkite
# ---------------------------------------------------------------------------


def resolve_gluttonous_hellkite_cast_trigger(
    x_value: int,
    player_creature_counts: Mapping[str, int],
    *,
    spell_still_on_stack: bool = True,
) -> dict[str, Any]:
    """Resolve Gluttonous Hellkite's cast trigger.

    Ruling (2024-06-07):
    - Uses the number of creatures actually sacrificed, not X.
    - Cast trigger still resolves if Hellkite is countered or leaves the stack;
      no counters are placed if Hellkite is no longer on the stack.
    """
    if x_value < 0:
        raise ValueError("X value must be non-negative")
    sacrificed_by_player: dict[str, int] = {}
    total_sacrificed = 0
    for player, count in player_creature_counts.items():
        actual = min(max(0, int(count)), x_value)
        sacrificed_by_player[player] = actual
        total_sacrificed += actual
    etb_counters = total_sacrificed * 2 if spell_still_on_stack else 0
    return {
        "sacrificed_by_player": sacrificed_by_player,
        "total_sacrificed": total_sacrificed,
        "etb_plus_one_counters": etb_counters,
        "spell_still_on_stack": spell_still_on_stack,
    }


# ---------------------------------------------------------------------------
# 3. Hideous Taskmaster
# ---------------------------------------------------------------------------


def resolve_hideous_taskmaster_cast_trigger(
    controller: str,
    targets_by_opponent: Mapping[str, str | None],
    *,
    opponent_creatures: Mapping[str, Sequence[str]],
    spell_still_on_stack: bool = True,
) -> dict[str, Any]:
    """Resolve Hideous Taskmaster's cast trigger.

    Ruling (2024-06-07):
    - Still resolves if Hideous Taskmaster is countered or leaves the stack.
    - For each opponent, gains control of up to one target creature that player
      controls until end of turn, untaps it, and grants trample, haste, and
      annihilator 1 until end of turn.
    """
    if not controller:
        raise ValueError("Controller must be a non-empty string")
    gained: list[dict[str, Any]] = []
    for opponent, target_id in targets_by_opponent.items():
        if opponent == controller:
            raise ValueError("Targets must belong to opponents")
        if target_id is None:
            continue
        legal = set(opponent_creatures.get(opponent, ()))
        if target_id not in legal:
            raise ValueError(f"Target {target_id!r} is not controlled by opponent {opponent!r}")
        gained.append(
            {
                "creature_id": target_id,
                "from_player": opponent,
                "new_controller": controller,
                "untap": True,
                "granted_keywords": ("trample", "haste", "annihilator 1"),
                "duration": "until_end_of_turn",
            }
        )
    return {
        "controller": controller,
        "gained_creatures": tuple(gained),
        "spell_still_on_stack": spell_still_on_stack,
    }


# ---------------------------------------------------------------------------
# 4. Hourglass of the Lost
# ---------------------------------------------------------------------------


def resolve_hourglass_mana_ability(current_time_counters: int) -> dict[str, Any]:
    """Resolve `{T}: Add {W}. Put a time counter on this artifact.`"""
    if current_time_counters < 0:
        raise ValueError("Current time counters must be non-negative")
    return {
        "mana_added": "{W}",
        "time_counters_added": 1,
        "new_time_counters": current_time_counters + 1,
    }


def graveyard_card_mana_value(base_mana_value: int, *, has_x_in_cost: bool = False) -> int:
    """Compute mana value of a card in a graveyard (CR 202.3e: {X} is 0)."""
    _ = has_x_in_cost  # X contributes 0 in non-stack zones; caller supplies base MV
    return max(0, int(base_mana_value))


def resolve_hourglass_reanimate_ability(
    x_value: int,
    current_time_counters: int,
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    can_activate_as_sorcery: bool = True,
) -> dict[str, Any]:
    """Resolve Hourglass of the Lost's second activated ability.

    Ruling (2024-06-07):
    - If a card in your graveyard has {X} in its mana cost, X is considered to be 0.
    - Returns each nonland permanent card with mana value == X.
    - Must be activated as a sorcery; removes X time counters and exiles self.
    """
    if not can_activate_as_sorcery:
        raise ValueError("Hourglass of the Lost reanimate ability can only be activated as a sorcery")
    if x_value < 0 or x_value > current_time_counters:
        raise ValueError("Cannot remove more time counters than are on Hourglass of the Lost")
    returned: list[str] = []
    for card in graveyard_cards:
        types = {t.casefold() for t in card.get("types", ())}
        is_land = "land" in types
        is_permanent = bool(types & {"artifact", "creature", "enchantment", "planeswalker", "battle"})
        if is_land or not is_permanent:
            continue
        mv = graveyard_card_mana_value(
            card.get("mana_value", 0),
            has_x_in_cost=bool(card.get("has_x_in_cost", False)),
        )
        if mv == x_value:
            returned.append(str(card["id"]))
    return {
        "x_value": x_value,
        "new_time_counters": current_time_counters - x_value,
        "exile_source": True,
        "returned_card_ids": tuple(returned),
    }


# ---------------------------------------------------------------------------
# 5. Infested Thrinax
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SaprolingTokenSpec:
    """1/1 green Saproling creature token created by Infested Thrinax's delayed trigger."""

    controller: str
    power: int = 1
    toughness: int = 1
    colors: tuple[str, ...] = ("G",)
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Saproling",)
    is_token: bool = True


def resolve_infested_thrinax_death_trigger(
    controller: str,
    *,
    dying_controller: str,
    is_token: bool,
    last_known_power: int,
    delayed_trigger_active: bool = True,
) -> tuple[SaprolingTokenSpec, ...]:
    """Create 1/1 green Saproling tokens equal to a dying nontoken creature's LKI power.

    Ruling (2024-06-07):
    - Uses the creature's power as it last existed on the battlefield.
    """
    if not delayed_trigger_active or is_token or dying_controller != controller:
        return ()
    count = max(0, int(last_known_power))
    return tuple(SaprolingTokenSpec(controller=controller) for _ in range(count))


# ---------------------------------------------------------------------------
# 6. Izzet Generatorium
# ---------------------------------------------------------------------------


def apply_izzet_generatorium_energy_replacement(
    base_energy_gain: int,
    *,
    generatorium_count: int = 1,
) -> int:
    """Apply Izzet Generatorium's replacement effect to an energy gain event.

    Ruling (2024-06-07):
    - Only applies when you would get one or more {E} (0 stays 0).
    - Multiple Generatoriums stack additively (+N for N copies).
    """
    if generatorium_count < 0:
        raise ValueError("Generatorium count must be non-negative")
    gain = int(base_energy_gain)
    if gain <= 0:
        return 0
    return gain + generatorium_count


def can_activate_izzet_generatorium_draw(
    energy_paid_this_turn: int,
    energy_lost_this_turn: int,
) -> bool:
    """Return True iff the player has paid or lost 4 or more {E} this turn."""
    total = max(0, int(energy_paid_this_turn)) + max(0, int(energy_lost_this_turn))
    return total >= 4


__all__ = [
    "CAP_GARRUK_EMBLEM",
    "CAP_GENERATORIUM_DRAW",
    "CAP_GENERATORIUM_REPLACE",
    "CAP_HELLKITE_CAST",
    "CAP_HOURGLASS_MANA",
    "CAP_HOURGLASS_REANIMATE",
    "CAP_TASKMASTER_CAST",
    "CAP_THRINAX_ETB",
    "GARRUK_EMBLEM_ABILITY_TEXT",
    "GARRUK_EMBLEM_DEPS",
    "GENERATORIUM_DRAW_DEPS",
    "GENERATORIUM_REPLACE_DEPS",
    "HELLKITE_CAST_DEPS",
    "HOURGLASS_MANA_DEPS",
    "HOURGLASS_REANIMATE_DEPS",
    "TASKMASTER_CAST_DEPS",
    "THRINAX_ETB_DEPS",
    "GarrukEmblemSpec",
    "SaprolingTokenSpec",
    "apply_izzet_generatorium_energy_replacement",
    "can_activate_izzet_generatorium_draw",
    "create_garruk_opponent_emblem",
    "graveyard_card_mana_value",
    "resolve_garruk_emblem_attack_trigger",
    "resolve_gluttonous_hellkite_cast_trigger",
    "resolve_hideous_taskmaster_cast_trigger",
    "resolve_hourglass_mana_ability",
    "resolve_hourglass_reanimate_ability",
    "resolve_infested_thrinax_death_trigger",
]
