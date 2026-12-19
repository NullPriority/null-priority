"""Typed rules helpers for Stage A ``sa-16`` (6 newest Commander precon cards).

Cards covered:
- ``Fatespinner`` (upkeep trigger: opponent chooses draw step, main phase, or combat phase to skip)
- ``Inniaz, the Gale Force`` (flying; hybrid pump activation; 3+ flying attackers directional nonland control rotation)
- ``Master of Predicaments`` (flying; combat damage secret hand MV > 4 guess, free cast if wrong)
- ``Planeswalker's Mischief`` (sorcery-speed activation: random opponent hand reveal, exile instant/sorcery, free cast, end-step return)
- ``Psychic Battle`` (targets-chosen trigger: reveal top cards, unique greatest MV may change targets, no self-retrigger)
- ``Shared Fate`` (mandatory draw replacement into face-down opponent-library exile + linked look/play/cast permission)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Fatespinner",
    "Inniaz, the Gale Force",
    "Master of Predicaments",
    "Planeswalker's Mischief",
    "Psychic Battle",
    "Shared Fate",
)

FATESPINNER_CAPABILITY = "trigger.upkeep.opponent_choose_skip_phase_or_step"
INNIAZ_CAPABILITY = "trigger.attack_three_flyers.directional_nonland_control_rotation"
MASTER_OF_PREDICAMENTS_CAPABILITY = "trigger.combat_damage.secret_hand_mv_guess_free_cast"
PLANESWALKERS_MISCHIEF_CAPABILITY = (
    "activated.sorcery.random_opponent_hand_exile_free_cast_return"
)
PSYCHIC_BATTLE_CAPABILITY = "trigger.targets_chosen.clash_greatest_mv_change_targets"
SHARED_FATE_CAPABILITY = "replacement.draw.exile_opponent_top_face_down_linked_play"

FATESPINNER_VALID_CHOICES: tuple[str, ...] = (
    "draw_step",
    "main_phase",
    "combat_phase",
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


def _is_nonland_permanent(card: Mapping[str, Any]) -> bool:
    return "land" not in _card_types(card)


def _has_flying(card: Mapping[str, Any]) -> bool:
    keywords = card.get("keywords")
    if isinstance(keywords, (list, tuple, set, frozenset)):
        return any(str(kw).strip().casefold() == "flying" for kw in keywords)
    return bool(card.get("has_flying", False))


def _mana_value_of_card(card: Mapping[str, Any]) -> int:
    """Compute mana value per CR 202.3 / 202.3e / 709.4b.

    - ``{X}`` in a mana cost contributes 0 off the stack.
    - Split cards contribute the combined mana value of both halves.
    """
    halves = card.get("halves")
    if isinstance(halves, (list, tuple)) and halves:
        return sum(_mana_value_of_card(h) for h in halves)
    mv = card.get("mana_value")
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return int(mv)
    cost = str(card.get("mana_cost") or "")
    total = 0
    idx = 0
    while idx < len(cost):
        if cost[idx] == "{":
            end = cost.find("}", idx + 1)
            if end == -1:
                break
            sym = cost[idx + 1 : end].strip().upper()
            idx = end + 1
            if sym == "X" or sym == "Y" or sym == "Z":
                continue
            if sym.isdigit():
                total += int(sym)
            elif sym:
                total += 1
        else:
            idx += 1
    return total


# ---------------------------------------------------------------------------
# Fatespinner
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FatespinnerChoice:
    source_id: str
    opponent: str
    chosen_skip: str

    def __post_init__(self) -> None:
        if self.chosen_skip not in FATESPINNER_VALID_CHOICES:
            raise ValueError(
                f"Fatespinner choice must be one of {FATESPINNER_VALID_CHOICES}, got {self.chosen_skip!r}"
            )


def record_fatespinner_choice(
    existing_choices: Sequence[FatespinnerChoice],
    *,
    source_id: str,
    opponent: str,
    chosen_skip: str,
) -> tuple[FatespinnerChoice, ...]:
    """Record a Fatespinner upkeep choice.

    Per ruling (2004-12-01), multiple Fatespinners allow the opponent to choose
    the same step or phase for each one.
    """
    entry = FatespinnerChoice(
        source_id=source_id,
        opponent=opponent,
        chosen_skip=chosen_skip,
    )
    return (*existing_choices, entry)


def should_skip_step_or_phase(
    choices: Sequence[FatespinnerChoice],
    *,
    active_player: str,
    step_or_phase: str,
) -> bool:
    """Return True if ``active_player`` must skip ``step_or_phase`` this turn.

    Per rulings (2004-12-01):
    - Only the chosen step or phase is skipped.
    - Every instance of that step or phase is skipped, including newly added ones.
    """
    if step_or_phase not in FATESPINNER_VALID_CHOICES:
        return False
    return any(
        choice.opponent == active_player and choice.chosen_skip == step_or_phase
        for choice in choices
    )


# ---------------------------------------------------------------------------
# Inniaz, the Gale Force
# ---------------------------------------------------------------------------


def inniaz_pump_bonus(permanent: Mapping[str, Any]) -> tuple[int, int]:
    """Return ``(power, toughness)`` bonus from Inniaz's ``{2}{W/U}`` ability."""
    if bool(permanent.get("attacking", False)) and _has_flying(permanent):
        return (1, 1)
    return (0, 0)


def should_trigger_inniaz_attack(
    attacking_creatures: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> bool:
    """Return True if Inniaz's attack trigger fires (exactly once for 3+ flyers)."""
    flying_attackers = sum(
        1
        for creature in attacking_creatures
        if creature.get("controller") == controller
        and "creature" in _card_types(creature)
        and _has_flying(creature)
    )
    return flying_attackers >= 3


@dataclass(frozen=True, slots=True)
class InniazRotationResult:
    transfers: tuple[tuple[str, str, str], ...]  # (object_id, from_seat, to_seat)
    removed_from_combat: tuple[str, ...]
    indefinite_duration: bool = True
    atomic_resolution: bool = True


def resolve_inniaz_control_rotation(
    seat_order: Sequence[str],
    permanents_by_seat: Mapping[str, Sequence[Mapping[str, Any]]],
    chosen_from_seat: Mapping[str, str | None],
    *,
    attacking_ids: Iterable[str] = (),
) -> InniazRotationResult:
    """Resolve Inniaz's directional control rotation atomically.

    Per rulings (2020-06-23):
    - Each player gains control of a nonland permanent of Inniaz's controller's
      choice controlled by the player to their right (next index in ``seat_order``).
    - If a player controls no nonland permanents, the player to their left gains nothing.
    - In a 2-player game, this exchanges control of two chosen nonland permanents.
    - In multiplayer / THG, team affiliation is ignored.
    - Any attacking creature whose controller changes is removed from combat (remains tapped).
    - The control change lasts indefinitely.
    """
    n = len(seat_order)
    if n < 2:
        raise ValueError("Inniaz rotation requires at least two seats")
    attacking_set = set(attacking_ids)
    transfers: list[tuple[str, str, str]] = []
    removed: list[str] = []

    for idx, recipient in enumerate(seat_order):
        donor = seat_order[(idx + 1) % n]
        donor_nonlands = [
            perm for perm in permanents_by_seat.get(donor, ()) if _is_nonland_permanent(perm)
        ]
        if not donor_nonlands:
            continue
        chosen_id = chosen_from_seat.get(donor)
        if chosen_id is None:
            raise ValueError(
                f"Must choose a nonland permanent controlled by {donor!r} (nonlands available)"
            )
        perm = next((p for p in donor_nonlands if p.get("object_id") == chosen_id), None)
        if perm is None:
            raise ValueError(
                f"Chosen object {chosen_id!r} is not a nonland permanent controlled by {donor!r}"
            )
        transfers.append((chosen_id, donor, recipient))
        if chosen_id in attacking_set and donor != recipient:
            removed.append(chosen_id)

    return InniazRotationResult(
        transfers=tuple(transfers),
        removed_from_combat=tuple(removed),
        indefinite_duration=True,
        atomic_resolution=True,
    )


def apply_player_leave_cleanup(
    transfers: Sequence[tuple[str, str, str]],
    *,
    leaving_seat: str,
) -> tuple[tuple[str, str, str], ...]:
    """Undo control-change entries involving a player who leaves the game (CR 800.4a)."""
    return tuple(
        (obj_id, from_seat, to_seat)
        for obj_id, from_seat, to_seat in transfers
        if from_seat != leaving_seat and to_seat != leaving_seat
    )


# ---------------------------------------------------------------------------
# Master of Predicaments
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MasterOfPredicamentsResult:
    mana_value: int
    is_greater_than_four: bool
    guessed_wrong: bool
    can_cast: bool
    cast: bool
    revealed: bool
    additional_costs_allowed: bool = True
    alternative_costs_allowed: bool = False


def master_of_predicaments_mana_value(card: Mapping[str, Any]) -> int:
    """Return mana value for Master of Predicaments (X=0, split=combined)."""
    return _mana_value_of_card(card)


def resolve_master_of_predicaments(
    card: Mapping[str, Any],
    *,
    guess_greater_than_four: bool,
    choose_to_cast: bool,
    alternative_cost_chosen: bool = False,
    non_type_timing_ok: bool = True,
) -> MasterOfPredicamentsResult:
    """Resolve Master of Predicaments' combat-damage trigger.

    Per rulings (2014-07-18, 2017-04-18):
    - ``{X}`` counts as 0; split cards use combined mana value of both halves.
    - Land cards may be chosen, but cannot be played even on a wrong guess.
    - Alternative costs (e.g. bestow) cannot be paid when casting without paying mana cost.
    - Type-based timing restrictions are ignored; non-type restrictions still apply.
    - If not cast (guessed right or declined), the card is NOT revealed.
    """
    mv = master_of_predicaments_mana_value(card)
    gt4 = mv > 4
    guessed_wrong = guess_greater_than_four != gt4
    is_land = "land" in _card_types(card)
    can_cast = guessed_wrong and not is_land and non_type_timing_ok and not alternative_cost_chosen
    did_cast = can_cast and choose_to_cast
    return MasterOfPredicamentsResult(
        mana_value=mv,
        is_greater_than_four=gt4,
        guessed_wrong=guessed_wrong,
        can_cast=can_cast,
        cast=did_cast,
        revealed=did_cast,
        additional_costs_allowed=True,
        alternative_costs_allowed=False,
    )


# ---------------------------------------------------------------------------
# Planeswalker's Mischief
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MischiefExiledCard:
    source_id: str
    card_id: str
    owner: str
    controller: str
    card_types: tuple[str, ...]
    cast_already: bool = False


@dataclass(frozen=True, slots=True)
class MischiefActivationResult:
    revealed_card_id: str | None
    exiled: MischiefExiledCard | None
    returned_to_hand: bool = False


def resolve_planeswalkers_mischief_activation(
    opponent_hand: Sequence[Mapping[str, Any]],
    *,
    source_id: str,
    controller: str,
    opponent: str,
    random_index: int = 0,
    is_sorcery_speed: bool = True,
) -> MischiefActivationResult:
    """Resolve Planeswalker's Mischief's ``{3}{U}`` activated ability.

    Per rulings (2004-10-04):
    - Activate only as a sorcery.
    - If the opponent has no cards in hand, does nothing.
    - If the revealed card is an instant or sorcery, exile it with a free-cast
      permission and delayed end-step return trigger independent of the source.
    """
    if not is_sorcery_speed:
        raise ValueError("Planeswalker's Mischief can only be activated as a sorcery")
    if not opponent_hand:
        return MischiefActivationResult(revealed_card_id=None, exiled=None)
    idx = random_index % len(opponent_hand)
    card = opponent_hand[idx]
    card_id = str(card["object_id"])
    ctypes = _card_types(card)
    if ctypes & {"instant", "sorcery"}:
        exiled = MischiefExiledCard(
            source_id=source_id,
            card_id=card_id,
            owner=str(card.get("owner") or opponent),
            controller=controller,
            card_types=tuple(sorted(ctypes)),
        )
        return MischiefActivationResult(revealed_card_id=card_id, exiled=exiled)
    return MischiefActivationResult(revealed_card_id=card_id, exiled=None)


def resolve_mischief_end_step_return(
    entry: MischiefExiledCard,
    *,
    source_still_on_battlefield: bool = False,
) -> tuple[bool, str]:
    """Return ``(should_return_to_owner_hand, destination)`` at next end step.

    Per rulings (2004-10-04):
    - Leaving the battlefield does NOT stop the free-cast permission or end-step return.
    - If already cast, the card goes to its owner's graveyard and is not returned.
    """
    _ = source_still_on_battlefield
    if entry.cast_already:
        return (False, "graveyard")
    return (True, "owner_hand")


# ---------------------------------------------------------------------------
# Psychic Battle
# ---------------------------------------------------------------------------


def psychic_battle_should_trigger(*, caused_by_psychic_battle: bool) -> bool:
    """Psychic Battle does not trigger from changing targets via Psychic Battle."""
    return not caused_by_psychic_battle


@dataclass(frozen=True, slots=True)
class PsychicBattleRevealResult:
    revealed_mvs: dict[str, int]
    winner: str | None
    tied: bool


def resolve_psychic_battle_reveal(
    top_cards_by_seat: Mapping[str, Mapping[str, Any] | None],
) -> PsychicBattleRevealResult:
    """Compare revealed top cards of each player's library.

    Per rulings (2004-10-04, 2017-04-18):
    - Empty libraries reveal no card and are excluded from comparison.
    - Split cards use combined mana value of both halves.
    - Ties leave targets unchanged (``winner=None, tied=True``).
    """
    revealed: dict[str, int] = {}
    for seat, card in top_cards_by_seat.items():
        if card is None:
            continue
        revealed[seat] = _mana_value_of_card(card)
    if not revealed:
        return PsychicBattleRevealResult(revealed_mvs={}, winner=None, tied=False)
    max_mv = max(revealed.values())
    leaders = [seat for seat, mv in revealed.items() if mv == max_mv]
    if len(leaders) > 1:
        return PsychicBattleRevealResult(revealed_mvs=revealed, winner=None, tied=True)
    return PsychicBattleRevealResult(revealed_mvs=revealed, winner=leaders[0], tied=False)


def validate_psychic_battle_retarget(
    original_targets: Sequence[str],
    new_targets: Sequence[str],
    *,
    legal_targets: Iterable[str],
) -> tuple[str, ...]:
    """Validate retarget choices for Psychic Battle.

    Per rulings (2004-10-04):
    - Cannot change the number of targets.
    - Cannot choose an illegal target.
    - Cannot make something get targeted more than once (no duplicates).
    - May change all, some, or none of the targets.
    """
    if len(new_targets) != len(original_targets):
        raise ValueError(
            f"Psychic Battle cannot change target count ({len(original_targets)} -> {len(new_targets)})"
        )
    legal = set(legal_targets)
    if len(set(new_targets)) != len(new_targets):
        raise ValueError("Psychic Battle cannot make an object be targeted more than once")
    for tgt in new_targets:
        if tgt not in legal:
            raise ValueError(f"Illegal retarget choice {tgt!r}")
    return tuple(new_targets)


# ---------------------------------------------------------------------------
# Shared Fate
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SharedFateExileEntry:
    card_id: str
    owner: str
    exiled_by: str
    source_instance_id: str
    face_down: bool = True
    zone: str = "exile"


@dataclass(frozen=True, slots=True)
class SharedFateDrawResult:
    replaced: bool
    exiled_entry: SharedFateExileEntry | None
    drew_from_own_library: bool = False
    chosen_source_instance_id: str | None = None


def resolve_shared_fate_draw_replacement(
    drawing_player: str,
    *,
    chosen_opponent: str,
    opponent_libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    source_instance_id: str,
) -> SharedFateDrawResult:
    """Replace a card draw under Shared Fate.

    Per rulings (2004-12-01, 2008-08-01):
    - Mandatory replacement: players cannot draw from their own library even if
      all opponents' libraries are empty.
    - Each draw is replaced only once (by the chosen Shared Fate instance).
    - The exiled card is face down and linked to ``source_instance_id``.
    """
    if chosen_opponent == drawing_player:
        raise ValueError("Shared Fate must exile from an opponent's library, not your own")
    lib = opponent_libraries.get(chosen_opponent, ())
    if not lib:
        return SharedFateDrawResult(
            replaced=True,
            exiled_entry=None,
            drew_from_own_library=False,
            chosen_source_instance_id=source_instance_id,
        )
    top_card = lib[0]
    entry = SharedFateExileEntry(
        card_id=str(top_card["object_id"]),
        owner=str(top_card.get("owner") or chosen_opponent),
        exiled_by=drawing_player,
        source_instance_id=source_instance_id,
        face_down=True,
        zone="exile",
    )
    return SharedFateDrawResult(
        replaced=True,
        exiled_entry=entry,
        drew_from_own_library=False,
        chosen_source_instance_id=source_instance_id,
    )


def shared_fate_can_look_or_play(
    entry: SharedFateExileEntry,
    *,
    player: str,
    active_source_instance_ids: Iterable[str],
) -> bool:
    """Return True if ``player`` may look at / play / cast ``entry``.

    Per ruling (2008-08-01), each Shared Fate tracks only the cards it exiled.
    If that Shared Fate leaves the battlefield, a different Shared Fate does NOT
    grant access to previously exiled cards.
    """
    active = set(active_source_instance_ids)
    return (
        entry.zone == "exile"
        and entry.exiled_by == player
        and entry.source_instance_id in active
    )


def shared_fate_can_discard_or_cycle(entry: SharedFateExileEntry) -> bool:
    """Per ruling (2004-12-01), exiled cards are not in hand and can't be discarded or cycled."""
    _ = entry
    return False
