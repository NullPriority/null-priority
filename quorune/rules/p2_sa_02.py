"""Typed rules helpers for Stage A ``sa-02`` (6 newest 2026-11-13 TRC Commander cards).

Cards covered:
1. Borg Incursion
2. Captain Kirk, Boldly Going
3. Chief Montgomery Scott
4. Chronomantic Escape
5. Cmdr. Troi, Outgoing Empath
6. Colossal Clone Master
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Borg Incursion",
    "Captain Kirk, Boldly Going",
    "Chief Montgomery Scott",
    "Chronomantic Escape",
    "Cmdr. Troi, Outgoing Empath",
    "Colossal Clone Master",
)

BORG_COLORS: frozenset[str] = frozenset({"white", "blue", "black", "red", "green"})
STARSHIP_ENTERPRISE_NAME = "Starship Enterprise"


def _normalize_text(value: str) -> str:
    return " ".join(value.strip().split())


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(t.strip().casefold() for t in raw if isinstance(t, str) and t.strip())


def count_differently_named_lands(lands: Sequence[Mapping[str, Any]], *, controller: str) -> int:
    """Count lands controlled by ``controller`` with distinct exact English names.

    Matches the 2026-10-07 WotC ruling on Chief Montgomery Scott and Colossal Clone Master:
    "count each land you control once, but only if its English name isn't exactly the same
    as another land you've already counted this way."
    """
    seen: set[str] = set()
    for perm in lands:
        if perm.get("controller") != controller:
            continue
        types = _normalize_types(perm.get("types", ()))
        if "land" not in types:
            continue
        name = perm.get("name")
        if not isinstance(name, str) or not name:
            continue
        seen.add(name)
    return len(seen)


# ---------------------------------------------------------------------------
# 1. Borg Incursion
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BorgTokenSpec:
    name: str = "Borg"
    power: int = 1
    toughness: int = 1
    colors: tuple[str, ...] = ()
    types: tuple[str, ...] = ("artifact", "creature")
    subtypes: tuple[str, ...] = ("Borg",)


@dataclass(frozen=True, slots=True)
class BorgIncursionResult:
    controller: str
    created_tokens: tuple[BorgTokenSpec, ...]
    protected_object_ids: tuple[str, ...]
    chosen_color: str
    expires: str = "end_of_turn"


def resolve_borg_incursion(
    *,
    controller: str,
    chosen_color: str,
    existing_battlefield: Sequence[Mapping[str, Any]],
) -> BorgIncursionResult:
    """Create two 1/1 colorless Borg artifact creature tokens, then grant protection.

    Protection is granted to ALL artifact creatures ``controller`` controls (including the
    two Borg tokens just created) from ``chosen_color`` until end of turn.
    """
    color = chosen_color.strip().casefold()
    if color not in BORG_COLORS:
        raise ValueError(f"Borg Incursion requires a valid MTG color choice, got {chosen_color!r}")
    token_ids = (f"{controller}:borg_token:1", f"{controller}:borg_token:2")
    protected: list[str] = []
    for perm in existing_battlefield:
        if perm.get("controller") != controller:
            continue
        types = _normalize_types(perm.get("types", ()))
        if "artifact" in types and "creature" in types:
            oid = str(perm.get("object_id", ""))
            if oid:
                protected.append(oid)
    protected.extend(token_ids)
    return BorgIncursionResult(
        controller=controller,
        created_tokens=(BorgTokenSpec(), BorgTokenSpec()),
        protected_object_ids=tuple(protected),
        chosen_color=color,
    )


# ---------------------------------------------------------------------------
# 2. Captain Kirk, Boldly Going
# ---------------------------------------------------------------------------


def captain_kirk_spacecraft_bonus(perm: Mapping[str, Any], *, controller: str) -> tuple[int, int]:
    """Return ``(+3, +3)`` for Spacecraft creatures controlled by ``controller``."""
    if perm.get("controller") != controller:
        return (0, 0)
    types = _normalize_types(perm.get("types", ()))
    subtypes = _normalize_types(perm.get("subtypes", ()))
    if "creature" in types and "spacecraft" in subtypes:
        return (3, 3)
    return (0, 0)


def is_captain_kirk_searchable_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is a basic land card or named ``Starship Enterprise``."""
    name = _normalize_text(str(card.get("name", "")))
    if name == STARSHIP_ENTERPRISE_NAME:
        return True
    supertypes = _normalize_types(card.get("supertypes", ()))
    types = _normalize_types(card.get("types", ()))
    return "basic" in supertypes and "land" in types


@dataclass(frozen=True, slots=True)
class CaptainKirkSearchResult:
    controller: str
    found_card_id: str | None
    found_from_zone: str | None
    revealed: bool
    shuffled_library: bool
    moved_to_hand: bool


def resolve_captain_kirk_search(
    *,
    controller: str,
    searched_library: bool,
    searched_graveyard: bool,
    chosen_card: Mapping[str, Any] | None,
    chosen_zone: str | None,
) -> CaptainKirkSearchResult:
    """Resolve Captain Kirk's enters-or-attacks search trigger.

    Shuffles only if the library was searched (CR 701.20 / oracle text:
    "If you search your library this way, shuffle.").
    """
    if not searched_library and not searched_graveyard:
        return CaptainKirkSearchResult(
            controller=controller,
            found_card_id=None,
            found_from_zone=None,
            revealed=False,
            shuffled_library=False,
            moved_to_hand=False,
        )
    if chosen_card is None:
        return CaptainKirkSearchResult(
            controller=controller,
            found_card_id=None,
            found_from_zone=None,
            revealed=False,
            shuffled_library=searched_library,
            moved_to_hand=False,
        )
    if chosen_zone not in {"library", "graveyard"}:
        raise ValueError(f"Invalid search zone {chosen_zone!r}")
    if chosen_zone == "library" and not searched_library:
        raise ValueError("Cannot select a card from library without searching library")
    if chosen_zone == "graveyard" and not searched_graveyard:
        raise ValueError("Cannot select a card from graveyard without searching graveyard")
    if not is_captain_kirk_searchable_card(chosen_card):
        raise ValueError(
            f"Card {chosen_card.get('name')!r} is not a basic land or {STARSHIP_ENTERPRISE_NAME}"
        )
    return CaptainKirkSearchResult(
        controller=controller,
        found_card_id=str(chosen_card.get("object_id", chosen_card.get("name", ""))),
        found_from_zone=chosen_zone,
        revealed=True,
        shuffled_library=searched_library,
        moved_to_hand=True,
    )


# ---------------------------------------------------------------------------
# 3. Chief Montgomery Scott
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScottDeploymentResult:
    controller: str
    card_id: str | None
    plus_one_counters: int
    charge_counters: int
    distinct_land_count: int


def resolve_chief_montgomery_scott(
    *,
    controller: str,
    chosen_hand_card: Mapping[str, Any] | None,
    battlefield: Sequence[Mapping[str, Any]],
) -> ScottDeploymentResult:
    """Put a creature or Spacecraft card from hand onto battlefield with entry counters.

    Uses ``count_differently_named_lands`` (2026-10-07 ruling):
    - +X +1/+1 counters if it's a creature
    - +X charge counters if it's a Spacecraft
    - Both if it's both a creature and a Spacecraft.
    """
    distinct = count_differently_named_lands(battlefield, controller=controller)
    if chosen_hand_card is None:
        return ScottDeploymentResult(
            controller=controller,
            card_id=None,
            plus_one_counters=0,
            charge_counters=0,
            distinct_land_count=distinct,
        )
    types = _normalize_types(chosen_hand_card.get("types", ()))
    subtypes = _normalize_types(chosen_hand_card.get("subtypes", ()))
    is_creature = "creature" in types
    is_spacecraft = "spacecraft" in subtypes
    if not is_creature and not is_spacecraft:
        raise ValueError("Chief Montgomery Scott can only put a creature or Spacecraft card onto the battlefield")
    return ScottDeploymentResult(
        controller=controller,
        card_id=str(chosen_hand_card.get("object_id", chosen_hand_card.get("name", ""))),
        plus_one_counters=distinct if is_creature else 0,
        charge_counters=distinct if is_spacecraft else 0,
        distinct_land_count=distinct,
    )


# ---------------------------------------------------------------------------
# 4. Chronomantic Escape
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChronomanticEscapeState:
    protected_player: str
    active_until_next_turn_of: str
    exiled_with_time_counters: int = 3
    expires_on_next_turn: bool = True


def resolve_chronomantic_escape(*, controller: str) -> ChronomanticEscapeState:
    """Apply attack restriction until ``controller``'s next turn and exile with 3 time counters."""
    return ChronomanticEscapeState(
        protected_player=controller,
        active_until_next_turn_of=controller,
        exiled_with_time_counters=3,
    )


def can_attack_defender_with_chronomantic_escape(
    state: ChronomanticEscapeState,
    *,
    current_turn_owner: str,
    defender_kind: str,
    defender_id: str,
) -> bool:
    """Check CR 508.1c attack legality under Chronomantic Escape.

    2013-04-15 ruling: affects creatures that enter after resolution too (modifies attack declaration).
    2014-02-01 ruling: creatures that can't attack you can still attack a planeswalker you control.
    """
    if current_turn_owner == state.active_until_next_turn_of:
        return True
    if defender_kind == "player" and defender_id == state.protected_player:
        return False
    return True


# ---------------------------------------------------------------------------
# 5. Cmdr. Troi, Outgoing Empath
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CmdrTroiResult:
    controller: str
    target_opponent: str
    opponent_cast_spell: bool
    effective_x: int | None
    copied_spell_id: str | None
    copy_is_cast: bool
    copy_resolves_before_original: bool
    copy_token_counts_as_created: bool
    controller_drew_card: bool
    copy_inherits_mode: bool
    alternative_costs_allowed: bool


def resolve_cmdr_troi(
    *,
    controller: str,
    target_opponent: str,
    active_player: str,
    chosen_spell: Mapping[str, Any] | None,
) -> CmdrTroiResult:
    """Resolve Cmdr. Troi's tap ability per the 2026-10-07 WotC rulings."""
    if target_opponent == controller:
        raise ValueError("Cmdr. Troi must target an opponent")
    if target_opponent != active_player:
        raise ValueError("Cmdr. Troi must target an opponent whose turn it is")
    if chosen_spell is None:
        return CmdrTroiResult(
            controller=controller,
            target_opponent=target_opponent,
            opponent_cast_spell=False,
            effective_x=None,
            copied_spell_id=None,
            copy_is_cast=False,
            copy_resolves_before_original=False,
            copy_token_counts_as_created=False,
            controller_drew_card=True,
            copy_inherits_mode=False,
            alternative_costs_allowed=False,
        )
    has_x = bool(chosen_spell.get("has_x", False))
    spell_id = str(chosen_spell.get("object_id", chosen_spell.get("name", "spell")))
    return CmdrTroiResult(
        controller=controller,
        target_opponent=target_opponent,
        opponent_cast_spell=True,
        effective_x=0 if has_x else None,
        copied_spell_id=f"{spell_id}:copy:{controller}",
        copy_is_cast=False,
        copy_resolves_before_original=True,
        copy_token_counts_as_created=False,
        controller_drew_card=False,
        copy_inherits_mode=bool(chosen_spell.get("modal", False)),
        alternative_costs_allowed=False,
    )


# ---------------------------------------------------------------------------
# 6. Colossal Clone Master
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ColossalCloneCharacteristics:
    name: str
    supertypes: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    mana_cost: str
    power: int
    toughness: int
    effective_x: int
    copied_from_copiable_values: bool
    has_distinct_lands_cda: bool = True


def compute_colossal_clone_copy(
    *,
    controller: str,
    target_creature: Mapping[str, Any] | None,
    battlefield: Sequence[Mapping[str, Any]],
) -> ColossalCloneCharacteristics:
    """Compute Colossal Clone Master's copiable values per the 2026-10-07 WotC rulings.

    - Copies only printed/copiable values (or original token characteristics), NOT counters,
      tapped state, attached Auras/Equipment, or non-copy modifiers.
    - Removes ``legendary`` supertype.
    - Sets power and toughness each equal to ``count_differently_named_lands``.
    - X in mana cost is 0.
    """
    distinct = count_differently_named_lands(battlefield, controller=controller)
    if target_creature is None:
        return ColossalCloneCharacteristics(
            name="Colossal Clone Master",
            supertypes=(),
            types=("creature",),
            subtypes=("Giant",),
            mana_cost="{5}{U}",
            power=0,
            toughness=0,
            effective_x=0,
            copied_from_copiable_values=False,
            has_distinct_lands_cda=False,
        )
    base = target_creature.get("copiable_values") or target_creature
    supertypes = tuple(
        s for s in base.get("supertypes", ()) if str(s).strip().casefold() != "legendary"
    )
    types = tuple(str(t) for t in base.get("types", ("creature",)))
    subtypes = tuple(str(st) for st in base.get("subtypes", ()))
    return ColossalCloneCharacteristics(
        name=str(base.get("name", "Unknown")),
        supertypes=supertypes,
        types=types,
        subtypes=subtypes,
        mana_cost=str(base.get("mana_cost", "")),
        power=distinct,
        toughness=distinct,
        effective_x=0,
        copied_from_copiable_values=True,
        has_distinct_lands_cda=True,
    )


__all__ = [
    "BORG_COLORS",
    "BorgIncursionResult",
    "BorgTokenSpec",
    "CaptainKirkSearchResult",
    "ChronomanticEscapeState",
    "CmdrTroiResult",
    "ColossalCloneCharacteristics",
    "FAMILY_CARDS",
    "STARSHIP_ENTERPRISE_NAME",
    "ScottDeploymentResult",
    "can_attack_defender_with_chronomantic_escape",
    "captain_kirk_spacecraft_bonus",
    "compute_colossal_clone_copy",
    "count_differently_named_lands",
    "is_captain_kirk_searchable_card",
    "resolve_borg_incursion",
    "resolve_captain_kirk_search",
    "resolve_chief_montgomery_scott",
    "resolve_chronomantic_escape",
    "resolve_cmdr_troi",
]
