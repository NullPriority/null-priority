"""Rules helpers for Stage A ``sa-75`` Commander precon cards.

Already-exact cards skipped (left untouched in ``oracle_ir``):
- ``Yuma, Proud Protector`` (all 3 nodes already exact, 0 residuals)
- ``Acquired Mutation`` (all 3 nodes already exact, 0 residuals)

Residual nodes wired by ``quorune/compiler/p2_wire_sa_75.py``:
1. ``Agility Bobblehead`` — node 1 ({3}, {T}: Up to X target creatures gain
   haste and can't be blocked except by creatures with haste, where X is the
   number of Bobbleheads you control as you activate this ability).
2. ``Aradesh, the Founder`` — node 2 (attack trigger with intervening-if
   enlisted check: double strike until end of turn, draw if power >= 4).
3. ``Arcade Gannon`` — node 1 (For Auld Lang Syne: once during each of your
   turns, cast an artifact or Human spell from your graveyard with MV <= quest
   counters on Arcade Gannon).
4. ``Assaultron Dominator`` — node 1 (when an artifact creature you control
   attacks, you may pay {E}; if you do, put a +1/+1, first strike, or trample
   counter on that creature).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# Capability IDs
CAP_AGILITY_BOBBLEHEAD = "activated.agility_bobblehead.haste_and_evasion_up_to_x_bobbleheads"
CAP_ARADESH_ENLIST_TRIGGER = "trigger.attack.enlisted_creature_double_strike_and_power_draw"
CAP_ARCADE_GANNON_CAST = "static.graveyard.cast_artifact_or_human_once_per_turn_quest_counters"
CAP_ASSAULTRON_DOMINATOR = "trigger.attack.artifact_creature_may_pay_energy_choice_counter"

AGILITY_BOBBLEHEAD_DEPS = (
    CAP_AGILITY_BOBBLEHEAD,
    "activation.mana_cost.ability_local_public_count",
    "trigger.event.normalized_public_action",
)
ARADESH_ENLIST_TRIGGER_DEPS = (
    CAP_ARADESH_ENLIST_TRIGGER,
    "combat.attack.enlist",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ARCADE_GANNON_CAST_DEPS = (
    CAP_ARCADE_GANNON_CAST,
    "casting.permission.graveyard_adventure_until_end_of_next_turn",
    "static.graveyard.cast_cycling_spells",
)
ASSAULTRON_DOMINATOR_DEPS = (
    CAP_ASSAULTRON_DOMINATOR,
    "activation.energy.fixed_payment",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

ASSAULTRON_COUNTER_CHOICES: frozenset[str] = frozenset(
    {"+1/+1", "first strike", "trample"}
)


def _has_type(obj: Mapping[str, Any], name: str) -> bool:
    needle = name.casefold()
    types = {str(t).casefold() for t in obj.get("types", ())}
    subtypes = {str(s).casefold() for s in obj.get("subtypes", ())}
    return needle in types or needle in subtypes


# ---------------------------------------------------------------------------
# 1. Agility Bobblehead
# ---------------------------------------------------------------------------


def validate_agility_bobblehead_targets(
    *,
    controller: str,
    target_ids: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate targets at activation time (CR 602.2b, 115.1c).

    Counts Bobbleheads controlled by ``controller`` as the ability is activated
    and locks ``max_targets`` so later changes to Bobbleheads do not matter.
    """
    if not controller:
        raise ValueError("controller must be non-empty")

    by_id = {str(p["id"]): p for p in permanents}
    bobblehead_count = sum(
        1
        for p in permanents
        if p.get("controller") == controller and _has_type(p, "Bobblehead")
    )

    seen: set[str] = set()
    validated: list[str] = []
    for raw_tid in target_ids:
        tid = str(raw_tid)
        if tid in seen:
            raise ValueError(f"Duplicate target {tid!r}")
        perm = by_id.get(tid)
        if perm is None:
            raise ValueError(f"Target {tid!r} not on the battlefield")
        if perm.get("controller") != controller:
            raise ValueError(f"Target {tid!r} is not controlled by {controller!r}")
        if not _has_type(perm, "creature"):
            raise ValueError(f"Target {tid!r} is not a creature")
        seen.add(tid)
        validated.append(tid)

    if len(validated) > bobblehead_count:
        raise ValueError(
            f"Too many targets ({len(validated)}) for {bobblehead_count} Bobbleheads controlled"
        )

    return {
        "max_targets": bobblehead_count,
        "target_ids": tuple(validated),
    }


def resolve_agility_bobblehead_ability(
    *,
    controller: str,
    target_ids: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
    locked_bobblehead_count: int,
) -> dict[str, Any]:
    """Resolve Agility Bobblehead's second ability (CR 608.2b, 509.1b, 702.10b).

    Uses ``locked_bobblehead_count`` captured at activation rather than
    recounting Bobbleheads on resolution. Existing blocks are unaffected.
    """
    if not controller:
        raise ValueError("controller must be non-empty")
    if locked_bobblehead_count < 0:
        raise ValueError("locked_bobblehead_count cannot be negative")

    by_id = {str(p["id"]): p for p in permanents}
    affected: list[str] = []
    illegal: list[str] = []
    for raw_tid in target_ids:
        tid = str(raw_tid)
        perm = by_id.get(tid)
        if (
            perm is None
            or perm.get("controller") != controller
            or not _has_type(perm, "creature")
        ):
            illegal.append(tid)
            continue
        affected.append(tid)

    return {
        "locked_bobblehead_count": int(locked_bobblehead_count),
        "affected_ids": tuple(affected),
        "illegal_ids": tuple(illegal),
        "granted_keyword": "haste",
        "cant_be_blocked_except_by_haste": True,
        "duration": "until_end_of_turn",
        "affects_existing_blocks": False,
    }


def can_block_agility_bobblehead_attacker(
    *,
    blocker: Mapping[str, Any],
    attacker_has_haste_evasion: bool,
) -> bool:
    """Return whether ``blocker`` can legally block an affected attacker (CR 509.1b)."""
    if not attacker_has_haste_evasion:
        return True
    keywords = {str(k).casefold() for k in blocker.get("keywords", ())}
    return "haste" in keywords


# ---------------------------------------------------------------------------
# 2. Aradesh, the Founder
# ---------------------------------------------------------------------------


def aradesh_should_trigger(
    *,
    controller: str,
    attacker_controller: str,
    enlisted_this_combat: bool,
) -> bool:
    """Evaluate Aradesh's intervening-if attack trigger condition (CR 603.4, 702.154a)."""
    return bool(controller) and attacker_controller == controller and bool(enlisted_this_combat)


def resolve_aradesh_trigger(
    *,
    attacker: Mapping[str, Any],
    enlisted_this_combat: bool = True,
) -> dict[str, Any]:
    """Resolve Aradesh's attack trigger (CR 603.4, 702.4a, 121.1).

    Does not require the enlisted creature to remain on the battlefield; checks
    the attacking creature's power on resolution for the optional card draw.
    """
    if not enlisted_this_combat:
        return {
            "resolved": False,
            "granted_keyword": None,
            "duration": None,
            "draw_cards": 0,
        }
    power = int(attacker.get("power", 0))
    return {
        "resolved": True,
        "attacker_id": str(attacker["id"]),
        "granted_keyword": "double strike",
        "duration": "until_end_of_turn",
        "draw_cards": 1 if power >= 4 else 0,
    }


# ---------------------------------------------------------------------------
# 3. Arcade Gannon
# ---------------------------------------------------------------------------


def can_cast_with_arcade_gannon(
    *,
    source_instance_id: str,
    controller: str,
    active_player: str,
    quest_counters: int,
    used_instance_ids_this_turn: Iterable[str],
    card: Mapping[str, Any],
    using_other_permission: bool = False,
    timing_legal: bool = True,
) -> bool:
    """Check whether Arcade Gannon's graveyard-cast permission applies (CR 601.3, 604.2)."""
    if not source_instance_id or not controller:
        return False
    if using_other_permission:
        return False
    if active_player != controller:
        return False
    if source_instance_id in {str(i) for i in used_instance_ids_this_turn}:
        return False
    if not timing_legal:
        return False
    if card.get("zone") != "graveyard" or card.get("owner") != controller:
        return False
    if not (_has_type(card, "artifact") or _has_type(card, "Human")):
        return False
    mana_value = int(card.get("mana_value", 0))
    return mana_value <= int(quest_counters)


def record_arcade_gannon_cast(
    *,
    source_instance_id: str,
    used_instance_ids_this_turn: Iterable[str],
) -> dict[str, Any]:
    """Commit one use of this Arcade Gannon instance's permission for the turn."""
    if not source_instance_id:
        raise ValueError("source_instance_id must be non-empty")
    used = frozenset({*(str(i) for i in used_instance_ids_this_turn), str(source_instance_id)})
    return {
        "used_instance_ids_this_turn": used,
        "cast_committed": True,
        "pays_normal_or_alt_cost": True,
    }


# ---------------------------------------------------------------------------
# 4. Assaultron Dominator
# ---------------------------------------------------------------------------


def assaultron_dominator_should_trigger(
    *,
    controller: str,
    attacker: Mapping[str, Any],
) -> bool:
    """Trigger once for each attacking artifact creature you control (CR 508.3a)."""
    return (
        bool(controller)
        and attacker.get("controller") == controller
        and _has_type(attacker, "artifact")
        and _has_type(attacker, "creature")
    )


def resolve_assaultron_dominator_trigger(
    *,
    controller: str,
    attacker: Mapping[str, Any],
    energy_counters: int,
    pay_energy: bool,
    chosen_counter: str | None = None,
) -> dict[str, Any]:
    """Resolve Assaultron Dominator's attack trigger (CR 107.14, 118.12, 122.1b).

    Paying {E} is optional and happens once per trigger ('If you do', not a
    reflexive trigger). You cannot pay more {E} than you have.
    """
    if not controller:
        raise ValueError("controller must be non-empty")
    current_energy = int(energy_counters)
    if current_energy < 0:
        raise ValueError("energy_counters cannot be negative")

    if not pay_energy:
        return {
            "paid_energy": 0,
            "energy_counters": current_energy,
            "attacker_id": str(attacker["id"]),
            "counter_added": None,
            "reflexive": False,
        }

    if current_energy < 1:
        raise ValueError("Cannot pay {E} with fewer than 1 energy counter")
    if chosen_counter not in ASSAULTRON_COUNTER_CHOICES:
        raise ValueError(
            f"chosen_counter must be one of {sorted(ASSAULTRON_COUNTER_CHOICES)!r}"
        )

    return {
        "paid_energy": 1,
        "energy_counters": current_energy - 1,
        "attacker_id": str(attacker["id"]),
        "counter_added": chosen_counter,
        "reflexive": False,
    }


__all__ = [
    "AGILITY_BOBBLEHEAD_DEPS",
    "ARADESH_ENLIST_TRIGGER_DEPS",
    "ARCADE_GANNON_CAST_DEPS",
    "ASSAULTRON_COUNTER_CHOICES",
    "ASSAULTRON_DOMINATOR_DEPS",
    "CAP_AGILITY_BOBBLEHEAD",
    "CAP_ARADESH_ENLIST_TRIGGER",
    "CAP_ARCADE_GANNON_CAST",
    "CAP_ASSAULTRON_DOMINATOR",
    "aradesh_should_trigger",
    "assaultron_dominator_should_trigger",
    "can_block_agility_bobblehead_attacker",
    "can_cast_with_arcade_gannon",
    "record_arcade_gannon_cast",
    "resolve_agility_bobblehead_ability",
    "resolve_aradesh_trigger",
    "resolve_assaultron_dominator_trigger",
    "validate_agility_bobblehead_targets",
]
