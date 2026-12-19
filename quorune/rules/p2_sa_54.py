"""Typed, rulings-faithful helpers for Stage A ``sa-54`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Saheeli, Radiant Creator** (``{1}{G}{U}{R}``, 4/4 Legendary Creature — Human Artificer):
  ``Whenever you cast an Artificer or artifact spell, you get {E} (an energy counter).``
  (already compiled ``exact=True`` by baseline).
  ``At the beginning of combat on your turn, you may pay {E}{E}{E}. When you do, create
  a token that's a copy of target permanent you control, except it's a 5/5 artifact
  creature in addition to its other types and has haste. Sacrifice it at the beginning
  of the next end step.``
- **Wizened Mentor** (``{1}{W}``, 2/2 Creature — Zombie Cleric):
  ``Whenever an opponent activates an ability of a permanent that isn't a mana ability,
  you create a 1/1 white Zombie creature token. This ability triggers only once each turn.``
- **Biovisionary** (``{1}{G}{U}``, 2/3 Creature — Human Wizard):
  ``At the beginning of the end step, if you control four or more creatures named
  Biovisionary, you win the game.``
- **Gond Gate** (Land — Gate):
  ``Gates you control enter untapped.``
  ``{T}: Add {C}.`` (already compiled ``exact=True`` by baseline).
  ``{T}: Add one mana of any color that a Gate you control could produce.``
- **Happily Ever After** (``{2}{W}``, Enchantment):
  ``When this enchantment enters, each player gains 5 life and draws a card.``
  (already compiled ``exact=True`` by baseline).
  ``At the beginning of your upkeep, if there are five colors among permanents you
  control, there are six or more card types among permanents you control and/or cards
  in your graveyard, and your life total is greater than or equal to your starting life
  total, you win the game.``
- **Maze's End** (Land):
  ``This land enters tapped.`` (already compiled ``exact=True`` by baseline).
  ``{T}: Add {C}.`` (already compiled ``exact=True`` by baseline).
  ``{3}, {T}, Return this land to its owner's hand: Search your library for a Gate card,
  put it onto the battlefield, then shuffle. If you control ten or more Gates with
  different names, you win the game.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-54"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Saheeli, Radiant Creator",
    "Wizened Mentor",
    "Biovisionary",
    "Gond Gate",
    "Happily Ever After",
    "Maze's End",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_54.py).
CAPABILITY_SAHEELI_COMBAT_COPY = (
    "trigger.combat.optional_energy_reflexive_copy_5_5_haste_sac"
)
CAPABILITY_WIZENED_MENTOR_TRIGGER = (
    "trigger.opponent_nonmana_activation.zombie_token_once_per_turn"
)
CAPABILITY_BIOVISIONARY_WIN = "trigger.end_step.four_creatures_named_biovisionary_win"
CAPABILITY_GOND_GATE_UNTAPPED = "static.gates_you_control_enter_untapped"
CAPABILITY_GOND_GATE_MANA = "mana.activated.any_color_gate_you_control_could_produce"
CAPABILITY_HAPPILY_EVER_AFTER_WIN = (
    "trigger.upkeep.five_colors_six_card_types_starting_life_win"
)
CAPABILITY_MAZES_END_ACTIVATE = (
    "activated.return_self_search_gate_ten_distinct_gates_win"
)

SAHEELI_ENERGY_COST = 3
BIOVISIONARY_REQUIRED_COUNT = 4
MAZES_END_DISTINCT_GATES_REQUIRED = 10
HAPPILY_REQUIRED_CARD_TYPES = 6
ALL_FIVE_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})
HAPPILY_CARD_TYPES: frozenset[str] = frozenset(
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
    }
)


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


def _is_gate_type_line(type_line: str) -> bool:
    _, subtypes = _split_type_line(type_line)
    return "gate" in subtypes


# ---------------------------------------------------------------------------
# 1. Saheeli, Radiant Creator
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SaheeliCopyResolution:
    paid_energy: bool
    remaining_energy: int
    reflexive_triggered: bool
    token_created: bool
    token_name: str | None
    token_power: int | None
    token_toughness: int | None
    token_types: tuple[str, ...]
    token_subtypes: tuple[str, ...]
    token_keywords: tuple[str, ...]
    sacrifice_at_next_end_step: bool


def resolve_saheeli_combat_copy(
    *,
    available_energy: int,
    choose_to_pay: bool,
    target_permanent: Mapping[str, object] | None = None,
    target_controller: str | None = None,
    controller: str = "p1",
) -> SaheeliCopyResolution:
    """Resolve Saheeli's beginning-of-combat optional ``{E}{E}{E}`` reflexive copy trigger.

    Rulings verified:
    - Energy counters are player counters; you can't pay more than you have (no partial/multi-pay).
    - Because the clause says "When you do", paying ``{E}{E}{E}`` puts a reflexive trigger
      on the stack that targets a permanent you control.
    - The token copies original printed characteristics (or copy value if copying something else),
      except it is a 5/5 artifact creature in addition to its other types, has haste, and is
      sacrificed at the beginning of the next end step.
    """
    if isinstance(available_energy, bool) or not isinstance(available_energy, int) or available_energy < 0:
        raise GameRuleError("available_energy must be a non-negative integer")
    if not choose_to_pay or available_energy < SAHEELI_ENERGY_COST:
        return SaheeliCopyResolution(
            paid_energy=False,
            remaining_energy=available_energy,
            reflexive_triggered=False,
            token_created=False,
            token_name=None,
            token_power=None,
            token_toughness=None,
            token_types=(),
            token_subtypes=(),
            token_keywords=(),
            sacrifice_at_next_end_step=False,
        )
    remaining = available_energy - SAHEELI_ENERGY_COST
    if target_permanent is None or (target_controller is not None and target_controller != controller):
        return SaheeliCopyResolution(
            paid_energy=True,
            remaining_energy=remaining,
            reflexive_triggered=True,
            token_created=False,
            token_name=None,
            token_power=None,
            token_toughness=None,
            token_types=(),
            token_subtypes=(),
            token_keywords=(),
            sacrifice_at_next_end_step=False,
        )
    raw_type_line = str(target_permanent.get("type_line") or "")
    primary, subtypes = _split_type_line(raw_type_line)
    # Remove supertypes that aren't card types? Keep original types plus artifact & creature.
    merged_types = tuple(sorted(primary | {"artifact", "creature"}))
    merged_subtypes = tuple(sorted(subtypes))
    raw_keywords = target_permanent.get("keywords") or ()
    merged_keywords = tuple(
        sorted({str(kw).strip().casefold() for kw in raw_keywords if str(kw).strip()} | {"haste"})
    )
    return SaheeliCopyResolution(
        paid_energy=True,
        remaining_energy=remaining,
        reflexive_triggered=True,
        token_created=True,
        token_name=str(target_permanent.get("name") or ""),
        token_power=5,
        token_toughness=5,
        token_types=merged_types,
        token_subtypes=merged_subtypes,
        token_keywords=merged_keywords,
        sacrifice_at_next_end_step=True,
    )


# ---------------------------------------------------------------------------
# 2. Wizened Mentor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WizenedMentorResult:
    triggered: bool
    tokens_created: int
    token_color: str | None
    token_subtype: str | None
    token_power: int | None
    token_toughness: int | None
    triggered_this_turn_after: bool


def evaluate_wizened_mentor_trigger(
    *,
    activator: str,
    controller: str,
    source_is_permanent: bool,
    is_mana_ability: bool,
    already_triggered_this_turn: bool,
) -> WizenedMentorResult:
    """Evaluate Wizened Mentor's once-each-turn opponent nonmana activation trigger."""
    if (
        activator == controller
        or not source_is_permanent
        or is_mana_ability
        or already_triggered_this_turn
    ):
        return WizenedMentorResult(
            triggered=False,
            tokens_created=0,
            token_color=None,
            token_subtype=None,
            token_power=None,
            token_toughness=None,
            triggered_this_turn_after=already_triggered_this_turn,
        )
    return WizenedMentorResult(
        triggered=True,
        tokens_created=1,
        token_color="W",
        token_subtype="Zombie",
        token_power=1,
        token_toughness=1,
        triggered_this_turn_after=True,
    )


# ---------------------------------------------------------------------------
# 3. Biovisionary
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BiovisionaryCheck:
    qualifying_count: int
    triggers: bool
    wins_on_resolution: bool


def check_biovisionary_end_step(
    controlled_creatures: Sequence[Mapping[str, object]],
    *,
    at_trigger: bool = True,
    at_resolution: bool | None = None,
    resolution_creatures: Sequence[Mapping[str, object]] | None = None,
) -> BiovisionaryCheck:
    """Evaluate Biovisionary's intervening-``if`` end step trigger.

    Rulings verified:
    - Token creatures that are copies of Biovisionary count.
    - If fewer than 4 creatures named Biovisionary are controlled at the beginning of
      the end step, the ability does not trigger.
    - If fewer than 4 are controlled on resolution, the ability does nothing.
    """

    def _count(items: Sequence[Mapping[str, object]]) -> int:
        count = 0
        for perm in items:
            primary, _ = _split_type_line(str(perm.get("type_line") or ""))
            if "creature" in primary and str(perm.get("name") or "") == "Biovisionary":
                count += 1
        return count

    initial_count = _count(controlled_creatures)
    triggers = bool(at_trigger and initial_count >= BIOVISIONARY_REQUIRED_COUNT)
    if not triggers:
        return BiovisionaryCheck(
            qualifying_count=initial_count,
            triggers=False,
            wins_on_resolution=False,
        )
    if resolution_creatures is not None:
        res_count = _count(resolution_creatures)
    elif at_resolution is False:
        res_count = 0
    else:
        res_count = initial_count
    return BiovisionaryCheck(
        qualifying_count=res_count,
        triggers=True,
        wins_on_resolution=res_count >= BIOVISIONARY_REQUIRED_COUNT,
    )


# ---------------------------------------------------------------------------
# 4. Gond Gate
# ---------------------------------------------------------------------------


def should_gate_enter_untapped(
    *,
    type_line: str,
    entrant_controller: str,
    gond_gate_controller: str,
) -> bool:
    """Return True if Gond Gate replaces a Gate's entry to be untapped."""
    return entrant_controller == gond_gate_controller and _is_gate_type_line(type_line)


def gond_gate_producible_colors(
    controlled_permanents: Sequence[Mapping[str, object]],
) -> tuple[str, ...]:
    """Return sorted colors (``W, U, B, R, G``) that any Gate you control could produce."""
    colors: set[str] = set()
    for perm in controlled_permanents:
        if not _is_gate_type_line(str(perm.get("type_line") or "")):
            continue
        for symbol in perm.get("producible_colors") or ():
            upper = str(symbol).strip().upper().strip("{}")
            if upper in ALL_FIVE_COLORS:
                colors.add(upper)
    return tuple(sorted(colors))


# ---------------------------------------------------------------------------
# 5. Happily Ever After
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HappilyEverAfterCheck:
    colors_found: tuple[str, ...]
    has_all_five_colors: bool
    card_types_found: tuple[str, ...]
    has_six_card_types: bool
    life_ok: bool
    triggers_and_wins: bool


def _extract_primary_card_types(type_line: str) -> set[str]:
    primary, _ = _split_type_line(type_line)
    return set(primary & HAPPILY_CARD_TYPES)


def check_happily_ever_after_upkeep(
    *,
    controlled_permanents: Sequence[Mapping[str, object]],
    graveyard_cards: Sequence[Mapping[str, object]],
    life_total: int,
    starting_life_total: int = 40,
) -> HappilyEverAfterCheck:
    """Evaluate Happily Ever After's intervening-``if`` upkeep win condition.

    Rulings verified:
    - Supertypes (legendary, basic, snow) are NOT card types.
    - Lands are normally colorless unless granted a color.
    - Adventurer alternative characteristics in graveyard are ignored (caller supplies
      the card's main ``type_line`` only).
    - All three clauses (5 colors, 6+ card types, life >= starting life) must hold.
    """
    colors: set[str] = set()
    card_types: set[str] = set()
    for perm in controlled_permanents:
        for color in perm.get("colors") or ():
            upper = str(color).strip().upper().strip("{}")
            if upper in ALL_FIVE_COLORS:
                colors.add(upper)
        card_types.update(_extract_primary_card_types(str(perm.get("type_line") or "")))
    for card in graveyard_cards:
        # Ignore alternative adventurer characteristics per Scryfall ruling #38652.
        card_types.update(_extract_primary_card_types(str(card.get("type_line") or "")))
    has_five = ALL_FIVE_COLORS.issubset(colors)
    has_six = len(card_types) >= HAPPILY_REQUIRED_CARD_TYPES
    life_ok = life_total >= starting_life_total
    return HappilyEverAfterCheck(
        colors_found=tuple(sorted(colors)),
        has_all_five_colors=has_five,
        card_types_found=tuple(sorted(card_types)),
        has_six_card_types=has_six,
        life_ok=life_ok,
        triggers_and_wins=has_five and has_six and life_ok,
    )


# ---------------------------------------------------------------------------
# 6. Maze's End
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MazesEndResolution:
    returned_self_as_cost: bool
    gate_found: str | None
    library_shuffled: bool
    distinct_gate_names: tuple[str, ...]
    counts_as_land_drop: bool
    wins_game: bool


def resolve_mazes_end_activation(
    *,
    library_cards: Sequence[Mapping[str, object]],
    controlled_permanents_after_put: Sequence[Mapping[str, object]],
    chosen_gate_name: str | None = None,
) -> MazesEndResolution:
    """Resolve Maze's End's activated ability.

    Rulings verified:
    - Returning Maze's End to its owner's hand is part of the activation cost.
    - Putting a Gate onto the battlefield does not count as the turn's land play.
    - Duplicate Gate names are ignored when counting toward 10 distinct Gates.
    - Win check happens on resolution even if no Gate was found in the library.
    """
    available_gates = [
        str(card.get("name") or "")
        for card in library_cards
        if _is_gate_type_line(str(card.get("type_line") or "")) and str(card.get("name") or "")
    ]
    found: str | None = None
    if chosen_gate_name is not None:
        if chosen_gate_name not in available_gates:
            raise GameRuleError(f"Chosen card {chosen_gate_name!r} is not a Gate card in library")
        found = chosen_gate_name
    elif available_gates:
        found = available_gates[0]

    distinct_names = sorted(
        {
            str(perm.get("name") or "")
            for perm in controlled_permanents_after_put
            if _is_gate_type_line(str(perm.get("type_line") or "")) and str(perm.get("name") or "")
        }
    )
    if found and found not in distinct_names:
        distinct_names.append(found)
        distinct_names.sort()
    distinct_tuple = tuple(distinct_names)
    return MazesEndResolution(
        returned_self_as_cost=True,
        gate_found=found,
        library_shuffled=True,
        distinct_gate_names=distinct_tuple,
        counts_as_land_drop=False,
        wins_game=len(distinct_tuple) >= MAZES_END_DISTINCT_GATES_REQUIRED,
    )


__all__ = [
    "ALL_FIVE_COLORS",
    "BIOVISIONARY_REQUIRED_COUNT",
    "BiovisionaryCheck",
    "CAPABILITY_BIOVISIONARY_WIN",
    "CAPABILITY_GOND_GATE_MANA",
    "CAPABILITY_GOND_GATE_UNTAPPED",
    "CAPABILITY_HAPPILY_EVER_AFTER_WIN",
    "CAPABILITY_MAZES_END_ACTIVATE",
    "CAPABILITY_SAHEELI_COMBAT_COPY",
    "CAPABILITY_WIZENED_MENTOR_TRIGGER",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "HAPPILY_CARD_TYPES",
    "HAPPILY_REQUIRED_CARD_TYPES",
    "HappilyEverAfterCheck",
    "MAZES_END_DISTINCT_GATES_REQUIRED",
    "MazesEndResolution",
    "SAHEELI_ENERGY_COST",
    "SCHEMA_VERSION",
    "SaheeliCopyResolution",
    "WizenedMentorResult",
    "check_biovisionary_end_step",
    "check_happily_ever_after_upkeep",
    "evaluate_wizened_mentor_trigger",
    "gond_gate_producible_colors",
    "resolve_mazes_end_activation",
    "resolve_saheeli_combat_copy",
    "should_gate_enter_untapped",
]
