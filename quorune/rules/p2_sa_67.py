"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-67``.

Cards covered:
1. Overclocked Electromancer — attack trigger doubles power until end of turn
   (+X/+0 locked at resolution); combat damage to a creature with excess damage
   gives that much energy.
2. Rampant Frogantua — gets +10/+10 for each player who has lost the game
   (including before entry and for any reason); combat damage to a player may
   mill that many cards (only if library has enough cards) and put any number
   of land cards from among them onto the battlefield tapped.
3. Razorfield Ripper — when it or equipped creature attacks, get {E}, then it
   gets +X/+X until end of turn where X is your {E} at resolution; Reconfigure
   with {2} or {E}{E}{E} at sorcery speed.
4. Salvation Colossus — Unearth for eight {E} from graveyard at sorcery speed
   (not casting a spell; gains haste, delayed end-step exile, and
   leave-battlefield exile replacement).
5. Satya, Aetherflux Genius — attack trigger creates a tapped and attacking
   copy token of up to one other target nontoken creature you control, gives
   {E}{E}, and sacrifices the token at the next end step unless you pay {E}
   equal to its mana value.
6. Selective Obliteration — each player chooses a color in turn order; exile
   each permanent unless it is colorless or only the color its controller chose.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .p2_sa_col_5_common import WUBRG_COLORS as VALID_COLORS

# Capability IDs
CAP_OVERCLOCKED_DOUBLE = "trigger.attack.double_self_power_until_end_of_turn"
CAP_OVERCLOCKED_EXCESS = "trigger.combat_damage.creature_excess_damage_energy"
CAP_FROGANTUA_LOST = "continuous.power_toughness.plus_ten_per_player_who_lost"
CAP_FROGANTUA_MILL = "trigger.combat_damage.player_optional_mill_land_deploy_tapped"
CAP_RAZORFIELD_ATTACK = "trigger.attack.self_or_equipped_energy_pump_until_eot"
CAP_RAZORFIELD_RECONFIGURE = "activation.reconfigure.mana_or_energy_payment"
CAP_SALVATION_UNEARTH = "activation.unearth.energy_payment"
CAP_SATYA_ATTACK = "trigger.attack.copy_nontoken_tapped_attacking_energy_sac_unless_mv"
CAP_SELECTIVE_OBLITERATION = "spell.each_player_choose_color_exile_non_colorless_non_only_chosen"

OVERCLOCKED_DOUBLE_DEPS = (
    CAP_OVERCLOCKED_DOUBLE,
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)
OVERCLOCKED_EXCESS_DEPS = (
    CAP_OVERCLOCKED_EXCESS,
    "damage.combat.excess",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)
FROGANTUA_LOST_DEPS = (
    CAP_FROGANTUA_LOST,
    "continuous.power_toughness.live_quantity",
)
FROGANTUA_MILL_DEPS = (
    CAP_FROGANTUA_MILL,
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.mill.fixed",
    "zone.mill.optional_land_from_current_owned_graveyard",
)
RAZORFIELD_ATTACK_DEPS = (
    CAP_RAZORFIELD_ATTACK,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
)
RAZORFIELD_RECONFIGURE_DEPS = (
    CAP_RAZORFIELD_RECONFIGURE,
    "attachment.reconfigure.fixed_mana",
    "activation.energy.fixed_payment",
)
SALVATION_UNEARTH_DEPS = (
    CAP_SALVATION_UNEARTH,
    "activation.unearth.fixed_mana",
    "activation.energy.fixed_payment",
)
SATYA_ATTACK_DEPS = (
    CAP_SATYA_ATTACK,
    "token.creation.fixed_copy",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "cost.energy.fixed_resolution_payment",
)
SELECTIVE_OBLITERATION_DEPS = (
    CAP_SELECTIVE_OBLITERATION,
    "permanent.exile.effect",
)


# ---------------------------------------------------------------------------
# 1. Overclocked Electromancer
# ---------------------------------------------------------------------------


def resolve_overclocked_electromancer_double_power(power_at_resolution: int) -> int:
    """Return the +X/+0 power bonus locked when the attack trigger resolves."""
    if not isinstance(power_at_resolution, int) or isinstance(power_at_resolution, bool):
        raise ValueError("power_at_resolution must be an int")
    return max(0, power_at_resolution)


def resolve_overclocked_electromancer_excess_energy(
    damage_dealt: int,
    excess_damage: int,
    *,
    to_creature: bool,
) -> int:
    """Return energy counters gained from excess combat damage to a creature."""
    if not to_creature or damage_dealt <= 0 or excess_damage <= 0:
        return 0
    return min(damage_dealt, excess_damage)


# ---------------------------------------------------------------------------
# 2. Rampant Frogantua
# ---------------------------------------------------------------------------


def compute_rampant_frogantua_bonus(
    players_who_lost: Iterable[Mapping[str, Any]],
) -> tuple[int, int]:
    """Return (+10*N, +10*N) for every player who has lost the game."""
    count = sum(1 for player in players_who_lost if bool(player.get("has_lost", False)))
    bonus = 10 * count
    return (bonus, bonus)


def resolve_rampant_frogantua_combat_mill(
    damage_dealt: int,
    library_cards: Sequence[Mapping[str, Any]],
    *,
    choose_to_mill: bool,
    land_ids_to_put: Sequence[str] = (),
) -> dict[str, Any]:
    """Resolve Rampant Frogantua's optional mill and tapped land deployment."""
    can_mill = damage_dealt > 0 and len(library_cards) >= damage_dealt
    if not can_mill or not choose_to_mill:
        return {
            "can_mill": can_mill,
            "milled": (),
            "remaining_library": tuple(library_cards),
            "lands_entered_tapped": (),
        }
    milled = tuple(library_cards[:damage_dealt])
    remaining = tuple(library_cards[damage_dealt:])
    milled_lands_by_id = {
        str(card["id"]): card
        for card in milled
        if "id" in card and "land" in {str(t).casefold() for t in card.get("types", ())}
    }
    wanted = dict.fromkeys(str(card_id) for card_id in land_ids_to_put)
    entered_tapped = tuple(
        milled_lands_by_id[card_id] for card_id in wanted if card_id in milled_lands_by_id
    )
    return {
        "can_mill": True,
        "milled": milled,
        "remaining_library": remaining,
        "lands_entered_tapped": entered_tapped,
    }


# ---------------------------------------------------------------------------
# 3. Razorfield Ripper
# ---------------------------------------------------------------------------


def resolve_razorfield_ripper_attack(
    current_energy: int,
    *,
    is_self_or_equipped: bool,
) -> dict[str, Any]:
    """Resolve Razorfield Ripper's attack trigger (gain {E}, then +X/+X until EOT)."""
    if current_energy < 0:
        raise ValueError("current_energy cannot be negative")
    if not is_self_or_equipped:
        return {
            "triggered": False,
            "energy_gained": 0,
            "new_energy": current_energy,
            "power_bonus": 0,
            "toughness_bonus": 0,
        }
    new_energy = current_energy + 1
    return {
        "triggered": True,
        "energy_gained": 1,
        "new_energy": new_energy,
        "power_bonus": new_energy,
        "toughness_bonus": new_energy,
    }


def resolve_razorfield_reconfigure(
    mode: str,
    payment_kind: str,
    *,
    mana_available: int = 0,
    energy_available: int = 0,
    target_creature_id: str | None = None,
    source_is_attached: bool = False,
    source_is_still_creature: bool = False,
    is_sorcery_timing: bool = True,
) -> dict[str, Any]:
    """Validate and resolve Razorfield Ripper's Reconfigure ({2} or {E}{E}{E}) ability."""
    if mode not in {"attach", "unattach"}:
        raise ValueError(f"Unsupported reconfigure mode: {mode!r}")
    if payment_kind not in {"mana", "energy"}:
        raise ValueError(f"Unsupported reconfigure payment_kind: {payment_kind!r}")
    if not is_sorcery_timing:
        return {"resolved": False, "reason": "sorcery_timing_required"}
    if mode == "attach" and not target_creature_id:
        return {"resolved": False, "reason": "target_creature_required"}
    if mode == "unattach" and not source_is_attached:
        return {"resolved": False, "reason": "not_attached"}

    if payment_kind == "mana":
        if mana_available < 2:
            return {"resolved": False, "reason": "insufficient_mana"}
        mana_spent, energy_spent = 2, 0
    else:
        if energy_available < 3:
            return {"resolved": False, "reason": "insufficient_energy"}
        mana_spent, energy_spent = 0, 3

    attached_to = None if mode == "unattach" else target_creature_id
    # CR 702.151b: if still a creature after becoming attached, it immediately unattaches.
    if attached_to is not None and source_is_still_creature:
        attached_to = None
    is_creature_after = True if attached_to is None else False

    return {
        "resolved": True,
        "mode": mode,
        "attached_to": attached_to,
        "is_creature": is_creature_after,
        "is_equip_ability": False,
        "mana_spent": mana_spent,
        "energy_spent": energy_spent,
    }


# ---------------------------------------------------------------------------
# 4. Salvation Colossus
# ---------------------------------------------------------------------------


def resolve_salvation_colossus_unearth(
    energy_available: int,
    *,
    in_graveyard: bool,
    is_sorcery_timing: bool = True,
) -> dict[str, Any]:
    """Resolve Salvation Colossus's Unearth—Pay eight {E} activated ability."""
    if not in_graveyard:
        return {"resolved": False, "reason": "not_in_graveyard"}
    if not is_sorcery_timing:
        return {"resolved": False, "reason": "sorcery_timing_required"}
    if energy_available < 8:
        return {"resolved": False, "reason": "insufficient_energy"}
    return {
        "resolved": True,
        "is_spell_cast": False,
        "returned_to_battlefield": True,
        "gains_haste": True,
        "delayed_exile_next_end_step": True,
        "leave_battlefield_replacement_exile": True,
        "energy_spent": 8,
        "remaining_energy": energy_available - 8,
    }


# ---------------------------------------------------------------------------
# 5. Satya, Aetherflux Genius
# ---------------------------------------------------------------------------


def resolve_satya_attack_trigger(
    current_energy: int,
    target_creature: Mapping[str, Any] | None,
    *,
    defending_target: str | None = None,
    pay_energy_at_end_step: bool = False,
) -> dict[str, Any]:
    """Resolve Satya's attack trigger (copy nontoken creature, gain {E}{E}, end-step pay)."""
    if current_energy < 0:
        raise ValueError("current_energy cannot be negative")
    new_energy = current_energy + 2
    if target_creature is None or bool(target_creature.get("is_token", False)):
        return {
            "token_created": False,
            "energy_gained": 2,
            "new_energy": new_energy,
            "token": None,
            "end_step_energy_cost": 0,
            "token_sacrificed_at_end_step": False,
            "remaining_energy_after_end_step": new_energy,
        }
    mana_value = max(0, int(target_creature.get("mana_value", 0)))
    paid = bool(pay_energy_at_end_step and new_energy >= mana_value)
    remaining = new_energy - mana_value if paid else new_energy
    token = {
        "copied_name": target_creature.get("name"),
        "tapped": True,
        "attacking": True,
        "defending_target": defending_target,
        "is_token": True,
        "mana_value": mana_value,
        "x_in_mana_cost": 0,
    }
    return {
        "token_created": True,
        "energy_gained": 2,
        "new_energy": new_energy,
        "token": token,
        "end_step_energy_cost": mana_value,
        "token_sacrificed_at_end_step": not paid,
        "remaining_energy_after_end_step": remaining,
    }


# ---------------------------------------------------------------------------
# 6. Selective Obliteration
# ---------------------------------------------------------------------------


def resolve_selective_obliteration(
    turn_order: Sequence[str],
    chosen_colors: Mapping[str, str],
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Selective Obliteration in turn order across all permanents."""
    normalized_choices: dict[str, str] = {}
    for player in turn_order:
        choice = str(chosen_colors.get(player, "")).upper()
        if choice not in VALID_COLORS:
            raise ValueError(f"Invalid chosen color {choice!r} for player {player!r}")
        normalized_choices[player] = choice

    kept_ids: list[str] = []
    exiled_ids: list[str] = []
    for perm in permanents:
        perm_id = str(perm["id"])
        controller = str(perm["controller"])
        colors = frozenset(str(c).upper() for c in perm.get("colors", ()) if str(c).upper() in VALID_COLORS)
        if len(colors) == 0:
            kept_ids.append(perm_id)
        elif len(colors) == 1 and next(iter(colors)) == normalized_choices.get(controller):
            kept_ids.append(perm_id)
        else:
            exiled_ids.append(perm_id)
    return {
        "choices_in_order": tuple((p, normalized_choices[p]) for p in turn_order),
        "kept_ids": tuple(kept_ids),
        "exiled_ids": tuple(exiled_ids),
    }
