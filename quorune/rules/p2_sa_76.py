"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-76``.

Cards covered:
1. Battle of Hoover Dam — As it enters, choose NCR or Legion.
   - NCR: At the beginning of your end step, return target creature card with mana
     value 3 or less from your graveyard to the battlefield with a finality counter.
   - Legion: Whenever a creature you control dies, put two +1/+1 counters on target
     creature you control.
2. Behemoth of Vault 0 — Trample and ETB {E}{E}{E}{E} (already exact); when it dies,
   you may pay {E} equal to target nonland permanent's mana value, triggering a
   reflexive ability (no target) that destroys that permanent.
3. Bloatfly Swarm — Flying and enters with five +1/+1 counters (already exact);
   if damage would be dealt to it while it has a +1/+1 counter on it, prevent that
   damage (unless unpreventable), remove that many +1/+1 counters, then give each
   player a rad counter for each +1/+1 counter removed this way.
4. Brotherhood Outcast — ETB choose one: return target Aura or Equipment card with
   mana value 3 or less from your graveyard to the battlefield, or put a shield
   counter on target creature.
5. Brotherhood Scribe — Metalcraft {T}: You get {E} (already exact); whenever you
   get one or more {E} during your turn, creatures you control get +1/+1 until end
   of turn.
6. Butch DeLoria, Tunnel Snake — Menace (already exact); when it attacks, it gets
   +1/+1 until end of turn for each other Rogue and/or Snake you control (counted
   once); {1}{B}: put a menace counter on another target creature and it becomes a
   Rogue in addition to its other types.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# Capability IDs
CAP_BATTLE_OF_HOOVER_DAM = "replacement.etb.choose_ncr_or_legion_branch_triggers"
CAP_BEHEMOTH_OF_VAULT_0 = "trigger.dies.pay_energy_mv_reflexive_destroy_nonland"
CAP_BLOATFLY_SWARM = "replacement.damage.prevent_remove_plus1_counters_give_rad"
CAP_BROTHERHOOD_OUTCAST = "trigger.etb.modal_reanimate_aura_equipment_or_shield_counter"
CAP_BROTHERHOOD_SCRIBE = "trigger.energy_gain.your_turn_creatures_pump_eot"
CAP_BUTCH_DELORIA = "trigger.attack.rogue_snake_pump_and_activated_menace_rogue"

BATTLE_OF_HOOVER_DAM_DEPS = (
    CAP_BATTLE_OF_HOOVER_DAM,
    "counter.rule.finality",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.reanimate.fixed_target",
    "zone.return.own_graveyard_choice",
)
BEHEMOTH_OF_VAULT_0_DEPS = (
    CAP_BEHEMOTH_OF_VAULT_0,
    "cost.energy.fixed_resolution_payment",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
BLOATFLY_SWARM_DEPS = (
    CAP_BLOATFLY_SWARM,
    "damage.prevention.fixed_self_counter_removal",
    "variant.rad.inherent_resolution",
)
BROTHERHOOD_OUTCAST_DEPS = (
    CAP_BROTHERHOOD_OUTCAST,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.reanimate.fixed_target",
    "zone.return.own_graveyard_choice",
)
BROTHERHOOD_SCRIBE_DEPS = (
    CAP_BROTHERHOOD_SCRIBE,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
BUTCH_DELORIA_DEPS = (
    CAP_BUTCH_DELORIA,
    "combat.block.menace",
    "continuous.layer4.chosen_creature_type_addition_multi_zone",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

BATTLE_OF_HOOVER_DAM_MODES: frozenset[str] = frozenset({"NCR", "Legion"})


# ---------------------------------------------------------------------------
# 1. Battle of Hoover Dam
# ---------------------------------------------------------------------------


def choose_battle_of_hoover_dam_mode(choice: str | None) -> str | None:
    """Validate the as-enters choice for Battle of Hoover Dam (CR 614.1c, 707.2).

    If another permanent becomes a copy of Battle of Hoover Dam without entering,
    ``choice`` is ``None`` and it has neither triggered ability.
    """
    if choice is None:
        return None
    if choice not in BATTLE_OF_HOOVER_DAM_MODES:
        raise ValueError(f"Choice must be 'NCR' or 'Legion', got {choice!r}")
    return choice


def resolve_battle_of_hoover_dam_ncr_trigger(
    *,
    chosen_mode: str | None,
    controller: str,
    target_card: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Battle of Hoover Dam's NCR end-step trigger (CR 513.1, 122.1h)."""
    if chosen_mode != "NCR":
        return {"triggered": False, "reason": "mode_not_ncr"}
    if target_card.get("owner") != controller:
        raise ValueError("Target card must be in your graveyard")
    types = {str(t).casefold() for t in target_card.get("types", ())}
    if "creature" not in types:
        raise ValueError("Target card must be a creature card")
    mv = int(target_card.get("mana_value", 0))
    if mv > 3:
        raise ValueError("Target creature card must have mana value 3 or less")
    return {
        "triggered": True,
        "returned_card_id": str(target_card["id"]),
        "destination": "battlefield",
        "controller": controller,
        "finality_counters_added": 1,
    }


def resolve_battle_of_hoover_dam_legion_trigger(
    *,
    chosen_mode: str | None,
    controller: str,
    dying_creature: Mapping[str, Any],
    target_creature: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Battle of Hoover Dam's Legion dies trigger (CR 603.10a, 122.1a)."""
    if chosen_mode != "Legion":
        return {"triggered": False, "reason": "mode_not_legion"}
    if dying_creature.get("controller") != controller:
        return {"triggered": False, "reason": "not_controlled_creature"}
    if target_creature.get("controller") != controller:
        raise ValueError("Target creature must be controlled by you")
    current = int(target_creature.get("plus1_counters", 0))
    return {
        "triggered": True,
        "target_id": str(target_creature["id"]),
        "plus1_counters_added": 2,
        "new_plus1_counters": current + 2,
    }


def apply_finality_counter_zone_replacement(
    *,
    from_zone: str,
    to_zone: str,
    finality_counters: int,
    has_abilities: bool = True,
) -> dict[str, Any]:
    """Apply the inherent finality counter replacement effect (CR 122.1h).

    Finality counters are not keyword counters: losing abilities does not stop
    them, they apply to any permanent (not just creatures), multiple finality
    counters are redundant, and moves to zones other than the graveyard proceed
    normally.
    """
    del has_abilities  # Deliberately irrelevant per CR 122.1h / Scryfall ruling.
    if from_zone == "battlefield" and to_zone == "graveyard" and finality_counters > 0:
        return {
            "replaced": True,
            "destination": "exile",
            "finality_counters_consumed": 0,
        }
    return {
        "replaced": False,
        "destination": to_zone,
        "finality_counters_consumed": 0,
    }


# ---------------------------------------------------------------------------
# 2. Behemoth of Vault 0
# ---------------------------------------------------------------------------


def resolve_behemoth_of_vault_0_dies_trigger(
    *,
    controller: str,
    available_energy: int,
    target_permanent: Mapping[str, Any] | None,
    target_is_legal: bool,
    pay_energy: bool,
) -> dict[str, Any]:
    """Resolve Behemoth of Vault 0's dies trigger (CR 107.14, 118.3, 603.12).

    Target is chosen when the ability triggers. If the target became illegal,
    the ability does not resolve and no {E} can be paid. Paying {E} equal to the
    target nonland permanent's mana value triggers a reflexive ability with no
    target that goes on the stack.
    """
    if target_permanent is None or not target_is_legal:
        return {
            "resolved": False,
            "reason": "illegal_target",
            "energy_paid": 0,
            "remaining_energy": available_energy,
            "reflexive_trigger": None,
        }
    types = {str(t).casefold() for t in target_permanent.get("types", ())}
    if "land" in types:
        raise ValueError("Target must be a nonland permanent")
    mv = int(target_permanent.get("mana_value", 0))
    if not pay_energy:
        return {
            "resolved": True,
            "energy_paid": 0,
            "remaining_energy": available_energy,
            "reflexive_trigger": None,
        }
    if available_energy < mv:
        raise ValueError(f"Cannot pay {mv} energy; player only has {available_energy}")
    return {
        "resolved": True,
        "energy_paid": mv,
        "remaining_energy": available_energy - mv,
        "reflexive_trigger": {
            "controller": controller,
            "has_target": False,
            "permanent_id": str(target_permanent["id"]),
            "effect": "destroy_permanent",
        },
    }


def resolve_behemoth_of_vault_0_reflexive_destroy(
    *,
    target_permanent: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolve Behemoth of Vault 0's reflexive destroy trigger (CR 603.12, 701.7a)."""
    if target_permanent is None:
        return {"destroyed": False, "reason": "permanent_missing"}
    if target_permanent.get("indestructible", False):
        return {"destroyed": False, "reason": "indestructible", "permanent_id": str(target_permanent["id"])}
    return {"destroyed": True, "permanent_id": str(target_permanent["id"])}


# ---------------------------------------------------------------------------
# 3. Bloatfly Swarm
# ---------------------------------------------------------------------------


def resolve_bloatfly_swarm_damage_replacement(
    *,
    damage: int,
    plus1_counters: int,
    players: Sequence[str],
    damage_can_be_prevented: bool = True,
) -> dict[str, Any]:
    """Apply Bloatfly Swarm's damage prevention/counter-removal replacement (CR 615.1, 615.12, 725.1).

    If damage would be dealt while it has a +1/+1 counter on it, prevent that
    damage (if preventable), remove that many +1/+1 counters (capped at current
    +1/+1 counters), and give each player a rad counter for each counter removed
    this way. If damage cannot be prevented, damage is still dealt, counters are
    still removed, and each player still receives rad counters.
    """
    if damage <= 0 or plus1_counters <= 0:
        return {
            "replaced": False,
            "damage_dealt": max(0, damage),
            "damage_prevented": 0,
            "counters_removed": 0,
            "remaining_plus1_counters": plus1_counters,
            "rad_counters_given": {p: 0 for p in players},
        }
    counters_removed = min(damage, plus1_counters)
    if damage_can_be_prevented:
        damage_prevented = damage
        damage_dealt = 0
    else:
        damage_prevented = 0
        damage_dealt = damage
    return {
        "replaced": True,
        "damage_dealt": damage_dealt,
        "damage_prevented": damage_prevented,
        "counters_removed": counters_removed,
        "remaining_plus1_counters": plus1_counters - counters_removed,
        "rad_counters_given": {p: counters_removed for p in players},
    }


# ---------------------------------------------------------------------------
# 4. Brotherhood Outcast
# ---------------------------------------------------------------------------


def resolve_brotherhood_outcast_etb(
    *,
    controller: str,
    mode: str,
    target_card: Mapping[str, Any] | None = None,
    enchant_target: Mapping[str, Any] | None = None,
    target_creature: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve Brotherhood Outcast's modal ETB trigger (CR 700.2a, 700.2b, 303.4f, 122.1c)."""
    if mode == "reanimate_aura_equipment":
        if target_card is None:
            raise ValueError("reanimate_aura_equipment mode requires target_card")
        if target_card.get("owner") != controller:
            raise ValueError("Target card must be in your graveyard")
        subtypes = {str(s).casefold() for s in target_card.get("subtypes", ())}
        is_aura = "aura" in subtypes
        is_equipment = "equipment" in subtypes
        if not (is_aura or is_equipment):
            raise ValueError("Target card must be an Aura or Equipment")
        if int(target_card.get("mana_value", 0)) > 3:
            raise ValueError("Target Aura or Equipment must have mana value 3 or less")
        if is_aura:
            if enchant_target is None or not enchant_target.get("legal_for_enchant", False):
                return {
                    "mode": mode,
                    "returned": False,
                    "reason": "no_legal_enchant_target",
                    "destination": "graveyard",
                }
            # Returning an Aura without casting does not target (bypasses hexproof).
            return {
                "mode": mode,
                "returned": True,
                "card_id": str(target_card["id"]),
                "destination": "battlefield",
                "attached_to": str(enchant_target["id"]),
                "targeted_attachment": False,
            }
        return {
            "mode": mode,
            "returned": True,
            "card_id": str(target_card["id"]),
            "destination": "battlefield",
            "attached_to": None,
        }
    if mode == "shield_counter":
        if target_creature is None:
            raise ValueError("shield_counter mode requires target_creature")
        current = int(target_creature.get("shield_counters", 0))
        return {
            "mode": mode,
            "target_id": str(target_creature["id"]),
            "shield_counters_added": 1,
            "new_shield_counters": current + 1,
        }
    raise ValueError(f"Unknown Brotherhood Outcast mode: {mode!r}")


def apply_shield_counter_replacement(
    *,
    event: str,
    shield_counters: int,
    damage: int = 0,
    damage_can_be_prevented: bool = True,
    has_abilities: bool = True,
    source_has_deathtouch: bool = False,
) -> dict[str, Any]:
    """Apply the inherent shield counter replacement effect (CR 122.1c).

    Shield counters are not keyword counters and not regeneration. They do not
    prevent sacrificing. When dealt damage with multiple shield counters, only
    one is removed. Unpreventable damage is still dealt and still removes one
    shield counter (and deathtouch may still cause lethal SBA destruction).
    """
    del has_abilities  # Deliberately irrelevant per CR 122.1c / Scryfall ruling.
    if event == "sacrifice" or shield_counters <= 0:
        return {
            "replaced": False,
            "shield_counters_removed": 0,
            "remaining_shield_counters": shield_counters,
            "damage_dealt": max(0, damage),
            "destroyed": event == "destroy",
            "deathtouch_damage_marked": False,
        }
    if event == "destroy":
        return {
            "replaced": True,
            "shield_counters_removed": 1,
            "remaining_shield_counters": shield_counters - 1,
            "damage_dealt": 0,
            "destroyed": False,
            "deathtouch_damage_marked": False,
        }
    if event == "damage":
        if damage <= 0:
            return {
                "replaced": False,
                "shield_counters_removed": 0,
                "remaining_shield_counters": shield_counters,
                "damage_dealt": 0,
                "destroyed": False,
                "deathtouch_damage_marked": False,
            }
        damage_dealt = 0 if damage_can_be_prevented else damage
        return {
            "replaced": True,
            "shield_counters_removed": 1,
            "remaining_shield_counters": shield_counters - 1,
            "damage_dealt": damage_dealt,
            "destroyed": False,
            "deathtouch_damage_marked": bool(damage_dealt > 0 and source_has_deathtouch),
        }
    raise ValueError(f"Unsupported shield counter event: {event!r}")


# ---------------------------------------------------------------------------
# 5. Brotherhood Scribe
# ---------------------------------------------------------------------------


def brotherhood_scribe_should_trigger(
    *,
    energy_gained: int,
    is_your_turn: bool,
) -> bool:
    """Return True if Brotherhood Scribe's trigger fires (CR 603.2, 603.2c)."""
    return bool(is_your_turn and energy_gained >= 1)


def resolve_brotherhood_scribe_trigger(
    *,
    controller: str,
    creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Brotherhood Scribe's +1/+1 until end of turn pump (CR 613.4c)."""
    affected = [str(c["id"]) for c in creatures if c.get("controller") == controller]
    return {
        "controller": controller,
        "affected_creature_ids": affected,
        "power_delta": 1,
        "toughness_delta": 1,
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# 6. Butch DeLoria, Tunnel Snake
# ---------------------------------------------------------------------------


def resolve_butch_deloria_attack_trigger(
    *,
    controller: str,
    source_id: str,
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Butch DeLoria's Tunnel Snakes Rule! attack trigger (CR 603.2, 613.4c).

    Counts each other permanent you control that is a Rogue and/or Snake at most
    once (a permanent that is both a Rogue and a Snake counts once).
    """
    counted_ids: list[str] = []
    for perm in permanents:
        pid = str(perm["id"])
        if pid == source_id or perm.get("controller") != controller:
            continue
        subtypes = {str(s).casefold() for s in perm.get("subtypes", ())}
        if "rogue" in subtypes or "snake" in subtypes:
            counted_ids.append(pid)
    bonus = len(counted_ids)
    return {
        "source_id": source_id,
        "counted_ids": counted_ids,
        "power_delta": bonus,
        "toughness_delta": bonus,
        "duration": "until_end_of_turn",
    }


def resolve_butch_deloria_activate(
    *,
    source_id: str,
    target_creature: Mapping[str, Any],
    mana_paid: str = "{1}{B}",
) -> dict[str, Any]:
    """Resolve Butch DeLoria's activated ability (CR 122.1b, 602.2, 613.1d)."""
    if mana_paid != "{1}{B}":
        raise ValueError(f"Expected activation cost '{{1}}{{B}}', got {mana_paid!r}")
    target_id = str(target_creature["id"])
    if target_id == source_id:
        raise ValueError("Butch DeLoria must target another creature")
    existing_subtypes = list(target_creature.get("subtypes", ()))
    if not any(str(s).casefold() == "rogue" for s in existing_subtypes):
        existing_subtypes.append("Rogue")
    return {
        "target_id": target_id,
        "menace_counters_added": 1,
        "new_subtypes": existing_subtypes,
        "layer": "layer_4_type_addition",
        "duration": "indefinite",
    }


__all__ = [
    "BATTLE_OF_HOOVER_DAM_DEPS",
    "BATTLE_OF_HOOVER_DAM_MODES",
    "BEHEMOTH_OF_VAULT_0_DEPS",
    "BLOATFLY_SWARM_DEPS",
    "BROTHERHOOD_OUTCAST_DEPS",
    "BROTHERHOOD_SCRIBE_DEPS",
    "BUTCH_DELORIA_DEPS",
    "CAP_BATTLE_OF_HOOVER_DAM",
    "CAP_BEHEMOTH_OF_VAULT_0",
    "CAP_BLOATFLY_SWARM",
    "CAP_BROTHERHOOD_OUTCAST",
    "CAP_BROTHERHOOD_SCRIBE",
    "CAP_BUTCH_DELORIA",
    "apply_finality_counter_zone_replacement",
    "apply_shield_counter_replacement",
    "brotherhood_scribe_should_trigger",
    "choose_battle_of_hoover_dam_mode",
    "resolve_battle_of_hoover_dam_legion_trigger",
    "resolve_battle_of_hoover_dam_ncr_trigger",
    "resolve_behemoth_of_vault_0_dies_trigger",
    "resolve_behemoth_of_vault_0_reflexive_destroy",
    "resolve_bloatfly_swarm_damage_replacement",
    "resolve_brotherhood_outcast_etb",
    "resolve_brotherhood_scribe_trigger",
    "resolve_butch_deloria_activate",
    "resolve_butch_deloria_attack_trigger",
]
