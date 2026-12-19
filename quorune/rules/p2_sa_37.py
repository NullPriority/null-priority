"""Typed runtime helpers and capability contract for Stage A ``sa-37``.

Cards covered (6 Commander precon cards, 7 faces):
- Tomik, Wielder of Law (``2ef0961a-0543-4371-8c2a-333881b735e5``)
- Venerable Warsinger (``e286d1aa-bb74-4568-98b5-a693ac7a369d``)
- Witherbloom Command (``7cc81fb3-495c-47cd-8c56-96197d87e9e0``)
- Yavimaya Bloomsage // Channel (``d9068051-b51c-4700-b492-30b148e3a72c``)
- Zimone, All-Questioning (``6c044dd1-8938-4d62-a7b2-e2298de08f70``)
- Bebop, Skull & Crossbones (``59a405d7-2f28-41b8-a5bb-011f45a5fdf2``)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Tomik, Wielder of Law",
    "Venerable Warsinger",
    "Witherbloom Command",
    "Yavimaya Bloomsage // Channel",
    "Zimone, All-Questioning",
    "Bebop, Skull & Crossbones",
)

TOMIK_CAPABILITY = "trigger.attack.opponent_two_plus_at_you_or_planeswalker_drain_draw"
WARSINGER_CAPABILITY = "trigger.combat_damage.reanimate_creature_mv_le_damage"
WITHERBLOOM_COMMAND_CAPABILITY = "spell.modal.witherbloom_command_choose_two"
YAVIMAYA_BLOOMSAGE_CAPABILITY = "trigger.end_step.counter_power_seven_prepare"
CHANNEL_CAPABILITY = "spell.mana_ability_grant.pay_life_for_colorless"
ZIMONE_CAPABILITY = "trigger.end_step.landfall_prime_lands_primo_token"
BEBOP_CAPABILITY = "trigger.combat_damage.optional_draw_lose_life_per_counter"

WITHERBLOOM_COMMAND_MODES: tuple[str, ...] = (
    "mill_return_land",
    "destroy_noncreature_nonland_mv2",
    "shrink_minus_3_minus_1",
    "drain_2",
)


# --- Tomik, Wielder of Law ---------------------------------------------------


def count_tomik_relevant_attackers(
    attack_assignments: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    controller_planeswalker_ids: Iterable[str] = (),
) -> int:
    """Count attacking creatures attacking ``controller`` or a planeswalker they control."""
    pw_ids = frozenset(controller_planeswalker_ids)
    count = 0
    for assignment in attack_assignments:
        defender_kind = assignment.get("defender_kind")
        defender_id = assignment.get("defender_id")
        if defender_kind == "player" and defender_id == controller:
            count += 1
        elif defender_kind == "planeswalker" and defender_id in pw_ids:
            count += 1
    return count


def should_trigger_tomik_attack(
    *,
    attacking_player: str,
    controller: str,
    attack_assignments: Sequence[Mapping[str, Any]],
    controller_planeswalker_ids: Iterable[str] = (),
) -> bool:
    """Return True if Tomik's attack trigger condition holds (CR 508.1, 603.2)."""
    if attacking_player == controller:
        return False
    return (
        count_tomik_relevant_attackers(
            attack_assignments,
            controller=controller,
            controller_planeswalker_ids=controller_planeswalker_ids,
        )
        >= 2
    )


def resolve_tomik_attack(
    *,
    attacking_player: str,
    controller: str,
    attack_assignments: Sequence[Mapping[str, Any]],
    controller_planeswalker_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Tomik's triggered ability: attacking opponent loses 3 life, you draw 1."""
    if not should_trigger_tomik_attack(
        attacking_player=attacking_player,
        controller=controller,
        attack_assignments=attack_assignments,
        controller_planeswalker_ids=controller_planeswalker_ids,
    ):
        return {"triggered": False, "life_loss": 0, "draw": 0}
    return {
        "triggered": True,
        "opponent": attacking_player,
        "controller": controller,
        "life_loss": 3,
        "draw": 1,
    }


# --- Venerable Warsinger -----------------------------------------------------


def is_eligible_warsinger_target(card: Mapping[str, Any], *, damage_dealt: int) -> bool:
    """Return True if ``card`` is a creature card in graveyard with mana value <= ``damage_dealt``."""
    if damage_dealt < 0:
        return False
    types = str(card.get("type_line") or "").casefold()
    mana_value = card.get("mana_value")
    if not isinstance(mana_value, int) or isinstance(mana_value, bool):
        return False
    return "creature" in types and mana_value <= damage_dealt


def resolve_warsinger_combat_damage(
    *,
    damage_dealt: int,
    target_card: Mapping[str, Any] | None,
    accept: bool = True,
) -> dict[str, Any]:
    """Resolve Venerable Warsinger's optional combat-damage reanimation trigger."""
    if damage_dealt <= 0:
        return {"triggered": False, "returned": False, "mana_value_limit": 0}
    if not accept or target_card is None:
        return {"triggered": True, "returned": False, "mana_value_limit": damage_dealt}
    if not is_eligible_warsinger_target(target_card, damage_dealt=damage_dealt):
        return {
            "triggered": True,
            "returned": False,
            "fizzled": True,
            "mana_value_limit": damage_dealt,
        }
    return {
        "triggered": True,
        "returned": True,
        "card_id": target_card.get("id"),
        "mana_value_limit": damage_dealt,
    }


# --- Witherbloom Command -----------------------------------------------------


def validate_witherbloom_command_choices(modes: Sequence[str]) -> tuple[str, str]:
    """Validate Witherbloom Command's 'Choose two' distinct-mode selection (CR 700.2)."""
    if len(modes) != 2:
        raise ValueError(f"Witherbloom Command requires exactly 2 modes, got {len(modes)}")
    first, second = modes[0], modes[1]
    if first == second:
        raise ValueError(f"Witherbloom Command modes must be distinct, got duplicate {first!r}")
    for mode in (first, second):
        if mode not in WITHERBLOOM_COMMAND_MODES:
            raise ValueError(f"Unknown Witherbloom Command mode: {mode!r}")
    return (first, second)


def resolve_witherbloom_command(
    *,
    controller: str,
    modes: Sequence[str],
    mode_targets: Mapping[str, Mapping[str, Any]],
    legal_target_ids: Iterable[str],
    milled_land_ids: Iterable[str] = (),
    existing_graveyard_land_ids: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Witherbloom Command respecting rulings 39475, 39476, and 39477.

    - If all chosen targets are illegal on resolution, the spell fizzles and does nothing (39476).
    - If at least one target remains legal, it resolves and does as much as it can (39475).
    - When targeting yourself with ``mill_return_land``, any land in your graveyard (including
      one just milled or one already there) may be returned to your hand (39477).
    """
    chosen = validate_witherbloom_command_choices(modes)
    legal = frozenset(legal_target_ids)
    has_any_legal = any(
        mode_targets.get(mode, {}).get("target_id") in legal for mode in chosen
    )
    if not has_any_legal:
        return {"resolved": False, "fizzled": True, "effects": []}

    effects: list[dict[str, Any]] = []
    for mode in chosen:
        spec = mode_targets.get(mode, {})
        target_id = spec.get("target_id")
        if target_id not in legal:
            effects.append({"mode": mode, "skipped_illegal_target": True})
            continue
        if mode == "mill_return_land":
            available_lands = list(existing_graveyard_land_ids)
            if target_id == controller:
                available_lands.extend(milled_land_ids)
            chosen_land = spec.get("return_land_id")
            returned = chosen_land if chosen_land in available_lands else None
            effects.append(
                {
                    "mode": mode,
                    "milled_player": target_id,
                    "mill_count": 3,
                    "returned_land_id": returned,
                    "available_land_ids": tuple(dict.fromkeys(available_lands)),
                }
            )
        elif mode == "destroy_noncreature_nonland_mv2":
            is_creature = bool(spec.get("is_creature", False))
            is_land = bool(spec.get("is_land", False))
            mv = int(spec.get("mana_value", 99))
            destroyed = (not is_creature) and (not is_land) and mv <= 2
            effects.append({"mode": mode, "target_id": target_id, "destroyed": destroyed})
        elif mode == "shrink_minus_3_minus_1":
            effects.append(
                {"mode": mode, "target_id": target_id, "power_delta": -3, "toughness_delta": -1}
            )
        elif mode == "drain_2":
            effects.append(
                {
                    "mode": mode,
                    "opponent_id": target_id,
                    "opponent_life_loss": 2,
                    "controller_life_gain": 2,
                }
            )
    return {"resolved": True, "fizzled": False, "effects": effects}


# --- Yavimaya Bloomsage // Channel -------------------------------------------


@dataclass(frozen=True, slots=True)
class PreparedState:
    """State snapshot for a permanent with a prepare spell (rulings 68654-68667)."""

    permanent_id: str
    controller: str
    is_prepared: bool
    exiled_copy_name: str | None = None
    on_battlefield: bool = True
    is_creature: bool = True
    has_abilities: bool = True


def resolve_yavimaya_bloomsage_end_step(
    *,
    bloomsage: PreparedState,
    target_creature_power_before: int,
    target_is_legal: bool = True,
) -> tuple[PreparedState, dict[str, Any]]:
    """Resolve Yavimaya Bloomsage's end-step trigger.

    Puts a +1/+1 counter on target creature you control, then checks whether its
    resulting power is 7 or greater. If already prepared, it cannot become prepared
    a second time or create a second copy in exile (ruling 68654).
    """
    if not target_is_legal:
        return bloomsage, {"resolved": False, "counter_added": False, "became_prepared": False}
    new_power = target_creature_power_before + 1
    if new_power < 7 or bloomsage.is_prepared or not bloomsage.on_battlefield:
        return bloomsage, {
            "resolved": True,
            "counter_added": True,
            "resulting_power": new_power,
            "became_prepared": False,
        }
    updated = PreparedState(
        permanent_id=bloomsage.permanent_id,
        controller=bloomsage.controller,
        is_prepared=True,
        exiled_copy_name="Channel",
        on_battlefield=bloomsage.on_battlefield,
        is_creature=bloomsage.is_creature,
        has_abilities=bloomsage.has_abilities,
    )
    return updated, {
        "resolved": True,
        "counter_added": True,
        "resulting_power": new_power,
        "became_prepared": True,
        "exiled_copy_name": "Channel",
    }


def can_cast_prepared_copy(state: PreparedState, *, actor: str) -> bool:
    """Only the current controller can cast the copy while prepared on battlefield (68661, 68664, 68665)."""
    return (
        state.on_battlefield
        and state.is_prepared
        and state.exiled_copy_name is not None
        and actor == state.controller
    )


def cast_prepared_copy(
    state: PreparedState,
    *,
    actor: str,
    fizzled: bool = False,
) -> tuple[PreparedState, dict[str, Any]]:
    """Cast the exiled prepare spell copy, unpreparing the permanent even if it fizzles (68656, 68662)."""
    if not can_cast_prepared_copy(state, actor=actor):
        return state, {"cast": False}
    unprepared = PreparedState(
        permanent_id=state.permanent_id,
        controller=state.controller,
        is_prepared=False,
        exiled_copy_name=None,
        on_battlefield=state.on_battlefield,
        is_creature=state.is_creature,
        has_abilities=state.has_abilities,
    )
    return unprepared, {
        "cast": True,
        "spell_name": state.exiled_copy_name,
        "is_alternative_cost": False,
        "fizzled": fizzled,
    }


def activate_channel_mana_ability(*, life_total: int, times: int = 1) -> dict[str, Any]:
    """Activate Channel's granted mana ability: pay 1 life to add {C} (ruling 68652).

    Once life total is 0 (or less), you cannot pay any more life.
    """
    if times < 0:
        raise ValueError("times must be non-negative")
    if times == 0:
        return {"activated": True, "life_paid": 0, "colorless_added": 0, "new_life_total": life_total}
    if life_total <= 0 or life_total < times:
        return {
            "activated": False,
            "reason": "insufficient_life",
            "life_paid": 0,
            "colorless_added": 0,
            "new_life_total": life_total,
        }
    return {
        "activated": True,
        "life_paid": times,
        "colorless_added": times,
        "new_life_total": life_total - times,
    }


# --- Zimone, All-Questioning -------------------------------------------------


def is_prime_number(n: int) -> bool:
    """General primality check (not capped at 31; see rulings 34222 and 34224)."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 2:
        return False
    if n == 2:
        return True
    if n % 2 == 0:
        return False
    d = 3
    while d * d <= n:
        if n % d == 0:
            return False
        d += 2
    return True


def should_trigger_zimone_end_step(*, land_entered_this_turn: bool, land_count: int) -> bool:
    """Intervening-if check at beginning of end step (ruling 34225)."""
    return bool(land_entered_this_turn) and is_prime_number(land_count)


def resolve_zimone_end_step(*, land_count: int) -> dict[str, Any]:
    """Resolve Zimone's end-step trigger, rechecking primality on resolution (ruling 34223)."""
    if not is_prime_number(land_count):
        return {"resolved": False, "token_created": False}
    return {
        "resolved": True,
        "token_created": True,
        "token": {
            "name": "Primo, the Indivisible",
            "legendary": True,
            "power": 0,
            "toughness": 0,
            "colors": ("G", "U"),
            "subtypes": ("Fractal",),
            "types": ("Creature",),
            "plus_one_counters": land_count,
        },
    }


# --- Bebop, Skull & Crossbones -----------------------------------------------


def resolve_bebop_combat_damage(
    *,
    counters_on_bebop: int,
    accept_draw: bool = True,
) -> dict[str, Any]:
    """Resolve Bebop's combat-damage trigger; X is calculated once on resolution (ruling 28543)."""
    x = max(0, int(counters_on_bebop))
    if not accept_draw:
        return {"triggered": True, "x": x, "draw": 0, "life_loss": 0}
    return {"triggered": True, "x": x, "draw": x, "life_loss": x}


__all__ = [
    "BEBOP_CAPABILITY",
    "CHANNEL_CAPABILITY",
    "FAMILY_CARDS",
    "PreparedState",
    "TOMIK_CAPABILITY",
    "WARSINGER_CAPABILITY",
    "WITHERBLOOM_COMMAND_CAPABILITY",
    "WITHERBLOOM_COMMAND_MODES",
    "YAVIMAYA_BLOOMSAGE_CAPABILITY",
    "ZIMONE_CAPABILITY",
    "activate_channel_mana_ability",
    "can_cast_prepared_copy",
    "cast_prepared_copy",
    "count_tomik_relevant_attackers",
    "is_eligible_warsinger_target",
    "is_prime_number",
    "resolve_bebop_combat_damage",
    "resolve_tomik_attack",
    "resolve_warsinger_combat_damage",
    "resolve_witherbloom_command",
    "resolve_yavimaya_bloomsage_end_step",
    "resolve_zimone_end_step",
    "should_trigger_tomik_attack",
    "should_trigger_zimone_end_step",
    "validate_witherbloom_command_choices",
]
