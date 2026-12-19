"""Typed rules helpers for Stage A ``sa-03`` cards (2026-11-13 TRC precon batch).

Covers the 5 residual cards in ``sa-03`` (``Curzon Dax, Bound by Blood`` is already
``exact`` in the baseline compiler and is left untouched):
- Command Chair (front:n3; front:n1/n2 already exact)
- Commander Spock (front:n1)
- Concerted Effort (front:n1)
- Conquest Mission (front:n1)
- Ensign Harry Kim, Operations (front:n1; front:n2 already exact)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Command Chair",
    "Commander Spock",
    "Concerted Effort",
    "Conquest Mission",
    "Curzon Dax, Bound by Blood",
    "Ensign Harry Kim, Operations",
)

RESIDUAL_CARDS: tuple[str, ...] = (
    "Command Chair",
    "Commander Spock",
    "Concerted Effort",
    "Conquest Mission",
    "Ensign Harry Kim, Operations",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Curzon Dax, Bound by Blood",)

VALID_MANA_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})

CONCERTED_EFFORT_BASE_KEYWORDS: frozenset[str] = frozenset(
    {
        "flying",
        "fear",
        "first strike",
        "double strike",
        "trample",
        "vigilance",
    }
)

BORG_TOKEN_SPEC: dict[str, Any] = {
    "name": "Borg",
    "power": 1,
    "toughness": 1,
    "colors": (),
    "types": ("artifact", "creature"),
    "subtypes": ("Borg",),
}


@dataclass(frozen=True, slots=True)
class ManaAdditionResult:
    """Result of resolving Command Chair's dynamic mana ability."""

    color: str
    amount: int
    is_mana_ability: bool = True
    uses_stack: bool = False


@dataclass(frozen=True, slots=True)
class SpockTriggerResult:
    """Result of resolving Commander Spock's Strange new worlds trigger."""

    revealed_card: Mapping[str, Any] | None
    action: str
    unique_land_count: int
    chosen_x: int | None = None
    ignores_type_timing: bool = False
    while_resolving: bool = False
    tapped: bool = False
    still_on_top: bool = False
    drew_card: bool = False


@dataclass(frozen=True, slots=True)
class ConcertedEffortResult:
    """Result of resolving Concerted Effort's upkeep trigger."""

    shared_keywords: tuple[str, ...]
    granted_by_object_id: dict[str, tuple[str, ...]]
    duration: str = "until_end_of_turn"
    persists_if_source_leaves: bool = True
    triggers_per_upkeep: int = 1


@dataclass(frozen=True, slots=True)
class ConquestMissionResult:
    """Result of resolving Conquest Mission's nontoken artifact ETB trigger."""

    triggered: bool
    counter_added: bool
    quest_counters: int
    tokens_created: int
    token_spec: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class EnsignKimResult:
    """Result of resolving Ensign Harry Kim, Operations's intervening-if trigger."""

    triggered: bool
    resolved: bool
    counters_added: int
    effective_entering_power: int | None = None
    effective_ensign_power: int | None = None


def _primary_types(card: Mapping[str, Any]) -> frozenset[str]:
    raw_types = card.get("types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        return frozenset(str(t).strip().casefold() for t in raw_types if str(t).strip())
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def effective_mana_value_x_zero(card: Mapping[str, Any]) -> int:
    """Return a card's mana value with X treated as 0 (CR 202.3e / Scryfall rulings)."""
    mv = int(card.get("mana_value", 0))
    if mv < 0:
        raise ValueError(f"mana_value must be non-negative, got {mv!r}")
    return mv


# ---------------------------------------------------------------------------
# Command Chair
# ---------------------------------------------------------------------------


def is_commander_permanent(permanent: Mapping[str, Any]) -> bool:
    """Return True if ``permanent`` is any player's commander (not only the controller's)."""
    return bool(permanent.get("is_commander", False))


def command_chair_x_value(
    battlefield: Sequence[Mapping[str, Any]],
    controller: str,
) -> int:
    """Return the greatest mana value among commanders controlled by ``controller``."""
    values = [
        effective_mana_value_x_zero(perm)
        for perm in battlefield
        if perm.get("controller") == controller and is_commander_permanent(perm)
    ]
    return max(values, default=0)


def resolve_command_chair_mana(
    battlefield: Sequence[Mapping[str, Any]],
    controller: str,
    color: str,
) -> ManaAdditionResult:
    """Resolve Command Chair's last ability as a mana ability that does not use the stack."""
    norm_color = color.strip().upper()
    if norm_color not in VALID_MANA_COLORS:
        raise ValueError(f"Command Chair requires one color in WUBRG, got {color!r}")
    amount = command_chair_x_value(battlefield, controller)
    return ManaAdditionResult(
        color=norm_color,
        amount=amount,
        is_mana_ability=True,
        uses_stack=False,
    )


# ---------------------------------------------------------------------------
# Commander Spock
# ---------------------------------------------------------------------------


def count_differently_named_lands(
    battlefield: Sequence[Mapping[str, Any]],
    controller: str,
) -> int:
    """Count lands controlled by ``controller`` with distinct exact English names."""
    seen: set[str] = set()
    for perm in battlefield:
        if perm.get("controller") != controller:
            continue
        if "land" not in _primary_types(perm):
            continue
        english_name = str(perm.get("english_name") or perm.get("name") or "").strip()
        if english_name:
            seen.add(english_name)
    return len(seen)


def resolve_commander_spock_trigger(
    top_card: Mapping[str, Any] | None,
    battlefield: Sequence[Mapping[str, Any]],
    controller: str,
    *,
    cast_choice: bool = False,
    put_land_choice: bool = False,
    alternative_cost: str | None = None,
    mandatory_additional_costs: Iterable[str] = (),
    paid_additional_costs: Iterable[str] = (),
) -> SpockTriggerResult:
    """Resolve Commander Spock's Strange new worlds enters-or-attacks trigger."""
    unique_lands = count_differently_named_lands(battlefield, controller)
    if top_card is None:
        return SpockTriggerResult(
            revealed_card=None,
            action="empty_library",
            unique_land_count=unique_lands,
            still_on_top=False,
            drew_card=False,
        )

    types = _primary_types(top_card)
    is_land = "land" in types
    mv = effective_mana_value_x_zero(top_card)
    can_cast = (not is_land) and (mv <= unique_lands)

    if cast_choice:
        if not can_cast:
            raise ValueError(
                f"Revealed card is not eligible for free cast (is_land={is_land}, mv={mv}, lands={unique_lands})"
            )
        if alternative_cost is not None:
            raise ValueError(
                "Cannot choose an alternative cost when casting without paying mana cost"
            )
        mandatory = set(mandatory_additional_costs)
        paid = set(paid_additional_costs)
        missing_mandatory = sorted(mandatory - paid)
        if missing_mandatory:
            raise ValueError(
                f"Mandatory additional costs must be paid: {missing_mandatory!r}"
            )
        has_x = bool(top_card.get("has_x_in_cost", False))
        return SpockTriggerResult(
            revealed_card=top_card,
            action="cast_without_paying_mana_cost",
            unique_land_count=unique_lands,
            chosen_x=0 if has_x else None,
            ignores_type_timing=True,
            while_resolving=True,
            still_on_top=False,
            drew_card=False,
        )

    if put_land_choice:
        if not is_land:
            raise ValueError("Only a revealed land card may be put onto the battlefield tapped")
        return SpockTriggerResult(
            revealed_card=top_card,
            action="put_land_tapped",
            unique_land_count=unique_lands,
            tapped=True,
            still_on_top=False,
            drew_card=False,
        )

    return SpockTriggerResult(
        revealed_card=top_card,
        action="draw_card",
        unique_land_count=unique_lands,
        still_on_top=True,
        drew_card=True,
    )


# ---------------------------------------------------------------------------
# Concerted Effort
# ---------------------------------------------------------------------------


def is_concerted_effort_keyword(keyword: str) -> bool:
    """Return True if ``keyword`` is shared by Concerted Effort."""
    norm = " ".join(keyword.strip().casefold().split())
    if not norm:
        return False
    if norm in CONCERTED_EFFORT_BASE_KEYWORDS:
        return True
    if norm.endswith("walk"):
        return True
    if norm.startswith("protection from "):
        return True
    return False


def collect_concerted_effort_keywords(
    creatures: Sequence[Mapping[str, Any]],
) -> tuple[str, ...]:
    """Return the sorted union of shareable keywords across ``creatures``."""
    shared: set[str] = set()
    for creature in creatures:
        for raw_kw in creature.get("keywords", ()):
            if not isinstance(raw_kw, str):
                continue
            norm = " ".join(raw_kw.strip().casefold().split())
            if is_concerted_effort_keyword(norm):
                shared.add(norm)
    return tuple(sorted(shared))


def resolve_concerted_effort_upkeep(
    creatures: Sequence[Mapping[str, Any]],
) -> ConcertedEffortResult:
    """Resolve Concerted Effort's upkeep trigger (triggers once per upkeep, even in 2HG)."""
    shared = collect_concerted_effort_keywords(creatures)
    granted: dict[str, tuple[str, ...]] = {}
    for creature in creatures:
        obj_id = str(creature.get("object_id") or creature.get("id") or "")
        existing = {
            " ".join(str(k).strip().casefold().split())
            for k in creature.get("keywords", ())
            if str(k).strip()
        }
        granted[obj_id] = tuple(sorted(existing | set(shared)))
    return ConcertedEffortResult(
        shared_keywords=shared,
        granted_by_object_id=granted,
        duration="until_end_of_turn",
        persists_if_source_leaves=True,
        triggers_per_upkeep=1,
    )


# ---------------------------------------------------------------------------
# Conquest Mission
# ---------------------------------------------------------------------------


def is_nontoken_artifact_entry(permanent: Mapping[str, Any]) -> bool:
    """Return True if ``permanent`` is a nontoken artifact entering the battlefield."""
    if bool(permanent.get("is_token", False)):
        return False
    return "artifact" in _primary_types(permanent)


def resolve_conquest_mission_trigger(
    entering_permanent: Mapping[str, Any],
    *,
    source_on_battlefield: bool = True,
    current_quest_counters: int = 0,
    lki_quest_counters: int = 0,
) -> ConquestMissionResult:
    """Resolve Conquest Mission's trigger, using LKI quest counters if source left the battlefield."""
    if not is_nontoken_artifact_entry(entering_permanent):
        return ConquestMissionResult(
            triggered=False,
            counter_added=False,
            quest_counters=current_quest_counters if source_on_battlefield else lki_quest_counters,
            tokens_created=0,
            token_spec=None,
        )
    if source_on_battlefield:
        quest_counters = current_quest_counters + 1
        counter_added = True
    else:
        quest_counters = lki_quest_counters
        counter_added = False
    tokens_created = 2 if quest_counters >= 6 else 1
    return ConquestMissionResult(
        triggered=True,
        counter_added=counter_added,
        quest_counters=quest_counters,
        tokens_created=tokens_created,
        token_spec=dict(BORG_TOKEN_SPEC),
    )


# ---------------------------------------------------------------------------
# Ensign Harry Kim, Operations
# ---------------------------------------------------------------------------


def should_trigger_ensign_kim(
    entering_power: int,
    ensign_power: int,
    *,
    is_self: bool = False,
    is_creature: bool = True,
    same_controller: bool = True,
) -> bool:
    """Return True if Ensign Harry Kim's intervening-if trigger condition is met on entry."""
    return (
        (not is_self)
        and is_creature
        and same_controller
        and (entering_power > ensign_power)
    )


def resolve_ensign_kim_trigger(
    *,
    initial_entering_power: int,
    initial_ensign_power: int,
    current_entering_power: int | None = None,
    lki_entering_power: int | None = None,
    entering_on_battlefield: bool = True,
    current_ensign_power: int | None = None,
    ensign_on_battlefield: bool = True,
) -> EnsignKimResult:
    """Resolve Ensign Harry Kim's intervening-if trigger with LKI support."""
    if not should_trigger_ensign_kim(initial_entering_power, initial_ensign_power):
        return EnsignKimResult(
            triggered=False,
            resolved=False,
            counters_added=0,
            effective_entering_power=initial_entering_power,
            effective_ensign_power=initial_ensign_power,
        )

    if entering_on_battlefield:
        eff_entering = (
            current_entering_power
            if current_entering_power is not None
            else initial_entering_power
        )
    else:
        eff_entering = (
            lki_entering_power
            if lki_entering_power is not None
            else initial_entering_power
        )

    eff_ensign = (
        current_ensign_power
        if current_ensign_power is not None
        else initial_ensign_power
    )

    if eff_entering <= eff_ensign:
        return EnsignKimResult(
            triggered=True,
            resolved=False,
            counters_added=0,
            effective_entering_power=eff_entering,
            effective_ensign_power=eff_ensign,
        )

    return EnsignKimResult(
        triggered=True,
        resolved=True,
        counters_added=1 if ensign_on_battlefield else 0,
        effective_entering_power=eff_entering,
        effective_ensign_power=eff_ensign,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "BORG_TOKEN_SPEC",
    "CONCERTED_EFFORT_BASE_KEYWORDS",
    "ConcertedEffortResult",
    "ConquestMissionResult",
    "EnsignKimResult",
    "FAMILY_CARDS",
    "ManaAdditionResult",
    "RESIDUAL_CARDS",
    "SpockTriggerResult",
    "VALID_MANA_COLORS",
    "collect_concerted_effort_keywords",
    "command_chair_x_value",
    "count_differently_named_lands",
    "effective_mana_value_x_zero",
    "is_commander_permanent",
    "is_concerted_effort_keyword",
    "is_nontoken_artifact_entry",
    "resolve_command_chair_mana",
    "resolve_commander_spock_trigger",
    "resolve_concerted_effort_upkeep",
    "resolve_conquest_mission_trigger",
    "resolve_ensign_kim_trigger",
    "should_trigger_ensign_kim",
]
