"""Typed rules helpers for Stage A ``sa-36`` (6 newest Commander precon cards).

Residual faces wired (7 nodes across 6 cards):
- ``Renegade Bull`` (``front:n3``):
  Attack trigger: exile up to one target instant or sorcery card from your graveyard,
  copy it, and you may cast the copy without paying its mana cost.
  (``front:n1`` Trample and ``front:n2`` spell-cast pump are already exact.)
- ``Rootha, Mastering the Moment`` (``front:n1``):
  Beginning-of-combat intervening-if trigger: if you've cast an instant or sorcery spell
  this turn, create an X/X blue and red Elemental creature token with flying and haste,
  where X is the greatest mana value among instant and sorcery spells you've cast this turn.
- ``Spirit of Resilience`` (``front:n1``):
  Whenever one or more cards leave your graveyard, put a +1/+1 counter on this creature,
  then you may have it become a copy of an artifact or creature card from among those
  cards until end of turn.
- ``Stensian Sanguinist // Exsanguinate``:
  - ``Stensian Sanguinist:n1``: Whenever you attack, target creature gains deathtouch until
    end of turn. Whenever that creature deals combat damage to a player this combat, this
    creature becomes prepared.
  - ``Exsanguinate:n1``: Each opponent loses X life. You gain life equal to the life lost
    this way.
- ``Striding Shotcaller // Run the Play``:
  - ``Striding Shotcaller`` face is already exact (left untouched, no handler registered).
  - ``Run the Play:n1``: Put a +1/+1 counter on each of up to X target creatures. Those
    creatures gain flying until end of turn. Draw a card.
- ``Tanazir Quandrix`` (``front:n3``):
  Attack trigger: you may have the base power and toughness of other creatures you control
  become equal to Tanazir Quandrix's power and toughness until end of turn.
  (``front:n1`` Flying/trample and ``front:n2`` ETB counter doubling are already exact.)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Renegade Bull",
    "Rootha, Mastering the Moment",
    "Spirit of Resilience",
    "Stensian Sanguinist // Exsanguinate",
    "Striding Shotcaller // Run the Play",
    "Tanazir Quandrix",
)

FAMILY_FACE_NAMES: tuple[str, ...] = (
    "Renegade Bull",
    "Rootha, Mastering the Moment",
    "Spirit of Resilience",
    "Stensian Sanguinist",
    "Exsanguinate",
    "Run the Play",
    "Tanazir Quandrix",
)

ALREADY_EXACT_FACES: tuple[str, ...] = ("Striding Shotcaller",)

RENEGADE_BULL_ATTACK_CAPABILITY = (
    "trigger.attack.exile_graveyard_instant_sorcery_copy_free_cast"
)
ROOTHA_COMBAT_TOKEN_CAPABILITY = (
    "trigger.begin_combat.if_cast_instant_sorcery_create_x_elemental"
)
SPIRIT_OF_RESILIENCE_CAPABILITY = (
    "trigger.leave_graveyard.counter_optional_copy_artifact_or_creature"
)
STENSIAN_SANGUINIST_CAPABILITY = (
    "trigger.attack.target_deathtouch_delayed_combat_damage_prepare"
)
EXSANGUINATE_CAPABILITY = (
    "spell.each_opponent_loses_x_life_gain_life_lost"
)
RUN_THE_PLAY_CAPABILITY = (
    "spell.up_to_x_targets_counter_flying_draw"
)
TANAZIR_QUANDRIX_ATTACK_CAPABILITY = (
    "trigger.attack.may_set_other_creatures_base_pt_to_source"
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


def is_instant_or_sorcery_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is an instant or sorcery card."""
    return bool(_card_types(card) & frozenset({"instant", "sorcery"}))


def is_artifact_or_creature_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is an artifact or creature card."""
    return bool(_card_types(card) & frozenset({"artifact", "creature"}))


# ---------------------------------------------------------------------------
# Renegade Bull (front:n3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenegadeBullAttackResult:
    exiled_card_id: str | None
    copy_created: bool
    cast_copy: bool
    alternative_cost_allowed: bool
    mandatory_additional_costs_required: bool
    chosen_x: int | None
    copy_ceases_to_exist: bool
    cast_window: str | None


def resolve_renegade_bull_attack_trigger(
    *,
    controller: str,
    target_card: Mapping[str, Any] | None,
    cast_copy: bool = True,
    choose_alternative_cost: bool = False,
    has_x_in_cost: bool = False,
    chosen_x: int | None = None,
) -> RenegadeBullAttackResult:
    """Resolve Renegade Bull's attack trigger (CR 118.9, 118.9d, 107.3b, 707.12).

    - Targets up to one instant or sorcery card in ``controller``'s graveyard.
    - Exiles it and creates a copy; optional cast happens during resolution.
    - Casting without paying mana cost forbids alternative costs and forces X=0.
    - Declining to cast leaves the copy to cease to exist when SBAs are checked.
    """
    if target_card is None:
        return RenegadeBullAttackResult(
            exiled_card_id=None,
            copy_created=False,
            cast_copy=False,
            alternative_cost_allowed=False,
            mandatory_additional_costs_required=True,
            chosen_x=None,
            copy_ceases_to_exist=False,
            cast_window=None,
        )
    owner = str(target_card.get("owner") or "")
    zone = str(target_card.get("zone") or "")
    if owner != controller:
        raise ValueError("Renegade Bull target must be in your graveyard")
    if zone != "graveyard":
        raise ValueError("Renegade Bull target must be in graveyard")
    if not is_instant_or_sorcery_card(target_card):
        raise ValueError("Renegade Bull target must be an instant or sorcery card")
    if cast_copy and choose_alternative_cost:
        raise ValueError(
            "Cannot choose an alternative cost when casting without paying mana cost"
        )
    resolved_x: int | None = None
    if cast_copy and has_x_in_cost:
        if chosen_x is not None and chosen_x != 0:
            raise ValueError("X must be 0 when casting a spell without paying its mana cost")
        resolved_x = 0
    return RenegadeBullAttackResult(
        exiled_card_id=str(target_card.get("id") or ""),
        copy_created=True,
        cast_copy=cast_copy,
        alternative_cost_allowed=False,
        mandatory_additional_costs_required=True,
        chosen_x=resolved_x,
        copy_ceases_to_exist=not cast_copy,
        cast_window="during_resolution" if cast_copy else None,
    )


# ---------------------------------------------------------------------------
# Rootha, Mastering the Moment (front:n1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RoothaTokenSpec:
    power: int
    toughness: int
    colors: tuple[str, ...]
    subtypes: tuple[str, ...]
    keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RoothaCombatResult:
    triggered: bool
    token: RoothaTokenSpec | None
    reason: str


def resolve_rootha_combat_trigger(
    *,
    is_controllers_turn: bool,
    cast_instant_sorcery_mana_values: Sequence[int],
) -> RoothaCombatResult:
    """Resolve Rootha, Mastering the Moment's beginning-of-combat trigger (CR 603.4, 202.3).

    Checks intervening-if at the start of controller's beginning of combat step.
    Uses the greatest mana value among instant/sorcery spells cast this turn
    (with chosen X already included in each spell's mana value on the stack).
    """
    if not is_controllers_turn:
        return RoothaCombatResult(
            triggered=False,
            token=None,
            reason="not_controllers_turn",
        )
    if not cast_instant_sorcery_mana_values:
        return RoothaCombatResult(
            triggered=False,
            token=None,
            reason="no_instant_or_sorcery_cast_this_turn",
        )
    for mv in cast_instant_sorcery_mana_values:
        if mv < 0:
            raise ValueError(f"Spell mana value cannot be negative, got {mv}")
    x = max(cast_instant_sorcery_mana_values)
    return RoothaCombatResult(
        triggered=True,
        token=RoothaTokenSpec(
            power=x,
            toughness=x,
            colors=("U", "R"),
            subtypes=("Elemental",),
            keywords=("flying", "haste"),
        ),
        reason="ok",
    )


# ---------------------------------------------------------------------------
# Spirit of Resilience (front:n1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SpiritOfResilienceResult:
    trigger_count: int
    counters_added: int
    copied_card_id: str | None
    copied_printed_values_only: bool
    triggers_etb_or_ltb: bool
    copy_x_value: int | None
    duration: str | None


def resolve_spirit_of_resilience_trigger(
    *,
    controller: str,
    cards_left_graveyard: Sequence[Mapping[str, Any]],
    chosen_copy_card_id: str | None = None,
) -> SpiritOfResilienceResult:
    """Resolve Spirit of Resilience's leave-graveyard trigger (CR 603.2c, 707.2).

    - Fires once per batch of one or more cards leaving controller's graveyard.
    - Adds one +1/+1 counter.
    - Optionally becomes a copy of an artifact or creature card from that batch
      using only printed values until end of turn (no ETB/LTB triggers; X is 0).
    """
    owned_left = [
        card
        for card in cards_left_graveyard
        if str(card.get("owner") or "") == controller
    ]
    if not owned_left:
        return SpiritOfResilienceResult(
            trigger_count=0,
            counters_added=0,
            copied_card_id=None,
            copied_printed_values_only=False,
            triggers_etb_or_ltb=False,
            copy_x_value=None,
            duration=None,
        )
    if chosen_copy_card_id is None:
        return SpiritOfResilienceResult(
            trigger_count=1,
            counters_added=1,
            copied_card_id=None,
            copied_printed_values_only=False,
            triggers_etb_or_ltb=False,
            copy_x_value=None,
            duration=None,
        )
    chosen = next(
        (card for card in owned_left if str(card.get("id") or "") == chosen_copy_card_id),
        None,
    )
    if chosen is None:
        raise ValueError("Chosen copy card must be among the cards that left your graveyard")
    if not is_artifact_or_creature_card(chosen):
        raise ValueError("Spirit of Resilience can only copy an artifact or creature card")
    has_x = bool(chosen.get("has_x_in_cost", False))
    return SpiritOfResilienceResult(
        trigger_count=1,
        counters_added=1,
        copied_card_id=chosen_copy_card_id,
        copied_printed_values_only=True,
        triggers_etb_or_ltb=False,
        copy_x_value=0 if has_x else None,
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# Stensian Sanguinist // Exsanguinate
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StensianAttackResult:
    target_creature_id: str
    granted_keyword: str
    duration: str
    delayed_trigger_combat_id: str


@dataclass(frozen=True, slots=True)
class StensianDelayedPrepareResult:
    becomes_prepared: bool
    copy_created_in_exile: bool
    reason: str


def resolve_stensian_sanguinist_attack_trigger(
    *,
    target_creature_id: str,
    combat_id: str,
) -> StensianAttackResult:
    """Resolve Stensian Sanguinist's attack trigger (CR 603.7, 702.2)."""
    if not target_creature_id:
        raise ValueError("Stensian Sanguinist requires a target creature")
    if not combat_id:
        raise ValueError("Stensian Sanguinist requires a non-empty combat_id")
    return StensianAttackResult(
        target_creature_id=target_creature_id,
        granted_keyword="deathtouch",
        duration="until_end_of_turn",
        delayed_trigger_combat_id=combat_id,
    )


def resolve_stensian_delayed_prepare(
    *,
    expected_creature_id: str,
    dealing_creature_id: str,
    expected_combat_id: str,
    current_combat_id: str,
    is_combat_damage: bool,
    damaged_is_player: bool,
    already_prepared: bool,
    has_prepare_spell: bool = True,
) -> StensianDelayedPrepareResult:
    """Resolve Stensian Sanguinist's delayed combat-damage trigger (CR 603.7, 723.2b, 723.3a)."""
    if not is_combat_damage or not damaged_is_player:
        return StensianDelayedPrepareResult(False, False, "not_combat_damage_to_player")
    if current_combat_id != expected_combat_id:
        return StensianDelayedPrepareResult(False, False, "different_combat")
    if dealing_creature_id != expected_creature_id:
        return StensianDelayedPrepareResult(False, False, "different_creature")
    if not has_prepare_spell:
        return StensianDelayedPrepareResult(False, False, "no_prepare_spell")
    if already_prepared:
        return StensianDelayedPrepareResult(False, False, "already_prepared")
    return StensianDelayedPrepareResult(True, True, "ok")


@dataclass(frozen=True, slots=True)
class ExsanguinateResult:
    opponent_losses: tuple[tuple[str, int], ...]
    controller_life_gained: int


def resolve_exsanguinate_spell(
    *,
    x: int,
    opponents: Sequence[str],
    actual_loss_override: Mapping[str, int] | None = None,
) -> ExsanguinateResult:
    """Resolve Exsanguinate: each opponent loses X life, controller gains life lost."""
    if x < 0:
        raise ValueError(f"Exsanguinate requires X >= 0, got {x}")
    losses: list[tuple[str, int]] = []
    total_lost = 0
    for opp in opponents:
        lost = actual_loss_override[opp] if (actual_loss_override and opp in actual_loss_override) else x
        if lost < 0:
            raise ValueError(f"Life loss for {opp!r} cannot be negative, got {lost}")
        losses.append((opp, lost))
        total_lost += lost
    return ExsanguinateResult(
        opponent_losses=tuple(losses),
        controller_life_gained=total_lost,
    )


# ---------------------------------------------------------------------------
# Run the Play (Striding Shotcaller // Run the Play)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunThePlayResult:
    counter_recipients: tuple[str, ...]
    flying_recipients: tuple[str, ...]
    flying_duration: str
    cards_drawn: int


def resolve_run_the_play_spell(
    *,
    x: int,
    target_creature_ids: Sequence[str],
) -> RunThePlayResult:
    """Resolve Run the Play: up to X targets get +1/+1 counter + flying EOT; draw 1."""
    if x < 0:
        raise ValueError(f"Run the Play requires X >= 0, got {x}")
    targets = tuple(target_creature_ids)
    if len(targets) > x:
        raise ValueError(f"Run the Play allows at most X={x} targets, got {len(targets)}")
    return RunThePlayResult(
        counter_recipients=targets,
        flying_recipients=targets,
        flying_duration="until_end_of_turn",
        cards_drawn=1,
    )


# ---------------------------------------------------------------------------
# Tanazir Quandrix (front:n3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TanazirAttackResult:
    accepted: bool
    affected_creature_ids: tuple[str, ...]
    base_power: int | None
    base_toughness: int | None
    locked_at_resolution: bool
    duration: str | None


def resolve_tanazir_quandrix_attack_trigger(
    *,
    accept: bool,
    source_id: str,
    source_actual_power: int,
    source_actual_toughness: int,
    controlled_creature_ids: Sequence[str],
) -> TanazirAttackResult:
    """Resolve Tanazir Quandrix's attack trigger (CR 613.4b, 613.7).

    Snapshots Tanazir's actual power and toughness at resolution time and sets
    other controlled creatures' base P/T to that snapshot until end of turn.
    """
    if not accept:
        return TanazirAttackResult(
            accepted=False,
            affected_creature_ids=(),
            base_power=None,
            base_toughness=None,
            locked_at_resolution=False,
            duration=None,
        )
    others = tuple(cid for cid in controlled_creature_ids if cid != source_id)
    return TanazirAttackResult(
        accepted=True,
        affected_creature_ids=others,
        base_power=source_actual_power,
        base_toughness=source_actual_toughness,
        locked_at_resolution=True,
        duration="until_end_of_turn",
    )
