"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-74``.

Cards covered:
1. Smirking Spelljacker — ETB exiles target spell an opponent controls (linked
   via CR 607.2a, even if uncounterable). Attack trigger with intervening-if
   allows casting the exiled card without paying its mana cost during resolution
   (ignoring card-type timing, X=0, no alternative costs, additional costs allowed/
   required, unlinked once cast).
2. Vengeful Regrowth — Returns up to three target land cards from your graveyard
   to the battlefield tapped, then creates that many 4/2 green Plant Warrior
   creature tokens with reach based on how many lands actually returned.
3. Vihaan, Goldwaker — At the beginning of combat on your turn, you may have
   Treasures you control become 3/3 Construct Assassin artifact creatures in
   addition to their other types until end of turn (retaining abilities,
   becoming outlaws, overwriting prior base P/T-setting effects while preserving
   P/T modifiers and +1/+1 counters).
4. Void Attendant — Activation cost includes {1}{G} and putting a card an
   opponent owns from exile into that player's graveyard (unrespondable cost,
   face-down exile group random selection); creates a 1/1 colorless Eldrazi
   Scion creature token with mana ability "Sacrifice this token: Add {C}."
5. We Ride at Dawn — Whenever your commander attacks (even if controlled by
   another player; triggers once per attacking commander you own), create a 1/1
   red Mercenary creature token with sorcery-speed "{T}: Target creature you
   control gets +1/+0 until end of turn."
6. Winding Way — Choose creature or land on resolution, reveal the top four
   cards of your library, put all revealed cards of the chosen type into your
   hand, and put the rest into your graveyard.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import random
from typing import Any

# Capability IDs
CAP_SMIRKING_SPELLJACKER_ETB = "trigger.etb.exile_target_opponent_spell"
CAP_SMIRKING_SPELLJACKER_ATTACK = "trigger.attack.if_exiled_with_cast_without_paying_mana_cost"
CAP_VENGEFUL_REGROWTH = "spell.reanimate.up_to_three_lands_tapped_create_plant_warriors"
CAP_VIHAAN_GOLDWAKER = "trigger.combat_begin.optional_animate_treasures_3_3_construct_assassin"
CAP_VOID_ATTENDANT = "activated.process_exiled_opponent_card_create_eldrazi_scion"
CAP_WE_RIDE_AT_DAWN = "trigger.commander_attacks.create_mercenary_token"
CAP_WINDING_WAY = "spell.reveal_top_four_choose_creature_or_land_hand_rest_graveyard"

SMIRKING_SPELLJACKER_ETB_DEPS = (
    CAP_SMIRKING_SPELLJACKER_ETB,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
SMIRKING_SPELLJACKER_ATTACK_DEPS = (
    CAP_SMIRKING_SPELLJACKER_ATTACK,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
VENGEFUL_REGROWTH_DEPS = (
    CAP_VENGEFUL_REGROWTH,
    "zone.reanimate.fixed_target_set",
    "zone.return.own_graveyard_choice",
    "token.creation.fixed_definition",
)
VIHAAN_GOLDWAKER_DEPS = (
    CAP_VIHAAN_GOLDWAKER,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
VOID_ATTENDANT_DEPS = (
    CAP_VOID_ATTENDANT,
    "token.creation.fixed_definition",
)
WE_RIDE_AT_DAWN_DEPS = (
    CAP_WE_RIDE_AT_DAWN,
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
WINDING_WAY_DEPS = (
    CAP_WINDING_WAY,
    "library.action.top.qualified",
)


# ---------------------------------------------------------------------------
# 1. Smirking Spelljacker
# ---------------------------------------------------------------------------


def resolve_smirking_spelljacker_etb(
    *,
    controller: str,
    source_id: str,
    stack_spell: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Smirking Spelljacker's ETB trigger (CR 406.5, 603.2, 603.6a, 607.2a).

    Exiles target spell controlled by an opponent (even if the spell can't be
    countered). Links the exiled card to ``source_id``.
    """
    if not controller or not source_id:
        raise ValueError("controller and source_id must be non-empty strings")
    spell_controller = str(stack_spell.get("controller", ""))
    if not spell_controller or spell_controller == controller:
        raise ValueError("Target spell must be controlled by an opponent")
    spell_id = str(stack_spell["id"])
    return {
        "source_id": source_id,
        "exiled_card_id": spell_id,
        "exiled_with": source_id,
        "owner": str(stack_spell.get("owner", spell_controller)),
        "countered": False,
        "bypassed_cant_be_countered": bool(stack_spell.get("cant_be_countered", False)),
        "resolved": False,
        "zone": "exile",
        "card_snapshot": dict(stack_spell),
    }


def resolve_smirking_spelljacker_attack(
    *,
    controller: str,
    source_id: str,
    exiled_card: Mapping[str, Any] | None,
    cast_card: bool,
    chosen_alternative_cost: bool = False,
    chosen_x: int | None = None,
    additional_costs_paid: bool = True,
    has_mandatory_additional_cost: bool = False,
) -> dict[str, Any]:
    """Resolve Smirking Spelljacker's intervening-if attack trigger (CR 107.3b, 118.9, 603.4).

    When a card is exiled with ``source_id``, you may cast it during resolution
    without paying its mana cost (ignoring card-type timing). Alternative costs
    are forbidden, X must be 0, and mandatory additional costs must be paid.
    Once cast, the card is no longer exiled with ``source_id``.
    """
    if not controller or not source_id:
        raise ValueError("controller and source_id must be non-empty strings")
    if exiled_card is None or exiled_card.get("exiled_with") != source_id:
        return {
            "triggered": False,
            "cast": False,
            "remaining_exiled_with": None,
        }
    if not cast_card:
        return {
            "triggered": True,
            "cast": False,
            "remaining_exiled_with": exiled_card,
        }
    if chosen_alternative_cost:
        raise ValueError("Cannot choose an alternative cost when casting without paying mana cost")
    if has_mandatory_additional_cost and not additional_costs_paid:
        raise ValueError("Mandatory additional costs must be paid to cast the exiled card")
    has_x = bool(exiled_card.get("has_x_in_mana_cost", False))
    if has_x and chosen_x not in (None, 0):
        raise ValueError("X must be 0 when casting a spell without paying its mana cost")
    effective_x = 0 if has_x else chosen_x
    return {
        "triggered": True,
        "cast": True,
        "caster": controller,
        "card_id": str(exiled_card["id"]),
        "mana_cost_paid": False,
        "ignored_type_timing": True,
        "cast_during_resolution": True,
        "x_value": effective_x,
        "destination_zone": "stack",
        "exiled_with_after": None,
        "remaining_exiled_with": None,
    }


# ---------------------------------------------------------------------------
# 2. Vengeful Regrowth
# ---------------------------------------------------------------------------


def resolve_vengeful_regrowth(
    *,
    controller: str,
    target_ids: Sequence[str],
    graveyard: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Vengeful Regrowth (CR 111.1, 115.1a, 608.2b, 608.2c).

    Returns up to three target land cards still in ``graveyard`` to the
    battlefield tapped, then creates that many 4/2 green Plant Warrior creature
    tokens with reach.
    """
    if not controller:
        raise ValueError("controller must be a non-empty string")
    if len(target_ids) > 3:
        raise ValueError("Vengeful Regrowth can target at most three land cards")
    if len(set(target_ids)) != len(target_ids):
        raise ValueError("Duplicate targets are not legal")

    by_id = {str(c["id"]): dict(c) for c in graveyard}
    returned: list[dict[str, Any]] = []
    for raw_id in target_ids:
        tid = str(raw_id)
        card = by_id.get(tid)
        if card is None:
            continue
        types = {str(t).casefold() for t in card.get("types", ())}
        if "land" not in types:
            continue
        card["zone"] = "battlefield"
        card["controller"] = controller
        card["tapped"] = True
        returned.append(card)

    tokens = [
        {
            "name": "Plant Warrior",
            "controller": controller,
            "power": 4,
            "toughness": 2,
            "colors": ("G",),
            "types": ("Creature",),
            "subtypes": ("Plant", "Warrior"),
            "keywords": ("reach",),
            "is_token": True,
        }
        for _ in returned
    ]
    return {
        "returned_lands": returned,
        "returned_count": len(returned),
        "tokens_created": tokens,
        "token_count": len(tokens),
    }


# ---------------------------------------------------------------------------
# 3. Vihaan, Goldwaker
# ---------------------------------------------------------------------------


def resolve_vihaan_goldwaker_combat_trigger(
    *,
    controller: str,
    active_player: str,
    permanents: Sequence[Mapping[str, Any]],
    accept: bool,
) -> dict[str, Any]:
    """Resolve Vihaan, Goldwaker's beginning-of-combat trigger (CR 205.1b, 507.2, 613.1d, 613.4b).

    If it is ``controller``'s turn and ``accept`` is True, Treasures controlled
    by ``controller`` become 3/3 Construct Assassin artifact creatures in
    addition to their other types until end of turn, retaining existing
    abilities and overwriting prior base P/T-setting effects while preserving
    P/T modifiers and +1/+1 counters.
    """
    if active_player != controller:
        return {"triggered": False, "accepted": False, "animated_ids": []}
    if not accept:
        return {"triggered": True, "accepted": False, "animated_ids": []}

    animated: list[dict[str, Any]] = []
    for raw in permanents:
        perm = dict(raw)
        if perm.get("controller") != controller:
            continue
        subtypes = set(str(s) for s in perm.get("subtypes", ()))
        if "Treasure" not in subtypes:
            continue
        types = set(str(t) for t in perm.get("types", ()))
        types.update(("Artifact", "Creature"))
        subtypes.update(("Construct", "Assassin"))
        plus1_counters = int(perm.get("plus1_counters", 0))
        mod_power = int(perm.get("power_modifier", 0))
        mod_toughness = int(perm.get("toughness_modifier", 0))
        perm["types"] = tuple(sorted(types))
        perm["subtypes"] = tuple(sorted(subtypes))
        perm["base_power"] = 3
        perm["base_toughness"] = 3
        perm["power"] = 3 + plus1_counters + mod_power
        perm["toughness"] = 3 + plus1_counters + mod_toughness
        perm["is_outlaw"] = True
        perm["retains_abilities"] = True
        perm["duration"] = "end_of_turn"
        animated.append(perm)
    return {
        "triggered": True,
        "accepted": True,
        "animated_ids": [str(p["id"]) for p in animated],
        "animated_permanents": animated,
    }


# ---------------------------------------------------------------------------
# 4. Void Attendant
# ---------------------------------------------------------------------------


def resolve_void_attendant_activation(
    *,
    controller: str,
    exiled_cards: Sequence[Mapping[str, Any]],
    chosen_card_id: str | None = None,
    chosen_face_down_group: tuple[str, int] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Pay Void Attendant's exile-processing cost and create an Eldrazi Scion (CR 118.1, 406.3, 602.2b, 605.1a).

    Exile-to-graveyard is part of the activation cost (cannot be responded to).
    If processing a face-down exiled card, the player chooses a (source_id,
    exile_timestamp) group and a card is chosen at random from that group.
    Creates a 1/1 colorless Eldrazi Scion creature token with mana ability
    ``Sacrifice this token: Add {C}.``.
    """
    if not controller:
        raise ValueError("controller must be a non-empty string")
    eligible = [
        dict(c) for c in exiled_cards if str(c.get("owner", "")) != controller
    ]
    if chosen_face_down_group is not None:
        group_cards = [
            c
            for c in eligible
            if bool(c.get("face_down", False))
            and (str(c.get("exile_source_id", "")), int(c.get("exile_order", 0)))
            == chosen_face_down_group
        ]
        if not group_cards:
            raise ValueError("No eligible face-down opponent-owned cards in chosen exile group")
        chooser = rng if rng is not None else random.Random(0)
        processed = chooser.choice(group_cards)
    else:
        if chosen_card_id is None:
            raise ValueError("Must choose an opponent-owned exiled card or face-down group")
        matches = [c for c in eligible if str(c["id"]) == str(chosen_card_id)]
        if not matches:
            raise ValueError(f"Opponent-owned exiled card {chosen_card_id!r} not found")
        processed = matches[0]
        if bool(processed.get("face_down", False)):
            raise ValueError("Face-down exiled cards must be selected by group at random")

    processed["zone"] = "graveyard"
    processed["destination_owner"] = str(processed["owner"])
    token = {
        "name": "Eldrazi Scion",
        "controller": controller,
        "power": 1,
        "toughness": 1,
        "colors": (),
        "types": ("Creature",),
        "subtypes": ("Eldrazi", "Scion"),
        "is_token": True,
        "abilities": (
            {
                "kind": "mana_ability",
                "cost": "sacrifice_self",
                "produces": "{C}",
                "uses_stack": False,
            },
        ),
    }
    return {
        "cost_paid": True,
        "cost_unrespondable": True,
        "processed_card": processed,
        "token_created": token,
    }


# ---------------------------------------------------------------------------
# 5. We Ride at Dawn
# ---------------------------------------------------------------------------


def resolve_we_ride_at_dawn_trigger(
    *,
    enchantment_owner: str,
    attacking_creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve We Ride at Dawn's commander-attack trigger (CR 111.1, 508.1m, 602.5d, 903.3).

    Triggers once for each of ``enchantment_owner``'s commanders declared as an
    attacker (even if controlled by another player). Does not trigger for another
    player's commander. Creates one 1/1 red Mercenary token per trigger.
    """
    if not enchantment_owner:
        raise ValueError("enchantment_owner must be a non-empty string")
    matched_commanders = [
        str(c["id"])
        for c in attacking_creatures
        if bool(c.get("is_commander", False))
        and str(c.get("commander_owner", c.get("owner", ""))) == enchantment_owner
    ]
    tokens = [
        {
            "name": "Mercenary",
            "controller": enchantment_owner,
            "power": 1,
            "toughness": 1,
            "colors": ("R",),
            "types": ("Creature",),
            "subtypes": ("Mercenary",),
            "is_token": True,
            "abilities": (
                {
                    "kind": "activated_ability",
                    "cost": "{T}",
                    "effect": "target_creature_you_control_gets_+1/+0_eot",
                    "sorcery_speed_only": True,
                },
            ),
        }
        for _ in matched_commanders
    ]
    return {
        "trigger_count": len(matched_commanders),
        "commander_ids": matched_commanders,
        "tokens_created": tokens,
    }


# ---------------------------------------------------------------------------
# 6. Winding Way
# ---------------------------------------------------------------------------


def resolve_winding_way(
    *,
    library_top_first: Sequence[Mapping[str, Any]],
    chosen_type: str,
) -> dict[str, Any]:
    """Resolve Winding Way (CR 608.2c, 701.20a, 701.20b).

    Chooses ``creature`` or ``land`` on resolution, reveals the top up to four
    cards of the library, puts all revealed cards matching the chosen type into
    hand, and puts the rest into the graveyard.
    """
    normalized = chosen_type.strip().casefold()
    if normalized not in {"creature", "land"}:
        raise ValueError("Winding Way must choose 'creature' or 'land'")
    revealed = [dict(c) for c in library_top_first[:4]]
    remaining = [dict(c) for c in library_top_first[4:]]
    to_hand: list[dict[str, Any]] = []
    to_graveyard: list[dict[str, Any]] = []
    for card in revealed:
        types = {str(t).casefold() for t in card.get("types", ())}
        if normalized in types:
            card["zone"] = "hand"
            to_hand.append(card)
        else:
            card["zone"] = "graveyard"
            to_graveyard.append(card)
    return {
        "chosen_type": normalized,
        "revealed": revealed,
        "to_hand": to_hand,
        "to_graveyard": to_graveyard,
        "remaining_library": remaining,
    }


__all__ = [
    "CAP_SMIRKING_SPELLJACKER_ATTACK",
    "CAP_SMIRKING_SPELLJACKER_ETB",
    "CAP_VENGEFUL_REGROWTH",
    "CAP_VIHAAN_GOLDWAKER",
    "CAP_VOID_ATTENDANT",
    "CAP_WE_RIDE_AT_DAWN",
    "CAP_WINDING_WAY",
    "SMIRKING_SPELLJACKER_ATTACK_DEPS",
    "SMIRKING_SPELLJACKER_ETB_DEPS",
    "VENGEFUL_REGROWTH_DEPS",
    "VIHAAN_GOLDWAKER_DEPS",
    "VOID_ATTENDANT_DEPS",
    "WE_RIDE_AT_DAWN_DEPS",
    "WINDING_WAY_DEPS",
    "resolve_smirking_spelljacker_attack",
    "resolve_smirking_spelljacker_etb",
    "resolve_vengeful_regrowth",
    "resolve_vihaan_goldwaker_combat_trigger",
    "resolve_void_attendant_activation",
    "resolve_we_ride_at_dawn_trigger",
    "resolve_winding_way",
]
