"""Typed rules helpers for Stage A ``sa-28`` (6 newest Commander precon cards).

Residual cards wired:
- ``Silver Surfer, Galactus's Herald`` (``front:n3``):
  Combat damage to a player trigger: until the end of your next turn, target creature
  attacks that player each combat if able.
- ``Stilt-Man, Towering Terror`` (``front:n2``):
  One or more Villains combat damage to a player trigger: gain control of target
  noncreature, nonland permanent that player controls until the end of your next turn;
  it gains "This permanent can't be sacrificed" until the end of your next turn.
- ``Storm, Queen of Wakanda`` (``front:n2``, ``front:n3``):
  1. Attack trigger: until end of turn, another target attacking creature gains flying
     and gets +X/+0, where X is Storm's power.
  2. Attacked-by-flying trigger: Storm deals damage equal to her power to that creature.
- ``Superior Foes of Spider-Man`` (``front:n2``):
  Cast spell with mana value 4 or greater trigger: may exile top card of library; if you
  do, you may play that card until you exile another card with this creature (following
  all normal timing rules).
- ``The Fantasticar`` (``front:n2``):
  Cast noncreature spell trigger: may have The Fantasticar become an artifact creature
  until end of turn.

Already-``exact`` card (left untouched, no handler registered):
- ``Shuri, the Black Panther``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Silver Surfer, Galactus's Herald",
    "Stilt-Man, Towering Terror",
    "Storm, Queen of Wakanda",
    "Superior Foes of Spider-Man",
    "The Fantasticar",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Shuri, the Black Panther",)

SILVER_SURFER_COMBAT_FORCE_ATTACK_CAPABILITY = (
    "trigger.combat_damage_player.force_target_attack_player_until_next_turn"
)
STILT_MAN_VILLAIN_STEAL_CAPABILITY = (
    "trigger.villain_combat_damage_player.steal_noncreature_nonland_no_sac_until_next_turn"
)
STORM_ATTACK_FLYING_PUMP_CAPABILITY = (
    "trigger.attack.another_attacker_flying_and_power_pump"
)
STORM_DEFEND_FLYING_DAMAGE_CAPABILITY = (
    "trigger.flying_attacks_you.source_deals_power_damage_to_attacker"
)
SUPERIOR_FOES_IMPULSE_CAPABILITY = (
    "trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile"
)
FANTASTICAR_ANIMATE_CAPABILITY = (
    "trigger.cast_noncreature.optional_vehicle_become_artifact_creature_eot"
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    if "—" in type_line:
        left, right = type_line.split("—", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    return _normalize_tokens(left.split()), _normalize_tokens(right.split())


def _card_types(obj: Mapping[str, Any]) -> frozenset[str]:
    raw_types = obj.get("card_types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        return _normalize_tokens(raw_types)
    return _split_type_line(str(obj.get("type_line") or ""))[0]


def _card_subtypes(obj: Mapping[str, Any]) -> frozenset[str]:
    raw_subtypes = obj.get("subtypes")
    if isinstance(raw_subtypes, (list, tuple, set, frozenset)):
        return _normalize_tokens(raw_subtypes)
    return _split_type_line(str(obj.get("type_line") or ""))[1]


def _remaining_end_steps_until_next_turn(controller: str, active_player: str) -> int:
    return 2 if controller == active_player else 1


# ---------------------------------------------------------------------------
# Silver Surfer, Galactus's Herald
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SilverSurferAttackRequirement:
    triggered: bool
    target_creature_id: str | None
    must_attack_player: str | None
    remaining_controller_end_steps: int


def resolve_silver_surfer_combat_damage_trigger(
    *,
    controller: str,
    active_player: str,
    damaged_player: str,
    target_creature_id: str | None,
    legal_creature_ids: Sequence[str],
) -> SilverSurferAttackRequirement:
    """Resolve Silver Surfer's combat-damage trigger (CR 508.1d, 603.2, 611.2a-b).

    Until the end of ``controller``'s next turn, target creature must attack
    ``damaged_player`` each combat if able.
    """
    if not target_creature_id:
        return SilverSurferAttackRequirement(
            triggered=False,
            target_creature_id=None,
            must_attack_player=None,
            remaining_controller_end_steps=0,
        )
    if target_creature_id not in legal_creature_ids:
        raise ValueError(
            f"Target creature {target_creature_id!r} is not a legal target"
        )
    return SilverSurferAttackRequirement(
        triggered=True,
        target_creature_id=target_creature_id,
        must_attack_player=damaged_player,
        remaining_controller_end_steps=_remaining_end_steps_until_next_turn(
            controller, active_player
        ),
    )


# ---------------------------------------------------------------------------
# Stilt-Man, Towering Terror
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StiltManStealResult:
    triggered: bool
    target_permanent_id: str | None
    new_controller: str | None
    cannot_be_sacrificed: bool
    remaining_controller_end_steps: int


def is_stilt_man_villain(permanent: Mapping[str, Any]) -> bool:
    """Return True if ``permanent`` has the Villain subtype."""
    return "villain" in _card_subtypes(permanent)


def is_stilt_man_legal_target(
    permanent: Mapping[str, Any],
    *,
    damaged_player: str,
) -> bool:
    """Return True if ``permanent`` is a noncreature, nonland permanent controlled by ``damaged_player``."""
    if str(permanent.get("controller") or "") != damaged_player:
        return False
    types = _card_types(permanent)
    return "creature" not in types and "land" not in types


def resolve_stilt_man_combat_damage_trigger(
    *,
    controller: str,
    active_player: str,
    damaged_player: str,
    damage_dealers: Sequence[Mapping[str, Any]],
    target_permanent: Mapping[str, Any] | None,
) -> StiltManStealResult:
    """Resolve Stilt-Man's Villain batch combat-damage trigger (CR 510.2, 603.2c, 613.1b, 613.1f).

    Triggers at most once per combat damage event when one or more Villains controlled
    by ``controller`` deal combat damage to ``damaged_player``. Gains control of a target
    noncreature, nonland permanent controlled by ``damaged_player`` until the end of
    ``controller``'s next turn, and grants "This permanent can't be sacrificed" for the
    same duration.
    """
    has_villain_dealer = any(
        str(dealer.get("controller") or "") == controller
        and is_stilt_man_villain(dealer)
        and int(dealer.get("combat_damage_to_player", 0)) > 0
        for dealer in damage_dealers
    )
    if not has_villain_dealer or target_permanent is None:
        return StiltManStealResult(
            triggered=False,
            target_permanent_id=None,
            new_controller=None,
            cannot_be_sacrificed=False,
            remaining_controller_end_steps=0,
        )
    if not is_stilt_man_legal_target(target_permanent, damaged_player=damaged_player):
        raise ValueError(
            "Stilt-Man target must be a noncreature, nonland permanent controlled by the damaged player"
        )
    return StiltManStealResult(
        triggered=True,
        target_permanent_id=str(target_permanent.get("object_id") or ""),
        new_controller=controller,
        cannot_be_sacrificed=True,
        remaining_controller_end_steps=_remaining_end_steps_until_next_turn(
            controller, active_player
        ),
    )


# ---------------------------------------------------------------------------
# Storm, Queen of Wakanda
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StormAttackBuffResult:
    triggered: bool
    target_creature_id: str | None
    power_delta: int
    toughness_delta: int
    granted_keywords: tuple[str, ...]
    duration: str


def resolve_storm_attack_trigger(
    *,
    storm_id: str,
    storm_power: int,
    target_creature_id: str | None,
    attacking_creature_ids: Sequence[str],
) -> StormAttackBuffResult:
    """Resolve Storm's attack trigger (CR 508.1, 603.2, 613.1f, 613.1g).

    Grants flying and +X/+0 until end of turn to another target attacking creature,
    where X is Storm's power (clamped at 0 if non-positive? Wait: in MTG negative X
    does not lower power via +X/+0; CR 107.1b uses 0 for +X/+0 pump checks or
    actual power. We pass ``max(0, int(storm_power))`` if non-positive? Actually
    CR 107.1b: "If a calculation yields a negative number, use zero" applies to
    most effects including +X/+0 unless explicitly subtracting.)
    """
    if not target_creature_id:
        return StormAttackBuffResult(
            triggered=False,
            target_creature_id=None,
            power_delta=0,
            toughness_delta=0,
            granted_keywords=(),
            duration="none",
        )
    if target_creature_id == storm_id:
        raise ValueError("Storm's attack trigger must target another attacking creature")
    if target_creature_id not in attacking_creature_ids:
        raise ValueError(
            f"Target creature {target_creature_id!r} is not an attacking creature"
        )
    return StormAttackBuffResult(
        triggered=True,
        target_creature_id=target_creature_id,
        power_delta=max(0, int(storm_power)),
        toughness_delta=0,
        granted_keywords=("flying",),
        duration="until_end_of_turn",
    )


@dataclass(frozen=True, slots=True)
class StormDefenseDamageResult:
    triggered: bool
    target_creature_id: str | None
    damage_amount: int


def resolve_storm_flying_attacks_you_trigger(
    *,
    controller: str,
    defending_player: str,
    storm_power: int,
    attacking_creature: Mapping[str, Any],
) -> StormDefenseDamageResult:
    """Resolve Storm's defensive trigger when a creature with flying attacks you (CR 120.3, 508.2, 603.2)."""
    keywords = _normalize_tokens(attacking_creature.get("keywords") or ())
    if defending_player != controller or "flying" not in keywords:
        return StormDefenseDamageResult(
            triggered=False,
            target_creature_id=None,
            damage_amount=0,
        )
    return StormDefenseDamageResult(
        triggered=True,
        target_creature_id=str(attacking_creature.get("object_id") or ""),
        damage_amount=max(0, int(storm_power)),
    )


# ---------------------------------------------------------------------------
# Superior Foes of Spider-Man
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SuperiorFoesImpulseResult:
    triggered: bool
    exiled_card_id: str | None
    replaced_card_id: str | None
    playable_card_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]


def resolve_superior_foes_cast_trigger(
    *,
    spell_mana_value: int,
    choose_exile: bool,
    library_top_to_bottom: Sequence[str],
    previously_exiled_card_id: str | None = None,
) -> SuperiorFoesImpulseResult:
    """Resolve Superior Foes of Spider-Man's MV 4+ cast trigger (CR 202.3, 406.1, 601.3, 603.2).

    Only triggers on spells with mana value 4 or greater. Exiling a new card ends
    permission to play any previously exiled card linked to this creature.
    """
    if spell_mana_value < 4 or not choose_exile or not library_top_to_bottom:
        kept = (previously_exiled_card_id,) if previously_exiled_card_id else ()
        return SuperiorFoesImpulseResult(
            triggered=spell_mana_value >= 4,
            exiled_card_id=None,
            replaced_card_id=None,
            playable_card_ids=kept,
            remaining_library_ids=tuple(library_top_to_bottom),
        )
    top = library_top_to_bottom[0]
    rest = tuple(library_top_to_bottom[1:])
    return SuperiorFoesImpulseResult(
        triggered=True,
        exiled_card_id=top,
        replaced_card_id=previously_exiled_card_id,
        playable_card_ids=(top,),
        remaining_library_ids=rest,
    )


def superior_foes_can_play_exiled_card(
    card: Mapping[str, Any],
    *,
    is_current_linked_exile: bool,
    controller_has_priority: bool,
    is_controller_turn: bool,
    stack_is_empty: bool,
    is_main_phase: bool,
    land_plays_remaining: int = 0,
) -> bool:
    """Enforce Scryfall ruling (2025-09-19): normal timing rules apply when playing/casting."""
    if not is_current_linked_exile or not controller_has_priority:
        return False
    types = _card_types(card)
    keywords = _normalize_tokens(card.get("keywords") or ())
    if "land" in types:
        return is_controller_turn and is_main_phase and stack_is_empty and land_plays_remaining > 0
    if "instant" in types or "flash" in keywords:
        return True
    return is_controller_turn and is_main_phase and stack_is_empty


# ---------------------------------------------------------------------------
# The Fantasticar
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FantasticarAnimateResult:
    triggered: bool
    animated: bool
    resulting_types: tuple[str, ...]
    duration: str


def resolve_fantasticar_noncreature_cast_trigger(
    *,
    spell: Mapping[str, Any],
    choose_animate: bool,
    current_types: Iterable[str] = ("artifact",),
) -> FantasticarAnimateResult:
    """Resolve The Fantasticar's noncreature cast trigger (CR 301.7, 301.7b, 603.2, 613.1d)."""
    if "creature" in _card_types(spell):
        return FantasticarAnimateResult(
            triggered=False,
            animated=False,
            resulting_types=tuple(sorted(_normalize_tokens(current_types))),
            duration="none",
        )
    if not choose_animate:
        return FantasticarAnimateResult(
            triggered=True,
            animated=False,
            resulting_types=tuple(sorted(_normalize_tokens(current_types))),
            duration="none",
        )
    new_types = tuple(sorted(_normalize_tokens(current_types) | {"artifact", "creature"}))
    return FantasticarAnimateResult(
        triggered=True,
        animated=True,
        resulting_types=new_types,
        duration="until_end_of_turn",
    )
