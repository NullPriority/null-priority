"""Shared-mechanic helpers for P2 family ``p2-sac-source`` (source-sacrifice & exile lands/artifacts/creatures).

Covers the eight cards in the family:
- Aeon Engine (CR 101.4 / 103.1: exile self to reverse turn order)
- Cliffside Rescuer (CR 702.16: sacrifice self to grant protection from each opponent until EOT)
- Coin of Fate (CR 701.25 / 722.2: ETB surveil 1; sacrifice + exile 2 graveyard creatures, opponent splits, monarch)
- Magus of the Balance (CR 608.2: sacrifice self to equalize lands, hands, then creatures)
- Surveyor's Scope (CR 701.23: exile self to search up to X basic lands onto battlefield untapped, shuffle)
- Tectonic Edge (CR 602.2 / 701.7: sacrifice land if opponent controls >= 4 lands, destroy nonbasic land)
- Tyrite Sanctum (CR 613.1d / 122.1b: make legendary creature a God +1/+1 counter; sacrifice for indestructible counter on God)
- Whisperwood Elemental (CR 701.34 / 611.2c: end-step manifest; sacrifice to grant death-manifest to current face-up nontoken creatures)

This module is pure Python (no native extension or forbidden-file coupling) so it can be
reused by rule evaluators, semantic handlers, and conformance tests.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


P2_SAC_SOURCE_CARDS: tuple[str, ...] = (
    "Aeon Engine",
    "Cliffside Rescuer",
    "Coin of Fate",
    "Magus of the Balance",
    "Surveyor's Scope",
    "Tectonic Edge",
    "Tyrite Sanctum",
    "Whisperwood Elemental",
)


# ---------------------------------------------------------------------------
# Canonical card/mechanic specifications
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SourceSacrificeAbilitySpec:
    """Metadata describing a P2 source-sacrifice/exile card ability."""

    card_name: str
    oracle_id: str
    cost_kind: str  # "sacrifice" | "exile" | "tap_sacrifice" | "tap_exile"
    mana_cost: str
    capability_ids: tuple[str, ...]
    rule_references: tuple[str, ...]
    existing_exact_in_registry: bool = False
    existing_test_module: str | None = None


P2_SAC_SOURCE_SPECS: Mapping[str, SourceSacrificeAbilitySpec] = {
    "Aeon Engine": SourceSacrificeAbilitySpec(
        card_name="Aeon Engine",
        oracle_id="af471455-6b9f-4c14-bb90-a74a44ecd247",
        cost_kind="tap_exile",
        mana_cost="{5}",
        capability_ids=(
            "turn_order.reverse.effect",
            "permanent.enters_tapped.self",
            "activation.cost.exile_self",
        ),
        rule_references=("101.4", "103.1", "500.7", "602.2"),
    ),
    "Cliffside Rescuer": SourceSacrificeAbilitySpec(
        card_name="Cliffside Rescuer",
        oracle_id="c53f2d1c-5a53-4020-aace-a1d9f75e47c7",
        cost_kind="tap_sacrifice",
        mana_cost="{1}{W}",
        capability_ids=(
            "protection.permanent.from_each_opponent_until_eot",
            "activation.cost.sacrifice_self",
            "target.revalidate_resolution",
        ),
        rule_references=("109.5", "602.2", "702.16", "704.5m"),
    ),
    "Coin of Fate": SourceSacrificeAbilitySpec(
        card_name="Coin of Fate",
        oracle_id="e43b478b-4cb8-42b1-a5b0-0b1421b84852",
        cost_kind="tap_sacrifice",
        mana_cost="{1}{W}",
        capability_ids=(
            "surveil.fixed_amount",
            "activation.cost.exile_graveyard_cards",
            "activation.cost.sacrifice_self",
            "choice.opponent_split_linked_exile",
            "monarch.become_controller",
        ),
        rule_references=("400.3", "602.2", "609.3", "701.25", "722.2"),
    ),
    "Magus of the Balance": SourceSacrificeAbilitySpec(
        card_name="Magus of the Balance",
        oracle_id="ed450f48-e69d-48d7-82cc-79cf89b2a1fb",
        cost_kind="tap_sacrifice",
        mana_cost="{1}{W}",
        capability_ids=(
            "activation.cost.sacrifice_self",
            "balance.equalize_lands_hands_creatures",
        ),
        rule_references=("101.4", "602.2", "608.2", "701.17"),
    ),
    "Surveyor's Scope": SourceSacrificeAbilitySpec(
        card_name="Surveyor's Scope",
        oracle_id="9633730d-c41f-4597-b806-55ce2dd848e9",
        cost_kind="tap_exile",
        mana_cost="{2}",
        capability_ids=(
            "activation.cost.exile_self",
            "library.search.basic_lands_opponent_lead_count",
        ),
        rule_references=("400.7", "602.2", "701.23"),
    ),
    "Tectonic Edge": SourceSacrificeAbilitySpec(
        card_name="Tectonic Edge",
        oracle_id="4927150d-7ff6-4232-b20e-d2ea245ac710",
        cost_kind="tap_sacrifice",
        mana_cost="",
        capability_ids=(
            "activation.condition.fixed_public_state",
            "permanent.destroy.effect",
        ),
        rule_references=("602.2", "602.5", "701.7"),
        existing_exact_in_registry=True,
        existing_test_module="tests.test_b2_w1_cards",
    ),
    "Tyrite Sanctum": SourceSacrificeAbilitySpec(
        card_name="Tyrite Sanctum",
        oracle_id="38c83332-2d21-450c-ae97-34109b565f59",
        cost_kind="tap_sacrifice",
        mana_cost="",
        capability_ids=(
            "continuous.creature_subtype.add_locked",
            "counter.producer.fixed_effect",
            "resolution.effect_sequence.fixed_target",
        ),
        rule_references=("122.1b", "602.2", "613.1d"),
        existing_exact_in_registry=True,
        existing_test_module="tests.test_b2_w2_cards",
    ),
    "Whisperwood Elemental": SourceSacrificeAbilitySpec(
        card_name="Whisperwood Elemental",
        oracle_id="8ec7c7ce-23a5-4ba7-8cfd-4caf8601a9c8",
        cost_kind="sacrifice",
        mana_cost="{3}{G}{G}",
        capability_ids=(
            "manifest.top_card",
            "activation.cost.sacrifice_self",
            "continuous.grant_death_manifest_face_up_nontoken_until_eot",
        ),
        rule_references=("602.2", "611.2c", "701.34"),
    ),
}


# ---------------------------------------------------------------------------
# 1. Aeon Engine — reverse the game's turn order
# ---------------------------------------------------------------------------

def reverse_turn_order(turn_order: Sequence[str]) -> tuple[str, ...]:
    """Return the reversed turn order while preserving every seat (CR 101.4 / 103.1).

    Reversing the sequence reverses cyclic successor direction around the table
    without changing whose turn is currently in progress.
    """
    if not turn_order:
        raise ValueError("turn_order must be non-empty")
    if len(set(turn_order)) != len(turn_order):
        raise ValueError("turn_order must not contain duplicate seats")
    return tuple(reversed(turn_order))


def next_seat_in_order(turn_order: Sequence[str], current_seat: str) -> str:
    """Return the next seat in cyclic turn order after ``current_seat``."""
    if not turn_order:
        raise ValueError("turn_order must be non-empty")
    if current_seat not in turn_order:
        raise ValueError(f"Unknown current seat: {current_seat!r}")
    idx = turn_order.index(current_seat)
    return turn_order[(idx + 1) % len(turn_order)]


def apply_aeon_engine_reversal(
    turn_order: Sequence[str],
    *,
    active_seat: str,
) -> dict[str, Any]:
    """Apply Aeon Engine's turn-order reversal and return a deterministic receipt."""
    if active_seat not in turn_order:
        raise ValueError(f"active_seat {active_seat!r} is not in turn_order")
    previous_next = next_seat_in_order(turn_order, active_seat)
    reversed_order = reverse_turn_order(turn_order)
    new_next = next_seat_in_order(reversed_order, active_seat)
    return {
        "previous_order": tuple(turn_order),
        "new_order": reversed_order,
        "active_seat": active_seat,
        "previous_next_seat": previous_next,
        "new_next_seat": new_next,
        "direction_changed": len(turn_order) >= 3 and previous_next != new_next,
    }


# ---------------------------------------------------------------------------
# 2. Cliffside Rescuer — protection from each opponent until end of turn
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PermanentProtectionGrant:
    """Granted protection from a snapshot of opponent seats until cleanup (CR 702.16)."""

    target_object_id: str
    controller: str
    protected_from_players: frozenset[str]
    source_name: str = "Cliffside Rescuer"
    expires_step: str = "cleanup"

    def protects_from(self, source_controller: str | None) -> bool:
        return source_controller is not None and source_controller in self.protected_from_players


def grant_protection_from_opponents(
    *,
    target_object_id: str,
    target_controller: str,
    activator: str,
    opponents: Iterable[str],
    source_name: str = "Cliffside Rescuer",
) -> PermanentProtectionGrant:
    """Validate target control and snapshot opponent protection (CR 702.16)."""
    if target_controller != activator:
        raise ValueError("Target permanent must be controlled by the activating player")
    opp_set = frozenset(p for p in opponents if p != activator)
    return PermanentProtectionGrant(
        target_object_id=target_object_id,
        controller=activator,
        protected_from_players=opp_set,
        source_name=source_name,
    )


def protection_blocks_action(
    grant: PermanentProtectionGrant,
    *,
    source_controller: str,
    action_kind: str,
) -> bool:
    """Return True if DEBT protection blocks ``action_kind`` from ``source_controller``."""
    debt_actions = frozenset({"damage", "enchant", "equip", "fortify", "block", "target"})
    if action_kind not in debt_actions:
        raise ValueError(f"Unsupported protection action kind: {action_kind!r}")
    return grant.protects_from(source_controller)


# ---------------------------------------------------------------------------
# 3. Coin of Fate — surveil 1 + linked graveyard exile split + monarch
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CoinOfFateResolution:
    """Deterministic outcome of resolving Coin of Fate's activated ability."""

    bottom_card_id: str | None
    battlefield_card_id: str | None
    battlefield_tapped: bool
    new_monarch: str
    previous_monarch: str | None
    monarch_changed: bool


def validate_coin_of_fate_exile_cost(
    exiled_card_ids: Sequence[str],
    graveyard_types: Mapping[str, frozenset[str]],
) -> tuple[str, str]:
    """Validate that exactly two distinct creature cards are exiled from the graveyard."""
    if len(exiled_card_ids) != 2:
        raise ValueError("Coin of Fate requires exiling exactly two creature cards")
    if len(set(exiled_card_ids)) != 2:
        raise ValueError("Coin of Fate exile cost cards must be distinct")
    for card_id in exiled_card_ids:
        types = graveyard_types.get(card_id)
        if types is None:
            raise ValueError(f"Card {card_id!r} is not in the controller's graveyard")
        if "Creature" not in types:
            raise ValueError(f"Card {card_id!r} is not a creature card")
    return (exiled_card_ids[0], exiled_card_ids[1])


def resolve_coin_of_fate_split(
    *,
    remaining_exiled_ids: Sequence[str],
    opponent_chosen_for_bottom: str | None,
    activator: str,
    previous_monarch: str | None,
) -> CoinOfFateResolution:
    """Resolve the opponent's choice over linked exiled cards and monarch transition (CR 609.3, 722.2)."""
    unique = tuple(dict.fromkeys(remaining_exiled_ids))
    if len(unique) > 2:
        raise ValueError("Coin of Fate tracks at most two linked exiled cards")
    if not unique:
        bottom_id = None
        battlefield_id = None
    else:
        if opponent_chosen_for_bottom not in unique:
            raise ValueError("Opponent must choose one of the remaining exiled cards")
        bottom_id = opponent_chosen_for_bottom
        others = [cid for cid in unique if cid != bottom_id]
        battlefield_id = others[0] if others else None
    return CoinOfFateResolution(
        bottom_card_id=bottom_id,
        battlefield_card_id=battlefield_id,
        battlefield_tapped=battlefield_id is not None,
        new_monarch=activator,
        previous_monarch=previous_monarch,
        monarch_changed=previous_monarch != activator,
    )


# ---------------------------------------------------------------------------
# 4. Magus of the Balance — sequential equalization of lands, hands, creatures
# ---------------------------------------------------------------------------

BALANCE_STEPS: tuple[str, ...] = ("lands", "hand", "creatures")


@dataclass(frozen=True, slots=True)
class BalanceStepPlan:
    """Per-player keep/remove plan for one equalization step."""

    step: str
    minimum_count: int
    keep_counts: Mapping[str, int]
    remove_counts: Mapping[str, int]
    apnap_order: tuple[str, ...]


def plan_balance_step(
    *,
    step: str,
    object_ids_by_player: Mapping[str, Sequence[str]],
    apnap_order: Sequence[str],
) -> BalanceStepPlan:
    """Compute the minimum count and how many each player keeps vs removes."""
    if step not in BALANCE_STEPS:
        raise ValueError(f"Unknown Balance step: {step!r}")
    if not apnap_order:
        raise ValueError("apnap_order must be non-empty")
    counts = {player: len(object_ids_by_player.get(player, ())) for player in apnap_order}
    minimum = min(counts.values())
    keep_counts = {player: min(counts[player], minimum) for player in apnap_order}
    remove_counts = {player: counts[player] - minimum for player in apnap_order}
    return BalanceStepPlan(
        step=step,
        minimum_count=minimum,
        keep_counts=keep_counts,
        remove_counts=remove_counts,
        apnap_order=tuple(apnap_order),
    )


def resolve_balance_step(
    *,
    step: str,
    object_ids_by_player: Mapping[str, Sequence[str]],
    kept_by_player: Mapping[str, Sequence[str]],
    apnap_order: Sequence[str],
) -> dict[str, tuple[str, ...]]:
    """Validate each player's kept selection and return object IDs to sacrifice/discard."""
    plan = plan_balance_step(
        step=step,
        object_ids_by_player=object_ids_by_player,
        apnap_order=apnap_order,
    )
    to_remove: dict[str, tuple[str, ...]] = {}
    for player in plan.apnap_order:
        pool = tuple(object_ids_by_player.get(player, ()))
        pool_set = set(pool)
        kept = tuple(kept_by_player.get(player, pool if plan.remove_counts[player] == 0 else ()))
        if len(kept) != plan.keep_counts[player]:
            raise ValueError(
                f"Player {player!r} must choose exactly {plan.keep_counts[player]} {step} to keep, got {len(kept)}"
            )
        if len(set(kept)) != len(kept):
            raise ValueError(f"Player {player!r} selected duplicate objects in step {step!r}")
        if not set(kept).issubset(pool_set):
            raise ValueError(f"Player {player!r} selected objects they do not control/hold in step {step!r}")
        kept_set = set(kept)
        to_remove[player] = tuple(oid for oid in pool if oid not in kept_set)
    return to_remove


# ---------------------------------------------------------------------------
# 5. Surveyor's Scope — search up to X basic lands (players >= 2 more lands)
# ---------------------------------------------------------------------------

def surveyor_scope_max_search_count(
    land_counts_by_player: Mapping[str, int],
    activator: str,
) -> int:
    """Return X = number of players controlling at least two more lands than ``activator``."""
    if activator not in land_counts_by_player:
        raise ValueError(f"Missing land count for activator {activator!r}")
    own_count = land_counts_by_player[activator]
    if own_count < 0:
        raise ValueError("Land counts cannot be negative")
    total = 0
    for player, count in land_counts_by_player.items():
        if count < 0:
            raise ValueError("Land counts cannot be negative")
        if player != activator and count >= own_count + 2:
            total += 1
    return total


def validate_surveyor_scope_selection(
    *,
    selected_card_ids: Sequence[str],
    library_supertypes: Mapping[str, frozenset[str]],
    library_types: Mapping[str, frozenset[str]],
    max_count: int,
) -> tuple[str, ...]:
    """Validate up to ``max_count`` distinct basic land cards from the controller's library."""
    if max_count < 0:
        raise ValueError("max_count cannot be negative")
    if len(selected_card_ids) > max_count:
        raise ValueError(f"May choose at most {max_count} basic land cards, got {len(selected_card_ids)}")
    if len(set(selected_card_ids)) != len(selected_card_ids):
        raise ValueError("Selected library cards must be distinct")
    for cid in selected_card_ids:
        if cid not in library_types:
            raise ValueError(f"Card {cid!r} is not in the controller's library")
        supers = library_supertypes.get(cid, frozenset())
        types = library_types[cid]
        if "Basic" not in supers or "Land" not in types:
            raise ValueError(f"Card {cid!r} is not a basic land card")
    return tuple(selected_card_ids)


def resolve_surveyor_scope(
    *,
    land_counts_by_player: Mapping[str, int],
    activator: str,
    selected_card_ids: Sequence[str],
    library_supertypes: Mapping[str, frozenset[str]],
    library_types: Mapping[str, frozenset[str]],
) -> dict[str, Any]:
    """Resolve Surveyor's Scope: lands enter untapped and library always shuffles (CR 701.23a)."""
    max_count = surveyor_scope_max_search_count(land_counts_by_player, activator)
    chosen = validate_surveyor_scope_selection(
        selected_card_ids=selected_card_ids,
        library_supertypes=library_supertypes,
        library_types=library_types,
        max_count=max_count,
    )
    return {
        "max_count": max_count,
        "to_battlefield": chosen,
        "tapped": False,
        "shuffled": True,
    }


# ---------------------------------------------------------------------------
# 6. Tectonic Edge — activation threshold & nonbasic land target validation
# ---------------------------------------------------------------------------

def opponent_land_threshold_met(
    land_counts_by_player: Mapping[str, int],
    *,
    activator: str,
    opponents: Iterable[str],
    threshold: int = 4,
) -> bool:
    """Return True if at least one opponent controls ``threshold`` or more lands."""
    return any(
        player != activator and land_counts_by_player.get(player, 0) >= threshold
        for player in opponents
    )


def is_legal_nonbasic_land_target(
    *,
    supertypes: frozenset[str],
    types: frozenset[str],
) -> bool:
    """Return True if a permanent is a nonbasic land."""
    return "Land" in types and "Basic" not in supertypes


# ---------------------------------------------------------------------------
# 7. Tyrite Sanctum — legendary creature -> God +1/+1; God -> indestructible counter
# ---------------------------------------------------------------------------

def is_legal_legendary_creature_target(
    *,
    supertypes: frozenset[str],
    types: frozenset[str],
) -> bool:
    """Return True if a permanent is a legendary creature."""
    return "Legendary" in supertypes and "Creature" in types


def is_legal_god_target(*, subtypes: frozenset[str]) -> bool:
    """Return True if a permanent has the God subtype (creature or noncreature)."""
    return "God" in subtypes


def apply_tyrite_god_grant(
    *,
    supertypes: frozenset[str],
    types: frozenset[str],
    subtypes: frozenset[str],
    counters: Mapping[str, int],
) -> dict[str, Any]:
    """Add God subtype in addition to other types and place a +1/+1 counter."""
    if not is_legal_legendary_creature_target(supertypes=supertypes, types=types):
        raise ValueError("Target must be a legendary creature")
    updated_counters = dict(counters)
    updated_counters["+1/+1"] = updated_counters.get("+1/+1", 0) + 1
    return {
        "subtypes": frozenset(subtypes | {"God"}),
        "counters": updated_counters,
    }


def apply_tyrite_indestructible_counter(
    *,
    subtypes: frozenset[str],
    counters: Mapping[str, int],
) -> dict[str, int]:
    """Place an indestructible counter on a target God permanent."""
    if not is_legal_god_target(subtypes=subtypes):
        raise ValueError("Target must be a God")
    updated_counters = dict(counters)
    updated_counters["indestructible"] = updated_counters.get("indestructible", 0) + 1
    return updated_counters


# ---------------------------------------------------------------------------
# 8. Whisperwood Elemental — snapshot face-up nontoken creatures for death manifest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CreatureSnapshot:
    """Minimal permanent state for Whisperwood Elemental's CR 611.2c snapshot."""

    object_id: str
    controller: str
    is_creature: bool
    is_face_up: bool
    is_token: bool


@dataclass(frozen=True, slots=True)
class WhisperwoodDeathManifestGrant:
    """Snapshot grant of 'When this creature dies, manifest the top card of your library.'"""

    controller: str
    affected_object_ids: frozenset[str]
    expires_step: str = "cleanup"

    def triggers_for_death(self, object_id: str) -> bool:
        return object_id in self.affected_object_ids


def snapshot_whisperwood_grant(
    *,
    activator: str,
    battlefield: Sequence[CreatureSnapshot],
) -> WhisperwoodDeathManifestGrant:
    """Snapshot face-up nontoken creatures controlled by ``activator`` at resolution (CR 611.2c)."""
    eligible = frozenset(
        perm.object_id
        for perm in battlefield
        if perm.controller == activator
        and perm.is_creature
        and perm.is_face_up
        and not perm.is_token
    )
    return WhisperwoodDeathManifestGrant(
        controller=activator,
        affected_object_ids=eligible,
    )
