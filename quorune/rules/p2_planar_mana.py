"""Shared mechanic helpers for P2 family `p2-planar-mana`.

Cards in family:
- Fractured Powerstone: ``{T}: Add {C}.`` / ``{T}: Roll the planar die. Activate only as a sorcery.``
- Ichor Elixir: ``If you would roll one or more planar dice, instead roll that many planar dice plus one and ignore one.`` / ``{T}: Add {C}{C}.``
- Eldrazi Temple: ``{T}: Add {C}.`` / ``{T}: Add {C}{C}. Spend this mana only to cast colorless Eldrazi spells or activate abilities of colorless Eldrazi.``

All existing fixed/restricted mana production is handled by the existing
compiler/runtime (`mana.activated.fixed_output`, `mana.activated.restricted_fixed_output`,
and `quorune.mana_restrictions`). This module provides the shared planar-die
activation and replacement-effect helpers without duplicating mana restriction
logic or modifying forbidden core files.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..mana_restrictions import mana_restriction_allows
from .die_roll_occurrence import PlanarRoll
from .main_phase_combat_model import MAIN_PHASES

FAMILY_ID = "p2-planar-mana"
EXISTING_CAPABILITIES = (
    "mana.activated.fixed_output",
    "mana.activated.restricted_fixed_output",
)
PROPOSED_CAPABILITIES = (
    "random.planar_die.activated_sorcery_roll",
    "random.planar_die.extra_roll_ignore_one",
)

ELDRAZI_TEMPLE_RESTRICTION = "colorless_eldrazi_spell_or_ability"

_ROLL_PLANAR_DIE_RE = re.compile(
    r"^roll the planar die\.(?:\s+activate only as a sorcery\.)?$",
    re.IGNORECASE,
)
_EXTRA_IGNORE_ONE_RE = re.compile(
    r"^if you would roll one or more planar dice, instead roll that many planar dice plus one and ignore one\.$",
    re.IGNORECASE,
)


def is_roll_planar_die_clause(text: str) -> bool:
    """Return True if ``text`` matches Fractured Powerstone's planar-die effect."""
    return isinstance(text, str) and bool(_ROLL_PLANAR_DIE_RE.match(text.strip()))


def is_extra_planar_die_ignore_one_clause(text: str) -> bool:
    """Return True if ``text`` matches Ichor Elixir's replacement effect."""
    return isinstance(text, str) and bool(_EXTRA_IGNORE_ONE_RE.match(text.strip()))


def _card_has_extra_ignore_one(card) -> bool:
    """Detect whether a battlefield permanent carries the Ichor Elixir replacement."""
    if getattr(card, "phased_out", False):
        return False
    oracle_text = (
        getattr(card, "effective_oracle_text", None)
        or getattr(card, "oracle_text", None)
        or getattr(card, "printed_oracle_text", None)
        or ""
    )
    if isinstance(oracle_text, str) and oracle_text:
        for line in oracle_text.splitlines():
            if is_extra_planar_die_ignore_one_clause(line):
                return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, dict):
        caps = annotations.get("semantic_capabilities")
        if isinstance(caps, (tuple, list, set, frozenset)) and "random.planar_die.extra_roll_ignore_one" in caps:
            return True
    caps = getattr(card, "semantic_capabilities", None)
    if isinstance(caps, (tuple, list, set, frozenset)) and "random.planar_die.extra_roll_ignore_one" in caps:
        return True
    return False


def count_extra_planar_die_replacements(state, seat: str) -> int:
    """Count active Ichor Elixir replacement effects controlled by ``seat``."""
    if type(seat) is not str or not seat:
        raise ValueError("Expected a valid seat identifier")
    cards = getattr(state, "cards", None)
    if not cards:
        return 0
    return sum(
        1
        for card in cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == seat
        and _card_has_extra_ignore_one(card)
    )


def allows_eldrazi_temple_mana(spend_context, *, source_zone: str | None = None) -> bool:
    """Delegate Eldrazi Temple spend restriction checks to the canonical owner.

    Per the 2016-04-08 Scryfall ruling, Eldrazi Temple's restricted mana cannot
    be spent to activate abilities of Eldrazi sources that aren't on the
    battlefield.
    """
    if (
        source_zone is not None
        and source_zone != "battlefield"
        and isinstance(spend_context, str)
        and "kind=ability" in spend_context
    ):
        return False
    return mana_restriction_allows(ELDRAZI_TEMPLE_RESTRICTION, spend_context)


def can_activate_planar_die_ability(state, seat: str) -> bool:
    """Return True when ``seat`` has sorcery-speed priority to activate Fractured Powerstone."""
    if (
        type(seat) is not str
        or not seat
        or not getattr(state, "started", False)
        or getattr(state, "game_over", False)
        or getattr(state, "pending_decision", None) is not None
    ):
        return False
    players = getattr(state, "players", {})
    player = players.get(seat)
    if player is None or not getattr(player, "in_game", False):
        return False
    return (
        state.active_player == seat
        and state.priority_player == seat
        and state.phase in MAIN_PHASES
        and state.step == "main"
        and not state.stack
    )


@dataclass(frozen=True, slots=True)
class PlanarDieBatch:
    """A resolved batch of planar die rolls after applying ignore-one replacements."""

    seat: str
    base_count: int
    replacement_count: int
    samples: tuple[PlanarRoll, ...]
    ignored_indices: tuple[int, ...]
    retained: tuple[PlanarRoll, ...]

    def __post_init__(self) -> None:
        if type(self.seat) is not str or not self.seat:
            raise ValueError("Expected a valid roller seat")
        if type(self.base_count) is not int or self.base_count < 1:
            raise ValueError("Expected at least one base planar die roll")
        if type(self.replacement_count) is not int or self.replacement_count < 0:
            raise ValueError("Expected a non-negative replacement count")
        expected_samples = self.base_count + self.replacement_count
        if (
            type(self.samples) is not tuple
            or len(self.samples) != expected_samples
            or any(type(r) is not PlanarRoll or r.seat != self.seat for r in self.samples)
        ):
            raise ValueError("Expected exact planar roll samples owned by the roller")
        if (
            type(self.ignored_indices) is not tuple
            or len(self.ignored_indices) != self.replacement_count
            or any(type(i) is not int or not 0 <= i < expected_samples for i in self.ignored_indices)
            or self.ignored_indices != tuple(sorted(set(self.ignored_indices)))
        ):
            raise ValueError("Expected exact unique sorted ignored indices")
        expected_retained = tuple(
            roll for idx, roll in enumerate(self.samples) if idx not in self.ignored_indices
        )
        if self.retained != expected_retained:
            raise ValueError("Retained planar rolls must exclude exactly the ignored indices")

    @property
    def numeric_results(self) -> tuple[int, ...]:
        """CR 901.9d: numeric observers receive no result for planar die rolls."""
        return ()

    def public_projection(self, viewer: str) -> dict:
        """Return a multiplayer-safe public summary without die indices or seed."""
        return {
            "seat": self.seat,
            "viewer": viewer,
            "rolled_count": len(self.samples),
            "ignored_count": len(self.ignored_indices),
            "retained_faces": tuple(r.face for r in self.retained),
            "ignored_faces": (
                tuple(self.samples[i].face for i in self.ignored_indices)
                if viewer == self.seat
                else None
            ),
            "numeric_results": (),
        }


def sample_planar_die_batch(
    die: tuple[str, ...],
    *,
    seed: int,
    instruction_key: str,
    seat: str,
    base_count: int = 1,
    extra_ignore_one: int = 0,
) -> tuple[PlanarRoll, ...]:
    """Deterministically sample ``base_count + extra_ignore_one`` planar die rolls."""
    if type(base_count) is not int or base_count < 1:
        raise ValueError("Expected at least one base planar die roll")
    if type(extra_ignore_one) is not int or extra_ignore_one < 0:
        raise ValueError("Expected a non-negative replacement count")
    total = base_count + extra_ignore_one
    keys = (
        instruction_key,
        *(f"{instruction_key}|planar_die:{i + 1}" for i in range(1, total)),
    )
    return tuple(
        PlanarRoll.sample(die, seed=seed, instruction_key=key, seat=seat)
        for key in keys
    )


def apply_planar_die_ignore_choice(
    samples: tuple[PlanarRoll, ...],
    *,
    seat: str,
    chooser: str,
    base_count: int = 1,
    extra_ignore_one: int = 0,
    ignored_indices: tuple[int, ...] | None = None,
) -> PlanarDieBatch:
    """Validate and apply the roller's choice of which extra planar die rolls to ignore."""
    if chooser != seat:
        raise ValueError("Only the rolling player may choose which planar dice to ignore")
    if type(extra_ignore_one) is not int or extra_ignore_one < 0:
        raise ValueError("Expected a non-negative replacement count")
    if len(samples) != base_count + extra_ignore_one:
        raise ValueError("Sample count does not match base_count + extra_ignore_one")
    if extra_ignore_one == 0:
        if ignored_indices not in (None, ()):
            raise ValueError("Cannot ignore planar die rolls without a replacement effect")
        chosen: tuple[int, ...] = ()
    else:
        if ignored_indices is None:
            # Default deterministic fallback when caller does not supply an explicit choice:
            # ignore the trailing extra rolls.
            chosen = tuple(range(base_count, len(samples)))
        else:
            if type(ignored_indices) is not tuple or len(ignored_indices) != extra_ignore_one:
                raise ValueError("Must ignore exact number of planar die rolls")
            if any(type(i) is not int or not 0 <= i < len(samples) for i in ignored_indices):
                raise ValueError("Ignored planar die index out of range")
            if len(set(ignored_indices)) != len(ignored_indices):
                raise ValueError("Duplicate ignored planar die index")
            chosen = tuple(sorted(ignored_indices))
    retained = tuple(roll for idx, roll in enumerate(samples) if idx not in chosen)
    return PlanarDieBatch(
        seat=seat,
        base_count=base_count,
        replacement_count=extra_ignore_one,
        samples=samples,
        ignored_indices=chosen,
        retained=retained,
    )


def resolve_planar_die_ability(
    table,
    host,
    seat: str,
    *,
    chooser: str | None = None,
    ignored_indices: tuple[int, ...] | None = None,
):
    """Resolve Fractured Powerstone's activated ability without consuming special-action rolls.

    Checks sorcery-speed activation legality against ``host.state`` and applies
    any active Ichor Elixir replacement effects controlled by ``seat``.
    Returns ``(new_table, staged_host, batch)``.
    """
    if not can_activate_planar_die_ability(host.state, seat):
        raise ValueError("Planar die ability may only be activated as a sorcery")
    if table is None:
        # 2012-06-01 Scryfall ruling: in non-Planechase games, Fractured
        # Powerstone's second ability has no effect.
        return None, host, None
    extra = count_extra_planar_die_replacements(host.state, seat)
    effective_chooser = seat if chooser is None else chooser
    return table.forced_with_batch(
        host,
        seat,
        extra_ignore_one=extra,
        chooser=effective_chooser,
        ignored_indices=ignored_indices,
    )
