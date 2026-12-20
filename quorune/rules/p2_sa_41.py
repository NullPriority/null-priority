"""Typed rules helpers for Stage A ``sa-41`` (6 newest Commander precon cards).

Residual cards wired:
- ``Cream of the Crop``:
  Triggered ability: whenever a creature you control enters, you may look at the top X cards of
  your library, where X is that creature's power (using last known information if it has left the
  battlefield). If you do, put one on top and the rest on the bottom in any order.
  - Power <= 0: no effect (empty look).
  - Power == 1: look at the top card and leave it on top.
- ``Eventide's Shadow``:
  Sorcery: remove any number of counters from among permanents on the battlefield (controlled by
  any player), then draw cards and lose life equal to the number of counters removed this way.
- ``Ferrafor, Young Yew`` (``front:n1`` only; ``front:n2`` counter-doubling already exact):
  ETB trigger: create a number of 1/1 green Saproling creature tokens equal to the number of
  counters among creatures target player controls, evaluated on resolution.
- ``Haunting Voyage`` (``front:n1`` only; ``front:n2`` Foretell already exact):
  Sorcery: choose an existing creature type on resolution (no targets); return up to two creature
  cards of that type from your graveyard to the battlefield, or all of them if this spell was
  foretold.
- ``Hoarder's Greed``:
  Sorcery: lose 2 life and draw two cards, then clash with an opponent. If you win, repeat
  automatically until you don't win the clash (no optional stop).
- ``Incremental Blight``:
  Sorcery: put one -1/-1 counter on target creature, two on another target creature, and three
  on a third target creature. Must target three distinct creatures to be cast.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Cream of the Crop",
    "Eventide's Shadow",
    "Ferrafor, Young Yew",
    "Haunting Voyage",
    "Hoarder's Greed",
    "Incremental Blight",
)

ALREADY_EXACT_NODES: tuple[tuple[str, str, str], ...] = (
    ("Ferrafor, Young Yew", "front:n2", "all-kind-counter-doubling-v1"),
    ("Haunting Voyage", "front:n2", "fixed-public-cast-lifecycle-v1"),
)

CREAM_OF_THE_CROP_CAPABILITY = (
    "trigger.creature_enter.look_top_power_one_top_rest_bottom"
)
EVENTIDES_SHADOW_CAPABILITY = (
    "spell.remove_any_counters_battlefield_draw_lose_life"
)
FERRAFOR_ETB_CAPABILITY = (
    "trigger.etb_self.create_saprolings_target_player_creature_counters"
)
HAUNTING_VOYAGE_CAPABILITY = (
    "spell.choose_creature_type_return_two_or_all_if_foretold"
)
HOARDERS_GREED_CAPABILITY = (
    "spell.lose_life_draw_clash_repeat_on_win"
)
INCREMENTAL_BLIGHT_CAPABILITY = (
    "spell.three_distinct_creatures_one_two_three_minus_counters"
)

_NON_CREATURE_SUBTYPE_EXAMPLES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
        "basic",
        "legendary",
        "ongoing",
        "snow",
        "world",
        "aura",
        "equipment",
        "saga",
        "vehicle",
        "forest",
        "island",
        "mountain",
        "plains",
        "swamp",
        "treasure",
        "food",
        "clue",
    }
)


# ---------------------------------------------------------------------------
# Cream of the Crop
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CreamOfTheCropResult:
    performed: bool
    look_count: int
    looked_cards: tuple[str, ...]
    kept_on_top: str | None
    put_on_bottom: tuple[str, ...]
    used_lki: bool
    reason: str


def resolve_cream_of_the_crop_trigger(
    *,
    library_top_to_bottom: Sequence[str],
    creature_power: int | None,
    creature_on_battlefield: bool = True,
    last_known_power: int | None = None,
    accept_optional: bool = True,
    chosen_top_card: str | None = None,
    bottom_order: Sequence[str] | None = None,
) -> CreamOfTheCropResult:
    """Resolve Cream of the Crop's ETB look-at-top-X trigger (CR 107.3a, 401.2, 608.2h).

    Rulings:
    - Power is checked on resolution; if the creature left the battlefield, use LKI.
    - Power <= 0 has no effect.
    - Power == 1 looks at the top card and must leave it on top.
    """
    if not accept_optional:
        return CreamOfTheCropResult(
            performed=False,
            look_count=0,
            looked_cards=(),
            kept_on_top=None,
            put_on_bottom=(),
            used_lki=not creature_on_battlefield,
            reason="declined_optional",
        )

    used_lki = not creature_on_battlefield
    resolved_power = creature_power if creature_on_battlefield else last_known_power
    if resolved_power is None:
        raise ValueError("Resolved power (or LKI power) is required for Cream of the Crop")
    if resolved_power <= 0:
        return CreamOfTheCropResult(
            performed=False,
            look_count=0,
            looked_cards=(),
            kept_on_top=None,
            put_on_bottom=(),
            used_lki=used_lki,
            reason="zero_or_negative_power_no_effect",
        )

    looked = tuple(library_top_to_bottom[:resolved_power])
    if not looked:
        return CreamOfTheCropResult(
            performed=False,
            look_count=0,
            looked_cards=(),
            kept_on_top=None,
            put_on_bottom=(),
            used_lki=used_lki,
            reason="empty_library",
        )

    if len(looked) == 1:
        return CreamOfTheCropResult(
            performed=True,
            look_count=1,
            looked_cards=looked,
            kept_on_top=looked[0],
            put_on_bottom=(),
            used_lki=used_lki,
            reason="single_card_stays_on_top",
        )

    top_card = chosen_top_card if chosen_top_card is not None else looked[0]
    if top_card not in looked:
        raise ValueError(f"Chosen top card {top_card!r} must be among looked cards {looked!r}")

    remaining = list(looked)
    remaining.remove(top_card)
    if bottom_order is None:
        bottom = tuple(remaining)
    else:
        if sorted(bottom_order) != sorted(remaining):
            raise ValueError(
                f"bottom_order {tuple(bottom_order)!r} must be a permutation of {tuple(remaining)!r}"
            )
        bottom = tuple(bottom_order)

    return CreamOfTheCropResult(
        performed=True,
        look_count=len(looked),
        looked_cards=looked,
        kept_on_top=top_card,
        put_on_bottom=bottom,
        used_lki=used_lki,
        reason="reordered_top_and_bottom",
    )


# ---------------------------------------------------------------------------
# Eventide's Shadow
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CounterRemovalChoice:
    permanent_id: str
    controller: str
    counter_kind: str
    count: int


@dataclass(frozen=True, slots=True)
class EventidesShadowResult:
    removed_total: int
    cards_drawn: int
    life_lost: int
    updated_counters: dict[str, dict[str, int]]


def resolve_eventides_shadow(
    *,
    permanents_counters: Mapping[str, Mapping[str, int]],
    permanent_controllers: Mapping[str, str],
    removals: Sequence[CounterRemovalChoice],
) -> EventidesShadowResult:
    """Resolve Eventide's Shadow (CR 121.1, 122.1, 608.2c).

    Ruling (2025-11-17): May remove counters from permanents controlled by ANY player,
    not just permanents the spell's controller controls.
    """
    updated: dict[str, dict[str, int]] = {
        perm_id: dict(counts) for perm_id, counts in permanents_counters.items()
    }
    total_removed = 0
    for choice in removals:
        if choice.count < 0:
            raise ValueError(f"Counter removal count must be non-negative, got {choice.count}")
        if choice.count == 0:
            continue
        if choice.permanent_id not in updated:
            raise ValueError(f"Unknown permanent_id {choice.permanent_id!r}")
        expected_controller = permanent_controllers.get(choice.permanent_id)
        if expected_controller is not None and expected_controller != choice.controller:
            raise ValueError(
                f"Controller mismatch for {choice.permanent_id!r}: "
                f"expected {expected_controller!r}, got {choice.controller!r}"
            )
        available = updated[choice.permanent_id].get(choice.counter_kind, 0)
        if choice.count > available:
            raise ValueError(
                f"Cannot remove {choice.count} {choice.counter_kind!r} counters from "
                f"{choice.permanent_id!r}; only {available} present"
            )
        new_count = available - choice.count
        if new_count == 0:
            updated[choice.permanent_id].pop(choice.counter_kind, None)
        else:
            updated[choice.permanent_id][choice.counter_kind] = new_count
        total_removed += choice.count

    return EventidesShadowResult(
        removed_total=total_removed,
        cards_drawn=total_removed,
        life_lost=total_removed,
        updated_counters=updated,
    )


# ---------------------------------------------------------------------------
# Ferrafor, Young Yew (front:n1 ETB trigger)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FerraforEtbResult:
    target_player: str
    total_counters: int
    tokens_created: int
    token_spec: dict[str, Any]


def resolve_ferrafor_etb_trigger(
    *,
    target_player: str,
    creatures_by_controller: Mapping[str, Sequence[Mapping[str, int]]],
) -> FerraforEtbResult:
    """Resolve Ferrafor, Young Yew's ETB Saproling-token trigger (CR 111.1, 122.1, 608.2c).

    Ruling (2025-11-17): Count counters among creatures the target player controls
    as this ability resolves.
    """
    if not target_player or not isinstance(target_player, str):
        raise ValueError("target_player must be a non-empty string")
    creatures = creatures_by_controller.get(target_player, ())
    total = 0
    for counter_map in creatures:
        for count in counter_map.values():
            if count < 0:
                raise ValueError(f"Negative counter count {count} is invalid")
            total += count
    return FerraforEtbResult(
        target_player=target_player,
        total_counters=total,
        tokens_created=total,
        token_spec={
            "name": "Saproling",
            "power": 1,
            "toughness": 1,
            "colors": ("G",),
            "types": ("Creature",),
            "subtypes": ("Saproling",),
        },
    )


# ---------------------------------------------------------------------------
# Haunting Voyage (front:n1 spell effect)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HauntingVoyageResult:
    chosen_creature_type: str
    returned_cards: tuple[str, ...]
    was_foretold: bool
    reason: str


def resolve_haunting_voyage(
    *,
    chosen_creature_type: str,
    valid_creature_types: Iterable[str],
    graveyard_cards: Sequence[Mapping[str, Any]],
    was_foretold: bool = False,
    chosen_card_ids: Sequence[str] | None = None,
) -> HauntingVoyageResult:
    """Resolve Haunting Voyage (CR 205.3m, 608.2c, 702.143).

    Rulings (2021-02-05):
    - Must choose an existing creature type; cannot choose card types, supertypes,
      or noncreature subtypes.
    - Does not target any creature cards; choose type on resolution, then return up to
      two matching creature cards (or all matching creature cards if foretold).
    """
    cleaned = chosen_creature_type.strip()
    if not cleaned:
        raise ValueError("Haunting Voyage requires a non-empty creature type choice")
    cf = cleaned.casefold()
    valid_norm = {t.strip().casefold(): t.strip() for t in valid_creature_types if t.strip()}
    if cf in _NON_CREATURE_SUBTYPE_EXAMPLES or cf not in valid_norm:
        raise ValueError(
            f"{chosen_creature_type!r} is not a valid existing creature type"
        )
    canonical_type = valid_norm[cf]

    matching_ids: list[str] = []
    for card in graveyard_cards:
        types = {str(t).strip().casefold() for t in card.get("card_types", ())}
        subtypes = {str(s).strip().casefold() for s in card.get("subtypes", ())}
        if "creature" in types and cf in subtypes:
            matching_ids.append(str(card["card_id"]))

    if was_foretold:
        return HauntingVoyageResult(
            chosen_creature_type=canonical_type,
            returned_cards=tuple(matching_ids),
            was_foretold=True,
            reason="foretold_returned_all",
        )

    if chosen_card_ids is None:
        return HauntingVoyageResult(
            chosen_creature_type=canonical_type,
            returned_cards=tuple(matching_ids[:2]),
            was_foretold=False,
            reason="returned_up_to_two",
        )

    if len(chosen_card_ids) > 2:
        raise ValueError(
            f"Non-foretold Haunting Voyage returns at most 2 creature cards, got {len(chosen_card_ids)}"
        )
    if len(set(chosen_card_ids)) != len(chosen_card_ids):
        raise ValueError("Cannot return the same graveyard card twice")
    matching_set = set(matching_ids)
    for cid in chosen_card_ids:
        if cid not in matching_set:
            raise ValueError(
                f"Card {cid!r} is not a creature card of type {canonical_type!r} in graveyard"
            )
    return HauntingVoyageResult(
        chosen_creature_type=canonical_type,
        returned_cards=tuple(chosen_card_ids),
        was_foretold=False,
        reason="returned_up_to_two",
    )


# ---------------------------------------------------------------------------
# Hoarder's Greed
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ClashRound:
    controller_card_mv: int
    opponent_card_mv: int
    controller_won: bool


@dataclass(frozen=True, slots=True)
class HoardersGreedResult:
    iterations: int
    total_life_lost: int
    total_cards_drawn: int
    rounds: tuple[ClashRound, ...]


def resolve_hoarders_greed(
    *,
    clash_pairs_mv: Sequence[tuple[int, int]],
) -> HoardersGreedResult:
    """Resolve Hoarder's Greed (CR 121.1, 608.2c, 701.30a-d).

    Ruling (2007-10-01): Repeats automatically until its controller doesn't win the clash.
    There is no optional way to stop the loop. A player wins a clash only if their card
    has a strictly greater mana value (ties are NOT wins).
    """
    if not clash_pairs_mv:
        raise ValueError("At least one clash outcome pair (controller_mv, opponent_mv) is required")
    rounds: list[ClashRound] = []
    for ctrl_mv, opp_mv in clash_pairs_mv:
        won = ctrl_mv > opp_mv
        rounds.append(
            ClashRound(
                controller_card_mv=ctrl_mv,
                opponent_card_mv=opp_mv,
                controller_won=won,
            )
        )
        if not won:
            break
    iterations = len(rounds)
    return HoardersGreedResult(
        iterations=iterations,
        total_life_lost=2 * iterations,
        total_cards_drawn=2 * iterations,
        rounds=tuple(rounds),
    )


# ---------------------------------------------------------------------------
# Incremental Blight
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IncrementalBlightResult:
    allocations: tuple[tuple[str, int], ...]
    total_counters: int


def resolve_incremental_blight(
    *,
    target_creatures: Sequence[str],
    legal_creatures: Iterable[str],
) -> IncrementalBlightResult:
    """Resolve Incremental Blight (CR 115.1, 115.3, 122.1a, 601.2c, 704.5f).

    Ruling (2008-05-01): You must target three different creatures. If you can't,
    you can't cast Incremental Blight.
    """
    legal_set = set(legal_creatures)
    if len(legal_set) < 3:
        raise ValueError(
            "Incremental Blight cannot be cast: fewer than three legal creature targets"
        )
    if len(target_creatures) != 3:
        raise ValueError(
            f"Incremental Blight requires exactly 3 target creatures, got {len(target_creatures)}"
        )
    if len(set(target_creatures)) != 3:
        raise ValueError("Incremental Blight must target three different creatures")
    for tid in target_creatures:
        if tid not in legal_set:
            raise ValueError(f"Target {tid!r} is not a legal creature on the battlefield")
    allocations = (
        (target_creatures[0], 1),
        (target_creatures[1], 2),
        (target_creatures[2], 3),
    )
    return IncrementalBlightResult(
        allocations=allocations,
        total_counters=6,
    )
