"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-60``.

Cards covered:
1. Garruk, Cursed Huntsman — 0 loyalty creates two 2/2 black and green Wolf tokens
   that put a loyalty counter on each Garruk you control when they die.
2. Gourmand's Talent — Level 1 static makes artifacts you control Foods with the
   standard Food sacrifice ability during your turn.
3. Grothama, All-Devouring — Static grants other creatures an optional attack-fight
   trigger against Grothama; LTB draws each player cards equal to damage their sources
   dealt to Grothama this turn.
4. Insatiable Frugivore — ETB repeats (create Food, optionally exile 3 cards from
   graveyard) until declined or graveyard has fewer than 3 cards; activated ability
   sacrifices X Foods (X may be 0) for +X/+0 and menace until end of turn.
5. Kodama of the East Tree — Non-recursive ETB trigger puts a permanent card with
   equal or lesser mana value ({X} counts as 0) from hand onto the battlefield.
6. Mr. Foxglove — Attack trigger draws (defending player's hand - your hand); if no
   cards were drawn this way (difference <= 0), may put a creature card from hand
   onto the battlefield.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Capability IDs
CAP_GARRUK_WOLVES = "activation.loyalty.create_wolf_tokens_death_garruk_loyalty"
CAP_GOURMAND_FOODS = "continuous.ability.your_turn_artifacts_are_foods"
CAP_GROTHAMA_FIGHT = "continuous.ability.other_creatures_attack_may_fight_source"
CAP_GROTHAMA_LTB = "trigger.ltb.each_player_draws_per_damage_dealt_this_turn"
CAP_FRUGIVORE_ETB = "trigger.etb.food_token_optional_exile_three_repeat"
CAP_FRUGIVORE_PUMP = "activation.cost.sacrifice_x_foods_team_pump_menace"
CAP_KODAMA_ETB = "trigger.etb.other_permanent_non_recursive_hand_deploy"
CAP_FOXGLOVE_ATTACK = "trigger.attack.draw_hand_diff_or_deploy_creature"

GARRUK_WOLVES_DEPS = (
    CAP_GARRUK_WOLVES,
    "token.creation.fixed_definition",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
GOURMAND_FOODS_DEPS = (
    CAP_GOURMAND_FOODS,
    "permanent.class.fixed_lifecycle",
    "continuous.ability.fixed_query_keyword_grant",
)
GROTHAMA_FIGHT_DEPS = (
    CAP_GROTHAMA_FIGHT,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
GROTHAMA_LTB_DEPS = (
    CAP_GROTHAMA_LTB,
    "zone.draw.library_to_hand",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
FRUGIVORE_ETB_DEPS = (
    CAP_FRUGIVORE_ETB,
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
FRUGIVORE_PUMP_DEPS = (
    CAP_FRUGIVORE_PUMP,
    "combat.block.menace",
    "continuous.ability.fixed_query_keyword_grant",
)
KODAMA_ETB_DEPS = (
    CAP_KODAMA_ETB,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
FOXGLOVE_ATTACK_DEPS = (
    CAP_FOXGLOVE_ATTACK,
    "zone.draw.library_to_hand",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

FOOD_ACTIVATED_ABILITY_TEXT = "{2}, {T}, Sacrifice this artifact: You gain 3 life."
GARRUK_WOLF_TRIGGER_TEXT = (
    "When this token dies, put a loyalty counter on each Garruk you control."
)
KODAMA_ORIGIN_MARKER = "kodama_east_tree_ability_id"


# ---------------------------------------------------------------------------
# 1. Garruk, Cursed Huntsman
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GarrukWolfTokenSpec:
    """Definition of one 2/2 black and green Wolf token from Garruk's 0 ability."""

    controller: str
    power: int = 2
    toughness: int = 2
    colors: tuple[str, ...] = ("B", "G")
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Wolf",)
    death_trigger_text: str = GARRUK_WOLF_TRIGGER_TEXT
    is_token: bool = True


def create_garruk_wolf_tokens(controller: str) -> tuple[GarrukWolfTokenSpec, GarrukWolfTokenSpec]:
    """Create the two 2/2 black and green Wolf tokens for Garruk's 0 loyalty ability."""
    if not controller or not isinstance(controller, str):
        raise ValueError("Garruk Wolf token controller must be a non-empty string")
    return (GarrukWolfTokenSpec(controller=controller), GarrukWolfTokenSpec(controller=controller))


def resolve_garruk_wolf_death_trigger(
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """Compute loyalty counters added to surviving Garruk planeswalkers you control.

    Per Scryfall ruling (2019-10-04), if lethal damage is dealt to a Wolf token at the
    same time Garruk's loyalty drops to 0 or less, state-based actions put Garruk into
    the graveyard before the Wolf's triggered ability can resolve, so only surviving
    Garruks receive a loyalty counter.
    """
    grants: dict[str, int] = {}
    for perm in permanents:
        if perm.get("controller") != controller:
            continue
        if perm.get("zone", "battlefield") != "battlefield":
            continue
        if perm.get("loyalty", 1) <= 0:
            continue
        subtypes = {str(s).casefold() for s in perm.get("subtypes", ())}
        types = {str(t).casefold() for t in perm.get("types", ())}
        if "planeswalker" in types and "garruk" in subtypes:
            oid = str(perm["object_id"])
            grants[oid] = grants.get(oid, 0) + 1
    return grants


# ---------------------------------------------------------------------------
# 2. Gourmand's Talent
# ---------------------------------------------------------------------------


def apply_gourmands_talent_food_layer(
    permanent: Mapping[str, Any],
    *,
    talent_controller: str,
    active_player: str,
) -> dict[str, Any]:
    """Apply Gourmand's Talent's level 1 static ability to a permanent.

    During its controller's turn, every artifact they control (including Gourmand's
    Talent itself if it becomes an artifact) gains the Food artifact subtype and
    ``{2}, {T}, Sacrifice this artifact: You gain 3 life.`` while retaining all
    existing types, subtypes, supertypes, and abilities.
    """
    result = dict(permanent)
    types = list(permanent.get("types", ()))
    subtypes = list(permanent.get("subtypes", ()))
    abilities = list(permanent.get("abilities", ()))

    is_artifact = any(str(t).casefold() == "artifact" for t in types)
    if (
        active_player == talent_controller
        and permanent.get("controller") == talent_controller
        and is_artifact
    ):
        if not any(str(s).casefold() == "food" for s in subtypes):
            subtypes.append("Food")
        if FOOD_ACTIVATED_ABILITY_TEXT not in abilities:
            abilities.append(FOOD_ACTIVATED_ABILITY_TEXT)

    result["types"] = tuple(types)
    result["subtypes"] = tuple(subtypes)
    result["abilities"] = tuple(abilities)
    return result


# ---------------------------------------------------------------------------
# 3. Grothama, All-Devouring
# ---------------------------------------------------------------------------


def resolve_grothama_attack_fight(
    *,
    attacker_controller: str,
    attacker_power: int,
    attacker_toughness: int,
    attacker_damage_taken: int,
    grothama_power: int,
    grothama_toughness: int,
    grothama_damage_taken: int,
    grothama_on_battlefield: bool,
    opt_in: bool,
) -> dict[str, Any]:
    """Resolve one creature's optional attack trigger to fight Grothama.

    Per Scryfall rulings (2018-06-08):
    - The attacking creature's controller chooses whether it fights Grothama.
    - Fights happen before blockers are declared.
    - Once Grothama has left the battlefield (been defeated), remaining attackers
      cannot fight it.
    """
    if not opt_in or not grothama_on_battlefield:
        return {
            "fought": False,
            "attacker_damage_dealt": 0,
            "grothama_damage_dealt": 0,
            "attacker_total_damage": attacker_damage_taken,
            "grothama_total_damage": grothama_damage_taken,
            "attacker_dies": False,
            "grothama_dies": not grothama_on_battlefield,
            "damage_source_controller": attacker_controller,
        }
    new_attacker_dmg = attacker_damage_taken + max(0, grothama_power)
    new_grothama_dmg = grothama_damage_taken + max(0, attacker_power)
    return {
        "fought": True,
        "attacker_damage_dealt": max(0, grothama_power),
        "grothama_damage_dealt": max(0, attacker_power),
        "attacker_total_damage": new_attacker_dmg,
        "grothama_total_damage": new_grothama_dmg,
        "attacker_dies": new_attacker_dmg >= attacker_toughness,
        "grothama_dies": new_grothama_dmg >= grothama_toughness,
        "damage_source_controller": attacker_controller,
    }


def compute_grothama_ltb_draws(damage_by_controller_this_turn: Mapping[str, int]) -> dict[str, int]:
    """Return cards drawn per player when Grothama leaves the battlefield.

    Triggers regardless of whether Grothama was fought by attacking creatures
    (e.g. if killed by a Blaze for 10, that spell's controller draws 10).
    """
    return {
        str(player): int(amount)
        for player, amount in damage_by_controller_this_turn.items()
        if int(amount) > 0
    }


# ---------------------------------------------------------------------------
# 4. Insatiable Frugivore
# ---------------------------------------------------------------------------


def resolve_insatiable_frugivore_etb(
    graveyard: Sequence[str],
    exile_choices: Sequence[Sequence[str]],
) -> dict[str, Any]:
    """Resolve Insatiable Frugivore's repeating ETB ability atomically.

    Per Scryfall rulings (2024-07-26):
    - Creates a Food token first.
    - May exile three cards from your graveyard; if you do, repeat this process.
    - Cannot exile three cards if fewer than three remain in your graveyard.
    - Runs atomically during resolution (no actions between repetitions; triggered
      abilities wait until the whole ability finishes resolving).
    """
    remaining = list(graveyard)
    exiled: list[str] = []
    food_tokens = 0
    choices_iter = iter(exile_choices)

    while True:
        food_tokens += 1
        if len(remaining) < 3:
            break
        choice = next(choices_iter, ())
        if not choice:
            break
        if len(choice) != 3 or len(set(choice)) != 3:
            raise ValueError("Insatiable Frugivore requires choosing exactly 3 distinct graveyard cards")
        if any(card_id not in remaining for card_id in choice):
            raise ValueError("Insatiable Frugivore can only exile cards currently in your graveyard")
        for card_id in choice:
            remaining.remove(card_id)
            exiled.append(card_id)

    return {
        "food_tokens_created": food_tokens,
        "exiled_cards": tuple(exiled),
        "remaining_graveyard": tuple(remaining),
    }


def resolve_insatiable_frugivore_pump(
    sacrificed_foods: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve ``{3}{B}, Sacrifice X Foods: Creatures you control get +X/+0 and gain menace``.

    Per Scryfall rulings (2024-07-26, 2024-11-08):
    - X may be 0; creatures still gain menace until end of turn.
    - Any Food artifact (not just Food tokens) may be sacrificed, and each Food
      may only be sacrificed once (no duplicate object IDs).
    """
    seen_ids: set[str] = set()
    for food in sacrificed_foods:
        types = {str(t).casefold() for t in food.get("types", ())}
        subtypes = {str(s).casefold() for s in food.get("subtypes", ())}
        if "artifact" not in types or "food" not in subtypes:
            raise ValueError("Insatiable Frugivore can only sacrifice Food artifacts")
        oid = str(food["object_id"])
        if oid in seen_ids:
            raise ValueError(f"Food artifact {oid!r} cannot be sacrificed multiple times")
        seen_ids.add(oid)
    x_value = len(sacrificed_foods)
    return {
        "x_value": x_value,
        "power_bonus": x_value,
        "toughness_bonus": 0,
        "granted_keyword": "menace",
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# 5. Kodama of the East Tree
# ---------------------------------------------------------------------------


def effective_mana_value_on_stack_or_hand(mana_value: int | None, *, has_x_in_cost: bool = False) -> int:
    """Return effective mana value for Kodama comparisons ({X} counts as 0)."""
    if mana_value is None:
        return 0
    return max(0, int(mana_value))


def kodama_east_tree_can_trigger(
    *,
    entering_permanent_id: str,
    kodama_object_id: str,
    entering_controller: str,
    kodama_controller: str,
    put_by_this_ability_source_id: str | None = None,
) -> bool:
    """Return True if an entering permanent satisfies Kodama's intervening-if trigger."""
    if entering_permanent_id == kodama_object_id:
        return False
    if entering_controller != kodama_controller:
        return False
    if put_by_this_ability_source_id == kodama_object_id:
        return False
    return True


def kodama_east_tree_eligible_hand_cards(
    hand_cards: Iterable[Mapping[str, Any]],
    *,
    triggering_mana_value: int,
) -> tuple[Mapping[str, Any], ...]:
    """Return permanent cards in hand with mana value <= triggering_mana_value ({X} = 0)."""
    permanent_types = {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
    cap = effective_mana_value_on_stack_or_hand(triggering_mana_value)
    eligible: list[Mapping[str, Any]] = []
    for card in hand_cards:
        types = {str(t).casefold() for t in card.get("types", ())}
        if not (types & permanent_types):
            continue
        mv = effective_mana_value_on_stack_or_hand(card.get("mana_value", 0))
        if mv <= cap:
            eligible.append(card)
    return tuple(eligible)


# ---------------------------------------------------------------------------
# 6. Mr. Foxglove
# ---------------------------------------------------------------------------


def resolve_mr_foxglove_attack_trigger(
    *,
    controller_hand_size: int,
    defending_player_hand_size: int,
    put_creature_from_hand: bool = False,
) -> dict[str, Any]:
    """Resolve Mr. Foxglove's attack trigger.

    Per Scryfall ruling (2024-07-26), if defending player's hand minus your hand
    is 0 or less, you draw 0 cards and may put a creature card from your hand onto
    the battlefield.
    """
    diff = int(defending_player_hand_size) - int(controller_hand_size)
    cards_drawn = diff if diff > 0 else 0
    drew_cards = cards_drawn > 0
    return {
        "cards_drawn": cards_drawn,
        "may_deploy_creature": not drew_cards,
        "deployed_creature": bool(not drew_cards and put_creature_from_hand),
    }
