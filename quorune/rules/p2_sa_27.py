"""Typed rules helpers for Stage A ``sa-27`` (6 newest Commander precon cards).

Residual cards wired:
- ``Puppet Master, String Puller``:
  Combat damage trigger: whenever one or more goaded creatures deal combat damage to
  one of your opponents, create a Treasure token.
- ``Rescue, Pepper Potts``:
  ETB trigger: return up to one other target artifact or creature you control to its
  owner's hand. If it was an artifact, put a +1/+1 counter on Rescue.
- ``Scarlet Witch, Chaotic Avenger``:
  Combat damage to player trigger: look at the top two cards of your library, exile them
  face down, then you may cast a Hero or noncreature spell from among cards exiled with
  Scarlet Witch without paying its mana cost.
- ``Shang-Chi and the Ten Rings``:
  1. Draw trigger: whenever you draw a card, put a +1/+1 counter on Shang-Chi.
  2. Tenth-counter trigger: when the tenth +1/+1 counter is put on Shang-Chi, draw five
     cards and gain 5 life.
- ``She-Hulk, Wallbreaker``:
  Blocked trigger: whenever a Hero you control becomes blocked, put a +1/+1 counter on
  that Hero for each creature blocking it.

Already-``exact`` card (left untouched, no handler registered):
- ``Recurring Insight``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Puppet Master, String Puller",
    "Rescue, Pepper Potts",
    "Scarlet Witch, Chaotic Avenger",
    "Shang-Chi and the Ten Rings",
    "She-Hulk, Wallbreaker",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Recurring Insight",)

PUPPET_MASTER_CAPABILITY = (
    "trigger.combat_damage_opponent.one_or_more_goaded_create_treasure"
)
RESCUE_PEPPER_POTTS_CAPABILITY = (
    "trigger.etb.bounce_up_to_one_other_artifact_or_creature_counter_if_artifact"
)
SCARLET_WITCH_CAPABILITY = (
    "trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free"
)
SHANG_CHI_DRAW_COUNTER_CAPABILITY = "trigger.draw.put_plus1_counter_on_self"
SHANG_CHI_TENTH_COUNTER_CAPABILITY = "trigger.tenth_plus1_counter.draw_five_gain_five"
SHE_HULK_BLOCKED_CAPABILITY = (
    "trigger.hero_becomes_blocked.plus1_counters_per_blocker"
)


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    if "—" in type_line:
        left, right = type_line.split("—", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    return _normalize_types(left.split()), _normalize_types(right.split())


def _card_types_and_subtypes(card: Mapping[str, Any]) -> tuple[frozenset[str], frozenset[str]]:
    type_line = str(card.get("type_line") or "")
    parsed_types, parsed_subtypes = _split_type_line(type_line)
    raw_types = card.get("card_types")
    raw_subtypes = card.get("subtypes")
    types = _normalize_types(raw_types) if isinstance(raw_types, (list, tuple, set, frozenset)) else parsed_types
    subtypes = (
        _normalize_types(raw_subtypes)
        if isinstance(raw_subtypes, (list, tuple, set, frozenset))
        else parsed_subtypes
    )
    return types, subtypes


# ---------------------------------------------------------------------------
# Puppet Master, String Puller
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PuppetMasterTreasureResult:
    triggered: bool
    treasure_count: int
    damaged_opponents: tuple[str, ...]


def resolve_puppet_master_goaded_damage_trigger(
    *,
    controller: str,
    legal_opponents: Sequence[str],
    damage_events: Sequence[Mapping[str, Any]],
) -> PuppetMasterTreasureResult:
    """Resolve Puppet Master's batch goaded combat-damage trigger (CR 510.2, 603.2c, 701.38).

    Triggers once per opponent dealt combat damage by one or more goaded creatures
    during the same combat damage step, creating one Treasure token per trigger.
    """
    opponents = set(legal_opponents)
    hit_opponents: list[str] = []
    seen: set[str] = set()
    for event in damage_events:
        if not event.get("is_combat", True):
            continue
        if not event.get("is_goaded", False):
            continue
        if int(event.get("amount", 0)) <= 0:
            continue
        recipient = str(event.get("recipient") or "")
        if recipient == controller or recipient not in opponents:
            continue
        if recipient not in seen:
            seen.add(recipient)
            hit_opponents.append(recipient)
    return PuppetMasterTreasureResult(
        triggered=bool(hit_opponents),
        treasure_count=len(hit_opponents),
        damaged_opponents=tuple(hit_opponents),
    )


# ---------------------------------------------------------------------------
# Rescue, Pepper Potts
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RescueETBResult:
    returned: bool
    bounced_ref: str | None
    counters_added: int
    reason: str


def resolve_rescue_etb_trigger(
    *,
    controller: str,
    source_ref: str,
    target: Mapping[str, Any] | None,
    target_still_legal: bool = True,
) -> RescueETBResult:
    """Resolve Rescue, Pepper Potts's ETB bounce trigger (CR 603.6a, 608.2c, 122.1a).

    May return up to one other target artifact or creature you control to its owner's hand.
    If an artifact (including an artifact creature) is returned, put a +1/+1 counter on Rescue.
    """
    if target is None:
        return RescueETBResult(
            returned=False,
            bounced_ref=None,
            counters_added=0,
            reason="no_target_chosen",
        )
    target_ref = str(target.get("ref") or "")
    if target_ref == source_ref:
        raise ValueError("Rescue, Pepper Potts cannot target itself")
    if str(target.get("controller") or "") != controller:
        raise ValueError("Rescue, Pepper Potts can only target a permanent you control")
    types, _ = _card_types_and_subtypes(target)
    if not (types & {"artifact", "creature"}):
        raise ValueError("Rescue, Pepper Potts can only target an artifact or creature")
    if not target_still_legal:
        return RescueETBResult(
            returned=False,
            bounced_ref=None,
            counters_added=0,
            reason="target_illegal_on_resolution",
        )
    counters = 1 if "artifact" in types else 0
    return RescueETBResult(
        returned=True,
        bounced_ref=target_ref,
        counters_added=counters,
        reason="returned_artifact" if counters else "returned_creature",
    )


# ---------------------------------------------------------------------------
# Scarlet Witch, Chaotic Avenger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScarletWitchResult:
    newly_exiled: tuple[dict[str, Any], ...]
    linked_exile_pool: tuple[dict[str, Any], ...]
    cast_card: dict[str, Any] | None
    free_cast: bool
    reason: str


def _is_scarlet_witch_castable(card: Mapping[str, Any]) -> bool:
    types, subtypes = _card_types_and_subtypes(card)
    if "land" in types:
        return False
    return "hero" in subtypes or "creature" not in types


def resolve_scarlet_witch_combat_damage_trigger(
    *,
    library_top: Sequence[Mapping[str, Any]],
    previously_exiled: Sequence[Mapping[str, Any]] = (),
    cast_ref: str | None = None,
) -> ScarletWitchResult:
    """Resolve Scarlet Witch's combat-damage trigger (CR 406.3, 607.2a, 118.9).

    Looks at the top two cards of the controller's library, exiles them face down
    linked to Scarlet Witch, then optionally casts a Hero or noncreature spell
    from among all cards exiled with Scarlet Witch without paying its mana cost.
    """
    newly_exiled = tuple(
        {**dict(card), "face_down": True}
        for card in library_top[:2]
    )
    pool = [dict(card) for card in previously_exiled] + list(newly_exiled)
    if cast_ref is None:
        return ScarletWitchResult(
            newly_exiled=newly_exiled,
            linked_exile_pool=tuple(pool),
            cast_card=None,
            free_cast=False,
            reason="declined_cast",
        )
    match_idx = next(
        (idx for idx, card in enumerate(pool) if str(card.get("ref") or "") == cast_ref),
        None,
    )
    if match_idx is None:
        raise ValueError(f"Card {cast_ref!r} is not exiled with Scarlet Witch")
    chosen = pool[match_idx]
    if not _is_scarlet_witch_castable(chosen):
        raise ValueError(
            f"Card {cast_ref!r} is neither a Hero spell nor a noncreature spell"
        )
    pool.pop(match_idx)
    return ScarletWitchResult(
        newly_exiled=newly_exiled,
        linked_exile_pool=tuple(pool),
        cast_card=chosen,
        free_cast=True,
        reason="cast_without_paying_mana_cost",
    )


# ---------------------------------------------------------------------------
# Shang-Chi and the Ten Rings
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShangChiDrawResult:
    previous_counters: int
    new_counters: int
    reached_tenth: bool


def resolve_shang_chi_draw_trigger(
    *,
    current_counters: int,
    cards_drawn: int = 1,
) -> ShangChiDrawResult:
    """Resolve Shang-Chi's card-draw trigger (CR 121.1, 122.1a, 122.6)."""
    if current_counters < 0:
        raise ValueError("current_counters must be non-negative")
    if cards_drawn < 0:
        raise ValueError("cards_drawn must be non-negative")
    new_counters = current_counters + cards_drawn
    reached_tenth = current_counters < 10 <= new_counters
    return ShangChiDrawResult(
        previous_counters=current_counters,
        new_counters=new_counters,
        reached_tenth=reached_tenth,
    )


@dataclass(frozen=True, slots=True)
class ShangChiTenthResult:
    triggered: bool
    cards_drawn: int
    life_gained: int


def resolve_shang_chi_tenth_counter_trigger(
    *,
    previous_counters: int,
    new_counters: int,
) -> ShangChiTenthResult:
    """Resolve Shang-Chi's tenth +1/+1 counter trigger (CR 122.6, 603.2).

    Triggers only when the tenth +1/+1 counter is put on Shang-Chi (crossing
    from fewer than 10 to 10 or more).
    """
    if previous_counters < 0 or new_counters < 0:
        raise ValueError("counter totals must be non-negative")
    triggered = previous_counters < 10 <= new_counters
    return ShangChiTenthResult(
        triggered=triggered,
        cards_drawn=5 if triggered else 0,
        life_gained=5 if triggered else 0,
    )


# ---------------------------------------------------------------------------
# She-Hulk, Wallbreaker
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SheHulkBlockedResult:
    triggered: bool
    counters_added: int
    reason: str


def resolve_she_hulk_blocked_trigger(
    *,
    controller: str,
    attacking_creature: Mapping[str, Any],
    blocker_count: int,
) -> SheHulkBlockedResult:
    """Resolve She-Hulk, Wallbreaker's blocked Hero trigger (CR 509.1h, 122.1a).

    Whenever a Hero you control becomes blocked, put a +1/+1 counter on that Hero
    for each creature blocking it.
    """
    if blocker_count < 0:
        raise ValueError("blocker_count must be non-negative")
    if str(attacking_creature.get("controller") or "") != controller:
        return SheHulkBlockedResult(
            triggered=False,
            counters_added=0,
            reason="not_controlled_by_owner",
        )
    _, subtypes = _card_types_and_subtypes(attacking_creature)
    if "hero" not in subtypes:
        return SheHulkBlockedResult(
            triggered=False,
            counters_added=0,
            reason="not_a_hero",
        )
    if blocker_count == 0:
        return SheHulkBlockedResult(
            triggered=False,
            counters_added=0,
            reason="not_blocked",
        )
    return SheHulkBlockedResult(
        triggered=True,
        counters_added=blocker_count,
        reason="hero_blocked_counters_added",
    )
