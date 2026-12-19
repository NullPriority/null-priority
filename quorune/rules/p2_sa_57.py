"""Typed Stage A ``sa-57`` rule helpers for 6 newest Commander precon cards.

Cards:
1. Kianne, Corrupted Memory — static conditional flash (even power -> noncreature, odd power -> creature).
2. Polluted Cistern // Dim Oubliette — Room door trigger: library-to-graveyard life loss per card type.
3. Rendmaw, Creaking Nest — ETB / play card with 2+ card types: each player creates tapped 2/2 black Bird token goaded forever.
4. Sadistic Shell Game — turn-order choice starting with next opponent: each player chooses a creature you don't control, destroy chosen.
5. Shriekwood Devourer — attack with one or more creatures: untap up to X lands, X = greatest power among declared attackers at resolution.
6. Star Athlete — attack trigger: up to one target nonland permanent, controller may sacrifice it or take 5 damage.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Canonical card / face names
KIANNE_NAME = "Kianne, Corrupted Memory"
POLLUTED_CISTERN_FULL_NAME = "Polluted Cistern // Dim Oubliette"
POLLUTED_CISTERN_FACE_NAME = "Polluted Cistern"
DIM_OUBLIETTE_FACE_NAME = "Dim Oubliette"
RENDMAW_NAME = "Rendmaw, Creaking Nest"
SADISTIC_SHELL_GAME_NAME = "Sadistic Shell Game"
SHRIEKWOOD_DEVOURER_NAME = "Shriekwood Devourer"
STAR_ATHLETE_NAME = "Star Athlete"

# Capability IDs (one per residual node across the 6 cards)
CAPABILITY_KIANNE_EVEN_NONCREATURE_FLASH = (
    "continuous.permission.kianne_even_power_noncreature_flash"
)
CAPABILITY_KIANNE_ODD_CREATURE_FLASH = (
    "continuous.permission.kianne_odd_power_creature_flash"
)
CAPABILITY_POLLUTED_CISTERN_MILL_LOSS = (
    "trigger.library_to_graveyard.opponents_lose_life_per_card_type"
)
CAPABILITY_RENDMAW_GOADED_BIRDS = (
    "trigger.etb_or_play_multitype.each_player_tapped_goaded_bird"
)
CAPABILITY_SADISTIC_SHELL_GAME = (
    "spell.turn_order_choose_creature_you_dont_control_destroy"
)
CAPABILITY_SHRIEKWOOD_DEVOURER = (
    "trigger.attack_one_or_more.untap_up_to_x_lands_greatest_power"
)
CAPABILITY_STAR_ATHLETE_ATTACK = (
    "trigger.attack.target_nonland_sacrifice_or_5_damage"
)

# Trusted base dependencies (verified in quorune/rules/capability-registry.json)
KIANNE_EVEN_DEPS = (
    CAPABILITY_KIANNE_EVEN_NONCREATURE_FLASH,
    "casting.permission.classic_flash_cleanup",
)
KIANNE_ODD_DEPS = (
    CAPABILITY_KIANNE_ODD_CREATURE_FLASH,
    "casting.permission.classic_flash_cleanup",
)
POLLUTED_CISTERN_DEPS = (
    CAPABILITY_POLLUTED_CISTERN_MILL_LOSS,
    "trigger.event.normalized_public_action",
    "trigger.event.room_unlock",
    "trigger.placement.apnap",
)
RENDMAW_DEPS = (
    CAPABILITY_RENDMAW_GOADED_BIRDS,
    "combat.block.flying",
    "combat.block.menace",
    "combat.block.reach",
    "combat.goad.fixed_instruction",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
SADISTIC_SHELL_GAME_DEPS = (
    CAPABILITY_SADISTIC_SHELL_GAME,
    "permanent.destroy.effect",
)
SHRIEKWOOD_DEVOURER_DEPS = (
    CAPABILITY_SHRIEKWOOD_DEVOURER,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
STAR_ATHLETE_DEPS = (
    CAPABILITY_STAR_ATHLETE_ATTACK,
    "combat.block.menace",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

# Official Magic card types (CR 300.1; supertypes like legendary/basic/snow and subtypes excluded)
CARD_TYPES: frozenset[str] = frozenset(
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

BIRD_TOKEN_SPEC: dict[str, Any] = {
    "name": "Bird",
    "power": 2,
    "toughness": 2,
    "colors": ("B",),
    "supertypes": (),
    "types": ("Creature",),
    "subtypes": ("Bird",),
    "keywords": ("flying",),
    "enters_tapped": True,
}


class P2SA57Error(ValueError):
    """Raised when a Stage A ``sa-57`` rule invariant is violated."""


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    if "—" in type_line:
        left, right = type_line.split("—", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    left_tokens = frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())
    right_tokens = frozenset(tok.strip().casefold() for tok in right.split() if tok.strip())
    return left_tokens, right_tokens


def extract_card_types(type_line: str) -> frozenset[str]:
    """Return the official MTG card types present on ``type_line`` (ignores supertypes/subtypes)."""
    left, _ = _split_type_line(type_line)
    return frozenset(tok for tok in left if tok in CARD_TYPES)


# ---------------------------------------------------------------------------
# 1. Kianne, Corrupted Memory
# ---------------------------------------------------------------------------


def is_even_power(power: int) -> bool:
    """Return True if ``power`` is even (0 and negative even integers are even)."""
    return int(power) % 2 == 0


def can_cast_with_flash_from_kianne(
    *,
    kianne_power: int,
    is_creature_spell: bool,
) -> bool:
    """Return True if Kianne grants flash permission for this spell given her current power."""
    if is_even_power(kianne_power):
        return not is_creature_spell
    return bool(is_creature_spell)


# ---------------------------------------------------------------------------
# 2. Polluted Cistern // Dim Oubliette
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PollutedCisternResult:
    """Outcome of Polluted Cistern's library-to-graveyard trigger."""

    triggered: bool
    distinct_card_types: tuple[str, ...]
    life_loss_per_opponent: int


def resolve_polluted_cistern_trigger(
    cards_put_into_graveyard_from_library: Sequence[Mapping[str, Any]],
) -> PollutedCisternResult:
    """Compute distinct card types and per-opponent life loss for one or more milled/moved cards."""
    if not cards_put_into_graveyard_from_library:
        return PollutedCisternResult(
            triggered=False,
            distinct_card_types=(),
            life_loss_per_opponent=0,
        )
    types: set[str] = set()
    for card in cards_put_into_graveyard_from_library:
        types.update(extract_card_types(str(card.get("type_line", ""))))
    ordered = tuple(sorted(types))
    return PollutedCisternResult(
        triggered=True,
        distinct_card_types=ordered,
        life_loss_per_opponent=len(ordered),
    )


def room_unlocked_characteristics(
    doors: Mapping[str, Mapping[str, Any]],
    unlocked_door_names: Iterable[str],
) -> dict[str, Any]:
    """Combine characteristics of unlocked Room doors on the battlefield (CR 709.5).

    If neither door is unlocked, returns a Room enchantment with no names and no abilities.
    """
    unlocked = [name for name in unlocked_door_names if name in doors]
    if not unlocked:
        return {
            "names": (),
            "mana_value": 0,
            "type_line": "Enchantment — Room",
            "abilities": (),
        }
    total_mv = sum(int(doors[name].get("mana_value", 0)) for name in unlocked)
    abilities = tuple(
        ab for name in unlocked for ab in doors[name].get("abilities", ())
    )
    return {
        "names": tuple(unlocked),
        "mana_value": total_mv,
        "type_line": "Enchantment — Room",
        "abilities": abilities,
    }


# ---------------------------------------------------------------------------
# 3. Rendmaw, Creaking Nest
# ---------------------------------------------------------------------------


def has_two_or_more_card_types(type_line: str) -> bool:
    """Return True iff the card has two or more official MTG card types."""
    return len(extract_card_types(type_line)) >= 2


def should_rendmaw_trigger(
    *,
    is_rendmaw_etb: bool,
    is_controller_play: bool,
    played_type_line: str = "",
) -> bool:
    """Trigger when Rendmaw enters or when you play a card with two or more card types."""
    if is_rendmaw_etb:
        return True
    return bool(is_controller_play and has_two_or_more_card_types(played_type_line))


@dataclass(frozen=True, slots=True)
class RendmawTokenInstance:
    """A tapped 2/2 black Bird token with flying, goaded for the rest of the game."""

    controller: str
    goaded_by: str
    tapped: bool
    goaded_for_rest_of_game: bool
    spec: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class RendmawTriggerResult:
    """Outcome of Rendmaw, Creaking Nest's trigger."""

    triggered: bool
    tokens_by_player: tuple[RendmawTokenInstance, ...]


def resolve_rendmaw_trigger(
    *,
    players: Sequence[str],
    goading_controller: str,
    is_rendmaw_etb: bool = False,
    is_controller_play: bool = False,
    played_type_line: str = "",
) -> RendmawTriggerResult:
    """Each player creates a tapped 2/2 black Bird token with flying, goaded for the rest of the game."""
    if not should_rendmaw_trigger(
        is_rendmaw_etb=is_rendmaw_etb,
        is_controller_play=is_controller_play,
        played_type_line=played_type_line,
    ):
        return RendmawTriggerResult(triggered=False, tokens_by_player=())
    if not goading_controller:
        raise P2SA57Error("goading_controller must be non-empty")
    tokens = tuple(
        RendmawTokenInstance(
            controller=player,
            goaded_by=goading_controller,
            tapped=True,
            goaded_for_rest_of_game=True,
            spec=dict(BIRD_TOKEN_SPEC),
        )
        for player in players
    )
    return RendmawTriggerResult(triggered=True, tokens_by_player=tokens)


def goad_attack_targets(
    *,
    controller: str,
    opponents: Sequence[str],
    goaded_by: Iterable[str],
    can_attack: bool,
    has_abilities: bool = True,
) -> tuple[str, ...]:
    """Return legal player attack targets honoring goad rulings (CR 701.15).

    - Losing all abilities does not remove goad status.
    - If tapped/sick/restricted (``can_attack=False``), returns ``()``.
    - If goaded by some opponents, must attack an opponent who did NOT goad it if able.
    - If goaded by all opponents, must attack any opponent (rather than planeswalker/battle).
    """
    _ = has_abilities  # Explicitly irrelevant per official ruling.
    if not can_attack:
        return ()
    opp_list = tuple(p for p in opponents if p != controller)
    if not opp_list:
        return ()
    goaders = set(goaded_by)
    preferred = tuple(p for p in opp_list if p not in goaders)
    return preferred if preferred else opp_list


# ---------------------------------------------------------------------------
# 4. Sadistic Shell Game
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SadisticShellGameResult:
    """Outcome of Sadistic Shell Game resolution."""

    choice_order: tuple[str, ...]
    recorded_choices: tuple[tuple[str, str], ...]
    destroyed_refs: tuple[str, ...]


def turn_order_starting_with_next_opponent(
    players: Sequence[str],
    caster: str,
) -> tuple[str, ...]:
    """Return turn order starting with the next opponent after ``caster``, ending with ``caster``."""
    if caster not in players:
        raise P2SA57Error(f"Caster {caster!r} is not in players {tuple(players)!r}")
    idx = list(players).index(caster)
    return tuple(players[idx + 1 :]) + tuple(players[: idx + 1])


def resolve_sadistic_shell_game(
    *,
    players: Sequence[str],
    caster: str,
    battlefield: Sequence[Mapping[str, Any]],
    choices: Mapping[str, str],
) -> SadisticShellGameResult:
    """Each player chooses a creature you don't control in turn order; destroy chosen creatures.

    Official ruling: each player knows what choices players earlier in turn order made.
    """
    order = turn_order_starting_with_next_opponent(players, caster)
    by_ref = {str(obj["ref"]): obj for obj in battlefield}
    recorded: list[tuple[str, str]] = []
    chosen_refs: list[str] = []
    seen_destroy: set[str] = set()
    destroyed: list[str] = []

    for player in order:
        if player not in choices:
            continue
        target_ref = str(choices[player])
        obj = by_ref.get(target_ref)
        if obj is None:
            raise P2SA57Error(f"Chosen creature {target_ref!r} is not on the battlefield")
        if "creature" not in extract_card_types(str(obj.get("type_line", ""))):
            raise P2SA57Error(f"Chosen permanent {target_ref!r} is not a creature")
        if str(obj.get("controller", "")) == caster:
            raise P2SA57Error(
                f"Player {player!r} cannot choose creature {target_ref!r} controlled by caster"
            )
        recorded.append((player, target_ref))
        chosen_refs.append(target_ref)
        if target_ref not in seen_destroy:
            seen_destroy.add(target_ref)
            if not bool(obj.get("indestructible", False)):
                destroyed.append(target_ref)

    return SadisticShellGameResult(
        choice_order=order,
        recorded_choices=tuple(recorded),
        destroyed_refs=tuple(destroyed),
    )


# ---------------------------------------------------------------------------
# 5. Shriekwood Devourer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShriekwoodDevourerResult:
    """Outcome of Shriekwood Devourer's attack trigger."""

    triggered: bool
    greatest_power_x: int
    untapped_land_refs: tuple[str, ...]


def resolve_shriekwood_devourer_trigger(
    *,
    declared_attackers: Sequence[Mapping[str, Any]],
    selected_land_refs: Sequence[str],
    land_type_lines: Mapping[str, str],
) -> ShriekwoodDevourerResult:
    """Untap up to X lands, where X is the greatest power among declared attackers at resolution.

    Official rulings:
    - Creatures that entered attacking (never declared) are ignored.
    - X is computed only once at resolution from remaining declared attackers' current power.
    """
    eligible = [
        atk
        for atk in declared_attackers
        if bool(atk.get("was_declared_attacker", True))
        and bool(atk.get("still_on_battlefield", True))
    ]
    if not any(bool(atk.get("was_declared_attacker", True)) for atk in declared_attackers):
        return ShriekwoodDevourerResult(
            triggered=False,
            greatest_power_x=0,
            untapped_land_refs=(),
        )
    max_power = max((int(atk["power"]) for atk in eligible), default=0)
    x_value = max(0, max_power)
    if len(selected_land_refs) > x_value:
        raise P2SA57Error(
            f"Cannot untap {len(selected_land_refs)} lands when greatest power X={x_value}"
        )
    seen: set[str] = set()
    untapped: list[str] = []
    for ref in selected_land_refs:
        if ref in seen:
            raise P2SA57Error(f"Duplicate land target {ref!r}")
        seen.add(ref)
        tline = land_type_lines.get(ref, "")
        if "land" not in extract_card_types(tline):
            raise P2SA57Error(f"Selected permanent {ref!r} is not a land")
        untapped.append(ref)
    return ShriekwoodDevourerResult(
        triggered=True,
        greatest_power_x=x_value,
        untapped_land_refs=tuple(untapped),
    )


# ---------------------------------------------------------------------------
# 6. Star Athlete
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StarAthleteResult:
    """Outcome of Star Athlete's attack trigger."""

    resolved: bool
    sacrificed_ref: str | None
    damage_target_player: str | None
    damage_amount: int


def resolve_star_athlete_trigger(
    *,
    target_ref: str | None,
    target_type_line: str = "",
    target_controller: str | None = None,
    target_is_legal: bool = True,
    controller_sacrifices: bool = False,
) -> StarAthleteResult:
    """Resolve Star Athlete's attack trigger for 0 or 1 target nonland permanent.

    Official ruling: if the target permanent is illegal at resolution, the ability
    does not resolve and neither sacrifice nor damage occurs.
    """
    if target_ref is None:
        return StarAthleteResult(
            resolved=True,
            sacrificed_ref=None,
            damage_target_player=None,
            damage_amount=0,
        )
    if not target_is_legal:
        return StarAthleteResult(
            resolved=False,
            sacrificed_ref=None,
            damage_target_player=None,
            damage_amount=0,
        )
    if "land" in extract_card_types(target_type_line):
        raise P2SA57Error("Star Athlete target must be a nonland permanent")
    if not target_controller:
        raise P2SA57Error("target_controller is required for a legal target")
    if controller_sacrifices:
        return StarAthleteResult(
            resolved=True,
            sacrificed_ref=target_ref,
            damage_target_player=None,
            damage_amount=0,
        )
    return StarAthleteResult(
        resolved=True,
        sacrificed_ref=None,
        damage_target_player=target_controller,
        damage_amount=5,
    )


def blitz_copy_inherits_blitz() -> bool:
    """Copies of a blitzed creature do not gain haste, sacrifice trigger, or draw trigger."""
    return False


__all__ = [
    "BIRD_TOKEN_SPEC",
    "CAPABILITY_KIANNE_EVEN_NONCREATURE_FLASH",
    "CAPABILITY_KIANNE_ODD_CREATURE_FLASH",
    "CAPABILITY_POLLUTED_CISTERN_MILL_LOSS",
    "CAPABILITY_RENDMAW_GOADED_BIRDS",
    "CAPABILITY_SADISTIC_SHELL_GAME",
    "CAPABILITY_SHRIEKWOOD_DEVOURER",
    "CAPABILITY_STAR_ATHLETE_ATTACK",
    "CARD_TYPES",
    "DIM_OUBLIETTE_FACE_NAME",
    "KIANNE_EVEN_DEPS",
    "KIANNE_NAME",
    "KIANNE_ODD_DEPS",
    "P2SA57Error",
    "POLLUTED_CISTERN_DEPS",
    "POLLUTED_CISTERN_FACE_NAME",
    "POLLUTED_CISTERN_FULL_NAME",
    "RENDMAW_DEPS",
    "RENDMAW_NAME",
    "RendmawTokenInstance",
    "RendmawTriggerResult",
    "SADISTIC_SHELL_GAME_DEPS",
    "SADISTIC_SHELL_GAME_NAME",
    "SHRIEKWOOD_DEVOURER_DEPS",
    "SHRIEKWOOD_DEVOURER_NAME",
    "STAR_ATHLETE_DEPS",
    "STAR_ATHLETE_NAME",
    "SadisticShellGameResult",
    "ShriekwoodDevourerResult",
    "StarAthleteResult",
    "PollutedCisternResult",
    "blitz_copy_inherits_blitz",
    "can_cast_with_flash_from_kianne",
    "extract_card_types",
    "goad_attack_targets",
    "has_two_or_more_card_types",
    "is_even_power",
    "resolve_polluted_cistern_trigger",
    "resolve_rendmaw_trigger",
    "resolve_sadistic_shell_game",
    "resolve_shriekwood_devourer_trigger",
    "resolve_star_athlete_trigger",
    "room_unlocked_characteristics",
    "should_rendmaw_trigger",
    "turn_order_starting_with_next_opponent",
]
