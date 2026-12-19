"""Shared rule helpers for the Stage A ``sa-53`` Commander precon family.

Covers the five residual cards wired by ``quorune.compiler.p2_wire_sa_53``:
- Pia Nalaar, Chief Mechanic (artifact-creature combat-damage energy trigger +
  end-step variable energy payment to create Nalaar Aetherjet X/X Vehicle token)
- Prophet of the Scarab (ETB draw max(Zombies controlled, Zombie cards in graveyard))
- Rampaging Aetherhood (upkeep energy equal to power, optional variable energy payment
  for that many +1/+1 counters)
- Rhet-Tomb Mystic (static grant of cycling {1}{U} to creature cards in controller's hand)
- Rot Hulk (ETB return up to X target Zombie cards from graveyard, X = opponent count)

``Priest of the Crossing`` already compiles cleanly to ``status="exact"`` in the base
compiler and is not altered.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-53"

NALAAR_AETHERJET_NAME = "Nalaar Aetherjet"
RHET_TOMB_CYCLING_COST = "{1}{U}"

P2_SA_53_CARDS: dict[str, dict[str, Any]] = {
    "Pia Nalaar, Chief Mechanic": {
        "oracle_id": "31cb87bf-1020-4fd5-95f7-8ecb197d823b",
        "mana_cost": "{G}{U}{R}",
        "type_line": "Legendary Creature — Human Artificer",
    },
    "Priest of the Crossing": {
        "oracle_id": "524e5098-9c6d-43ad-80cb-52fd6d14ef53",
        "mana_cost": "{3}{W}",
        "type_line": "Creature — Zombie Bird Cleric",
        "already_exact": True,
    },
    "Prophet of the Scarab": {
        "oracle_id": "eefe2d53-4856-465d-a900-77836ef9ae07",
        "mana_cost": "{4}{U}",
        "type_line": "Creature — Zombie Wizard",
    },
    "Rampaging Aetherhood": {
        "oracle_id": "9b1f0780-072a-4fe6-91d8-e546a8aaea20",
        "mana_cost": "{4}{G}",
        "type_line": "Creature — Snake Hydra",
    },
    "Rhet-Tomb Mystic": {
        "oracle_id": "e445825a-e70e-4796-99be-4a7c4080b8cc",
        "mana_cost": "{1}{U}",
        "type_line": "Creature — Zombie Bird Wizard",
    },
    "Rot Hulk": {
        "oracle_id": "36117e99-a2bc-46f9-8e17-bd2e2a9c31f4",
        "mana_cost": "{5}{B}{B}",
        "type_line": "Creature — Zombie",
    },
}


def pia_nalaar_combat_damage_energy(
    damage_events: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Return energy counters gained from Pia Nalaar's combat-damage trigger.

    "Whenever one or more artifact creatures you control deal combat damage to a player,
    you get {E}{E}." Triggers once per damaged player when at least one qualifying
    artifact creature dealt positive combat damage to that player.
    """
    if not controller:
        raise GameRuleError("Pia Nalaar controller must be a non-empty string")
    damaged_players: set[str] = set()
    for event in damage_events:
        if not event.get("is_combat"):
            continue
        if event.get("controller") != controller:
            continue
        if not event.get("is_artifact") or not event.get("is_creature"):
            continue
        amount = int(event.get("amount", 0))
        target_player = event.get("damaged_player")
        if amount > 0 and isinstance(target_player, str) and target_player:
            damaged_players.add(target_player)
    return 2 * len(damaged_players)


def pia_nalaar_end_step_energy_to_vehicle(
    *,
    energy_available: int,
    energy_paid: int,
) -> dict[str, Any]:
    """Resolve Pia Nalaar's end-step optional variable energy payment.

    Paying ``0`` declines the optional payment and creates no token.
    Paying more than ``energy_available`` or a negative amount raises ``GameRuleError``.
    """
    if energy_available < 0:
        raise GameRuleError("energy_available cannot be negative")
    if energy_paid < 0:
        raise GameRuleError("energy_paid cannot be negative")
    if energy_paid > energy_available:
        raise GameRuleError(
            f"Cannot pay {energy_paid} energy counters when only {energy_available} are available"
        )
    if energy_paid == 0:
        return {
            "paid": 0,
            "energy_after": energy_available,
            "token": None,
        }
    return {
        "paid": energy_paid,
        "energy_after": energy_available - energy_paid,
        "token": {
            "name": NALAAR_AETHERJET_NAME,
            "type_line": "Token Artifact — Vehicle",
            "colors": [],
            "power": energy_paid,
            "toughness": energy_paid,
            "keywords": ["flying", "crew 2"],
            "crew": 2,
        },
    }


def prophet_of_the_scarab_draw_count(
    *,
    battlefield_zombies: int,
    graveyard_zombie_cards: int,
) -> int:
    """Return cards drawn for Prophet of the Scarab's ETB trigger."""
    if battlefield_zombies < 0 or graveyard_zombie_cards < 0:
        raise GameRuleError("Zombie counts cannot be negative")
    return max(battlefield_zombies, graveyard_zombie_cards)


def rampaging_aetherhood_upkeep_trigger(
    *,
    current_power: int,
    energy_before: int,
    energy_paid: int,
) -> dict[str, int]:
    """Resolve Rampaging Aetherhood's upkeep trigger sequentially.

    First gains ``max(0, current_power)`` energy counters; then optionally pays
    ``energy_paid`` (0 declines; cannot exceed available energy after gain) to add
    that many +1/+1 counters to Rampaging Aetherhood.
    """
    if energy_before < 0:
        raise GameRuleError("energy_before cannot be negative")
    if energy_paid < 0:
        raise GameRuleError("energy_paid cannot be negative")
    energy_gained = max(0, current_power)
    energy_after_gain = energy_before + energy_gained
    if energy_paid > energy_after_gain:
        raise GameRuleError(
            f"Cannot pay {energy_paid} energy counters when only {energy_after_gain} are available"
        )
    return {
        "energy_gained": energy_gained,
        "energy_paid": energy_paid,
        "energy_after": energy_after_gain - energy_paid,
        "plus_one_counters_added": energy_paid,
    }


def _primary_card_types(type_line: str) -> frozenset[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def rhet_tomb_mystic_grants_cycling(
    type_line: str,
    *,
    in_hand: bool,
    same_controller: bool,
) -> str | None:
    """Return ``"{1}{U}"`` if Rhet-Tomb Mystic grants cycling to the given card."""
    if not in_hand or not same_controller:
        return None
    if "creature" not in _primary_card_types(type_line):
        return None
    return RHET_TOMB_CYCLING_COST


def rot_hulk_select_targets(
    *,
    opponent_count: int,
    selected_targets: Sequence[str],
    graveyard_zombies: Sequence[str],
) -> tuple[str, ...]:
    """Validate and return Rot Hulk's ETB targets ("up to X target Zombie cards")."""
    if opponent_count < 0:
        raise GameRuleError("opponent_count cannot be negative")
    if len(selected_targets) > opponent_count:
        raise GameRuleError(
            f"Rot Hulk may target at most {opponent_count} Zombie cards, got {len(selected_targets)}"
        )
    seen: set[str] = set()
    legal = set(graveyard_zombies)
    chosen: list[str] = []
    for ref in selected_targets:
        if ref in seen:
            raise GameRuleError(f"Rot Hulk cannot target {ref!r} more than once")
        if ref not in legal:
            raise GameRuleError(f"Rot Hulk target {ref!r} is not a Zombie card in your graveyard")
        seen.add(ref)
        chosen.append(ref)
    return tuple(chosen)


__all__ = [
    "FAMILY_ID",
    "NALAAR_AETHERJET_NAME",
    "P2_SA_53_CARDS",
    "RHET_TOMB_CYCLING_COST",
    "pia_nalaar_combat_damage_energy",
    "pia_nalaar_end_step_energy_to_vehicle",
    "prophet_of_the_scarab_draw_count",
    "rampaging_aetherhood_upkeep_trigger",
    "rhet_tomb_mystic_grants_cycling",
    "rot_hulk_select_targets",
]
