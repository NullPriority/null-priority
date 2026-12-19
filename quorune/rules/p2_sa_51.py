"""Typed rules helpers for Stage A ``sa-51`` (6 newest Commander precon cards).

Residual cards wired (5):
- ``Transforming Flourish``:
  Spell effect (``front:n2``): destroy target artifact or creature you don't control;
  if destroyed this way, its controller exiles from top of library until a nonland
  card is exiled, then may cast it without paying its mana cost.
  (``front:n1`` Demonstrate is already exact and preserved.)
- ``Velomachus Lorehold``:
  Attack trigger (``front:n2``): look at top 7 cards of library; may cast an instant
  or sorcery spell with mana value <= Velomachus Lorehold's power without paying its
  mana cost; put the rest on the bottom in a random order.
  (``front:n1`` Flying, vigilance, haste is already exact and preserved.)
- ``Voracious Bibliophile``:
  Cast trigger (``front:n2``): whenever you cast a spell with one or more targets,
  draw that many cards.
  (``front:n1`` Flying, vigilance is already exact and preserved.)
- ``Welcome the Dead``:
  Spell effect (``front:n1``): draw two cards, then discard a card and lose 2 life;
  create X tapped 2/2 black Zombie Druid creature tokens, where X is the number of
  cards put into your graveyard from your hand or library this turn.
  (``front:n2`` Flashback {5}{B} is already exact and preserved.)
- ``Aetherflux Conduit``:
  1. Cast trigger (``front:n1``): whenever you cast a spell, get {E} equal to the
     amount of mana spent to cast that spell.
  2. Activated ability (``front:n2``): {T}, Pay fifty {E}: draw seven cards; you may
     cast any number of spells from your hand without paying their mana costs.

Already-``exact`` card (left untouched, no handler registered):
- ``Commence the Endgame``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Transforming Flourish",
    "Velomachus Lorehold",
    "Voracious Bibliophile",
    "Welcome the Dead",
    "Aetherflux Conduit",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Commence the Endgame",)

TRANSFORMING_FLOURISH_CAPABILITY = (
    "spell.destroy_opponent_permanent.controller_exile_until_nonland_free_cast"
)
VELOMACHUS_CAPABILITY = (
    "trigger.attack.look_seven_free_cast_instant_or_sorcery_mv_le_power"
)
VORACIOUS_BIBLIOPHILE_CAPABILITY = "trigger.spell_cast.targets_count_draw"
WELCOME_THE_DEAD_CAPABILITY = (
    "spell.draw_discard_lose_life.zombie_druid_tokens_from_hand_or_library_gy"
)
AETHERFLUX_CAST_ENERGY_CAPABILITY = (
    "trigger.spell_cast.gain_energy_equal_mana_spent"
)
AETHERFLUX_ACTIVATE_CAPABILITY = (
    "activation.tap_pay_fifty_energy.draw_seven_free_cast_hand"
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


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    raw_types = card.get("card_types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        return _normalize_types(raw_types)
    parsed_types, _ = _split_type_line(str(card.get("type_line") or ""))
    return parsed_types


# ---------------------------------------------------------------------------
# Transforming Flourish
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransformingFlourishResult:
    destroyed: bool
    exiled_cards: tuple[dict[str, Any], ...]
    discovered_nonland: dict[str, Any] | None
    cast_free: bool
    forced_x_value: int | None
    alternative_cost_allowed: bool
    additional_costs_allowed: bool
    reason: str


def resolve_transforming_flourish_effect(
    *,
    caster: str,
    target: Mapping[str, Any] | None,
    target_controller_library: Sequence[Mapping[str, Any]] = (),
    destroyed_this_way: bool = True,
    cast_exiled_card: bool = False,
    chosen_alternative_cost: bool = False,
    has_x_in_mana_cost: bool = False,
) -> TransformingFlourishResult:
    """Resolve Transforming Flourish's spell effect (CR 701.7, 118.9, 107.3b).

    Destroys target artifact or creature you don't control. Only if destroyed
    this way does its controller exile from the top of their library until a
    nonland card is exiled, then optionally cast it without paying its mana cost
    (X must be 0; no alternative costs allowed; additional costs allowed).
    """
    if target is None:
        raise ValueError("Transforming Flourish requires a target artifact or creature")
    target_controller = str(target.get("controller") or "")
    if target_controller == caster:
        raise ValueError("Transforming Flourish can only target a permanent you don't control")
    types = _card_types(target)
    if not (types & {"artifact", "creature"}):
        raise ValueError("Transforming Flourish can only target an artifact or creature")

    if not destroyed_this_way:
        return TransformingFlourishResult(
            destroyed=False,
            exiled_cards=(),
            discovered_nonland=None,
            cast_free=False,
            forced_x_value=None,
            alternative_cost_allowed=False,
            additional_costs_allowed=False,
            reason="permanent_not_destroyed",
        )

    exiled: list[dict[str, Any]] = []
    discovered: dict[str, Any] | None = None
    for card in target_controller_library:
        entry = dict(card)
        exiled.append(entry)
        if "land" not in _card_types(entry):
            discovered = entry
            break

    if discovered is None:
        return TransformingFlourishResult(
            destroyed=True,
            exiled_cards=tuple(exiled),
            discovered_nonland=None,
            cast_free=False,
            forced_x_value=None,
            alternative_cost_allowed=False,
            additional_costs_allowed=False,
            reason="no_nonland_found",
        )

    if cast_exiled_card and chosen_alternative_cost:
        raise ValueError(
            "Cannot choose an alternative cost when casting without paying mana cost"
        )

    return TransformingFlourishResult(
        destroyed=True,
        exiled_cards=tuple(exiled),
        discovered_nonland=discovered,
        cast_free=cast_exiled_card,
        forced_x_value=0 if (cast_exiled_card and has_x_in_mana_cost) else None,
        alternative_cost_allowed=False,
        additional_costs_allowed=True,
        reason="cast_without_paying_mana_cost" if cast_exiled_card else "declined_free_cast",
    )


# ---------------------------------------------------------------------------
# Velomachus Lorehold
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VelomachusAttackResult:
    looked_count: int
    cast_card: dict[str, Any] | None
    free_cast: bool
    ignores_timing_restrictions: bool
    forced_x_value: int | None
    bottom_cards: tuple[dict[str, Any], ...]
    bottom_random_order: bool
    reason: str


def resolve_velomachus_attack_trigger(
    *,
    library_top: Sequence[Mapping[str, Any]],
    source_power: int,
    cast_ref: str | None = None,
) -> VelomachusAttackResult:
    """Resolve Velomachus Lorehold's attack trigger (CR 508.1, 603.2, 118.9, 107.3b).

    Looks at the top seven cards of the controller's library. May immediately cast
    an instant or sorcery spell with mana value <= source_power without paying its
    mana cost (ignoring timing restrictions; X must be 0). Remaining cards go to
    the bottom of the library in a random order.
    """
    looked = [dict(card) for card in library_top[:7]]
    if cast_ref is None:
        return VelomachusAttackResult(
            looked_count=len(looked),
            cast_card=None,
            free_cast=False,
            ignores_timing_restrictions=False,
            forced_x_value=None,
            bottom_cards=tuple(looked),
            bottom_random_order=True,
            reason="declined_cast",
        )

    match_idx = next(
        (idx for idx, card in enumerate(looked) if str(card.get("ref") or "") == cast_ref),
        None,
    )
    if match_idx is None:
        raise ValueError(f"Card {cast_ref!r} is not among the top seven cards looked at")

    chosen = looked[match_idx]
    types = _card_types(chosen)
    if not (types & {"instant", "sorcery"}):
        raise ValueError(f"Card {cast_ref!r} is not an instant or sorcery")
    mana_value = int(chosen.get("mana_value", 0))
    if mana_value > source_power:
        raise ValueError(
            f"Card {cast_ref!r} mana value ({mana_value}) exceeds Velomachus power ({source_power})"
        )

    remaining = looked[:match_idx] + looked[match_idx + 1 :]
    has_x = bool(chosen.get("has_x_cost", False))
    return VelomachusAttackResult(
        looked_count=len(looked),
        cast_card=chosen,
        free_cast=True,
        ignores_timing_restrictions=True,
        forced_x_value=0 if has_x else None,
        bottom_cards=tuple(remaining),
        bottom_random_order=True,
        reason="cast_without_paying_mana_cost",
    )


# ---------------------------------------------------------------------------
# Voracious Bibliophile
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VoraciousBibliophileResult:
    triggered: bool
    target_count: int
    cards_drawn: int
    reason: str


def resolve_voracious_bibliophile_trigger(
    *,
    controller: str,
    caster: str,
    spell_type_line: str = "",
    targets: Sequence[str] = (),
) -> VoraciousBibliophileResult:
    """Resolve Voracious Bibliophile's targeted-spell cast trigger (CR 115.1, 303.4a, 121.1).

    Whenever you cast a spell with one or more targets, draw that many cards.
    Aura spells require a target as defined by their enchant ability.
    """
    if caster != controller:
        return VoraciousBibliophileResult(
            triggered=False,
            target_count=0,
            cards_drawn=0,
            reason="opponent_spell",
        )
    target_count = len(targets)
    _, subtypes = _split_type_line(spell_type_line)
    if "aura" in subtypes and target_count == 0:
        raise ValueError("Aura spells require at least one target (CR 303.4a)")
    if target_count == 0:
        return VoraciousBibliophileResult(
            triggered=False,
            target_count=0,
            cards_drawn=0,
            reason="no_targets",
        )
    return VoraciousBibliophileResult(
        triggered=True,
        target_count=target_count,
        cards_drawn=target_count,
        reason="drew_per_target",
    )


# ---------------------------------------------------------------------------
# Welcome the Dead
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WelcomeTheDeadResult:
    cards_drawn: int
    cards_discarded: int
    life_lost: int
    graveyard_from_hand_or_library_count: int
    tokens_created: int
    token_tapped: bool
    token_power: int
    token_toughness: int
    token_types: tuple[str, ...]


def resolve_welcome_the_dead_effect(
    *,
    prior_gy_from_hand_or_library_this_turn: int,
    discard_from_hand_count: int = 1,
) -> WelcomeTheDeadResult:
    """Resolve Welcome the Dead's spell effect (CR 121.1, 701.8a, 119.3, 111.2).

    Draw two cards, then discard a card and lose 2 life. Create X tapped 2/2
    black Zombie Druid creature tokens, where X is the number of cards put into
    your graveyard from your hand or library this turn (including the discard).
    """
    if prior_gy_from_hand_or_library_this_turn < 0:
        raise ValueError("prior_gy_from_hand_or_library_this_turn must be non-negative")
    if discard_from_hand_count < 0:
        raise ValueError("discard_from_hand_count must be non-negative")
    total_x = prior_gy_from_hand_or_library_this_turn + discard_from_hand_count
    return WelcomeTheDeadResult(
        cards_drawn=2,
        cards_discarded=discard_from_hand_count,
        life_lost=2,
        graveyard_from_hand_or_library_count=total_x,
        tokens_created=total_x,
        token_tapped=True,
        token_power=2,
        token_toughness=2,
        token_types=("black", "Zombie", "Druid", "creature"),
    )


# ---------------------------------------------------------------------------
# Aetherflux Conduit
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AetherfluxCastEnergyResult:
    triggered: bool
    energy_gained: int
    new_energy_total: int
    is_mana: bool


def resolve_aetherflux_conduit_cast_trigger(
    *,
    controller: str,
    caster: str,
    current_energy: int,
    mana_spent: int,
) -> AetherfluxCastEnergyResult:
    """Resolve Aetherflux Conduit's cast trigger (CR 107.14, 122.1c, 122.6, 603.2).

    Whenever you cast a spell, get {E} equal to the amount of mana spent to cast it.
    Energy counters are player counters, not mana, and persist across steps/phases/turns.
    """
    if current_energy < 0:
        raise ValueError("current_energy must be non-negative")
    if mana_spent < 0:
        raise ValueError("mana_spent must be non-negative")
    if caster != controller:
        return AetherfluxCastEnergyResult(
            triggered=False,
            energy_gained=0,
            new_energy_total=current_energy,
            is_mana=False,
        )
    return AetherfluxCastEnergyResult(
        triggered=True,
        energy_gained=mana_spent,
        new_energy_total=current_energy + mana_spent,
        is_mana=False,
    )


@dataclass(frozen=True, slots=True)
class AetherfluxActivationResult:
    energy_paid: int
    remaining_energy: int
    cards_drawn: int
    cast_refs: tuple[str, ...]
    free_cast: bool
    source_tapped: bool


def resolve_aetherflux_conduit_activation(
    *,
    current_energy: int,
    is_tapped: bool,
    hand_spells_to_cast: Sequence[Mapping[str, Any]] = (),
) -> AetherfluxActivationResult:
    """Resolve Aetherflux Conduit's activated ability (CR 107.14, 118.9, 602.2).

    {T}, Pay fifty {E}: Draw seven cards. You may cast any number of spells from
    your hand without paying their mana costs.
    """
    if is_tapped:
        raise ValueError("Aetherflux Conduit must be untapped to activate")
    if current_energy < 50:
        raise ValueError(
            f"Cannot pay fifty energy counters with only {current_energy} energy"
        )
    cast_refs: list[str] = []
    for card in hand_spells_to_cast:
        types = _card_types(card)
        if "land" in types:
            raise ValueError("Lands cannot be cast as spells from hand")
        cast_refs.append(str(card.get("ref") or ""))
    return AetherfluxActivationResult(
        energy_paid=50,
        remaining_energy=current_energy - 50,
        cards_drawn=7,
        cast_refs=tuple(cast_refs),
        free_cast=True,
        source_tapped=True,
    )
