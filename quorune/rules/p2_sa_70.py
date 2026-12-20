"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-70``.

Cards covered:
1. Aetherborn Marauder — ETB trigger moves any number of +1/+1 counters from any
   number of other permanents you control onto this creature as the ability resolves.
2. Arcane Bombardment — First instant/sorcery spell cast each turn exiles an instant
   or sorcery card at random from your graveyard, copies each card linked to this
   instance, and allows casting any number of copies without paying mana costs.
3. Back in Town — Returns X target outlaw creature cards (Assassin, Mercenary,
   Pirate, Rogue, or Warlock) from your graveyard to the battlefield.
4. Bladegriff Prototype — Combat damage trigger lets the damaged player (or another
   opponent if that player left the game) choose a target nonland permanent controlled
   by one of your opponents for you to destroy.
5. Bloodthirsty Adversary — ETB lets you pay {2}{R} any number of times; paying one
   or more times triggers a reflexive ability that puts that many +1/+1 counters on
   it, exiles up to that many target instant/sorcery cards (MV <= 3) from your
   graveyard, copies them, and lets you free-cast any number during resolution.
6. Cataclysmic Prospecting — Deals X damage to each creature and creates a tapped
   Treasure token for each mana from a Desert spent to cast it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import random
from typing import Any

# Capability IDs
CAP_AETHERBORN_MOVE_COUNTERS = "trigger.etb.move_any_plus1_counters_from_other_permanents"
CAP_ARCANE_BOMBARDMENT = "trigger.cast.first_instant_sorcery_exile_random_copy_cast"
CAP_BACK_IN_TOWN = "spell.reanimate.x_target_outlaw_creature_cards"
CAP_BLADEGRIFF_PROTOTYPE = "trigger.combat_damage.destroy_opponent_choice_nonland_permanent"
CAP_BLOODTHIRSTY_ADVERSARY = "trigger.etb.pay_times_reflexive_counters_exile_copy_cast"
CAP_CATACLYSMIC_PROSPECTING = "spell.damage.x_each_creature_desert_mana_treasure_tokens"

AETHERBORN_MARAUDER_DEPS = (
    CAP_AETHERBORN_MOVE_COUNTERS,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
ARCANE_BOMBARDMENT_DEPS = (
    CAP_ARCANE_BOMBARDMENT,
    "copy.card.retained_snapshot",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
BACK_IN_TOWN_DEPS = (
    CAP_BACK_IN_TOWN,
    "zone.reanimate.fixed_target_set",
    "zone.return.own_graveyard_choice",
)
BLADEGRIFF_PROTOTYPE_DEPS = (
    CAP_BLADEGRIFF_PROTOTYPE,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
BLOODTHIRSTY_ADVERSARY_DEPS = (
    CAP_BLOODTHIRSTY_ADVERSARY,
    "counter.producer.fixed_permanent_set_effect",
    "copy.card.retained_snapshot",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
CATACLYSMIC_PROSPECTING_DEPS = (
    CAP_CATACLYSMIC_PROSPECTING,
    "token.creation.fixed_definition",
    "damage.amount.positive",
)

OUTLAW_CREATURE_TYPES: frozenset[str] = frozenset(
    {"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}
)


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    types = {str(t).casefold() for t in card.get("types", ())}
    return "instant" in types or "sorcery" in types


# ---------------------------------------------------------------------------
# 1. Aetherborn Marauder
# ---------------------------------------------------------------------------


def resolve_aetherborn_marauder_move_counters(
    *,
    controller: str,
    source_id: str,
    permanents: Sequence[Mapping[str, Any]],
    moves: Mapping[str, int],
) -> dict[str, Any]:
    """Resolve Aetherborn Marauder's ETB counter move (CR 122.5, 704.5g).

    Moves +1/+1 counters chosen at resolution from any number of other
    permanents you control onto ``source_id``. Moving zero counters is legal.
    Creatures whose marked damage is now >= toughness are flagged lethal for SBA.
    """
    if not controller or not source_id:
        raise ValueError("controller and source_id must be non-empty strings")

    by_id = {str(p["id"]): dict(p) for p in permanents}
    if source_id not in by_id:
        raise ValueError(f"source permanent {source_id!r} not found")

    total_moved = 0
    moved_from: dict[str, int] = {}
    for perm_id, raw_count in moves.items():
        pid = str(perm_id)
        count = int(raw_count)
        if count == 0:
            continue
        if count < 0:
            raise ValueError("Cannot move a negative number of +1/+1 counters")
        if pid == source_id:
            raise ValueError("Cannot move +1/+1 counters from Aetherborn Marauder onto itself")
        perm = by_id.get(pid)
        if perm is None:
            raise ValueError(f"Permanent {pid!r} not found")
        if perm.get("controller") != controller:
            raise ValueError(f"Permanent {pid!r} is not controlled by {controller!r}")
        available = int(perm.get("plus1_counters", 0))
        if count > available:
            raise ValueError(f"Permanent {pid!r} only has {available} +1/+1 counters, requested {count}")
        perm["plus1_counters"] = available - count
        by_id[pid] = perm
        moved_from[pid] = count
        total_moved += count

    source = by_id[source_id]
    source["plus1_counters"] = int(source.get("plus1_counters", 0)) + total_moved
    by_id[source_id] = source

    lethal_ids: list[str] = []
    for pid, perm in by_id.items():
        types = {str(t).casefold() for t in perm.get("types", ("creature",))}
        if "creature" not in types:
            continue
        toughness = int(perm.get("base_toughness", 0)) + int(perm.get("plus1_counters", 0))
        marked = int(perm.get("marked_damage", 0))
        if toughness <= 0 or (marked > 0 and marked >= toughness):
            lethal_ids.append(pid)

    return {
        "source_id": source_id,
        "total_moved": total_moved,
        "moved_from": moved_from,
        "updated_permanents": by_id,
        "lethal_sba_ids": tuple(lethal_ids),
    }


# ---------------------------------------------------------------------------
# 2. Arcane Bombardment
# ---------------------------------------------------------------------------


def arcane_bombardment_should_trigger(
    *,
    entered_this_turn: bool,
    instant_or_sorcery_cast_count_this_turn: int,
    spell_types: Iterable[str],
    is_controller: bool,
) -> bool:
    """Return True iff casting this spell triggers Arcane Bombardment (CR 603.2).

    If you already cast an instant or sorcery earlier this turn before Arcane
    Bombardment entered, ``instant_or_sorcery_cast_count_this_turn`` will be >= 2
    when the next one is cast, so it will not trigger until a later turn.
    """
    _ = entered_this_turn  # Trigger checks whether this is the first cast this turn overall.
    types = {str(t).casefold() for t in spell_types}
    if not is_controller:
        return False
    if "instant" not in types and "sorcery" not in types:
        return False
    return int(instant_or_sorcery_cast_count_this_turn) == 1


def resolve_arcane_bombardment_trigger(
    *,
    source_instance_id: str,
    triggering_spell_id: str | None,
    graveyard: Sequence[Mapping[str, Any]],
    exiled_by_instance: Mapping[str, Sequence[Mapping[str, Any]]],
    cast_order_ids: Sequence[str] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve Arcane Bombardment's trigger (CR 107.3b, 118.9, 607.2a, 707.12).

    Exiles one instant/sorcery card at random from your graveyard (excluding the
    triggering spell still on the stack), links it solely to ``source_instance_id``,
    copies every card linked to that instance, and records free-casts in chosen order
    with X forced to 0.
    """
    if not source_instance_id:
        raise ValueError("source_instance_id must be non-empty")

    chooser = rng if rng is not None else random.Random(0)
    eligible = [
        dict(c)
        for c in graveyard
        if _is_instant_or_sorcery(c) and str(c["id"]) != str(triggering_spell_id or "")
    ]
    newly_exiled: dict[str, Any] | None = None
    remaining_graveyard = [dict(c) for c in graveyard]
    if eligible:
        newly_exiled = chooser.choice(eligible)
        exiled_id = str(newly_exiled["id"])
        remaining_graveyard = [c for c in remaining_graveyard if str(c["id"]) != exiled_id]

    prior = [dict(c) for c in exiled_by_instance.get(source_instance_id, ())]
    linked_exiled = [*prior, newly_exiled] if newly_exiled is not None else prior

    # Copies exist only for cards linked to this specific instance.
    copies_by_id = {str(c["id"]): dict(c) for c in linked_exiled}
    ordered_ids = list(cast_order_ids) if cast_order_ids is not None else list(copies_by_id.keys())
    cast_copies: list[dict[str, Any]] = []
    for cid in ordered_ids:
        key = str(cid)
        if key not in copies_by_id:
            raise ValueError(f"Card {key!r} is not exiled with Arcane Bombardment instance {source_instance_id!r}")
        card = copies_by_id[key]
        cast_copies.append(
            {
                "id": key,
                "name": card.get("name", key),
                "without_paying_mana_cost": True,
                "x_value": 0 if card.get("has_x_cost") else None,
                "cast_during_resolution": True,
            }
        )

    return {
        "source_instance_id": source_instance_id,
        "newly_exiled_id": str(newly_exiled["id"]) if newly_exiled is not None else None,
        "remaining_graveyard": tuple(remaining_graveyard),
        "linked_exiled": tuple(linked_exiled),
        "available_copies": tuple(copies_by_id.keys()),
        "cast_copies": tuple(cast_copies),
    }


# ---------------------------------------------------------------------------
# 3. Back in Town
# ---------------------------------------------------------------------------


def is_outlaw_card(card: Mapping[str, Any]) -> bool:
    """Return True iff ``card`` has at least one outlaw subtype (CR 700.12)."""
    subtypes = {str(s) for s in card.get("subtypes", ())}
    return bool(subtypes & OUTLAW_CREATURE_TYPES)


def resolve_back_in_town(
    *,
    x_value: int,
    graveyard: Sequence[Mapping[str, Any]],
    target_ids: Sequence[str],
) -> dict[str, Any]:
    """Return X target outlaw creature cards from your graveyard to the battlefield."""
    x = int(x_value)
    if x < 0:
        raise ValueError("X cannot be negative")
    if len(target_ids) != x:
        raise ValueError(f"Back in Town requires exactly {x} target(s), got {len(target_ids)}")
    if len(set(str(t) for t in target_ids)) != len(target_ids):
        raise ValueError("Targets must be distinct cards")

    by_id = {str(c["id"]): dict(c) for c in graveyard}
    returned: list[dict[str, Any]] = []
    for tid in target_ids:
        key = str(tid)
        card = by_id.get(key)
        if card is None:
            raise ValueError(f"Target card {key!r} is not in graveyard")
        types = {str(t).casefold() for t in card.get("types", ())}
        if "creature" not in types:
            raise ValueError(f"Target card {key!r} is not a creature card")
        if not is_outlaw_card(card):
            raise ValueError(f"Target card {key!r} is not an outlaw card")
        returned.append(card)

    returned_ids = {str(c["id"]) for c in returned}
    remaining = [dict(c) for c in graveyard if str(c["id"]) not in returned_ids]
    return {
        "x_value": x,
        "returned_ids": tuple(str(c["id"]) for c in returned),
        "remaining_graveyard": tuple(remaining),
    }


# ---------------------------------------------------------------------------
# 4. Bladegriff Prototype
# ---------------------------------------------------------------------------


def resolve_bladegriff_prototype_trigger(
    *,
    controller: str,
    damaged_player: str,
    opponents_in_game: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
    chooser_override: str | None = None,
    chosen_target_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Bladegriff Prototype's combat damage trigger (CR 115.1d, 603.3d, 800.4a).

    ``controller`` always controls the triggered ability. The damaged opponent
    chooses the target nonland permanent controlled by one of ``controller``'s
    opponents; if that player left the game before the trigger went on the stack,
    ``controller`` selects another opponent (``chooser_override``) to choose.
    """
    active_opponents = [str(p) for p in opponents_in_game if str(p) != str(controller)]
    if damaged_player in active_opponents:
        chooser = str(damaged_player)
    else:
        if chooser_override is None or str(chooser_override) not in active_opponents:
            if not active_opponents:
                return {
                    "ability_controller": controller,
                    "target_chooser": None,
                    "destroyed_id": None,
                    "legal_targets": (),
                }
            raise ValueError("Damaged player left the game; chooser_override must be an active opponent")
        chooser = str(chooser_override)

    legal = [
        str(p["id"])
        for p in permanents
        if str(p.get("controller")) in active_opponents
        and "land" not in {str(t).casefold() for t in p.get("types", ())}
    ]
    if chosen_target_id is None:
        return {
            "ability_controller": controller,
            "target_chooser": chooser,
            "destroyed_id": None,
            "legal_targets": tuple(legal),
        }
    target_key = str(chosen_target_id)
    if target_key not in legal:
        raise ValueError(f"Target {target_key!r} is not a legal nonland permanent controlled by an opponent")
    return {
        "ability_controller": controller,
        "target_chooser": chooser,
        "destroyed_id": target_key,
        "legal_targets": tuple(legal),
    }


# ---------------------------------------------------------------------------
# 5. Bloodthirsty Adversary
# ---------------------------------------------------------------------------


def resolve_bloodthirsty_adversary_etb(
    *,
    times_paid: int,
    graveyard: Sequence[Mapping[str, Any]],
    target_ids: Sequence[str] = (),
    cast_order_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Resolve Bloodthirsty Adversary's ETB & reflexive trigger (CR 603.12, 707.12).

    Paying ``{2}{R}`` zero times does not fire the reflexive trigger. Paying one
    or more times fires a reflexive trigger that puts ``times_paid`` +1/+1 counters
    on Bloodthirsty Adversary, exiles up to ``times_paid`` target instant/sorcery
    cards with mana value <= 3 from your graveyard, copies them, and allows casting
    any number during resolution without paying mana costs (originals stay in exile).
    """
    n = int(times_paid)
    if n < 0:
        raise ValueError("times_paid cannot be negative")
    if n == 0:
        if target_ids:
            raise ValueError("Cannot select targets when {2}{R} was paid 0 times")
        return {
            "reflexive_triggered": False,
            "counters_added": 0,
            "exiled_ids": (),
            "remaining_graveyard": tuple(dict(c) for c in graveyard),
            "cast_copies": (),
        }

    if len(target_ids) > n:
        raise ValueError(f"May target at most {n} card(s), got {len(target_ids)}")
    if len(set(str(t) for t in target_ids)) != len(target_ids):
        raise ValueError("Targets must be distinct cards")

    by_id = {str(c["id"]): dict(c) for c in graveyard}
    exiled: list[dict[str, Any]] = []
    for tid in target_ids:
        key = str(tid)
        card = by_id.get(key)
        if card is None:
            raise ValueError(f"Target card {key!r} is not in graveyard")
        if not _is_instant_or_sorcery(card):
            raise ValueError(f"Target card {key!r} must be an instant or sorcery card")
        if int(card.get("mana_value", 0)) > 3:
            raise ValueError(f"Target card {key!r} has mana value > 3")
        exiled.append(card)

    exiled_by_id = {str(c["id"]): c for c in exiled}
    ordered_cast = list(cast_order_ids) if cast_order_ids is not None else list(exiled_by_id.keys())
    cast_copies: list[dict[str, Any]] = []
    for cid in ordered_cast:
        key = str(cid)
        if key not in exiled_by_id:
            raise ValueError(f"Card {key!r} was not exiled by this reflexive trigger")
        card = exiled_by_id[key]
        cast_copies.append(
            {
                "id": key,
                "name": card.get("name", key),
                "without_paying_mana_cost": True,
                "x_value": 0 if card.get("has_x_cost") else None,
                "cast_during_resolution": True,
            }
        )

    exiled_ids = tuple(exiled_by_id.keys())
    remaining = tuple(dict(c) for c in graveyard if str(c["id"]) not in exiled_by_id)
    return {
        "reflexive_triggered": True,
        "counters_added": n,
        "exiled_ids": exiled_ids,
        "remaining_graveyard": remaining,
        "cast_copies": tuple(cast_copies),
    }


# ---------------------------------------------------------------------------
# 6. Cataclysmic Prospecting
# ---------------------------------------------------------------------------


def resolve_cataclysmic_prospecting(
    *,
    x_value: int,
    desert_mana_spent: int,
    creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Cataclysmic Prospecting (CR 107.3a, 111.10a, 120.3a, 205.3i).

    Deals ``x_value`` damage to each creature and creates ``desert_mana_spent``
    tapped Treasure tokens.
    """
    x = int(x_value)
    desert = int(desert_mana_spent)
    if x < 0:
        raise ValueError("x_value cannot be negative")
    if desert < 0:
        raise ValueError("desert_mana_spent cannot be negative")

    damage_by_creature: dict[str, int] = {str(c["id"]): x for c in creatures}
    treasures = tuple(
        {
            "name": "Treasure",
            "types": ("artifact",),
            "subtypes": ("Treasure",),
            "tapped": True,
            "is_token": True,
            "ability_text": "{T}, Sacrifice this artifact: Add one mana of any color.",
        }
        for _ in range(desert)
    )
    return {
        "x_value": x,
        "desert_mana_spent": desert,
        "damage_by_creature": damage_by_creature,
        "tapped_treasure_tokens": treasures,
    }


__all__ = [
    "AETHERBORN_MARAUDER_DEPS",
    "ARCANE_BOMBARDMENT_DEPS",
    "BACK_IN_TOWN_DEPS",
    "BLADEGRIFF_PROTOTYPE_DEPS",
    "BLOODTHIRSTY_ADVERSARY_DEPS",
    "CAP_AETHERBORN_MOVE_COUNTERS",
    "CAP_ARCANE_BOMBARDMENT",
    "CAP_BACK_IN_TOWN",
    "CAP_BLADEGRIFF_PROTOTYPE",
    "CAP_BLOODTHIRSTY_ADVERSARY",
    "CAP_CATACLYSMIC_PROSPECTING",
    "CATACLYSMIC_PROSPECTING_DEPS",
    "OUTLAW_CREATURE_TYPES",
    "arcane_bombardment_should_trigger",
    "is_outlaw_card",
    "resolve_aetherborn_marauder_move_counters",
    "resolve_arcane_bombardment_trigger",
    "resolve_back_in_town",
    "resolve_bladegriff_prototype_trigger",
    "resolve_bloodthirsty_adversary_etb",
    "resolve_cataclysmic_prospecting",
]
