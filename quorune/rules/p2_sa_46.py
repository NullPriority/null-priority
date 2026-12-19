"""Typed, rulings-faithful helpers for Stage A ``sa-46`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Tazri, Beacon of Unity** (``{4}{W}``, 4/6 Legendary Creature — Human Warrior):
  Already compiled ``exact=True`` by the baseline compiler (party cost reduction +
  activated top-6 reveal). NOT registered in ``p2_wire_sa_46.py`` and left untouched.
- **The Bears of Littjara** (``{1}{G}{U}``, Enchantment — Saga):
  Chapter I (``front:n1``) is already compiled ``exact=True`` by baseline.
  Chapter II: ``Any number of target Shapeshifter creatures you control have base power
  and toughness 4/4.`` (indefinite duration, Layer 7b).
  Chapter III: ``Choose up to one target creature or planeswalker. Each creature with
  power 4 or greater you control deals damage equal to its power to that permanent.``
- **Adaptive Training Post** (``{2}{U}``, Artifact):
  Activated ability (``front:n2``) is already compiled ``exact=True`` by baseline.
  Trigger: ``Whenever you cast an instant or sorcery spell, if this artifact has fewer
  than three charge counters on it, put a charge counter on it.`` (intervening-if CR 603.4).
- **Afterlife from the Loam** (``{5}{B}{B}{B}``, Sorcery):
  ``Delve`` (``front:n1:delve``) is already compiled ``exact=True`` by baseline.
  Spell effect: ``For each player, choose up to one target creature card in that player's
  graveyard. Put those cards onto the battlefield under your control. They're Zombies in
  addition to their other types.``
- **Baldin, Century Herdmaster** (``{4}{W}{W}``, 0/7 Legendary Creature — Human Warrior):
  Static ability (``front:n1``, toughness-as-power combat damage) is already compiled
  ``exact=True`` by baseline.
  Trigger: ``Whenever Baldin attacks, up to one hundred target creatures each get +0/+X
  until end of turn, where X is the number of cards in your hand.``
  (Universes Within alias of ``E. Honda, Sumo Champion`` per 2024-11-08 ruling.)
- **Baral and Kari Zev** (``{1}{U}{R}``, 2/4 Legendary Creature — Human):
  Keywords (``front:n1``, ``First strike, menace``) are already compiled ``exact=True``.
  Trigger: ``Whenever you cast your first instant or sorcery spell each turn, you may
  cast a spell with lesser mana value that shares a card type with it from your hand
  without paying its mana cost. If you don't, create First Mate Ragavan, a legendary 2/1
  red Monkey Pirate creature token. It gains haste until end of turn.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-46"
SCHEMA_VERSION = 1

# Cards wired by p2_wire_sa_46.py (Tazri, Beacon of Unity is already exact and excluded).
FAMILY_CARDS: tuple[str, ...] = (
    "The Bears of Littjara",
    "Adaptive Training Post",
    "Afterlife from the Loam",
    "Baldin, Century Herdmaster",
    "Baral and Kari Zev",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Tazri, Beacon of Unity",)

CAPABILITY_BEARS_CH2 = "saga.bears_of_littjara.chapter_two_base_pt_4_4"
CAPABILITY_BEARS_CH3 = "saga.bears_of_littjara.chapter_three_power_four_bite"
CAPABILITY_ADAPTIVE_TRAINING_POST = (
    "trigger.cast.instant_or_sorcery_intervening_if_charge_counter_cap_three"
)
CAPABILITY_AFTERLIFE_FROM_THE_LOAM = (
    "spell.reanimate.each_player_up_to_one_creature_as_zombie"
)
CAPABILITY_BALDIN_ATTACK = (
    "trigger.attack.up_to_hundred_targets_toughness_pump_hand_size"
)
CAPABILITY_BARAL_AND_KARI_ZEV = (
    "trigger.cast.first_instant_sorcery_free_cast_or_first_mate_ragavan"
)

BALDIN_CANONICAL_ALIAS = "E. Honda, Sumo Champion"
BALDIN_MAX_TARGETS = 100
ADAPTIVE_TRAINING_POST_COUNTER_CAP = 3
BEARS_CH2_BASE_PT = (4, 4)
BEARS_CH3_MIN_POWER = 4


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in raw
        if isinstance(item, str) and item.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    """Split a Magic type line into ``(primary_types, subtypes)`` lowercased sets."""
    text = str(type_line or "")
    if "—" in text:
        left, right = text.split("—", 1)
    elif " - " in text:
        left, right = text.split(" - ", 1)
    else:
        left, right = text, ""
    return _normalize_tokens(left.split()), _normalize_tokens(right.split())


def _is_instant_or_sorcery(card_types: Iterable[str]) -> bool:
    normalized = _normalize_tokens(card_types)
    return bool(normalized & {"instant", "sorcery"})


# ---------------------------------------------------------------------------
# 1. The Bears of Littjara (Chapters II & III)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BasePTEffect:
    """Indefinite Layer 7b base power/toughness setting effect."""

    target_ref: str
    controller: str
    base_power: int
    base_toughness: int
    timestamp: int
    duration: str = "indefinite"
    layer: str = "7b"


@dataclass(frozen=True, slots=True)
class BearsCh2Resolution:
    effects: tuple[BasePTEffect, ...]
    skipped_illegal: tuple[str, ...]


def is_shapeshifter_creature(
    type_line: str,
    *,
    has_changeling: bool = False,
    type_overwritten: bool = False,
) -> bool:
    """Return True if a permanent currently has the Shapeshifter creature subtype.

    Per Scryfall ruling (2021-02-05): if an effect causes a creature with changeling
    to become a new creature type, it is only that new creature type (changeling's
    type-adding CDA is overwritten in Layer 4).
    """
    primary, subtypes = _split_type_line(type_line)
    if "creature" not in primary:
        return False
    if "shapeshifter" in subtypes:
        return True
    return has_changeling and not type_overwritten


def resolve_bears_ch2_base_pt(
    targets: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    timestamp: int,
) -> BearsCh2Resolution:
    """Resolve Chapter II: any number of target Shapeshifter creatures you control
    have base power and toughness 4/4 indefinitely.
    """
    effects: list[BasePTEffect] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for target in targets:
        ref = str(target.get("ref") or "")
        if not ref or ref in seen:
            continue
        seen.add(ref)
        legal = (
            target.get("zone", "battlefield") == "battlefield"
            and target.get("controller") == controller
            and is_shapeshifter_creature(
                str(target.get("type_line") or ""),
                has_changeling=bool(target.get("has_changeling", False)),
                type_overwritten=bool(target.get("type_overwritten", False)),
            )
        )
        if not legal:
            skipped.append(ref)
            continue
        effects.append(
            BasePTEffect(
                target_ref=ref,
                controller=controller,
                base_power=BEARS_CH2_BASE_PT[0],
                base_toughness=BEARS_CH2_BASE_PT[1],
                timestamp=timestamp,
                duration="indefinite",
                layer="7b",
            )
        )
    return BearsCh2Resolution(effects=tuple(effects), skipped_illegal=tuple(skipped))


def compute_effective_pt(
    printed_pt: tuple[int, int],
    base_pt_effects: Sequence[BasePTEffect],
    *,
    modifiers_pt: tuple[int, int] = (0, 0),
    plus_one_counters: int = 0,
    minus_one_counters: int = 0,
) -> tuple[int, int]:
    """Compute effective P/T following Layer 7b (latest timestamp wins) then 7c.

    Per Scryfall rulings (2021-02-05):
    - Chapter II overwrites earlier base P/T setting effects; later ones override it.
    - Modifiers and counters apply after base P/T is set regardless of timestamp.
    """
    power, toughness = printed_pt
    if base_pt_effects:
        latest = max(base_pt_effects, key=lambda eff: eff.timestamp)
        power, toughness = latest.base_power, latest.base_toughness
    delta = plus_one_counters - minus_one_counters
    return (power + modifiers_pt[0] + delta, toughness + modifiers_pt[1] + delta)


@dataclass(frozen=True, slots=True)
class BiteDamageEvent:
    source_ref: str
    target_ref: str
    amount: int


@dataclass(frozen=True, slots=True)
class BearsCh3Resolution:
    target_ref: str | None
    fizzled: bool
    damage_events: tuple[BiteDamageEvent, ...]


def resolve_bears_ch3_bite(
    target: Mapping[str, Any] | None,
    controlled_creatures: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> BearsCh3Resolution:
    """Resolve Chapter III: up to one target creature or planeswalker. Each creature
    with power 4 or greater you control deals damage equal to its power to that permanent.
    """
    if target is None:
        return BearsCh3Resolution(target_ref=None, fizzled=False, damage_events=())
    ref = str(target.get("ref") or "")
    primary, _ = _split_type_line(str(target.get("type_line") or ""))
    legal = (
        bool(ref)
        and target.get("zone", "battlefield") == "battlefield"
        and bool(primary & {"creature", "planeswalker"})
    )
    if not legal:
        return BearsCh3Resolution(target_ref=ref or None, fizzled=True, damage_events=())

    events: list[BiteDamageEvent] = []
    for creature in controlled_creatures:
        if creature.get("zone", "battlefield") != "battlefield":
            continue
        if creature.get("controller") != controller:
            continue
        power = int(creature.get("power", 0))
        if power >= BEARS_CH3_MIN_POWER:
            events.append(
                BiteDamageEvent(
                    source_ref=str(creature["ref"]),
                    target_ref=ref,
                    amount=power,
                )
            )
    return BearsCh3Resolution(target_ref=ref, fizzled=False, damage_events=tuple(events))


# ---------------------------------------------------------------------------
# 2. Adaptive Training Post
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdaptiveTrainingPostResolution:
    added_counter: bool
    new_charge_counters: int
    reason: str


def should_trigger_adaptive_training_post(
    spell_types: Iterable[str],
    current_charge_counters: int,
) -> bool:
    """Check intervening-if trigger condition (CR 603.4) at cast time."""
    if isinstance(current_charge_counters, bool) or not isinstance(current_charge_counters, int):
        raise GameRuleError("charge counter count must be an int")
    if current_charge_counters < 0:
        raise GameRuleError("charge counter count cannot be negative")
    return _is_instant_or_sorcery(spell_types) and (
        current_charge_counters < ADAPTIVE_TRAINING_POST_COUNTER_CAP
    )


def resolve_adaptive_training_post_trigger(
    current_charge_counters: int,
    *,
    source_on_battlefield: bool = True,
) -> AdaptiveTrainingPostResolution:
    """Re-check intervening-if (CR 603.4) on resolution and add a charge counter if < 3."""
    if isinstance(current_charge_counters, bool) or not isinstance(current_charge_counters, int):
        raise GameRuleError("charge counter count must be an int")
    if current_charge_counters < 0:
        raise GameRuleError("charge counter count cannot be negative")
    if not source_on_battlefield:
        return AdaptiveTrainingPostResolution(
            added_counter=False,
            new_charge_counters=current_charge_counters,
            reason="source_left_battlefield",
        )
    if current_charge_counters >= ADAPTIVE_TRAINING_POST_COUNTER_CAP:
        return AdaptiveTrainingPostResolution(
            added_counter=False,
            new_charge_counters=current_charge_counters,
            reason="intervening_if_failed_at_resolution",
        )
    return AdaptiveTrainingPostResolution(
        added_counter=True,
        new_charge_counters=current_charge_counters + 1,
        reason="charge_counter_added",
    )


# ---------------------------------------------------------------------------
# 3. Afterlife from the Loam
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReanimatedZombieEntry:
    card_ref: str
    previous_owner_graveyard: str
    controller: str
    added_subtype: str = "Zombie"


@dataclass(frozen=True, slots=True)
class AfterlifeFromTheLoamResolution:
    reanimated: tuple[ReanimatedZombieEntry, ...]
    skipped_illegal: tuple[str, ...]


def resolve_afterlife_from_the_loam(
    *,
    controller: str,
    players: Sequence[str],
    chosen_targets_by_player: Mapping[str, Mapping[str, Any] | None],
) -> AfterlifeFromTheLoamResolution:
    """Resolve Afterlife from the Loam: for each player, up to one target creature
    card in that player's graveyard enters under ``controller``'s control as a Zombie
    in addition to its other types.
    """
    player_set = set(players)
    for owner in chosen_targets_by_player:
        if owner not in player_set:
            raise GameRuleError(f"Unknown player seat {owner!r} for Afterlife from the Loam")

    reanimated: list[ReanimatedZombieEntry] = []
    skipped: list[str] = []
    for player in players:
        target = chosen_targets_by_player.get(player)
        if target is None:
            continue
        ref = str(target.get("ref") or "")
        primary, _ = _split_type_line(str(target.get("type_line") or ""))
        legal = (
            bool(ref)
            and target.get("zone") == "graveyard"
            and target.get("owner") == player
            and "creature" in primary
        )
        if not legal:
            skipped.append(ref)
            continue
        reanimated.append(
            ReanimatedZombieEntry(
                card_ref=ref,
                previous_owner_graveyard=player,
                controller=controller,
                added_subtype="Zombie",
            )
        )
    return AfterlifeFromTheLoamResolution(
        reanimated=tuple(reanimated),
        skipped_illegal=tuple(skipped),
    )


# ---------------------------------------------------------------------------
# 4. Baldin, Century Herdmaster
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BaldinPumpEffect:
    target_ref: str
    power_delta: int
    toughness_delta: int
    duration: str = "end_of_turn"


@dataclass(frozen=True, slots=True)
class BaldinAttackResolution:
    hand_size: int
    pumps: tuple[BaldinPumpEffect, ...]
    skipped_illegal: tuple[str, ...]


def baldin_effective_name(card_name: str) -> str:
    """Per Scryfall ruling (2024-11-08): Baldin, Century Herdmaster has the same name
    as E. Honda, Sumo Champion for all rules, abilities, and effects.
    """
    if card_name == "Baldin, Century Herdmaster":
        return BALDIN_CANONICAL_ALIAS
    return card_name


def resolve_baldin_attack_trigger(
    targets: Sequence[Mapping[str, Any]],
    *,
    hand_size: int,
) -> BaldinAttackResolution:
    """Resolve Baldin's attack trigger: up to 100 target creatures each get +0/+X
    until end of turn, where X is the number of cards in your hand.
    """
    if isinstance(hand_size, bool) or not isinstance(hand_size, int) or hand_size < 0:
        raise GameRuleError("hand_size must be a non-negative integer")
    if len(targets) > BALDIN_MAX_TARGETS:
        raise GameRuleError(
            f"Baldin can target at most {BALDIN_MAX_TARGETS} creatures, got {len(targets)}"
        )

    pumps: list[BaldinPumpEffect] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for target in targets:
        ref = str(target.get("ref") or "")
        if not ref:
            continue
        if ref in seen:
            raise GameRuleError(f"Duplicate target {ref!r} for Baldin attack trigger")
        seen.add(ref)
        primary, _ = _split_type_line(str(target.get("type_line") or ""))
        if target.get("zone", "battlefield") != "battlefield" or "creature" not in primary:
            skipped.append(ref)
            continue
        pumps.append(
            BaldinPumpEffect(
                target_ref=ref,
                power_delta=0,
                toughness_delta=hand_size,
                duration="end_of_turn",
            )
        )
    return BaldinAttackResolution(
        hand_size=hand_size,
        pumps=tuple(pumps),
        skipped_illegal=tuple(skipped),
    )


# ---------------------------------------------------------------------------
# 5. Baral and Kari Zev
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FirstMateRagavanToken:
    name: str = "First Mate Ragavan"
    legendary: bool = True
    power: int = 2
    toughness: int = 1
    colors: tuple[str, ...] = ("R",)
    subtypes: tuple[str, ...] = ("Monkey", "Pirate")
    types: tuple[str, ...] = ("Creature",)
    temporary_keywords: tuple[str, ...] = ("haste",)
    temporary_keyword_duration: str = "end_of_turn"


@dataclass(frozen=True, slots=True)
class BaralAndKariZevResolution:
    cast_free_spell_ref: str | None
    chosen_x: int | None
    ignores_card_type_timing: bool
    token_created: FirstMateRagavanToken | None


def should_trigger_baral_and_kari_zev(
    spell_types: Iterable[str],
    *,
    prior_instant_or_sorcery_casts_this_turn: int,
) -> bool:
    """Return True only for the controller's first instant or sorcery spell this turn.

    Per Scryfall ruling (2023-04-14): Baral and Kari Zev counts any instant or sorcery
    spell cast earlier in the turn even if it wasn't on the battlefield at the time.
    """
    if (
        isinstance(prior_instant_or_sorcery_casts_this_turn, bool)
        or not isinstance(prior_instant_or_sorcery_casts_this_turn, int)
        or prior_instant_or_sorcery_casts_this_turn < 0
    ):
        raise GameRuleError("prior_instant_or_sorcery_casts_this_turn must be a non-negative int")
    return _is_instant_or_sorcery(spell_types) and prior_instant_or_sorcery_casts_this_turn == 0


def resolve_baral_and_kari_zev_trigger(
    *,
    trigger_spell_types: Iterable[str],
    trigger_spell_mv: int,
    chosen_hand_card: Mapping[str, Any] | None = None,
    chosen_x: int = 0,
    using_alternative_cost: bool = False,
) -> BaralAndKariZevResolution:
    """Resolve Baral and Kari Zev's triggered ability.

    Per Scryfall rulings (2023-04-14):
    - If casting a spell from hand without paying its mana cost, card-type timing
      restrictions are ignored and it resolves before the triggering spell.
    - Alternative costs cannot be chosen; if the spell has ``{X}``, ``X`` must be 0.
    - If the player doesn't cast a spell this way, create First Mate Ragavan (legendary
      2/1 red Monkey Pirate token) and it gains haste until end of turn.
    """
    if isinstance(trigger_spell_mv, bool) or not isinstance(trigger_spell_mv, int) or trigger_spell_mv < 0:
        raise GameRuleError("trigger_spell_mv must be a non-negative int")
    if chosen_hand_card is None:
        return BaralAndKariZevResolution(
            cast_free_spell_ref=None,
            chosen_x=None,
            ignores_card_type_timing=False,
            token_created=FirstMateRagavanToken(),
        )
    if using_alternative_cost:
        raise GameRuleError(
            "Cannot choose an alternative cost when casting without paying mana cost"
        )
    if chosen_hand_card.get("zone") != "hand":
        raise GameRuleError("Baral and Kari Zev can only cast a spell from your hand")
    card_mv = int(chosen_hand_card.get("mana_value", 0))
    if card_mv >= trigger_spell_mv:
        raise GameRuleError(
            f"Chosen spell mana value ({card_mv}) must be less than triggering spell ({trigger_spell_mv})"
        )
    trig_types = _normalize_tokens(trigger_spell_types)
    card_primary, _ = _split_type_line(str(chosen_hand_card.get("type_line") or ""))
    if not (trig_types & card_primary):
        raise GameRuleError(
            "Chosen spell must share at least one card type with the triggering spell"
        )
    if bool(chosen_hand_card.get("has_x_in_mana_cost", False)) and chosen_x != 0:
        raise GameRuleError("X must be 0 when casting a spell without paying its mana cost")
    return BaralAndKariZevResolution(
        cast_free_spell_ref=str(chosen_hand_card.get("ref") or ""),
        chosen_x=chosen_x if bool(chosen_hand_card.get("has_x_in_mana_cost", False)) else None,
        ignores_card_type_timing=True,
        token_created=None,
    )


__all__ = [
    "ADAPTIVE_TRAINING_POST_COUNTER_CAP",
    "ALREADY_EXACT_CARDS",
    "AdaptiveTrainingPostResolution",
    "AfterlifeFromTheLoamResolution",
    "BALDIN_CANONICAL_ALIAS",
    "BALDIN_MAX_TARGETS",
    "BEARS_CH2_BASE_PT",
    "BEARS_CH3_MIN_POWER",
    "BaldinAttackResolution",
    "BaldinPumpEffect",
    "BaralAndKariZevResolution",
    "BasePTEffect",
    "BearsCh2Resolution",
    "BearsCh3Resolution",
    "BiteDamageEvent",
    "CAPABILITY_ADAPTIVE_TRAINING_POST",
    "CAPABILITY_AFTERLIFE_FROM_THE_LOAM",
    "CAPABILITY_BALDIN_ATTACK",
    "CAPABILITY_BARAL_AND_KARI_ZEV",
    "CAPABILITY_BEARS_CH2",
    "CAPABILITY_BEARS_CH3",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FirstMateRagavanToken",
    "ReanimatedZombieEntry",
    "SCHEMA_VERSION",
    "baldin_effective_name",
    "compute_effective_pt",
    "is_shapeshifter_creature",
    "resolve_adaptive_training_post_trigger",
    "resolve_afterlife_from_the_loam",
    "resolve_baldin_attack_trigger",
    "resolve_baral_and_kari_zev_trigger",
    "resolve_bears_ch2_base_pt",
    "resolve_bears_ch3_bite",
    "should_trigger_adaptive_training_post",
    "should_trigger_baral_and_kari_zev",
]
