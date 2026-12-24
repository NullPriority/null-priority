"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-73``.

Cards covered:
1. Lock and Load — Draw a card, then draw a card for each other instant and
   sorcery spell you've cast this turn. (Plot node already exact.)
2. Mari, the Killing Quill — Whenever a creature an opponent controls dies,
   exile it with a hit counter on it. Assassins, Mercenaries, and Rogues you
   control have deathtouch and a combat-damage trigger that may remove a hit
   counter from a card that player owns in exile to draw a card and create two
   Treasure tokens.
3. Nashi, Moon Sage's Scion — Combat damage trigger exiles the top card of each
   player's library; until end of turn you may play one of them, paying life
   equal to its mana value rather than its mana cost if casting a spell.
   (Ninjutsu node already exact.)
4. Orochi Soul-Reaver — Whenever one or more creatures you control deal combat
   damage to a player, create a Treasure token and manifest the top card of
   that player's library. (Ninjutsu node already exact.)
5. Pyretic Charge — Discard your hand, then draw four cards. For each card
   discarded this way, creatures you control at resolution get +1/+0 until end
   of turn. (Plot node already exact.)
6. Sand Scout — Whenever one or more land cards are put into your graveyard
   from anywhere (while Sand Scout is on the battlefield), create a 1/1 red,
   green, and white Sand Warrior creature token; triggers only once each turn.
   (ETB Desert search node already exact.)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# Capability IDs
CAP_LOCK_AND_LOAD = "spell.draw.one_plus_other_instant_sorcery_cast_this_turn"
CAP_MARI_DEATH_EXILE_HIT = "trigger.death.opponent_creature_exile_with_hit_counter"
CAP_MARI_SUBTYPE_GRANT = "static.grant.assassins_mercenaries_rogues_deathtouch_hit_combat_trigger"
CAP_NASHI_COMBAT_EXILE_PLAY = "trigger.combat_damage.exile_each_top_play_one_pay_life"
CAP_OROCHI_SOUL_REAVER = "trigger.combat_damage.one_or_more_treasure_and_manifest_top"
CAP_PYRETIC_CHARGE = "spell.wheel.discard_hand_draw_four_pump_per_discarded"
CAP_SAND_SCOUT_LAND_GY = "trigger.zone_change.land_to_graveyard_once_each_turn_sand_warrior"

LOCK_AND_LOAD_DEPS = (
    CAP_LOCK_AND_LOAD,
    "trigger.event.normalized_public_action",
)
MARI_DEATH_EXILE_DEPS = (
    CAP_MARI_DEATH_EXILE_HIT,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.move.fixed_public_set",
)
MARI_SUBTYPE_GRANT_DEPS = (
    CAP_MARI_SUBTYPE_GRANT,
    "continuous.ability.fixed_subtype_composite_grant",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
NASHI_DEPS = (
    CAP_NASHI_COMBAT_EXILE_PLAY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.exile.combat_damage_opponent_library_cast",
)
OROCHI_DEPS = (
    CAP_OROCHI_SOUL_REAVER,
    "permanent.manifest.end_step_optional_and_exile_play",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
PYRETIC_CHARGE_DEPS = (
    CAP_PYRETIC_CHARGE,
    "continuous.characteristics.query_count_modifier",
    "zone.move.fixed_public_set",
)
SAND_SCOUT_DEPS = (
    CAP_SAND_SCOUT_LAND_GY,
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

MARI_GRANTED_SUBTYPES: frozenset[str] = frozenset({"Assassin", "Mercenary", "Rogue"})


# ---------------------------------------------------------------------------
# 1. Lock and Load
# ---------------------------------------------------------------------------


def resolve_lock_and_load_draw_count(
    *,
    instant_sorcery_cast_this_turn: int,
    exclude_self: bool = True,
) -> dict[str, Any]:
    """Compute Lock and Load draw count (CR 121.1, 121.2, 601.2i).

    Counts every other instant and sorcery spell cast this turn regardless of
    whether it resolved, failed to resolve, was countered, or is still on the
    stack.
    """
    if instant_sorcery_cast_this_turn < 0:
        raise ValueError("instant_sorcery_cast_this_turn must be non-negative")
    other_count = (
        max(0, instant_sorcery_cast_this_turn - 1)
        if exclude_self
        else instant_sorcery_cast_this_turn
    )
    return {
        "other_instant_sorcery_count": other_count,
        "draw_count": 1 + other_count,
        "counts_countered_and_unresolved": True,
        "counts_spells_still_on_stack": True,
    }


# ---------------------------------------------------------------------------
# 2. Mari, the Killing Quill
# ---------------------------------------------------------------------------


def resolve_mari_opponent_creature_dies_exile(
    *,
    controller: str,
    creature: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Mari's death trigger (CR 603.2, 603.6c, 122.1a).

    Only triggers when a creature controlled by an opponent dies; exiles it
    with a single ``hit`` counter on it.
    """
    if not controller:
        raise ValueError("controller must be a non-empty string")
    creature_controller = str(creature.get("controller", ""))
    is_creature = bool(creature.get("is_creature", True))
    if not is_creature or not creature_controller or creature_controller == controller:
        return {
            "triggered": False,
            "exiled_card_id": None,
            "counter_kind": None,
            "counters_placed": 0,
        }
    return {
        "triggered": True,
        "exiled_card_id": creature.get("id"),
        "counter_kind": "hit",
        "counters_placed": 1,
    }


def mari_grants_abilities(
    permanent: Mapping[str, Any],
    *,
    controller: str,
) -> dict[str, Any]:
    """Evaluate Mari's static grant on layer 6 (CR 613.1f, 702.2a)."""
    if not controller:
        raise ValueError("controller must be a non-empty string")
    subtypes = {str(s) for s in permanent.get("subtypes", ())}
    applies = (
        str(permanent.get("controller", "")) == controller
        and bool(subtypes & MARI_GRANTED_SUBTYPES)
    )
    return {
        "applies": applies,
        "granted_keywords": ("deathtouch",) if applies else (),
        "granted_trigger": (
            "combat_damage_player_remove_hit_counter_draw_two_treasures"
            if applies
            else None
        ),
        "layer": 6,
    }


def resolve_mari_granted_combat_damage(
    *,
    controller: str,
    damaged_player: str,
    exiled_cards: Sequence[Mapping[str, Any]],
    remove_from_card_id: str | None = None,
) -> dict[str, Any]:
    """Resolve the combat-damage trigger granted by Mari (CR 510.3a, 122.1a).

    Removing a hit counter is optional. Only a card owned by ``damaged_player``
    in exile that currently has at least one ``hit`` counter is legal.
    """
    if not controller or not damaged_player:
        raise ValueError("controller and damaged_player must be non-empty strings")
    if remove_from_card_id is None:
        return {
            "removed": False,
            "card_id": None,
            "draw_count": 0,
            "treasure_tokens": 0,
        }
    for card in exiled_cards:
        if card.get("id") != remove_from_card_id:
            continue
        owner = str(card.get("owner", ""))
        zone = str(card.get("zone", "exile")).casefold()
        hit_counters = int(card.get("hit_counters", 0))
        if owner != damaged_player or zone != "exile" or hit_counters <= 0:
            return {
                "removed": False,
                "card_id": None,
                "draw_count": 0,
                "treasure_tokens": 0,
            }
        return {
            "removed": True,
            "card_id": remove_from_card_id,
            "remaining_hit_counters": hit_counters - 1,
            "draw_count": 1,
            "treasure_tokens": 2,
        }
    return {
        "removed": False,
        "card_id": None,
        "draw_count": 0,
        "treasure_tokens": 0,
    }


# ---------------------------------------------------------------------------
# 3. Nashi, Moon Sage's Scion
# ---------------------------------------------------------------------------


def resolve_nashi_combat_damage_exile(
    *,
    controller: str,
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    """Exile the top card of each player's library for Nashi (CR 510.3a, 608.2c)."""
    if not controller:
        raise ValueError("controller must be a non-empty string")
    exiled: list[dict[str, Any]] = []
    for player_id, lib in libraries.items():
        if not lib:
            continue
        top = dict(lib[0])
        top.setdefault("owner", player_id)
        top["zone"] = "exile"
        top["permission_controller"] = controller
        exiled.append(top)
    return {
        "controller": controller,
        "exiled_cards": tuple(exiled),
        "max_plays_until_eot": 1,
        "expires_at": "end_of_turn",
    }


def resolve_nashi_play_choice(
    *,
    controller: str,
    exiled_cards: Sequence[Mapping[str, Any]],
    chosen_card_id: str | None,
    life_total: int,
    land_played_this_turn: bool = False,
    alternative_cost_requested: bool = False,
    x_value: int = 0,
) -> dict[str, Any]:
    """Validate playing one exiled card via Nashi's permission (CR 118.9, 107.3b).

    Enforces Nashi rulings:
    - At most one of the exiled cards may be played until end of turn.
    - Lands follow normal timing rules (blocked if already played a land).
    - Spells MUST pay life equal to mana value rather than paying mana cost;
      other alternative costs are disallowed and {X} must be 0.
    """
    if not controller:
        raise ValueError("controller must be a non-empty string")
    if chosen_card_id is None:
        return {"allowed": False, "reason": "declined", "life_paid": 0, "remaining_life": life_total}
    target = next((c for c in exiled_cards if c.get("id") == chosen_card_id), None)
    if target is None:
        return {"allowed": False, "reason": "not_exiled_by_nashi", "life_paid": 0, "remaining_life": life_total}
    is_land = bool(target.get("is_land", False))
    if is_land:
        if land_played_this_turn:
            return {"allowed": False, "reason": "land_timing_rule", "life_paid": 0, "remaining_life": life_total}
        return {
            "allowed": True,
            "mode": "play_land",
            "card_id": chosen_card_id,
            "life_paid": 0,
            "remaining_life": life_total,
            "consumes_permission": True,
        }
    if alternative_cost_requested:
        return {"allowed": False, "reason": "no_other_alternative_cost", "life_paid": 0, "remaining_life": life_total}
    if x_value != 0:
        return {"allowed": False, "reason": "x_must_be_zero", "life_paid": 0, "remaining_life": life_total}
    mana_value = max(0, int(target.get("mana_value", 0)))
    if mana_value > life_total:
        return {"allowed": False, "reason": "insufficient_life", "life_paid": 0, "remaining_life": life_total}
    return {
        "allowed": True,
        "mode": "cast_spell_pay_life",
        "card_id": chosen_card_id,
        "life_paid": mana_value,
        "remaining_life": life_total - mana_value,
        "x_value": 0,
        "additional_costs_still_allowed_or_required": True,
        "consumes_permission": True,
    }


# ---------------------------------------------------------------------------
# 4. Orochi Soul-Reaver
# ---------------------------------------------------------------------------


def resolve_orochi_combat_damage_trigger(
    *,
    controller: str,
    damaged_player: str,
    damaging_creature_ids: Sequence[str],
    target_library: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Orochi Soul-Reaver's batched combat damage trigger (CR 510.3a, 701.34a).

    Triggers once per damaged player when one or more creatures you control deal
    combat damage to that player. Creates a Treasure token and manifests the top
    card of that player's library face down as a 2/2 creature; opponents cannot
    look at the card they own that you manifested.
    """
    if not controller or not damaged_player:
        raise ValueError("controller and damaged_player must be non-empty strings")
    if not damaging_creature_ids:
        return {
            "triggered": False,
            "treasure_tokens": 0,
            "manifested_permanent": None,
        }
    manifested: dict[str, Any] | None = None
    if target_library:
        top = target_library[0]
        manifested = {
            "card_id": top.get("id"),
            "owner": damaged_player,
            "controller": controller,
            "face_down": True,
            "power": 2,
            "toughness": 2,
            "types": ("Creature",),
            "subtypes": (),
            "name": "",
            "owner_can_look": False,
            "turn_face_up_for_mana_cost": bool(top.get("is_creature", False)),
        }
    return {
        "triggered": True,
        "batch_size": len(damaging_creature_ids),
        "treasure_tokens": 1,
        "manifested_permanent": manifested,
    }


# ---------------------------------------------------------------------------
# 5. Pyretic Charge
# ---------------------------------------------------------------------------


def resolve_pyretic_charge(
    *,
    hand_count: int,
    creatures_at_resolution: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Pyretic Charge (CR 701.8a, 121.1, 611.2c, 613.1g).

    Discards your hand, draws four cards, then gives only creatures you
    controlled at resolution +discarded/+0 until end of turn.
    """
    if hand_count < 0:
        raise ValueError("hand_count must be non-negative")
    discarded = hand_count
    affected_ids = tuple(
        str(c["id"]) for c in creatures_at_resolution if c.get("id") is not None
    )
    return {
        "discarded_count": discarded,
        "draw_count": 4,
        "power_bonus": discarded,
        "toughness_bonus": 0,
        "duration": "until_end_of_turn",
        "affected_creature_ids": affected_ids,
        "locked_at_resolution": True,
    }


# ---------------------------------------------------------------------------
# 6. Sand Scout
# ---------------------------------------------------------------------------


def resolve_sand_scout_land_to_graveyard(
    *,
    source_on_battlefield: bool,
    land_cards_put_in_gy: int,
    already_triggered_this_turn: bool,
) -> dict[str, Any]:
    """Resolve Sand Scout's once-per-turn land-to-graveyard trigger (CR 603.2, 603.10a).

    Sand Scout must be on the battlefield to trigger (simultaneous graveyard
    entry does not trigger). Batches one or more land cards and triggers at most
    once each turn.
    """
    if land_cards_put_in_gy < 0:
        raise ValueError("land_cards_put_in_gy must be non-negative")
    if not source_on_battlefield or land_cards_put_in_gy <= 0 or already_triggered_this_turn:
        return {
            "triggered": False,
            "token": None,
            "triggers_remaining_this_turn": 0 if already_triggered_this_turn else 1,
        }
    return {
        "triggered": True,
        "token": {
            "name": "Sand Warrior",
            "power": 1,
            "toughness": 1,
            "colors": ("R", "G", "W"),
            "types": ("Creature",),
            "subtypes": ("Sand", "Warrior"),
        },
        "triggers_remaining_this_turn": 0,
    }
