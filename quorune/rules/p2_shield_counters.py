"""Canonical shield counter damage and destroy replacement helpers (CR 122.1c).

Shared by ``quorune.rules.p2_b42`` (counter-mapping API) and
``quorune.rules.p2_b44`` (shield-count API).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .p2_common import require_nonneg_int

__all__ = [
    "apply_shield_counter_damage",
    "apply_shield_counter_destroy",
    "apply_shield_damage_replacement",
    "apply_shield_destroy_replacement",
]


def _copy_positive_counters(counters: Mapping[str, int] | None) -> dict[str, int]:
    if not counters:
        return {}
    result: dict[str, int] = {}
    for key, val in counters.items():
        if type(val) is not int or val < 0:
            raise ValueError(f"counter count for {key!r} must be a non-negative integer")
        if val > 0:
            result[str(key)] = val
    return result


def _with_shield_count(counters: dict[str, int], remaining: int) -> dict[str, int]:
    if remaining == 0:
        counters.pop("shield", None)
    else:
        counters["shield"] = remaining
    return counters


def apply_shield_counter_damage(
    shield_counters: int,
    incoming_damage: int,
    *,
    preventable: bool = True,
) -> dict[str, Any]:
    """Apply shield counter replacement to incoming damage (CR 122.1c).

    Per rulings (2022-04-29, 2025-06-06):
    - If a permanent has multiple shield counters, only ONE is removed.
    - If damage is unpreventable, damage is still dealt AND a shield counter is still removed.
    """
    shields = require_nonneg_int(shield_counters, "shield_counters")
    dmg = require_nonneg_int(incoming_damage, "incoming_damage")
    if shields == 0 or dmg == 0:
        return {
            "damage_dealt": dmg,
            "shield_counters_removed": 0,
            "shield_counters_remaining": shields,
            "prevented": False,
        }
    prevented = bool(preventable)
    return {
        "damage_dealt": 0 if prevented else dmg,
        "shield_counters_removed": 1,
        "shield_counters_remaining": shields - 1,
        "prevented": prevented,
    }


def apply_shield_counter_destroy(
    shield_counters: int,
    *,
    reason: str = "destroy",
) -> dict[str, Any]:
    """Apply shield counter replacement to a destroy event (CR 122.1c).

    Shield counters do NOT prevent sacrifices.
    """
    shields = require_nonneg_int(shield_counters, "shield_counters")
    if reason == "sacrifice" or shields == 0:
        return {
            "destroyed": True,
            "shield_counters_removed": 0,
            "shield_counters_remaining": shields,
        }
    return {
        "destroyed": False,
        "shield_counters_removed": 1,
        "shield_counters_remaining": shields - 1,
    }


def apply_shield_damage_replacement(
    counters: Mapping[str, int],
    damage_amount: int,
    *,
    unpreventable: bool = False,
) -> dict[str, Any]:
    """Apply shield counter damage replacement to a counter mapping (removes 1 counter).

    Per ruling (2022-04-29): if damage is unpreventable, the damage is still
    dealt and one shield counter is still removed.
    """
    require_nonneg_int(damage_amount, "damage_amount")
    updated = _copy_positive_counters(counters)
    res = apply_shield_counter_damage(
        updated.get("shield", 0),
        damage_amount,
        preventable=not unpreventable,
    )
    removed = res["shield_counters_removed"] > 0
    return {
        "counters": _with_shield_count(updated, res["shield_counters_remaining"]) if removed else updated,
        "damage_dealt": res["damage_dealt"],
        "damage_prevented": damage_amount if res["prevented"] else 0,
        "shield_removed": removed,
    }


def apply_shield_destroy_replacement(
    counters: Mapping[str, int],
) -> dict[str, Any]:
    """Apply shield counter destroy replacement to a counter mapping (not regeneration)."""
    updated = _copy_positive_counters(counters)
    res = apply_shield_counter_destroy(updated.get("shield", 0))
    removed = res["shield_counters_removed"] > 0
    return {
        "counters": _with_shield_count(updated, res["shield_counters_remaining"]) if removed else updated,
        "destroyed": res["destroyed"],
        "shield_removed": removed,
    }
