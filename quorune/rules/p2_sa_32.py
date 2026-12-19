"""Stage A ``sa-32`` rule helpers for 6 newest Commander precon cards.

Cards:
- Augusta, Order Returned (front:n2 residual; front:n1 preserved exact)
- Brass Infiniscope (front:n1 residual)
- Changing Loyalty (front:n2 residual; front:n1:flash, front:n3, front:n4 preserved exact)
- Dirgur Focusmage // Braingeyser (Dirgur Focusmage:n2 & Braingeyser:n1 residuals; Dirgur Focusmage:n1 preserved exact)
- Eccentric Pestfinder // Turn Stones (Turn Stones:n1 residual; Eccentric Pestfinder face 100% exact)
- Elusive Otter // Grove's Bounty (Grove's Bounty:n1 residual; Elusive Otter face 100% exact)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Augusta, Order Returned",
    "Brass Infiniscope",
    "Changing Loyalty",
    "Dirgur Focusmage // Braingeyser",
    "Eccentric Pestfinder // Turn Stones",
    "Elusive Otter // Grove's Bounty",
)

RESIDUAL_FACES: tuple[str, ...] = (
    "Augusta, Order Returned",
    "Brass Infiniscope",
    "Changing Loyalty",
    "Dirgur Focusmage",
    "Braingeyser",
    "Turn Stones",
    "Grove's Bounty",
)

ALREADY_EXACT_FACES: tuple[str, ...] = (
    "Eccentric Pestfinder",
    "Elusive Otter",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

PEST_TOKEN_SPEC: dict[str, Any] = {
    "name": "Pest",
    "power": 1,
    "toughness": 1,
    "colors": ("B", "G"),
    "types": ("Creature",),
    "subtypes": ("Pest",),
    "triggered_abilities": ("When this token dies, you gain 1 life.",),
}


@dataclass(frozen=True, slots=True)
class AugustaAttackResult:
    """Result of resolving Augusta's attack trigger (rulings 53213, 53214)."""

    exiled_by_player: tuple[tuple[str, str], ...]
    nonland_exiled_count: int
    reflexive_trigger_fired: bool
    target_chosen_on_attack_trigger: bool = False
    exiled_simultaneously: bool = True


def _is_land_type_line(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return "land" in {tok.strip().casefold() for tok in left.split() if tok.strip()}


def resolve_augusta_attack_exile(
    turn_order: Sequence[str],
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    choices: Mapping[str, str | None],
) -> AugustaAttackResult:
    """Resolve Augusta, Order Returned's attack trigger.

    Ruling 53214: Active player chooses a card from their graveyard first, then each other
    player in turn order chooses (knowing prior choices), then all chosen cards are exiled
    simultaneously.
    Ruling 53213: Target for the +1/+1 counters is NOT chosen when Augusta attacks; instead
    a reflexive triggered ability fires when one or more nonland cards are exiled this way.
    """
    if not turn_order:
        raise ValueError("turn_order must be non-empty")
    exiled: list[tuple[str, str]] = []
    nonland_count = 0
    for player in turn_order:
        gy = graveyards.get(player, ())
        choice = choices.get(player)
        if not gy:
            if choice is not None:
                raise ValueError(f"Player {player!r} has an empty graveyard but chose {choice!r}")
            continue
        if choice is None:
            raise ValueError(f"Player {player!r} has cards in graveyard and must choose one to exile")
        matched = next((card for card in gy if card.get("card_ref") == choice), None)
        if matched is None:
            raise ValueError(f"Chosen card {choice!r} is not in {player!r}'s graveyard")
        exiled.append((player, choice))
        if not _is_land_type_line(str(matched.get("type_line") or "")):
            nonland_count += 1
    return AugustaAttackResult(
        exiled_by_player=tuple(exiled),
        nonland_exiled_count=nonland_count,
        reflexive_trigger_fired=nonland_count >= 1,
        target_chosen_on_attack_trigger=False,
        exiled_simultaneously=True,
    )


@dataclass(frozen=True, slots=True)
class BrassInfiniscopeResult:
    """Result of activating Brass Infiniscope and its delayed X-spell trigger."""

    mana_added: tuple[str, ...]
    delayed_trigger_fired: bool
    consumed_delayed_trigger: bool
    draw_count: int
    life_gain: int
    used_x_value: int | None
    resolves_before_spell: bool = True


def _mana_cost_has_x(mana_cost: str) -> bool:
    return "{X}" in mana_cost.upper()


def resolve_brass_infiniscope_activation(
    cast_spell_mana_cost: str | None = None,
    *,
    stack_x_value: int | None = None,
    already_consumed: bool = False,
    spell_left_stack: bool = False,
    last_known_x: int | None = None,
) -> BrassInfiniscopeResult:
    """Resolve Brass Infiniscope's mana ability and optional delayed trigger.

    Ruling 77994: X is read from the spell as it exists on the stack when the delayed trigger resolves.
    Ruling 77995: Trigger resolves before the spell and still resolves if countered (using last_known_x).
    Ruling 77996: Gain half X life, rounded down, regardless of how many {X} symbols appear in the cost.
    """
    mana_added = ("{C}", "{C}")
    if cast_spell_mana_cost is None or already_consumed or not _mana_cost_has_x(cast_spell_mana_cost):
        return BrassInfiniscopeResult(
            mana_added=mana_added,
            delayed_trigger_fired=False,
            consumed_delayed_trigger=already_consumed,
            draw_count=0,
            life_gain=0,
            used_x_value=None,
        )
    effective_x = last_known_x if spell_left_stack else stack_x_value
    if effective_x is None or type(effective_x) is not int or effective_x < 0:
        raise ValueError("Delayed X trigger requires a non-negative integer X value")
    return BrassInfiniscopeResult(
        mana_added=mana_added,
        delayed_trigger_fired=True,
        consumed_delayed_trigger=True,
        draw_count=1,
        life_gain=effective_x // 2,
        used_x_value=effective_x,
        resolves_before_spell=True,
    )


@dataclass(frozen=True, slots=True)
class ReplicateAuraResult:
    """Result of resolving Changing Loyalty's replicate trigger (rulings 65270-65273)."""

    copies_created: int
    copies_are_cast: bool
    copies_become_tokens: bool
    original_counter_affects_copies: bool
    copy_targets: tuple[str, ...]


def resolve_changing_loyalty_replicate(
    replicate_times_paid: int,
    *,
    original_on_stack: bool = True,
    replicate_countered: bool = False,
    targets_for_copies: Sequence[str] = (),
) -> ReplicateAuraResult:
    """Resolve Changing Loyalty's replicate triggered ability on the stack.

    Ruling 65270: Replicate copies are created on the stack, not cast.
    Ruling 65271: Countering the replicate triggered ability prevents any copies.
    Ruling 65272: Each copy can be countered individually; countering original does not affect copies.
    Ruling 65273: Copies are still created even if the original spell left the stack before resolution.
    """
    if type(replicate_times_paid) is not int or replicate_times_paid < 0:
        raise ValueError("replicate_times_paid must be a non-negative integer")
    del original_on_stack  # Copies are created regardless of whether original remains on stack.
    if replicate_countered or replicate_times_paid == 0:
        return ReplicateAuraResult(
            copies_created=0,
            copies_are_cast=False,
            copies_become_tokens=True,
            original_counter_affects_copies=False,
            copy_targets=(),
        )
    if targets_for_copies and len(targets_for_copies) != replicate_times_paid:
        raise ValueError("targets_for_copies length must match replicate_times_paid when supplied")
    return ReplicateAuraResult(
        copies_created=replicate_times_paid,
        copies_are_cast=False,
        copies_become_tokens=True,
        original_counter_affects_copies=False,
        copy_targets=tuple(targets_for_copies),
    )


@dataclass(frozen=True, slots=True)
class DirgurPrepareResult:
    """Result of evaluating Dirgur Focusmage's prepare trigger (rulings 32035, 32041, 32043, 32044)."""

    triggered: bool
    becomes_prepared: bool
    creates_exile_copy: bool
    resolves_before_spell: bool = True


def _is_instant_or_sorcery(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    types = {tok.strip().casefold() for tok in left.split() if tok.strip()}
    return bool(types & {"instant", "sorcery"})


def resolve_dirgur_focusmage_prepare_trigger(
    spell_type_line: str,
    spell_mana_value: int,
    *,
    cast_zone: str = "hand",
    already_prepared: bool = False,
    spell_countered: bool = False,
) -> DirgurPrepareResult:
    """Evaluate Dirgur Focusmage's prepare trigger.

    Rulings 32041/32052: ``spell_mana_value`` is based solely on mana cost, ignoring cost reductions.
    Ruling 32043: Resolves before the spell and even if that spell is countered.
    Ruling 32044: A creature that is already prepared cannot become prepared a second time.
    """
    if type(spell_mana_value) is not int or spell_mana_value < 0:
        raise ValueError("spell_mana_value must be a non-negative integer")
    del spell_countered  # Trigger resolves before the spell and even if it is countered.
    triggered = (
        cast_zone == "hand"
        and _is_instant_or_sorcery(spell_type_line)
        and spell_mana_value >= 5
    )
    if not triggered or already_prepared:
        return DirgurPrepareResult(
            triggered=triggered,
            becomes_prepared=False,
            creates_exile_copy=False,
            resolves_before_spell=True,
        )
    return DirgurPrepareResult(
        triggered=True,
        becomes_prepared=True,
        creates_exile_copy=True,
        resolves_before_spell=True,
    )


def braingeyser_draw_amount(x_value: int) -> int:
    """Return validated draw count for Braingeyser ('Target player draws X cards.')."""
    if type(x_value) is not int or x_value < 0:
        raise ValueError("Braingeyser X must be a non-negative integer")
    return x_value


def resolve_turn_stones_pest_tokens(opponent_count: int) -> tuple[dict[str, Any], ...]:
    """Return one 1/1 black and green Pest creature token spec per opponent for Turn Stones."""
    if type(opponent_count) is not int or opponent_count < 0:
        raise ValueError("opponent_count must be a non-negative integer")
    return tuple(dict(PEST_TOKEN_SPEC) for _ in range(opponent_count))


@dataclass(frozen=True, slots=True)
class GrovesBountyResult:
    """Result of resolving Grove's Bounty (rulings 26815, 26816, 26817)."""

    applied_counters: tuple[tuple[str, int], ...]
    lost_counters: int
    exile_as_adventure: bool


def resolve_groves_bounty_distribution(
    x_value: int,
    target_allocations: Mapping[str, int],
    *,
    legal_targets: Sequence[str],
) -> GrovesBountyResult:
    """Resolve Grove's Bounty counter distribution and Adventure exile-on-resolution.

    Ruling 26816: Distribution is chosen on cast; each target must receive at least 1 +1/+1 counter.
    Ruling 26815: Counters allocated to illegal targets on resolution are lost (not redistributed).
    Ruling 26817: Card is exiled as an Adventure only if it resolves (not if all targets are illegal).
    """
    if type(x_value) is not int or x_value < 0:
        raise ValueError("Grove's Bounty X must be a non-negative integer")
    if x_value == 0:
        if target_allocations:
            raise ValueError("Cannot target creatures when X is 0 because each target must receive at least 1 counter")
        return GrovesBountyResult(applied_counters=(), lost_counters=0, exile_as_adventure=True)
    if not target_allocations:
        raise ValueError("Must choose at least one target when X > 0")
    total = 0
    for target_ref, amount in target_allocations.items():
        if type(amount) is not int or amount < 1:
            raise ValueError(f"Target {target_ref!r} must receive at least 1 +1/+1 counter")
        total += amount
    if total != x_value:
        raise ValueError(f"Counter distribution total {total} does not equal X={x_value}")

    legal_set = set(legal_targets)
    applied: list[tuple[str, int]] = []
    lost = 0
    for target_ref, amount in target_allocations.items():
        if target_ref in legal_set:
            applied.append((target_ref, amount))
        else:
            lost += amount
    return GrovesBountyResult(
        applied_counters=tuple(applied),
        lost_counters=lost,
        exile_as_adventure=bool(applied),
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "ALREADY_EXACT_FACES",
    "AugustaAttackResult",
    "BrassInfiniscopeResult",
    "DirgurPrepareResult",
    "FAMILY_CARDS",
    "GrovesBountyResult",
    "PEST_TOKEN_SPEC",
    "RESIDUAL_FACES",
    "ReplicateAuraResult",
    "braingeyser_draw_amount",
    "resolve_augusta_attack_exile",
    "resolve_brass_infiniscope_activation",
    "resolve_changing_loyalty_replicate",
    "resolve_dirgur_focusmage_prepare_trigger",
    "resolve_groves_bounty_distribution",
    "resolve_turn_stones_pest_tokens",
]
