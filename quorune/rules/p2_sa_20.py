"""Typed runtime helpers for Stage A ``sa-20`` Commander precon cards.

Cards covered by this module (5 residual cards; ``Dora Milaje Elite`` already
compiles ``status="exact"`` under the default trusted capability registry and
is intentionally left untouched):

1. Doctor Doom, King of Latveria
2. Doom's Time Platform
3. Dragon Man, Reformed Robot
4. Endless Ranks of HYDRA
5. Extract Power
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

CAPABILITY_DOCTOR_DOOM = (
    "trigger.discard_land.opponent_life_loss_and_begin_combat_villain_menace_connive"
)
CAPABILITY_DOOMS_TIME_PLATFORM = (
    "trigger.attack.graveyard_nonland_exile_two_time_suspend"
)
CAPABILITY_DRAGON_MAN = (
    "static.cda.power_greatest_noncreature_mv_permanent_and_graveyard"
)
CAPABILITY_ENDLESS_RANKS_OF_HYDRA = (
    "spell.token_per_opponent_villain_menace_and_graveyard_commander_return"
)
CAPABILITY_EXTRACT_POWER = "spell.exile_top_each_library_face_down_free_play"

DOCTOR_DOOM_DEPS = (
    CAPABILITY_DOCTOR_DOOM,
    "combat.block.menace",
    "hand.connive.fixed_count",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
DOOMS_TIME_PLATFORM_DEPS = (
    CAPABILITY_DOOMS_TIME_PLATFORM,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.exile.optional_nonland_mana_value_suspend",
)
DRAGON_MAN_DEPS = (CAPABILITY_DRAGON_MAN,)
ENDLESS_RANKS_OF_HYDRA_DEPS = (
    CAPABILITY_ENDLESS_RANKS_OF_HYDRA,
    "combat.block.menace",
    "format.commander.designated_construction",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
EXTRACT_POWER_DEPS = (
    CAPABILITY_EXTRACT_POWER,
    "zone.exile.linked_library_face_down",
)


def _is_land_type_line(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    tokens = {tok.strip().casefold() for tok in left.split() if tok.strip()}
    return "land" in tokens


def _has_subtype(type_line: str, subtype: str) -> bool:
    if "—" in type_line:
        right = type_line.split("—", 1)[1]
    elif "-" in type_line:
        right = type_line.split("-", 1)[1]
    else:
        return False
    tokens = {tok.strip().casefold() for tok in right.split() if tok.strip()}
    return subtype.strip().casefold() in tokens


# ---------------------------------------------------------------------------
# 1. Doctor Doom, King of Latveria
# ---------------------------------------------------------------------------


def is_doctor_doom_land_discard_trigger(
    discarded_cards: Sequence[Mapping[str, Any]],
) -> bool:
    """Return True if a single discard event included one or more land cards."""
    return any(
        _is_land_type_line(str(card.get("type_line") or ""))
        for card in discarded_cards
    )


def resolve_doctor_doom_discard_trigger(
    opponents: Sequence[str],
    discarded_cards: Sequence[Mapping[str, Any]],
    *,
    life_loss: int = 2,
) -> dict[str, int]:
    """Each opponent loses 2 life once when one or more land cards are discarded."""
    if life_loss <= 0:
        raise ValueError("life_loss must be positive")
    if not is_doctor_doom_land_discard_trigger(discarded_cards):
        return {}
    return {opp: life_loss for opp in opponents}


def resolve_doctor_doom_begin_combat_trigger(
    *,
    target_type_line: str,
    target_controller: str,
    controller: str,
    discarded_card_type_line: str,
) -> dict[str, Any]:
    """Target Villain you control gains menace until EOT, then connives."""
    if target_controller != controller:
        raise ValueError("Doctor Doom must target a Villain you control")
    if not _has_subtype(target_type_line, "Villain"):
        raise ValueError("Doctor Doom must target a Villain creature")
    discarded_nonland = not _is_land_type_line(discarded_card_type_line)
    return {
        "granted_keyword": "menace",
        "duration": "end_of_turn",
        "drew_cards": 1,
        "discarded_cards": 1,
        "plus_one_counters_added": 1 if discarded_nonland else 0,
    }


# ---------------------------------------------------------------------------
# 2. Doom's Time Platform
# ---------------------------------------------------------------------------


def validate_dooms_time_platform_target(
    *,
    zone: str,
    owner: str,
    controller: str,
    type_line: str,
) -> bool:
    """Validate target nonland card in controller's graveyard."""
    return (
        zone == "graveyard"
        and owner == controller
        and not _is_land_type_line(type_line)
    )


def resolve_dooms_time_platform_attack_trigger(
    *,
    card_id: str,
    zone: str,
    owner: str,
    controller: str,
    type_line: str,
    already_has_suspend: bool,
    time_counters: int = 2,
) -> dict[str, Any]:
    """Exile target nonland card from your graveyard with two time counters and suspend."""
    if time_counters <= 0:
        raise ValueError("time_counters must be positive")
    if not validate_dooms_time_platform_target(
        zone=zone,
        owner=owner,
        controller=controller,
        type_line=type_line,
    ):
        raise ValueError(
            "Doom's Time Platform must target a nonland card in your graveyard"
        )
    return {
        "card_id": card_id,
        "new_zone": "exile",
        "time_counters": time_counters,
        "has_suspend": True,
        "granted_suspend": not already_has_suspend,
    }


# ---------------------------------------------------------------------------
# 3. Dragon Man, Reformed Robot
# ---------------------------------------------------------------------------


def compute_dragon_man_power(
    *,
    noncreature_permanent_mvs: Sequence[int],
    noncreature_graveyard_mvs: Sequence[int],
) -> int:
    """CDA: greatest MV among noncreature permanents you control and noncreature cards in your graveyard."""
    all_mvs = (*noncreature_permanent_mvs, *noncreature_graveyard_mvs)
    for mv in all_mvs:
        if mv < 0:
            raise ValueError(f"Mana value cannot be negative, got {mv}")
    return max(all_mvs, default=0)


def dragon_man_stats_in_zone(
    *,
    noncreature_permanent_mvs: Sequence[int],
    noncreature_graveyard_mvs: Sequence[int],
) -> tuple[int, int]:
    """Return Dragon Man's (power, toughness) CDA tuple in any zone (CR 604.3)."""
    return (
        compute_dragon_man_power(
            noncreature_permanent_mvs=noncreature_permanent_mvs,
            noncreature_graveyard_mvs=noncreature_graveyard_mvs,
        ),
        5,
    )


# ---------------------------------------------------------------------------
# 4. Endless Ranks of HYDRA
# ---------------------------------------------------------------------------


def resolve_endless_ranks_of_hydra_spell(
    opponent_count: int,
) -> tuple[dict[str, Any], ...]:
    """Create one 2/1 black Villain creature token with menace for each opponent."""
    if opponent_count < 0:
        raise ValueError("opponent_count cannot be negative")
    return tuple(
        {
            "power": 2,
            "toughness": 1,
            "colors": ("B",),
            "types": ("Creature",),
            "subtypes": ("Villain",),
            "keywords": ("menace",),
        }
        for _ in range(opponent_count)
    )


def resolve_endless_ranks_of_hydra_graveyard_trigger(
    *,
    card_zone: str,
    event_is_own_commander_enter_or_attack: bool,
    pays_cost: bool,
    cost: str = "{1}{B}",
) -> dict[str, Any]:
    """Optional {1}{B} return from graveyard to hand when your commander enters or attacks."""
    if card_zone != "graveyard" or not event_is_own_commander_enter_or_attack:
        return {"triggered": False, "returned": False, "cost_paid": None, "new_zone": card_zone}
    if pays_cost:
        return {"triggered": True, "returned": True, "cost_paid": cost, "new_zone": "hand"}
    return {"triggered": True, "returned": False, "cost_paid": None, "new_zone": "graveyard"}


# ---------------------------------------------------------------------------
# 5. Extract Power
# ---------------------------------------------------------------------------


def resolve_extract_power_spell(
    library_tops: Mapping[str, str | None],
    *,
    caster: str,
) -> tuple[dict[str, Any], ...]:
    """Exile the top card of each player's library face down with free-play permission for caster."""
    exiled: list[dict[str, Any]] = []
    for owner, card_id in library_tops.items():
        if card_id is None:
            continue
        exiled.append(
            {
                "owner": owner,
                "card_id": card_id,
                "caster": caster,
                "zone": "exile",
                "face_down": True,
                "visible_to": (caster,),
                "play_without_paying_mana_cost": True,
                "duration": "while_exiled",
            }
        )
    return tuple(exiled)


def can_play_extract_power_exiled(
    entry: Mapping[str, Any],
    *,
    player: str,
    zone: str,
) -> bool:
    """Return True iff the caster may still play the linked face-down exiled card for free."""
    return (
        zone == "exile"
        and player == entry.get("caster")
        and bool(entry.get("play_without_paying_mana_cost"))
    )


def extract_power_public_view(
    entries: Sequence[Mapping[str, Any]],
    *,
    viewer: str,
) -> tuple[dict[str, Any], ...]:
    """Mask face-down exiled card identities from every player except the caster (CR 406.3a)."""
    view: list[dict[str, Any]] = []
    for entry in entries:
        can_see = viewer in entry.get("visible_to", ())
        view.append(
            {
                "owner": entry["owner"],
                "face_down": True,
                "card_id": entry["card_id"] if can_see else None,
            }
        )
    return tuple(view)


__all__ = [
    "CAPABILITY_DOCTOR_DOOM",
    "CAPABILITY_DOOMS_TIME_PLATFORM",
    "CAPABILITY_DRAGON_MAN",
    "CAPABILITY_ENDLESS_RANKS_OF_HYDRA",
    "CAPABILITY_EXTRACT_POWER",
    "DOCTOR_DOOM_DEPS",
    "DOOMS_TIME_PLATFORM_DEPS",
    "DRAGON_MAN_DEPS",
    "ENDLESS_RANKS_OF_HYDRA_DEPS",
    "EXTRACT_POWER_DEPS",
    "can_play_extract_power_exiled",
    "compute_dragon_man_power",
    "dragon_man_stats_in_zone",
    "extract_power_public_view",
    "is_doctor_doom_land_discard_trigger",
    "resolve_doctor_doom_begin_combat_trigger",
    "resolve_doctor_doom_discard_trigger",
    "resolve_dooms_time_platform_attack_trigger",
    "resolve_endless_ranks_of_hydra_graveyard_trigger",
    "resolve_endless_ranks_of_hydra_spell",
    "resolve_extract_power_spell",
    "validate_dooms_time_platform_target",
]
