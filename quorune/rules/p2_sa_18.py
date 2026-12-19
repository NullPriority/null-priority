"""Typed rules helpers for Stage A ``sa-18`` (6 newest Commander precon cards).

Cards covered:
- ``Lathiel, the Bounteous Dawn`` (end-step intervening-if life gained, distribute +1/+1 counters)
- ``Phyrexian Processor`` (as-enters pay any amount of life, linked X/X black Phyrexian Minion token factory)
- ``Song of Freyalise`` (Saga I/II mana grant until next turn; III +1/+1 counter + vigilance, trample, indestructible)
- ``Age of Ultron`` (Saga II 2/2 Robot Villain artifact tokens per opponent; III deathtouch + +1/+1 counter on artifact creatures)
- ``Ancestral Communion`` (cast trigger intervening-if control commander: copy spell with optional new target)
- ``Baron Strucker, HYDRA Overlord`` (another Villain ETB: optional connive, once each turn)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Lathiel, the Bounteous Dawn",
    "Phyrexian Processor",
    "Song of Freyalise",
    "Age of Ultron",
    "Ancestral Communion",
    "Baron Strucker, HYDRA Overlord",
)

LATHIEL_CAPABILITY = (
    "trigger.end_step.intervening_if_life_gained_distribute_counters"
)
PHYREXIAN_PROCESSOR_CAPABILITY = (
    "artifact.etb_pay_any_life_linked_token_factory"
)
SONG_OF_FREYALISE_CAPABILITY = (
    "saga.song_of_freyalise.mana_grant_and_chapter_iii_buff"
)
AGE_OF_ULTRON_CAPABILITY = (
    "saga.age_of_ultron.robot_villain_tokens_and_artifact_buff"
)
ANCESTRAL_COMMUNION_CAPABILITY = (
    "trigger.cast.while_control_commander_copy_spell"
)
BARON_STRUCKER_CAPABILITY = (
    "trigger.etb.other_villain_optional_connive_once_each_turn"
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    explicit = card.get("card_types")
    if isinstance(explicit, (list, tuple, set, frozenset)):
        return _normalize_tokens(explicit)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_tokens(left.split())


def _card_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    explicit = card.get("subtypes")
    if isinstance(explicit, (list, tuple, set, frozenset)):
        return _normalize_tokens(explicit)
    type_line = str(card.get("type_line") or "")
    for sep in ("—", "-"):
        if sep in type_line:
            return _normalize_tokens(type_line.split(sep, 1)[1].split())
    return frozenset()


# ---------------------------------------------------------------------------
# Lathiel, the Bounteous Dawn
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LathielResolution:
    triggered: bool
    resolved: bool
    snapshot_life_gained: int
    placed_counters: tuple[tuple[str, int], ...]
    lost_counters: int


def resolve_lathiel_end_step(
    *,
    source_id: str,
    life_gained_this_turn_at_trigger: int,
    distribution: Mapping[str, int],
    legal_creature_ids_at_resolution: Iterable[str],
) -> LathielResolution:
    """Resolve Lathiel, the Bounteous Dawn's end-step intervening-if trigger.

    Uses total life gained this turn (never net life change). Each chosen target
    must be another creature and must receive at least 1 counter. At resolution,
    if some targets are illegal, their allocated counters are lost; if all
    targets are illegal, the ability fails to resolve. Choosing zero targets
    is legal and resolves with no counters placed.
    """
    if life_gained_this_turn_at_trigger <= 0:
        return LathielResolution(
            triggered=False,
            resolved=False,
            snapshot_life_gained=0,
            placed_counters=(),
            lost_counters=0,
        )

    total_allocated = 0
    for target_id, amount in distribution.items():
        if target_id == source_id:
            raise ValueError("Lathiel cannot target itself ('other target creatures')")
        if amount < 1:
            raise ValueError("Each chosen target must receive at least one +1/+1 counter")
        total_allocated += amount
    if total_allocated > life_gained_this_turn_at_trigger:
        raise ValueError(
            f"Cannot distribute {total_allocated} counters when only "
            f"{life_gained_this_turn_at_trigger} life was gained this turn"
        )

    if not distribution:
        return LathielResolution(
            triggered=True,
            resolved=True,
            snapshot_life_gained=life_gained_this_turn_at_trigger,
            placed_counters=(),
            lost_counters=0,
        )

    legal_ids = frozenset(legal_creature_ids_at_resolution)
    placed: list[tuple[str, int]] = []
    lost = 0
    for target_id, amount in distribution.items():
        if target_id in legal_ids and target_id != source_id:
            placed.append((target_id, amount))
        else:
            lost += amount

    if not placed:
        return LathielResolution(
            triggered=True,
            resolved=False,
            snapshot_life_gained=life_gained_this_turn_at_trigger,
            placed_counters=(),
            lost_counters=lost,
        )

    return LathielResolution(
        triggered=True,
        resolved=True,
        snapshot_life_gained=life_gained_this_turn_at_trigger,
        placed_counters=tuple(placed),
        lost_counters=lost,
    )


# ---------------------------------------------------------------------------
# Phyrexian Processor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PhyrexianProcessorToken:
    name: str
    power: int
    toughness: int
    colors: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    controller: str


def record_phyrexian_processor_life_paid(
    *,
    current_life: int,
    life_to_pay: int,
) -> tuple[int, int]:
    """Validate and apply Phyrexian Processor's as-enters life payment.

    Returns ``(new_life_total, recorded_life_paid)``. Paying 0 life is legal.
    """
    if life_to_pay < 0:
        raise ValueError("Cannot pay a negative amount of life")
    if life_to_pay > current_life:
        raise ValueError(
            f"Cannot pay {life_to_pay} life when current life total is {current_life}"
        )
    return current_life - life_to_pay, life_to_pay


def create_phyrexian_processor_token(
    *,
    controller: str,
    recorded_life_paid: int,
) -> PhyrexianProcessorToken:
    """Create the X/X black Phyrexian Minion creature token for the linked payment."""
    if recorded_life_paid < 0:
        raise ValueError("Recorded life paid cannot be negative")
    return PhyrexianProcessorToken(
        name="Phyrexian Minion",
        power=recorded_life_paid,
        toughness=recorded_life_paid,
        colors=("black",),
        types=("creature",),
        subtypes=("phyrexian", "minion"),
        controller=controller,
    )


# ---------------------------------------------------------------------------
# Song of Freyalise
# ---------------------------------------------------------------------------


def saga_chapters_triggered(
    *,
    previous_lore: int,
    new_lore: int,
    chapter_numbers: Sequence[int],
) -> tuple[int, ...]:
    """Return Saga chapter numbers that trigger when lore changes from previous to new.

    Per CR 714.2b, a chapter triggers only when adding lore counters causes the
    total to go from strictly less than the chapter number to greater than or
    equal to it. Removing counters never triggers chapters.
    """
    if new_lore <= previous_lore:
        return ()
    return tuple(
        ch for ch in chapter_numbers if previous_lore < ch <= new_lore
    )


@dataclass(frozen=True, slots=True)
class SongOfFreyaliseChapterResult:
    chapter: int
    affected_creature_ids: tuple[str, ...]
    granted_mana_ability: str | None
    mana_duration: str | None
    plus_one_counters: int
    granted_keywords: tuple[str, ...]
    keyword_duration: str | None
    should_sacrifice_after_stack_clears: bool


def resolve_song_of_freyalise_chapter(
    *,
    chapter: int,
    controlled_creatures_at_resolution: Sequence[str],
    lore_counters_after_resolution: int,
) -> SongOfFreyaliseChapterResult:
    """Resolve one chapter ability of Song of Freyalise.

    Affects only creatures controlled at the time the chapter ability resolves.
    Chapter I/II grant ``{T}: Add one mana of any color.`` until your next turn.
    Chapter III puts a +1/+1 counter on each controlled creature and grants
    vigilance, trample, and indestructible until end of turn.
    """
    affected = tuple(controlled_creatures_at_resolution)
    sacrifice_sba = lore_counters_after_resolution >= 3
    if chapter in (1, 2):
        return SongOfFreyaliseChapterResult(
            chapter=chapter,
            affected_creature_ids=affected,
            granted_mana_ability="{T}: Add one mana of any color.",
            mana_duration="until_your_next_turn",
            plus_one_counters=0,
            granted_keywords=(),
            keyword_duration=None,
            should_sacrifice_after_stack_clears=sacrifice_sba,
        )
    if chapter == 3:
        return SongOfFreyaliseChapterResult(
            chapter=3,
            affected_creature_ids=affected,
            granted_mana_ability=None,
            mana_duration=None,
            plus_one_counters=1,
            granted_keywords=("vigilance", "trample", "indestructible"),
            keyword_duration="until_end_of_turn",
            should_sacrifice_after_stack_clears=sacrifice_sba,
        )
    raise ValueError(f"Unknown Song of Freyalise chapter: {chapter!r}")


# ---------------------------------------------------------------------------
# Age of Ultron
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RobotVillainToken:
    name: str
    power: int
    toughness: int
    colors: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    controller: str


@dataclass(frozen=True, slots=True)
class AgeOfUltronChapterIIIResult:
    affected_artifact_creature_ids: tuple[str, ...]
    granted_keywords: tuple[str, ...]
    plus_one_counters: int
    duration: str


def resolve_age_of_ultron_chapter_ii(
    *,
    controller: str,
    opponent_count: int,
) -> tuple[RobotVillainToken, ...]:
    """Create one 2/2 colorless Robot Villain artifact creature token per opponent."""
    if opponent_count < 0:
        raise ValueError("opponent_count cannot be negative")
    return tuple(
        RobotVillainToken(
            name="Robot Villain",
            power=2,
            toughness=2,
            colors=(),
            types=("artifact", "creature"),
            subtypes=("robot", "villain"),
            controller=controller,
        )
        for _ in range(opponent_count)
    )


def resolve_age_of_ultron_chapter_iii(
    *,
    controlled_permanents: Sequence[Mapping[str, Any]],
) -> AgeOfUltronChapterIIIResult:
    """Grant deathtouch until end of turn and put a +1/+1 counter on each artifact creature you control."""
    affected = tuple(
        str(perm["object_id"])
        for perm in controlled_permanents
        if {"artifact", "creature"}.issubset(_card_types(perm))
    )
    return AgeOfUltronChapterIIIResult(
        affected_artifact_creature_ids=affected,
        granted_keywords=("deathtouch",),
        plus_one_counters=1,
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# Ancestral Communion
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AncestralCommunionCastTriggerResult:
    triggered: bool
    copied: bool
    copy_target_id: str | None


def resolve_ancestral_communion_cast_trigger(
    *,
    controls_commander_at_cast: bool,
    controls_commander_at_resolution: bool,
    original_target_id: str,
    chosen_new_target_id: str | None = None,
    legal_graveyard_permanent_ids: Iterable[str] = (),
) -> AncestralCommunionCastTriggerResult:
    """Resolve Ancestral Communion's intervening-if commander copy trigger.

    Triggers only if you control your commander when cast, and resolves only if
    you still control your commander at resolution. When copied, the controller
    may choose a new legal permanent-card target from their graveyard; otherwise
    the copy retains the original target.
    """
    if not controls_commander_at_cast:
        return AncestralCommunionCastTriggerResult(
            triggered=False,
            copied=False,
            copy_target_id=None,
        )
    if not controls_commander_at_resolution:
        return AncestralCommunionCastTriggerResult(
            triggered=True,
            copied=False,
            copy_target_id=None,
        )
    if chosen_new_target_id is None:
        return AncestralCommunionCastTriggerResult(
            triggered=True,
            copied=True,
            copy_target_id=original_target_id,
        )
    legal_set = frozenset(legal_graveyard_permanent_ids)
    if chosen_new_target_id not in legal_set:
        raise ValueError(
            f"New target {chosen_new_target_id!r} is not a legal permanent card in graveyard"
        )
    return AncestralCommunionCastTriggerResult(
        triggered=True,
        copied=True,
        copy_target_id=chosen_new_target_id,
    )


# ---------------------------------------------------------------------------
# Baron Strucker, HYDRA Overlord
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BaronStruckerConniveResult:
    triggered: bool
    connived: bool
    drew_card: bool
    discarded_card_is_nonland: bool
    added_plus_one_counter: bool
    once_per_turn_used: bool


def resolve_baron_strucker_etb_trigger(
    *,
    source_id: str,
    entering_permanent: Mapping[str, Any],
    controller: str,
    already_connived_this_turn: bool,
    choose_to_connive: bool,
    discarded_card: Mapping[str, Any] | None = None,
) -> BaronStruckerConniveResult:
    """Resolve Baron Strucker, HYDRA Overlord's Villain ETB connive trigger.

    Triggers when another Villain you control enters. The controller may have
    it connive, and may do so only once each turn. Declining the optional
    connive does not consume the once-each-turn limit.
    """
    entering_id = str(entering_permanent.get("object_id") or "")
    entering_controller = str(entering_permanent.get("controller") or "")
    is_other_controlled_villain = (
        entering_id != source_id
        and entering_controller == controller
        and "villain" in _card_subtypes(entering_permanent)
    )
    if not is_other_controlled_villain or already_connived_this_turn:
        return BaronStruckerConniveResult(
            triggered=False,
            connived=False,
            drew_card=False,
            discarded_card_is_nonland=False,
            added_plus_one_counter=False,
            once_per_turn_used=already_connived_this_turn,
        )
    if not choose_to_connive:
        return BaronStruckerConniveResult(
            triggered=True,
            connived=False,
            drew_card=False,
            discarded_card_is_nonland=False,
            added_plus_one_counter=False,
            once_per_turn_used=False,
        )
    is_nonland = discarded_card is not None and "land" not in _card_types(discarded_card)
    return BaronStruckerConniveResult(
        triggered=True,
        connived=True,
        drew_card=True,
        discarded_card_is_nonland=is_nonland,
        added_plus_one_counter=is_nonland,
        once_per_turn_used=True,
    )
