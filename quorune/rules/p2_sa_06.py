"""Typed rules helpers for Stage A ``sa-06`` (newest ``2026-11-13 TRC`` Commander cards).

Cards already ``exact`` in the baseline compiler and intentionally left untouched:
- ``K'Vort-Class Raider`` (4 exact nodes, 4 generated programs)
- ``Lieutenant Hikaru Sulu`` (2 exact nodes, 2 generated programs)

Residual cards implemented here:
- ``Kang, Suspicious Captain`` (``front:n1`` ETB goad self + target, ``front:n2`` goaded attack trigger)
- ``Kes, Evolving Telepath`` (``front:n1`` end-step time counter, draw X with LKI, sac at >= 9)
- ``Koloth, Tribble Hunter`` (``front:n2`` static all Tribbles +1/+0 and goaded; ``front:n1`` already exact)
- ``Kor, Cause of Vengeance`` (``front:n1`` attack trigger optional sac another, draw + Klingon/Warrior +2/+2)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Kang, Suspicious Captain",
    "Kes, Evolving Telepath",
    "Koloth, Tribble Hunter",
    "Kor, Cause of Vengeance",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = (
    "K'Vort-Class Raider",
    "Lieutenant Hikaru Sulu",
)

KANG_NAME = "Kang, Suspicious Captain"
KES_NAME = "Kes, Evolving Telepath"
KOLOTH_NAME = "Koloth, Tribble Hunter"
KOR_NAME = "Kor, Cause of Vengeance"

KANG_ETB_CAPABILITY = "trigger.etb.kang_goad_self_and_target_while_controlled"
KANG_ATTACK_CAPABILITY = "trigger.attack.goaded_creatures_plus_one_counter"
KES_END_STEP_CAPABILITY = "trigger.end_step.time_counter_draw_x_sacrifice_at_nine"
KOLOTH_STATIC_CAPABILITY = "static.all_tribbles_plus_one_zero_and_goaded"
KOR_ATTACK_CAPABILITY = "trigger.attack.optional_sacrifice_draw_klingon_warrior_pump"

KANG_ETB_DEPS: tuple[str, ...] = (
    "combat.goad.fixed_instruction",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
KANG_ATTACK_DEPS: tuple[str, ...] = (
    "combat.goad.fixed_instruction",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
KES_END_STEP_DEPS: tuple[str, ...] = (
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)
KOLOTH_STATIC_DEPS: tuple[str, ...] = (
    "combat.goad.fixed_instruction",
    "continuous.characteristics.fixed_public_state",
)
KOR_ATTACK_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class GoadBinding:
    """Duration-bound goad designation (CR 701.15).

    Being goaded is a combat requirement imposed on a permanent, not a printed or
    granted ability — removing all abilities from the creature does not clear it.
    """

    source_ref: str
    goader_seat: str
    creature_ref: str
    while_controlled: bool = True

    def __post_init__(self) -> None:
        for label, value in (
            ("source_ref", self.source_ref),
            ("goader_seat", self.goader_seat),
            ("creature_ref", self.creature_ref),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"GoadBinding requires non-empty {label}")

    def is_active(
        self,
        *,
        source_on_battlefield: bool,
        source_controller: str | None,
    ) -> bool:
        if not self.while_controlled:
            return True
        return source_on_battlefield and source_controller == self.goader_seat


@dataclass(frozen=True, slots=True)
class GoadAttackRequirement:
    """Legal attack targets derived from active goad designations (CR 701.15b)."""

    must_attack: bool
    preferred_opponents: tuple[str, ...]
    fallback_targets: tuple[str, ...]
    any_opponent_choice: bool


def evaluate_goad_attack_requirement(
    *,
    controller: str,
    opponents: Sequence[str],
    goaded_by: Iterable[str],
    can_attack: bool,
    attack_cost_required: bool = False,
    planeswalkers_and_battles: Sequence[str] = (),
) -> GoadAttackRequirement:
    """Resolve goad attack requirements per CR 701.15b and Scryfall rulings.

    - If the creature cannot attack (tapped, summoning sickness without haste,
      can't attack effect) or attacking requires paying a cost, it is not forced.
    - Otherwise it must attack an opponent who did NOT goad it if able.
    - If goaded by every opponent, it must attack an opponent (rather than a
      planeswalker or battle), chosen by its controller.
    - If no non-goader opponent is attackable (empty ``opponents``), it falls back
      to planeswalkers/battles opponents control or the goading player.
    """
    goaders = {g for g in goaded_by if g != controller}
    if not goaders or not can_attack or attack_cost_required:
        return GoadAttackRequirement(
            must_attack=False,
            preferred_opponents=(),
            fallback_targets=(),
            any_opponent_choice=False,
        )
    opp_tuple = tuple(o for o in opponents if o != controller)
    non_goaders = tuple(o for o in opp_tuple if o not in goaders)
    if non_goaders:
        return GoadAttackRequirement(
            must_attack=True,
            preferred_opponents=non_goaders,
            fallback_targets=(),
            any_opponent_choice=False,
        )
    if opp_tuple:
        # Goaded by every opponent: must attack an opponent (not PW/battle), controller chooses.
        return GoadAttackRequirement(
            must_attack=True,
            preferred_opponents=opp_tuple,
            fallback_targets=tuple(planeswalkers_and_battles),
            any_opponent_choice=True,
        )
    return GoadAttackRequirement(
        must_attack=True,
        preferred_opponents=(),
        fallback_targets=tuple(planeswalkers_and_battles) + tuple(sorted(goaders)),
        any_opponent_choice=False,
    )


def build_kang_etb_goad_bindings(
    *,
    source_ref: str,
    controller: str,
    target_creature_ref: str,
    target_controller: str,
) -> tuple[GoadBinding, ...]:
    """Return goad bindings for Kang and the target opponent's creature while you control Kang."""
    if target_controller == controller:
        raise ValueError("Kang, Suspicious Captain must target a creature an opponent controls")
    return (
        GoadBinding(
            source_ref=source_ref,
            goader_seat=controller,
            creature_ref=source_ref,
            while_controlled=True,
        ),
        GoadBinding(
            source_ref=source_ref,
            goader_seat=controller,
            creature_ref=target_creature_ref,
            while_controlled=True,
        ),
    )


def kang_goaded_attack_trigger_fires(attacking_creatures_are_goaded: Iterable[bool]) -> bool:
    """Return True once per combat when one or more goaded creatures attack."""
    return any(bool(flag) for flag in attacking_creatures_are_goaded)


@dataclass(frozen=True, slots=True)
class KesEndStepResult:
    """Outcome of Kes, Evolving Telepath's end-step triggered ability."""

    new_time_counters: int
    cards_drawn: int
    sacrificed: bool
    used_lki: bool


def resolve_kes_end_step(
    *,
    on_battlefield: bool,
    current_time_counters: int,
    last_known_time_counters: int | None = None,
) -> KesEndStepResult:
    """Resolve Kes, Evolving Telepath's end-step trigger with LKI ruling (2026-10-07).

    If Kes left the battlefield while her ability is on the stack, no counter can be
    placed and she cannot be sacrificed, but X uses the number of time counters that
    were on her as she last existed on the battlefield.
    """
    if not on_battlefield:
        lki = max(0, current_time_counters if last_known_time_counters is None else last_known_time_counters)
        return KesEndStepResult(
            new_time_counters=lki,
            cards_drawn=lki,
            sacrificed=False,
            used_lki=True,
        )
    updated = max(0, current_time_counters) + 1
    return KesEndStepResult(
        new_time_counters=updated,
        cards_drawn=updated,
        sacrificed=updated >= 9,
        used_lki=False,
    )


@dataclass(frozen=True, slots=True)
class KolothTribbleBonus:
    """Static buff and goad designation applied by Koloth, Tribble Hunter."""

    power_bonus: int
    toughness_bonus: int
    goaded_by: str | None


def koloth_tribble_static_bonus(
    *,
    subtypes: Iterable[str],
    koloth_controller: str,
) -> KolothTribbleBonus:
    """Return +1/+0 and goad designation for every Tribble permanent."""
    normalized = {s.strip().casefold() for s in subtypes if isinstance(s, str) and s.strip()}
    if "tribble" not in normalized:
        return KolothTribbleBonus(power_bonus=0, toughness_bonus=0, goaded_by=None)
    return KolothTribbleBonus(power_bonus=1, toughness_bonus=0, goaded_by=koloth_controller)


@dataclass(frozen=True, slots=True)
class KorAttackResult:
    """Outcome of Kor, Cause of Vengeance's attack trigger."""

    sacrificed_ref: str | None
    cards_drawn: int
    pumped_refs: tuple[str, ...]
    power_bonus: int
    toughness_bonus: int


def resolve_kor_attack_trigger(
    *,
    source_ref: str,
    sacrifice_ref: str | None,
    controlled_creatures: Mapping[str, Iterable[str]],
) -> KorAttackResult:
    """Resolve Kor's optional sacrifice-another-creature trigger.

    If another creature is sacrificed, draw 1 card and give all remaining Klingons
    and Warriors you control +2/+2 until end of turn. A creature that is both a
    Klingon and a Warrior gets +2/+2 once, not +4/+4.
    """
    if sacrifice_ref is None:
        return KorAttackResult(
            sacrificed_ref=None,
            cards_drawn=0,
            pumped_refs=(),
            power_bonus=0,
            toughness_bonus=0,
        )
    if sacrifice_ref == source_ref:
        raise ValueError("Kor, Cause of Vengeance requires sacrificing *another* creature")
    if sacrifice_ref not in controlled_creatures:
        raise ValueError(f"Sacrifice candidate {sacrifice_ref!r} is not controlled by Kor's controller")
    pumped: list[str] = []
    for ref, raw_subtypes in controlled_creatures.items():
        if ref == sacrifice_ref:
            continue
        subtypes = {s.strip().casefold() for s in raw_subtypes if isinstance(s, str) and s.strip()}
        if "klingon" in subtypes or "warrior" in subtypes:
            pumped.append(ref)
    return KorAttackResult(
        sacrificed_ref=sacrifice_ref,
        cards_drawn=1,
        pumped_refs=tuple(sorted(pumped)),
        power_bonus=2,
        toughness_bonus=2,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "GoadAttackRequirement",
    "GoadBinding",
    "KANG_ATTACK_CAPABILITY",
    "KANG_ATTACK_DEPS",
    "KANG_ETB_CAPABILITY",
    "KANG_ETB_DEPS",
    "KANG_NAME",
    "KES_END_STEP_CAPABILITY",
    "KES_END_STEP_DEPS",
    "KES_NAME",
    "KOLOTH_NAME",
    "KOLOTH_STATIC_CAPABILITY",
    "KOLOTH_STATIC_DEPS",
    "KOR_ATTACK_CAPABILITY",
    "KOR_ATTACK_DEPS",
    "KOR_NAME",
    "KesEndStepResult",
    "KolothTribbleBonus",
    "KorAttackResult",
    "build_kang_etb_goad_bindings",
    "evaluate_goad_attack_requirement",
    "kang_goaded_attack_trigger_fires",
    "koloth_tribble_static_bonus",
    "resolve_kes_end_step",
    "resolve_kor_attack_trigger",
]
