"""Shared-mechanic helpers for the ``sa-13`` Commander precon batch.

Cards covered:
- Scrapshooter (Reach + Gift a card exact; residual ETB destroy opponent artifact/enchantment if gift promised)
- Serra Avenger (Flying, vigilance exact; residual cast prohibition during your 1st/2nd/3rd turns)
- Tangleweave Armor (Living weapon + Equip {4} exact; residual +X/+X greatest commander mana value)
- The Elder Dragon War (already exact — Read ahead Saga; intentionally no handler or new capability)
- Undead Butler (ETB mill 3 exact; residual dies optional exile self reflexive return creature card from GY to hand)
- Wojek Investigator (Flying, vigilance exact; residual upkeep investigate once per opponent with more cards in hand)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any

FAMILY_ID = "p2-sa-13"

FAMILY_CARDS = (
    "Scrapshooter",
    "Serra Avenger",
    "Tangleweave Armor",
    "The Elder Dragon War",
    "Undead Butler",
    "Wojek Investigator",
)

# ---------------------------------------------------------------------------
# Scrapshooter — CR 702.174 gift-promised ETB destroy trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ScrapshooterTargetCandidate:
    """Minimal public snapshot of a permanent evaluated for Scrapshooter's ETB trigger."""

    object_id: str
    controller: str
    card_types: tuple[str, ...]
    indestructible: bool = False


def scrapshooter_trigger_should_fire(*, gift_promised: bool, is_copy_of_permanent: bool = False) -> bool:
    """Return True only when the gift was promised on the spell (not a battlefield copy)."""
    if is_copy_of_permanent:
        return False
    return bool(gift_promised)


def scrapshooter_legal_targets(
    *,
    controller: str,
    permanents: Sequence[ScrapshooterTargetCandidate],
) -> tuple[str, ...]:
    """Return object IDs of artifacts or enchantments controlled by an opponent."""
    legal: list[str] = []
    for perm in permanents:
        if perm.controller == controller:
            continue
        types = {t.casefold() for t in perm.card_types}
        if "artifact" in types or "enchantment" in types:
            legal.append(perm.object_id)
    return tuple(legal)


def resolve_scrapshooter_etb(
    *,
    controller: str,
    gift_promised: bool,
    target_id: str | None,
    permanents: Sequence[ScrapshooterTargetCandidate],
    is_copy_of_permanent: bool = False,
) -> dict[str, Any]:
    """Resolve Scrapshooter's conditional ETB destruction trigger deterministically."""
    if not scrapshooter_trigger_should_fire(
        gift_promised=gift_promised,
        is_copy_of_permanent=is_copy_of_permanent,
    ):
        return {"fired": False, "destroyed": None, "reason": "gift_not_promised"}
    if target_id is None:
        return {"fired": True, "destroyed": None, "reason": "no_target"}
    legal = set(scrapshooter_legal_targets(controller=controller, permanents=permanents))
    if target_id not in legal:
        return {"fired": True, "destroyed": None, "reason": "illegal_target"}
    target = next(p for p in permanents if p.object_id == target_id)
    if target.indestructible:
        return {"fired": True, "destroyed": None, "reason": "indestructible"}
    return {"fired": True, "destroyed": target_id, "reason": "destroyed"}


# ---------------------------------------------------------------------------
# Serra Avenger — cast prohibition during your first, second, or third turns
# ---------------------------------------------------------------------------


SERRA_AVENGER_BLOCKED_TURNS = frozenset({1, 2, 3})


def serra_avenger_cast_allowed(
    *,
    caster: str,
    active_player: str,
    turns_taken_by_caster: int,
    has_flash_or_instant_speed: bool = False,
) -> bool:
    """Return False iff it is the caster's 1st, 2nd, or 3rd turn of the current game.

    Per Scryfall rulings:
    - Cares about how many turns *you* have taken (extra turns count).
    - Casting during another player's 1st/2nd/3rd turn is allowed if an effect grants timing.
    - Game restarts reset ``turns_taken_by_caster`` to 0 so the first 3 turns of the new game
      are prohibited again.
    """
    if turns_taken_by_caster < 0:
        raise ValueError("turns_taken_by_caster must be non-negative")
    if caster == active_player:
        return turns_taken_by_caster not in SERRA_AVENGER_BLOCKED_TURNS
    return bool(has_flash_or_instant_speed)


# ---------------------------------------------------------------------------
# Tangleweave Armor — +X/+X where X is greatest mana value among your commanders
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CommanderSnapshot:
    """Current characteristics snapshot of a player's designated commander (any zone)."""

    object_id: str
    owner: str
    zone: str
    current_mana_value: int


def greatest_commander_mana_value(
    *,
    controller: str,
    commanders: Sequence[CommanderSnapshot],
) -> int:
    """Return the greatest current mana value among the controller's commanders (0 if none).

    Per Scryfall rulings:
    - Zone does not matter (command zone, battlefield, graveyard, exile, hand, library).
    - Supports multiple commanders (e.g., partner).
    - Uses current characteristics (e.g., if a commander became a copy of something else).
    """
    values: list[int] = []
    for cmd in commanders:
        if cmd.owner != controller:
            continue
        if cmd.current_mana_value < 0:
            raise ValueError("current_mana_value must be non-negative")
        values.append(cmd.current_mana_value)
    return max(values, default=0)


def tangleweave_armor_bonus(
    *,
    controller: str,
    commanders: Sequence[CommanderSnapshot],
) -> tuple[int, int]:
    """Return ``(+X, +X)`` P/T bonus for the creature equipped with Tangleweave Armor."""
    x = greatest_commander_mana_value(controller=controller, commanders=commanders)
    return (x, x)


# ---------------------------------------------------------------------------
# Undead Butler — dies -> may exile self -> reflexive return target creature card
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GraveyardCardSnapshot:
    """Minimal snapshot of a card in a player's graveyard."""

    object_id: str
    owner: str
    card_types: tuple[str, ...]


def undead_butler_reflexive_targets(
    *,
    controller: str,
    self_object_id: str,
    self_was_exiled: bool,
    graveyard: Sequence[GraveyardCardSnapshot],
) -> tuple[str, ...]:
    """Return legal creature-card targets for Undead Butler's reflexive trigger.

    Because Undead Butler must be exiled first to trigger the reflexive "When you do"
    ability (CR 603.12), it is never a legal target of its own reflexive trigger.
    """
    if not self_was_exiled:
        return ()
    legal: list[str] = []
    for card in graveyard:
        if card.owner != controller:
            continue
        if card.object_id == self_object_id:
            continue
        if "creature" in {t.casefold() for t in card.card_types}:
            legal.append(card.object_id)
    return tuple(legal)


def resolve_undead_butler_dies(
    *,
    controller: str,
    self_object_id: str,
    self_in_graveyard: bool,
    choose_to_exile: bool,
    target_creature_id: str | None,
    graveyard: Sequence[GraveyardCardSnapshot],
) -> dict[str, Any]:
    """Resolve Undead Butler's optional self-exile and reflexive graveyard-to-hand trigger."""
    if not self_in_graveyard or not choose_to_exile:
        return {
            "exiled_self": False,
            "reflexive_triggered": False,
            "returned_to_hand": None,
        }
    legal = set(
        undead_butler_reflexive_targets(
            controller=controller,
            self_object_id=self_object_id,
            self_was_exiled=True,
            graveyard=graveyard,
        )
    )
    returned = target_creature_id if target_creature_id in legal else None
    return {
        "exiled_self": True,
        "reflexive_triggered": True,
        "returned_to_hand": returned,
    }


# ---------------------------------------------------------------------------
# Wojek Investigator — upkeep investigate once per opponent with more cards in hand
# ---------------------------------------------------------------------------


CLUE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Clue",
    "card_types": ("artifact",),
    "subtypes": ("Clue",),
    "is_token": True,
    "activated_ability": "{2}, Sacrifice this token: Draw a card.",
}


def wojek_investigator_clue_count(
    *,
    controller: str,
    hand_sizes: Mapping[str, int],
) -> int:
    """Return the number of opponents who strictly have more cards in hand than controller."""
    if controller not in hand_sizes:
        raise ValueError(f"controller {controller!r} missing from hand_sizes")
    controller_cards = hand_sizes[controller]
    if controller_cards < 0:
        raise ValueError("hand size must be non-negative")
    count = 0
    for player, size in hand_sizes.items():
        if size < 0:
            raise ValueError(f"hand size for {player!r} must be non-negative")
        if player != controller and size > controller_cards:
            count += 1
    return count


def resolve_wojek_investigator_upkeep(
    *,
    controller: str,
    hand_sizes: Mapping[str, int],
) -> dict[str, Any]:
    """Return the deterministic investigate result for Wojek Investigator's upkeep trigger."""
    clues = wojek_investigator_clue_count(controller=controller, hand_sizes=hand_sizes)
    return {
        "clue_count": clues,
        "tokens_created": tuple(dict(CLUE_TOKEN_SPEC) for _ in range(clues)),
    }


def sa_13_state_digest(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for sa-13 replay checks."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


__all__ = [
    "CLUE_TOKEN_SPEC",
    "CommanderSnapshot",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "GraveyardCardSnapshot",
    "SERRA_AVENGER_BLOCKED_TURNS",
    "ScrapshooterTargetCandidate",
    "greatest_commander_mana_value",
    "resolve_scrapshooter_etb",
    "resolve_undead_butler_dies",
    "resolve_wojek_investigator_upkeep",
    "sa_13_state_digest",
    "scrapshooter_legal_targets",
    "scrapshooter_trigger_should_fire",
    "serra_avenger_cast_allowed",
    "tangleweave_armor_bonus",
    "undead_butler_reflexive_targets",
    "wojek_investigator_clue_count",
]
