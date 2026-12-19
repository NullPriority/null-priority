"""Typed rules helpers for Stage A ``sa-26`` (6 newest Commander precon cards).

Residual cards wired:
- ``Namor, Atlantean King`` (``front:n3`` residual wired; ``front:n1`` Flying and
  ``front:n2`` noncreature spell Merfolk token trigger preserved):
  Whenever Namor attacks a player who has more life than you, other creatures you
  control attacking that player get +2/+0 until end of turn.
- ``Negative Zone Portal`` (``front:n1`` and ``front:n2`` residuals wired):
  1. ``{2}, {T}``: Exile target card from an opponent's graveyard. If it's a
     creature card, draw a card.
  2. At the beginning of your upkeep, if there are four or more creature cards
     exiled with this artifact, flip a coin. If you lose the flip, sacrifice this
     artifact and return a card exiled with it at random to its owner's hand.
- ``Nova Flame`` (``front:n1`` residual wired):
  Put X +1/+1 counters on target creature you control. It deals damage equal to
  its power to each other creature.
- ``Okoye, Mighty and Adored`` (``front:n2`` residual wired; ``front:n1`` ETB
  monarch trigger preserved):
  At the beginning of combat on your turn, put a +1/+1 counter on target
  creature. Whenever that creature attacks the monarch this turn, it gains
  double strike and trample until end of turn.
- ``Panther Habit`` (``front:n1`` residual wired; ``front:n2`` Equip {2} preserved):
  If equipped creature would be dealt damage, prevent that damage and put that
  many +1/+1 counters on it.
- ``Power Pack`` (``front:n2`` residual wired; ``front:n1`` keyword line preserved):
  Whenever Power Pack deals combat damage to a player, exile target instant or
  sorcery card from your graveyard chosen at random. At the beginning of your
  next upkeep, you may cast that card without paying its mana cost. If that
  spell would be put into your graveyard, exile it instead.

Note: Scryfall ``rulings`` table has 0 rows for all 6 cards in ``candidate287``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Namor, Atlantean King",
    "Negative Zone Portal",
    "Nova Flame",
    "Okoye, Mighty and Adored",
    "Panther Habit",
    "Power Pack",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

NAMOR_ATTACK_CAPABILITY = (
    "trigger.attack_player_more_life.other_attackers_same_player_plus2_0"
)
NEGATIVE_ZONE_EXILE_CAPABILITY = (
    "activated.exile_opponent_graveyard_creature_draw"
)
NEGATIVE_ZONE_UPKEEP_CAPABILITY = (
    "trigger.upkeep.four_exiled_creatures_coin_flip_sac_return_random"
)
NOVA_FLAME_CAPABILITY = (
    "spell.put_x_plus1_counters_then_bite_each_other_creature"
)
OKOYE_COMBAT_CAPABILITY = (
    "trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample"
)
PANTHER_HABIT_CAPABILITY = (
    "static.equipped_creature_prevent_damage_plus1_counters"
)
POWER_PACK_CAPABILITY = (
    "trigger.combat_damage_player.exile_random_gy_spell_cast_next_upkeep_free"
)


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_types(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def _is_creature_card(card: Mapping[str, Any]) -> bool:
    return "creature" in _card_types(card)


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    types = _card_types(card)
    return "instant" in types or "sorcery" in types


# ---------------------------------------------------------------------------
# Namor, Atlantean King
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NamorAttackPumpResult:
    triggered: bool
    buffed_creature_ids: tuple[str, ...]
    power_delta: int
    toughness_delta: int
    duration: str
    reason: str


def resolve_namor_attack_trigger(
    *,
    namor_id: str,
    controller: str,
    defending_player: str,
    life_totals: Mapping[str, int],
    attackers: Sequence[Mapping[str, Any]],
) -> NamorAttackPumpResult:
    """Resolve Namor's attack trigger (CR 508.1, 508.1k, 603.2, 613.1f).

    Checks whether the defending player has strictly more life than ``controller``.
    Only *other* creatures controlled by ``controller`` attacking *that same player*
    receive +2/+0 until end of turn.
    """
    controller_life = life_totals.get(controller)
    defender_life = life_totals.get(defending_player)
    if controller_life is None or defender_life is None:
        return NamorAttackPumpResult(
            triggered=False,
            buffed_creature_ids=(),
            power_delta=0,
            toughness_delta=0,
            duration="",
            reason="missing_life_total",
        )
    if defender_life <= controller_life:
        return NamorAttackPumpResult(
            triggered=False,
            buffed_creature_ids=(),
            power_delta=0,
            toughness_delta=0,
            duration="",
            reason="defender_not_higher_life",
        )
    buffed = tuple(
        str(att["object_id"])
        for att in attackers
        if att.get("controller") == controller
        and att.get("object_id") != namor_id
        and att.get("defending_player") == defending_player
    )
    return NamorAttackPumpResult(
        triggered=True,
        buffed_creature_ids=buffed,
        power_delta=2 if buffed else 0,
        toughness_delta=0,
        duration="end_of_turn" if buffed else "",
        reason="buffed_other_attackers" if buffed else "no_other_matching_attackers",
    )


# ---------------------------------------------------------------------------
# Negative Zone Portal
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NegativeZoneExileResult:
    exiled_card_id: str
    drew_card: bool
    linked_source_id: str


def resolve_negative_zone_exile_ability(
    *,
    source_id: str,
    controller: str,
    target_card: Mapping[str, Any],
) -> NegativeZoneExileResult:
    """Resolve Negative Zone Portal's activated exile ability (CR 602.2, 607.2a, 608.2c)."""
    owner = str(target_card.get("owner") or "")
    if not owner or owner == controller:
        raise ValueError(
            "Negative Zone Portal must target a card in an opponent's graveyard"
        )
    zone = str(target_card.get("zone") or "")
    if zone != "graveyard":
        raise ValueError(
            f"Negative Zone Portal target must be in a graveyard, got {zone!r}"
        )
    card_id = str(target_card.get("object_id") or "")
    if not card_id:
        raise ValueError("Negative Zone Portal target requires non-empty object_id")
    return NegativeZoneExileResult(
        exiled_card_id=card_id,
        drew_card=_is_creature_card(target_card),
        linked_source_id=source_id,
    )


@dataclass(frozen=True, slots=True)
class NegativeZoneUpkeepResult:
    triggered: bool
    coin_flipped: bool
    won_flip: bool | None
    sacrificed_source: bool
    returned_card_id: str | None
    returned_to_owner: str | None
    reason: str


def resolve_negative_zone_upkeep_trigger(
    *,
    exiled_cards: Sequence[Mapping[str, Any]],
    coin_flip_won: bool | None,
    random_index: int = 0,
) -> NegativeZoneUpkeepResult:
    """Resolve Negative Zone Portal's upkeep intervening-if trigger (CR 603.4, 607.2a, 705.1).

    Counts only *creature* cards exiled with this artifact for the four-or-more
    threshold, but when returning a card at random on a lost flip it can select
    *any* card exiled with it.
    """
    creature_count = sum(1 for card in exiled_cards if _is_creature_card(card))
    if creature_count < 4:
        return NegativeZoneUpkeepResult(
            triggered=False,
            coin_flipped=False,
            won_flip=None,
            sacrificed_source=False,
            returned_card_id=None,
            returned_to_owner=None,
            reason="fewer_than_four_exiled_creatures",
        )
    if coin_flip_won is None:
        raise ValueError("coin_flip_won must be provided when upkeep trigger resolves")
    if coin_flip_won:
        return NegativeZoneUpkeepResult(
            triggered=True,
            coin_flipped=True,
            won_flip=True,
            sacrificed_source=False,
            returned_card_id=None,
            returned_to_owner=None,
            reason="won_coin_flip",
        )
    if not exiled_cards:
        return NegativeZoneUpkeepResult(
            triggered=True,
            coin_flipped=True,
            won_flip=False,
            sacrificed_source=True,
            returned_card_id=None,
            returned_to_owner=None,
            reason="lost_coin_flip_no_exiled_cards",
        )
    if not (0 <= random_index < len(exiled_cards)):
        raise ValueError(
            f"random_index {random_index} out of range for {len(exiled_cards)} exiled cards"
        )
    chosen = exiled_cards[random_index]
    return NegativeZoneUpkeepResult(
        triggered=True,
        coin_flipped=True,
        won_flip=False,
        sacrificed_source=True,
        returned_card_id=str(chosen.get("object_id") or ""),
        returned_to_owner=str(chosen.get("owner") or ""),
        reason="lost_coin_flip_sacrificed_and_returned_random",
    )


# ---------------------------------------------------------------------------
# Nova Flame
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NovaFlameResult:
    target_creature_id: str
    counters_added: int
    damage_amount: int
    damaged_creature_ids: tuple[str, ...]


def resolve_nova_flame(
    *,
    controller: str,
    target_creature: Mapping[str, Any],
    x_value: int,
    battlefield_creatures: Sequence[Mapping[str, Any]],
) -> NovaFlameResult:
    """Resolve Nova Flame (CR 107.3a, 122.1a, 608.2c, 608.2h).

    Adds X +1/+1 counters first, then uses the target creature's *updated* power
    (base power + X, clamped at 0) to deal damage to each other creature.
    """
    if x_value < 0:
        raise ValueError(f"Nova Flame X must be non-negative, got {x_value}")
    if target_creature.get("controller") != controller:
        raise ValueError("Nova Flame must target a creature you control")
    target_id = str(target_creature.get("object_id") or "")
    if not target_id:
        raise ValueError("Nova Flame target requires non-empty object_id")
    current_power = int(target_creature.get("power", 0))
    updated_power = current_power + x_value
    damage = max(0, updated_power)
    other_ids = tuple(
        str(c["object_id"])
        for c in battlefield_creatures
        if str(c.get("object_id") or "") != target_id
    )
    return NovaFlameResult(
        target_creature_id=target_id,
        counters_added=x_value,
        damage_amount=damage,
        damaged_creature_ids=other_ids if damage > 0 else (),
    )


# ---------------------------------------------------------------------------
# Okoye, Mighty and Adored
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OkoyeDelayedTriggerSpec:
    target_creature_id: str
    counters_added: int
    expires: str
    granted_keywords: tuple[str, ...]
    duration: str


def build_okoye_combat_trigger(
    *,
    target_creature_id: str,
) -> OkoyeDelayedTriggerSpec:
    """Build Okoye's beginning-of-combat counter placement and delayed trigger spec."""
    if not target_creature_id:
        raise ValueError("Okoye target_creature_id must be non-empty")
    return OkoyeDelayedTriggerSpec(
        target_creature_id=target_creature_id,
        counters_added=1,
        expires="end_of_turn",
        granted_keywords=("double strike", "trample"),
        duration="end_of_turn",
    )


def resolve_okoye_delayed_attack_trigger(
    *,
    spec: OkoyeDelayedTriggerSpec,
    attacking_creature_id: str,
    defending_player: str,
    current_monarch: str | None,
    is_same_turn: bool = True,
) -> tuple[str, ...]:
    """Return granted keywords if the delayed trigger fires (CR 603.7, 702.4, 702.19, 724.1)."""
    if (
        not is_same_turn
        or current_monarch is None
        or attacking_creature_id != spec.target_creature_id
        or defending_player != current_monarch
    ):
        return ()
    return spec.granted_keywords


# ---------------------------------------------------------------------------
# Panther Habit
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PantherHabitPreventionResult:
    prevented_damage: int
    remaining_damage: int
    counters_added: int


def resolve_panther_habit_damage_prevention(
    *,
    damage_amount: int,
    equipped_creature_id: str | None,
    target_creature_id: str,
) -> PantherHabitPreventionResult:
    """Resolve Panther Habit's damage-prevention replacement effect (CR 614.1a, 615.1, 615.6)."""
    if damage_amount <= 0 or equipped_creature_id is None or target_creature_id != equipped_creature_id:
        return PantherHabitPreventionResult(
            prevented_damage=0,
            remaining_damage=max(0, damage_amount),
            counters_added=0,
        )
    return PantherHabitPreventionResult(
        prevented_damage=damage_amount,
        remaining_damage=0,
        counters_added=damage_amount,
    )


# ---------------------------------------------------------------------------
# Power Pack
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PowerPackExileResult:
    exiled_card_id: str | None
    cast_window: str | None
    exile_if_graveyard: bool
    reason: str


def resolve_power_pack_combat_damage_trigger(
    *,
    controller: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
    random_index: int = 0,
) -> PowerPackExileResult:
    """Resolve Power Pack's combat-damage-to-player trigger (CR 510.1a, 603.7, 607.2a).

    Exiles one instant or sorcery card from ``controller``'s graveyard chosen at
    random and creates a delayed trigger allowing a free cast at the beginning
    of the controller's next upkeep with a graveyard-to-exile replacement rider.
    """
    eligible = [
        card
        for card in graveyard_cards
        if card.get("owner") == controller
        and card.get("zone") == "graveyard"
        and _is_instant_or_sorcery(card)
    ]
    if not eligible:
        return PowerPackExileResult(
            exiled_card_id=None,
            cast_window=None,
            exile_if_graveyard=False,
            reason="no_eligible_instant_or_sorcery",
        )
    if not (0 <= random_index < len(eligible)):
        raise ValueError(
            f"random_index {random_index} out of range for {len(eligible)} eligible cards"
        )
    chosen = eligible[random_index]
    return PowerPackExileResult(
        exiled_card_id=str(chosen.get("object_id") or ""),
        cast_window="next_upkeep",
        exile_if_graveyard=True,
        reason="exiled_random_spell_for_next_upkeep",
    )


def resolve_power_pack_spell_destination(
    *,
    cast_via_power_pack: bool,
    intended_zone: str,
) -> str:
    """Redirect a spell cast via Power Pack from graveyard to exile (CR 614.1a, 400.7)."""
    if cast_via_power_pack and intended_zone == "graveyard":
        return "exile"
    return intended_zone
