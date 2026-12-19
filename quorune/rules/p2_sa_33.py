"""Typed rules helpers for Stage A ``sa-33`` (6 newest Commander precon cards).

Residual cards wired:
- ``Eriette of the Charmed Apple``:
  Static ability (``front:n1``): Each creature that's enchanted by an Aura you control
  can't attack you or planeswalkers you control. (End-step drain trigger ``front:n2``
  is already ``exact`` and preserved untouched.)
- ``Expansion Algorithm``:
  Spell ability (``front:n1``): Proliferate X times.
- ``Fateful Tempest``:
  Spell ability (``front:n1``): Council's dilemma — vote past or present; mill & burn
  for past votes, impulse-exile until end of next turn for present votes.
- ``Forum Filibuster``:
  Triggered ability (``front:n1``): Upkeep create 2/1 W/B Inkling with flying, with
  reflexive trigger returning up to one target Aura or Equipment from graveyard
  attached to that token.
- ``Furygale Flocking``:
  Spell ability (``front:n2``): For each opponent, create two 3/3 U/R Elemental tokens
  with flying that attack that opponent this turn if able and gain haste until end of
  turn. (Self cost reduction ``front:n1`` is already ``exact`` and preserved untouched.)

Already-``exact`` card (left untouched, no handler registered):
- ``Entrancing Melody``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Eriette of the Charmed Apple",
    "Expansion Algorithm",
    "Fateful Tempest",
    "Forum Filibuster",
    "Furygale Flocking",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Entrancing Melody",)

ERIETTE_CAPABILITY = "static.aura_enchanted_cant_attack_controller_or_planeswalkers"
EXPANSION_ALGORITHM_CAPABILITY = "spell.proliferate_x_times"
FATEFUL_TEMPEST_CAPABILITY = "spell.councils_dilemma_past_mill_burn_present_impulse"
FORUM_FILIBUSTER_CAPABILITY = (
    "trigger.upkeep.create_inkling_reflexive_return_aura_or_equipment"
)
FURYGALE_FLOCKING_CAPABILITY = (
    "spell.per_opponent_create_two_elementals_flying_attack_if_able_haste"
)

_ATTACHABLE_SUBTYPES = frozenset({"aura", "equipment"})
_VALID_TEMPEST_VOTES = frozenset({"past", "present"})


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _subtypes_from_type_line(type_line: str) -> frozenset[str]:
    if "—" in type_line:
        right = type_line.split("—", 1)[1]
    elif "-" in type_line:
        right = type_line.split("-", 1)[1]
    else:
        return frozenset()
    return _normalize_tokens(right.split())


def _is_aura_or_equipment(card: Mapping[str, Any]) -> bool:
    subtypes_raw = card.get("subtypes")
    if isinstance(subtypes_raw, (list, tuple, set, frozenset)):
        subtypes = _normalize_tokens(subtypes_raw)
    else:
        subtypes = _subtypes_from_type_line(str(card.get("type_line") or ""))
    return bool(subtypes & _ATTACHABLE_SUBTYPES)


# ---------------------------------------------------------------------------
# Eriette of the Charmed Apple
# ---------------------------------------------------------------------------


def eriette_prevents_attack(
    *,
    enchanting_aura_controllers: Sequence[str],
    eriette_controller: str,
    defender_kind: str,
    defender_controller: str,
) -> bool:
    """Return True if Eriette's static ability forbids attacking the declared defender.

    CR 303.4, 508.1c, 611.3a, 613.1:
    - Any Aura controlled by ``eriette_controller`` attached to the attacking creature
      (including Role tokens created by ``eriette_controller`` on an opponent's creature)
      blocks attacks against ``eriette_controller`` or planeswalkers they control.
    - Attacks against other players, their planeswalkers, or battles are permitted.
    """
    if defender_kind not in {"player", "planeswalker", "battle"}:
        raise ValueError(f"Unsupported defender_kind: {defender_kind!r}")
    if eriette_controller not in enchanting_aura_controllers:
        return False
    if defender_kind in {"player", "planeswalker"} and defender_controller == eriette_controller:
        return True
    return False


def eriette_end_step_drain_amount(aura_controllers_on_battlefield: Sequence[str], controller: str) -> int:
    """Count Auras controlled by ``controller`` as the end-step trigger resolves (2023-09-01 ruling)."""
    return sum(1 for owner in aura_controllers_on_battlefield if owner == controller)


# ---------------------------------------------------------------------------
# Expansion Algorithm
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExpansionAlgorithmResult:
    iterations_completed: int
    permanent_counters: dict[str, dict[str, int]]
    player_counters: dict[str, dict[str, int]]


def resolve_expansion_algorithm_proliferate(
    *,
    announced_x: int,
    iteration_choices: Sequence[tuple[Sequence[str], Sequence[str]]],
    permanent_counters: Mapping[str, Mapping[str, int]],
    player_counters: Mapping[str, Mapping[str, int]],
    permanent_zones: Mapping[str, str] | None = None,
) -> ExpansionAlgorithmResult:
    """Resolve ``Proliferate X times.`` (CR 107.3a, 701.34a, 701.34b).

    Each iteration in ``iteration_choices`` is ``(chosen_permanents, chosen_players)``.
    - Each chosen permanent must be on the battlefield and already have >=1 counter.
    - Each chosen player must already have >=1 counter.
    - Every chosen object/player gets +1 of *every* kind of counter it already has.
    - Different iterations may pick different subsets (including empty sets).
    """
    if isinstance(announced_x, bool) or not isinstance(announced_x, int) or announced_x < 0:
        raise ValueError(f"announced_x must be a non-negative integer, got {announced_x!r}")
    if len(iteration_choices) != announced_x:
        raise ValueError(
            f"Expected {announced_x} proliferate choice iterations, got {len(iteration_choices)}"
        )

    perm_state: dict[str, dict[str, int]] = {
        pid: dict(counters) for pid, counters in permanent_counters.items()
    }
    player_state: dict[str, dict[str, int]] = {
        pid: dict(counters) for pid, counters in player_counters.items()
    }

    for chosen_perms, chosen_players in iteration_choices:
        for perm_id in dict.fromkeys(chosen_perms):
            if permanent_zones is not None and permanent_zones.get(perm_id) != "battlefield":
                raise ValueError(
                    f"Cannot proliferate {perm_id!r} outside the battlefield "
                    f"(zone={permanent_zones.get(perm_id)!r})"
                )
            existing = perm_state.get(perm_id)
            if not existing or not any(v > 0 for v in existing.values()):
                raise ValueError(f"Cannot proliferate permanent {perm_id!r} with no counters")
            for kind, count in list(existing.items()):
                if count > 0:
                    existing[kind] = count + 1
        for player_id in dict.fromkeys(chosen_players):
            existing = player_state.get(player_id)
            if not existing or not any(v > 0 for v in existing.values()):
                raise ValueError(f"Cannot proliferate player {player_id!r} with no counters")
            for kind, count in list(existing.items()):
                if count > 0:
                    existing[kind] = count + 1

    return ExpansionAlgorithmResult(
        iterations_completed=announced_x,
        permanent_counters=perm_state,
        player_counters=player_state,
    )


# ---------------------------------------------------------------------------
# Fateful Tempest
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FatefulTempestResult:
    past_votes: int
    present_votes: int
    milled_cards: tuple[Mapping[str, Any], ...]
    damage_per_opponent: int
    damage_by_opponent: dict[str, int]
    exiled_playable: tuple[Mapping[str, Any], ...]
    playable_until_turn: int
    remaining_library: tuple[Mapping[str, Any], ...]


def resolve_fateful_tempest(
    *,
    controller: str,
    turn_order_players: Sequence[str],
    votes: Mapping[str, str],
    library: Sequence[Mapping[str, Any]],
    opponents: Sequence[str],
    controller_next_turn_number: int,
) -> FatefulTempestResult:
    """Resolve Fateful Tempest's Council's dilemma (CR 207.2c, 701.38, 701.17, 202.3e).

    - Players vote strictly starting with ``controller`` in turn order.
    - Every player must vote ``"past"`` or ``"present"`` (no abstaining).
    - Mill 1 per ``past`` vote; deal damage to each opponent equal to total mana value
      milled (treating ``{X}`` as 0 per ruling).
    - Exile 1 per ``present`` vote; playable until end of controller's next turn.
    """
    if not turn_order_players or turn_order_players[0] != controller:
        raise ValueError("turn_order_players must start with the spell's controller")
    if set(votes.keys()) != set(turn_order_players):
        raise ValueError("Every player must vote exactly once; abstaining is not allowed")

    past_votes = 0
    present_votes = 0
    for player in turn_order_players:
        raw_vote = votes[player]
        if not isinstance(raw_vote, str):
            raise ValueError(f"Invalid vote from {player!r}: {raw_vote!r}")
        vote = raw_vote.strip().casefold()
        if vote not in _VALID_TEMPEST_VOTES:
            raise ValueError(f"Vote from {player!r} must be 'past' or 'present', got {raw_vote!r}")
        if vote == "past":
            past_votes += 1
        else:
            present_votes += 1

    milled = tuple(library[:past_votes])
    after_mill = library[past_votes:]
    total_mv = 0
    for card in milled:
        raw_mv = card.get("mana_value", 0)
        if isinstance(raw_mv, bool) or not isinstance(raw_mv, (int, float)) or raw_mv < 0:
            raise ValueError(f"Invalid mana_value for milled card: {raw_mv!r}")
        # X in mana cost is treated as 0 (already reflected in Scryfall mana_value).
        total_mv += int(raw_mv)

    exiled = tuple(after_mill[:present_votes])
    remaining = tuple(after_mill[present_votes:])
    damage_map = {opp: total_mv for opp in opponents if opp != controller}

    return FatefulTempestResult(
        past_votes=past_votes,
        present_votes=present_votes,
        milled_cards=milled,
        damage_per_opponent=total_mv,
        damage_by_opponent=damage_map,
        exiled_playable=exiled,
        playable_until_turn=controller_next_turn_number,
        remaining_library=remaining,
    )


# ---------------------------------------------------------------------------
# Forum Filibuster
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForumFilibusterToken:
    token_id: str
    controller: str
    name: str = "Inkling"
    power: int = 2
    toughness: int = 1
    colors: tuple[str, ...] = ("W", "B")
    keywords: tuple[str, ...] = ("flying",)


@dataclass(frozen=True, slots=True)
class ForumFilibusterUpkeepResult:
    token: ForumFilibusterToken | None
    reflexive_triggered: bool
    initial_targets_required: int = 0


@dataclass(frozen=True, slots=True)
class ForumFilibusterReflexiveResult:
    returned_card_id: str | None
    attached_to_token_id: str | None
    reason: str


def resolve_forum_filibuster_upkeep(
    *,
    controller: str,
    token_id: str,
    token_created: bool = True,
) -> ForumFilibusterUpkeepResult:
    """Resolve the upkeep trigger (CR 603.12): no target chosen on initial trigger."""
    if not token_created:
        return ForumFilibusterUpkeepResult(token=None, reflexive_triggered=False)
    token = ForumFilibusterToken(token_id=token_id, controller=controller)
    return ForumFilibusterUpkeepResult(token=token, reflexive_triggered=True)


def resolve_forum_filibuster_reflexive(
    *,
    controller: str,
    token_id: str,
    target_card: Mapping[str, Any] | None,
    token_on_battlefield: bool = True,
) -> ForumFilibusterReflexiveResult:
    """Resolve the reflexive ``When you do`` trigger (CR 303.4f, 301.5c, 603.12a)."""
    if target_card is None:
        return ForumFilibusterReflexiveResult(
            returned_card_id=None,
            attached_to_token_id=None,
            reason="no_target_chosen",
        )
    owner = target_card.get("owner")
    if owner is not None and owner != controller:
        raise ValueError(f"Target card owner {owner!r} does not match controller {controller!r}")
    zone = target_card.get("zone", "graveyard")
    if zone != "graveyard":
        raise ValueError(f"Target card must be in graveyard, got zone={zone!r}")
    if not _is_aura_or_equipment(target_card):
        raise ValueError(
            f"Target card must be an Aura or Equipment, got type_line={target_card.get('type_line')!r}"
        )
    if not token_on_battlefield:
        return ForumFilibusterReflexiveResult(
            returned_card_id=None,
            attached_to_token_id=None,
            reason="token_no_longer_on_battlefield",
        )
    card_id = str(target_card.get("card_id") or target_card.get("id") or target_card.get("name"))
    return ForumFilibusterReflexiveResult(
        returned_card_id=card_id,
        attached_to_token_id=token_id,
        reason="returned_and_attached",
    )


# ---------------------------------------------------------------------------
# Furygale Flocking
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FurygaleTokenSpec:
    token_id: str
    controller: str
    must_attack_opponent: str
    name: str = "Elemental"
    power: int = 3
    toughness: int = 3
    colors: tuple[str, ...] = ("U", "R")
    keywords: tuple[str, ...] = ("flying",)
    temporary_keywords_eot: tuple[str, ...] = ("haste",)


@dataclass(frozen=True, slots=True)
class FurygaleAttackDecision:
    legal: bool
    reason: str


def furygale_flocking_total_cost_generic(
    instant_and_sorcery_in_graveyard: int,
    *,
    base_generic: int = 8,
) -> int:
    """Compute generic portion of total cost after reduction (CR 601.2f).

    Mana value remains 10 regardless of the cost reduction.
    """
    if (
        isinstance(instant_and_sorcery_in_graveyard, bool)
        or not isinstance(instant_and_sorcery_in_graveyard, int)
        or instant_and_sorcery_in_graveyard < 0
    ):
        raise ValueError("instant_and_sorcery_in_graveyard must be a non-negative integer")
    return max(0, base_generic - instant_and_sorcery_in_graveyard)


def create_furygale_flocking_tokens(
    *,
    controller: str,
    opponents: Sequence[str],
) -> tuple[FurygaleTokenSpec, ...]:
    """Create two 3/3 U/R Elemental tokens with flying & haste per opponent."""
    tokens: list[FurygaleTokenSpec] = []
    idx = 1
    for opponent in opponents:
        if opponent == controller:
            continue
        for _ in range(2):
            tokens.append(
                FurygaleTokenSpec(
                    token_id=f"furygale-elemental-{idx}",
                    controller=controller,
                    must_attack_opponent=opponent,
                )
            )
            idx += 1
    return tuple(tokens)


def evaluate_furygale_token_attack_legality(
    token: FurygaleTokenSpec,
    *,
    chosen_defender_kind: str | None,
    chosen_defender_id: str | None,
    tapped: bool = False,
    cant_attack: bool = False,
    can_attack_assigned_opponent: bool = True,
    cost_to_attack_assigned_only: bool = False,
    cost_to_attack_at_all: bool = False,
) -> FurygaleAttackDecision:
    """Validate whether a Furygale Elemental token's attack declaration satisfies CR 508.1d.

    Matches all four 2026-03-20 rulings:
    1. Must attack the assigned opponent *player* if able (not planeswalker/battle).
    2. If tapped or affected by a "can't attack" effect, doesn't attack.
    3. If it can't attack the assigned opponent (or there's a cost only to attack that
       opponent), controller may attack any other legal defender or not attack.
    4. If there's a cost to attack at all, the token must attack the assigned opponent
       or not attack.
    """
    is_attacking = chosen_defender_kind is not None
    if not is_attacking:
        if tapped or cant_attack or not can_attack_assigned_opponent:
            return FurygaleAttackDecision(legal=True, reason="exempt_cant_attack")
        if cost_to_attack_assigned_only or cost_to_attack_at_all:
            return FurygaleAttackDecision(legal=True, reason="exempt_optional_cost")
        return FurygaleAttackDecision(legal=False, reason="must_attack_assigned_opponent")

    if tapped or cant_attack:
        return FurygaleAttackDecision(legal=False, reason="token_unable_to_attack")

    attacking_assigned_player = (
        chosen_defender_kind == "player" and chosen_defender_id == token.must_attack_opponent
    )
    if attacking_assigned_player:
        return FurygaleAttackDecision(legal=True, reason="satisfies_requirement")

    if cost_to_attack_at_all:
        return FurygaleAttackDecision(
            legal=False,
            reason="cost_to_attack_at_all_restricts_to_assigned_or_none",
        )
    if not can_attack_assigned_opponent or cost_to_attack_assigned_only:
        return FurygaleAttackDecision(legal=True, reason="free_choice_assigned_unavailable")
    return FurygaleAttackDecision(legal=False, reason="must_attack_assigned_player_not_other")


__all__ = [
    "ALREADY_EXACT_CARDS",
    "ERIETTE_CAPABILITY",
    "EXPANSION_ALGORITHM_CAPABILITY",
    "ExpansionAlgorithmResult",
    "FAMILY_CARDS",
    "FATEFUL_TEMPEST_CAPABILITY",
    "FURYGALE_FLOCKING_CAPABILITY",
    "FORUM_FILIBUSTER_CAPABILITY",
    "FatefulTempestResult",
    "ForumFilibusterReflexiveResult",
    "ForumFilibusterToken",
    "ForumFilibusterUpkeepResult",
    "FurygaleAttackDecision",
    "FurygaleTokenSpec",
    "create_furygale_flocking_tokens",
    "eriette_end_step_drain_amount",
    "eriette_prevents_attack",
    "evaluate_furygale_token_attack_legality",
    "furygale_flocking_total_cost_generic",
    "resolve_expansion_algorithm_proliferate",
    "resolve_fateful_tempest",
    "resolve_forum_filibuster_reflexive",
    "resolve_forum_filibuster_upkeep",
]
