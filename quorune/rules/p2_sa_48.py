"""Rules helpers for Stage A ``sa-48`` (5 residual Commander precon cards).

``Lord of the Forsaken`` is already ``exact=True`` in the baseline compiler and is
intentionally left untouched (listed in ``ALREADY_EXACT_CARDS`` for reference only).

All helpers are pure, typed, fail-closed, and model the Scryfall rulings for each card.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

CAPABILITY_HAMMERHEAD_BOUNCE = "trigger.cast_spell.return_nonland_opponent_mv_lte"
CAPABILITY_INFANTRY_SHIELD = "static.equipped.menace_and_mobilize_power"
CAPABILITY_IRONWILL_FORGER = "trigger.lieutenant_combat.grant_myriad_nonlegendary"
CAPABILITY_KAYA_PLUS_ONE = "activated.loyalty.team_deathtouch_and_token_counter"
CAPABILITY_KAYA_MINUS_TWO = "activated.loyalty.twice_tokens_until_end_of_turn"
CAPABILITY_KAYA_MINUS_SIX = "activated.loyalty.exile_all_graveyards_create_spirits"
CAPABILITY_LIER_FLASHBACK = "static.graveyard_instants_sorceries_flashback_mana_cost"

FAMILY_CARDS: tuple[str, ...] = (
    "Hammerhead Tyrant",
    "Infantry Shield",
    "Ironwill Forger",
    "Kaya, Geist Hunter",
    "Lier, Disciple of the Drowned",
)
ALREADY_EXACT_CARDS: tuple[str, ...] = ("Lord of the Forsaken",)


def _primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line or "").split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _is_legendary(type_line: str) -> bool:
    return "legendary" in _primary_types(type_line)


# ---------------------------------------------------------------------------
# Hammerhead Tyrant
# ---------------------------------------------------------------------------

def spell_mana_value(base_mana_value: int, *, x_count: int = 0, chosen_x: int = 0) -> int:
    """Compute a spell's mana value on the stack (2025-04-04 ruling: X is chosen value)."""
    if base_mana_value < 0 or x_count < 0 or chosen_x < 0:
        raise GameRuleError("mana value components must be non-negative")
    return base_mana_value + x_count * chosen_x


def permanent_mana_value(base_mana_value: int) -> int:
    """Compute a permanent's mana value on the battlefield (2025-04-04 ruling: X is 0)."""
    if base_mana_value < 0:
        raise GameRuleError("permanent mana value must be non-negative")
    return base_mana_value


@dataclass(frozen=True, slots=True)
class HammerheadBounceResult:
    returned_object_id: str | None
    destination: str | None
    owner: str | None


def resolve_hammerhead_tyrant_trigger(
    *,
    controller: str,
    cast_spell_base_mv: int,
    cast_spell_x_count: int = 0,
    cast_spell_chosen_x: int = 0,
    target: Mapping[str, Any] | None = None,
) -> HammerheadBounceResult:
    """Resolve Hammerhead Tyrant's cast-spell bounce trigger.

    Returns up to one target nonland permanent an opponent controls with mana value
    less than or equal to the cast spell's mana value (including chosen X) to its
    owner's hand. A permanent's {X} counts as 0.
    """
    if target is None:
        return HammerheadBounceResult(returned_object_id=None, destination=None, owner=None)
    types = _primary_types(str(target.get("type_line") or ""))
    if "land" in types:
        raise GameRuleError("Hammerhead Tyrant cannot target a land permanent")
    target_controller = str(target.get("controller") or "")
    if not target_controller or target_controller == controller:
        raise GameRuleError("Hammerhead Tyrant must target a permanent an opponent controls")
    spell_mv = spell_mana_value(
        cast_spell_base_mv,
        x_count=cast_spell_x_count,
        chosen_x=cast_spell_chosen_x,
    )
    target_mv = permanent_mana_value(int(target.get("base_mana_value", target.get("mana_value", 0))))
    if target_mv > spell_mv:
        raise GameRuleError("Target permanent's mana value exceeds the cast spell's mana value")
    owner = str(target.get("owner") or target_controller)
    return HammerheadBounceResult(
        returned_object_id=str(target["object_id"]),
        destination="hand",
        owner=owner,
    )


# ---------------------------------------------------------------------------
# Infantry Shield
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MobilizeWarriorToken:
    name: str
    power: int
    toughness: int
    colors: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    tapped: bool
    attacking_target: str
    declared_as_attacker: bool
    sacrifice_at_next_end_step: bool


@dataclass(frozen=True, slots=True)
class InfantryShieldGrant:
    grants_menace: bool
    mobilize_x: int


def infantry_shield_grant(equipped_power: int) -> InfantryShieldGrant:
    """Equipped creature has menace and mobilize X, where X is its power."""
    return InfantryShieldGrant(grants_menace=True, mobilize_x=max(0, int(equipped_power)))


def resolve_mobilize_tokens(
    *,
    equipped_power: int,
    attack_targets: Sequence[str],
) -> tuple[MobilizeWarriorToken, ...]:
    """Create X tapped and attacking 1/1 red Warrior tokens (2025-04-04 rulings).

    - Each token's attacking player, planeswalker, or battle may be chosen independently.
    - Tokens enter attacking and were NOT declared as attacking creatures, so attack
      triggers do not fire for them.
    - Sacrifice them at the beginning of the next end step.
    """
    x = max(0, int(equipped_power))
    if x == 0:
        return ()
    if len(attack_targets) != x:
        raise GameRuleError(f"Expected {x} independent attack target choices for mobilize {x}")
    tokens: list[MobilizeWarriorToken] = []
    for target in attack_targets:
        if not isinstance(target, str) or not target.strip():
            raise GameRuleError("Mobilize token attack target must be a non-empty player/planeswalker/battle ref")
        tokens.append(
            MobilizeWarriorToken(
                name="Warrior",
                power=1,
                toughness=1,
                colors=("R",),
                types=("creature",),
                subtypes=("warrior",),
                tapped=True,
                attacking_target=target.strip(),
                declared_as_attacker=False,
                sacrifice_at_next_end_step=True,
            )
        )
    return tuple(tokens)


# ---------------------------------------------------------------------------
# Ironwill Forger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MyriadTokenCopy:
    copied_name: str
    attacking_target: str
    defending_kind: str  # "player" or "planeswalker"
    tapped: bool
    declared_as_attacker: bool
    triggers_myriad: bool
    triggers_enters: bool
    copies_counters_or_attachments: bool
    copies_non_copy_effects: bool
    exile_at_end_of_combat: bool


def can_ironwill_forger_grant_myriad(
    *,
    controls_commander: bool,
    target: Mapping[str, Any],
    controller: str,
) -> bool:
    """Intervening-if check + target legality for Ironwill Forger's Lieutenant ability."""
    if not controls_commander:
        return False
    if str(target.get("controller") or "") != controller:
        return False
    type_line = str(target.get("type_line") or "")
    types = _primary_types(type_line)
    return "creature" in types and not _is_legendary(type_line)


def resolve_myriad_tokens(
    *,
    source_creature: Mapping[str, Any],
    opponents: Sequence[str],
    defending_player: str,
    target_choices: Mapping[str, tuple[str, str]] | None = None,
) -> tuple[MyriadTokenCopy, ...]:
    """Create myriad token copies for each opponent other than defending player (2025-04-04 rulings).

    - No tokens if defending_player is the only opponent.
    - Tokens may attack the opponent or a planeswalker they control, NOT a battle.
    - Tokens enter attacking simultaneously: enters triggers fire, attack/myriad triggers do not.
    - Tokens copy only printed characteristics (no counters, attachments, tapped state, or non-copy effects).
    """
    other_opponents = [opp for opp in opponents if opp != defending_player]
    if not other_opponents:
        return ()
    choices = target_choices or {}
    copied_name = str(source_creature.get("name") or "")
    tokens: list[MyriadTokenCopy] = []
    for opp in other_opponents:
        kind, ref = choices.get(opp, ("player", opp))
        if kind not in ("player", "planeswalker"):
            raise GameRuleError(
                f"Myriad token cannot attack {kind!r}; only 'player' or 'planeswalker' is legal"
            )
        tokens.append(
            MyriadTokenCopy(
                copied_name=copied_name,
                attacking_target=ref,
                defending_kind=kind,
                tapped=True,
                declared_as_attacker=False,
                triggers_myriad=False,
                triggers_enters=True,
                copies_counters_or_attachments=False,
                copies_non_copy_effects=False,
                exile_at_end_of_combat=True,
            )
        )
    return tuple(tokens)


# ---------------------------------------------------------------------------
# Kaya, Geist Hunter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KayaPlusOneResult:
    deathtouch_granted_to: tuple[str, ...]
    counter_target: str | None


def resolve_kaya_plus_one(
    *,
    controller: str,
    controlled_creatures: Sequence[Mapping[str, Any]],
    counter_target: Mapping[str, Any] | None = None,
) -> KayaPlusOneResult:
    """+1: Creatures you control gain deathtouch EOT; +1/+1 counter on up to one target creature token you control."""
    granted = tuple(
        str(c["object_id"])
        for c in controlled_creatures
        if str(c.get("controller") or controller) == controller
        and "creature" in _primary_types(str(c.get("type_line") or ""))
    )
    target_id: str | None = None
    if counter_target is not None:
        if str(counter_target.get("controller") or "") != controller:
            raise GameRuleError("Kaya +1 counter target must be controlled by you")
        if "creature" not in _primary_types(str(counter_target.get("type_line") or "")):
            raise GameRuleError("Kaya +1 counter target must be a creature")
        if not bool(counter_target.get("is_token", False)):
            raise GameRuleError("Kaya +1 counter target must be a creature token")
        target_id = str(counter_target["object_id"])
    return KayaPlusOneResult(deathtouch_granted_to=granted, counter_target=target_id)


def apply_kaya_minus_two_replacement(
    *,
    active: bool,
    controller: str,
    token_controller: str,
    original_tokens: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """−2: Until EOT, if one or more tokens would be created under your control, twice that many exact copies."""
    base = [dict(tok) for tok in original_tokens]
    if not active or controller != token_controller or not base:
        return tuple(base)
    # 2021-11-19 ruling: extra tokens are exact copies of the tokens being created.
    return tuple([dict(tok) for tok in base] + [dict(tok) for tok in base])


@dataclass(frozen=True, slots=True)
class KayaUltimateResult:
    exiled_card_ids: tuple[str, ...]
    spirit_token_count: int
    spirit_characteristics: dict[str, Any]


def resolve_kaya_minus_six(
    *,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
) -> KayaUltimateResult:
    """−6: Exile all cards from all graveyards, then create a 1/1 white Spirit with flying for each exiled card."""
    exiled: list[str] = []
    for _seat, cards in sorted(graveyards.items()):
        for card in cards:
            exiled.append(str(card["object_id"]))
    return KayaUltimateResult(
        exiled_card_ids=tuple(exiled),
        spirit_token_count=len(exiled),
        spirit_characteristics={
            "name": "Spirit",
            "power": 1,
            "toughness": 1,
            "colors": ("W",),
            "types": ("creature",),
            "subtypes": ("spirit",),
            "keywords": ("flying",),
        },
    )


# ---------------------------------------------------------------------------
# Lier, Disciple of the Drowned
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LierFlashbackGrant:
    card_id: str
    castable: bool
    flashback_cost: str | None
    exile_on_leave_stack: bool
    allows_alternative_costs: bool
    allows_additional_costs: bool
    casting_face: str | None = None
    reason: str | None = None


def evaluate_lier_flashback(
    card: Mapping[str, Any],
    *,
    owner: str,
    controller: str,
    zone: str,
) -> LierFlashbackGrant:
    """Evaluate Lier's flashback grant (2025-06-06 & 2025-10-02 rulings).

    - Applies only to instant and sorcery cards in controller's graveyard.
    - Cards with no mana cost gain flashback with no cost and cannot be cast this way.
    - Split cards pay only the cost of the half being cast.
    - Adventurer / Omen cards may be cast only as the Adventure / Omen half.
    - Alternative costs (e.g. overload) are disallowed; additional costs are allowed/required.
    - Always exiled on leaving the stack.
    """
    card_id = str(card.get("object_id") or "")
    if zone != "graveyard" or owner != controller:
        return LierFlashbackGrant(
            card_id=card_id,
            castable=False,
            flashback_cost=None,
            exile_on_leave_stack=False,
            allows_alternative_costs=False,
            allows_additional_costs=True,
            reason="not_in_controller_graveyard",
        )
    types = _primary_types(str(card.get("type_line") or ""))
    alt_kind = str(card.get("alt_face_kind") or "").casefold()
    casting_face: str | None = None
    mana_cost: str | None = card.get("mana_cost")
    if alt_kind in ("adventure", "omen"):
        alt_types = _primary_types(str(card.get("alt_face_type_line") or ""))
        if not (alt_types & {"instant", "sorcery"}):
            return LierFlashbackGrant(
                card_id=card_id,
                castable=False,
                flashback_cost=None,
                exile_on_leave_stack=False,
                allows_alternative_costs=False,
                allows_additional_costs=True,
                reason="alt_face_not_instant_or_sorcery",
            )
        casting_face = alt_kind
        mana_cost = card.get("alt_face_mana_cost")
    elif not (types & {"instant", "sorcery"}):
        return LierFlashbackGrant(
            card_id=card_id,
            castable=False,
            flashback_cost=None,
            exile_on_leave_stack=False,
            allows_alternative_costs=False,
            allows_additional_costs=True,
            reason="not_instant_or_sorcery",
        )
    elif bool(card.get("is_split", False)):
        chosen_half = card.get("chosen_half_mana_cost")
        casting_face = str(card.get("chosen_half_name") or "half")
        mana_cost = chosen_half

    if not mana_cost or not str(mana_cost).strip():
        return LierFlashbackGrant(
            card_id=card_id,
            castable=False,
            flashback_cost=None,
            exile_on_leave_stack=True,
            allows_alternative_costs=False,
            allows_additional_costs=True,
            casting_face=casting_face,
            reason="no_mana_cost",
        )

    return LierFlashbackGrant(
        card_id=card_id,
        castable=True,
        flashback_cost=str(mana_cost).strip(),
        exile_on_leave_stack=True,
        allows_alternative_costs=False,
        allows_additional_costs=True,
        casting_face=casting_face,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "CAPABILITY_HAMMERHEAD_BOUNCE",
    "CAPABILITY_INFANTRY_SHIELD",
    "CAPABILITY_IRONWILL_FORGER",
    "CAPABILITY_KAYA_MINUS_SIX",
    "CAPABILITY_KAYA_MINUS_TWO",
    "CAPABILITY_KAYA_PLUS_ONE",
    "CAPABILITY_LIER_FLASHBACK",
    "FAMILY_CARDS",
    "HammerheadBounceResult",
    "InfantryShieldGrant",
    "KayaPlusOneResult",
    "KayaUltimateResult",
    "LierFlashbackGrant",
    "MobilizeWarriorToken",
    "MyriadTokenCopy",
    "apply_kaya_minus_two_replacement",
    "can_ironwill_forger_grant_myriad",
    "evaluate_lier_flashback",
    "infantry_shield_grant",
    "permanent_mana_value",
    "resolve_hammerhead_tyrant_trigger",
    "resolve_kaya_minus_six",
    "resolve_kaya_plus_one",
    "resolve_mobilize_tokens",
    "resolve_myriad_tokens",
    "spell_mana_value",
]
