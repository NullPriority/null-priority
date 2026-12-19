"""Shared-mechanic helpers for the ``p2-b23-combat-util`` combat/board utility family.

Cards covered:
- Stalking Leonin (secret opponent choice on entry, once-only reveal to exile attacker)
- Shadrix Silverquill (begin-combat modal trigger: choose 0 or 2 distinct modes, distinct target players)
- TARDIS (Crew 2, Time Lord intervening-if attack trigger granting next-spell cascade + optional planeswalk)
- Wrexial, the Risen Deep (islandwalk/swampwalk, combat-damage free graveyard instant/sorcery cast + exile replacement)
- Barret Wallace (attack trigger dealing damage equal to equipped creatures controlled at resolution)
- Battle Screech (create two 1/1 white Bird flyers + flashback tap 3 untapped white creatures)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any

FAMILY_ID = "p2-b23-combat-util"

FAMILY_CARDS = (
    "Stalking Leonin",
    "Shadrix Silverquill",
    "TARDIS",
    "Wrexial, the Risen Deep",
    "Barret Wallace",
    "Battle Screech",
)


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# Stalking Leonin (secret opponent choice + once-only reveal to exile)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StalkingLeoninState:
    """Per-object hidden-choice state for Stalking Leonin."""

    source_ref: str
    controller: str
    chosen_opponent: str | None = None
    activated: bool = False
    revealed: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("StalkingLeoninState requires schema_version=1")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("StalkingLeoninState requires a non-empty source_ref")
        if type(self.controller) is not str or not self.controller:
            raise ValueError("StalkingLeoninState requires a non-empty controller")
        if self.chosen_opponent is not None:
            if type(self.chosen_opponent) is not str or not self.chosen_opponent:
                raise ValueError("chosen_opponent must be a non-empty string or None")
            if self.chosen_opponent == self.controller:
                raise ValueError("Stalking Leonin must choose an opponent, not its controller")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "chosen_opponent": self.chosen_opponent,
            "activated": self.activated,
            "revealed": self.revealed,
        }

    @classmethod
    def from_dict(cls, value: Any) -> StalkingLeoninState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "chosen_opponent",
            "activated",
            "revealed",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("StalkingLeoninState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            chosen_opponent=value["chosen_opponent"],
            activated=bool(value["activated"]),
            revealed=bool(value["revealed"]),
        )


def record_stalking_leonin_entry_choice(
    source_ref: str,
    controller: str,
    seats: Sequence[str],
    chosen_opponent: str,
) -> StalkingLeoninState:
    """Secretly record an opponent chosen as Stalking Leonin enters the battlefield."""
    if controller not in seats:
        raise ValueError(f"Unknown controller {controller!r}")
    if chosen_opponent not in seats:
        raise ValueError(f"Unknown chosen_opponent {chosen_opponent!r}")
    if chosen_opponent == controller:
        raise ValueError("Stalking Leonin must choose an opponent, not its controller")
    return StalkingLeoninState(
        source_ref=source_ref,
        controller=controller,
        chosen_opponent=chosen_opponent,
    )


def stalking_leonin_public_view(state: StalkingLeoninState, viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-safe view of Stalking Leonin's secret choice."""
    can_see_choice = state.revealed or viewer_seat == state.controller
    return {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "has_secret_choice": state.chosen_opponent is not None,
        "chosen_opponent": state.chosen_opponent if can_see_choice else None,
        "activated": state.activated,
        "revealed": state.revealed,
    }


def can_activate_stalking_leonin(
    state: StalkingLeoninState,
    target_creature: Mapping[str, Any] | None,
) -> tuple[bool, str | None]:
    """Check whether Stalking Leonin's reveal-to-exile ability can be activated."""
    if state.activated:
        return False, "already_activated"
    if state.chosen_opponent is None:
        return False, "no_chosen_opponent"
    if target_creature is None:
        return False, "missing_target"
    if not target_creature.get("is_creature", True):
        return False, "not_a_creature"
    if target_creature.get("attacking_player") != state.controller:
        # Per 2017-08-25 ruling: attacking a planeswalker you control is not attacking you.
        return False, "not_attacking_controller"
    if target_creature.get("shroud", False):
        return False, "target_has_shroud"
    if target_creature.get("hexproof", False) and target_creature.get("controller") != state.controller:
        return False, "target_has_hexproof"
    return True, None


def activate_and_resolve_stalking_leonin(
    state: StalkingLeoninState,
    target_creature: Mapping[str, Any] | None,
) -> tuple[StalkingLeoninState, str]:
    """Pay the reveal cost (once per object) and resolve the exile check."""
    ok, reason = can_activate_stalking_leonin(state, target_creature)
    if not ok:
        return state, str(reason)
    # Cost is paid immediately: reveal chosen opponent and spend the single activation.
    spent = StalkingLeoninState(
        source_ref=state.source_ref,
        controller=state.controller,
        chosen_opponent=state.chosen_opponent,
        activated=True,
        revealed=True,
    )
    assert target_creature is not None
    if target_creature.get("controller") != state.chosen_opponent:
        return spent, "wrong_controller"
    if target_creature.get("attacking_player") != state.controller:
        return spent, "not_attacking_controller"
    return spent, "exiled"


# ---------------------------------------------------------------------------
# Shadrix Silverquill (choose 0 or 2 distinct modes, distinct target players)
# ---------------------------------------------------------------------------

SHADRIX_MODES = ("inkling", "draw_lose_life", "counters")

SHADRIX_INKLING_TOKEN: dict[str, Any] = {
    "quantity": 1,
    "name": "Inkling",
    "type_line": "Token Creature — Inkling",
    "power": 2,
    "toughness": 1,
    "colors": ("W", "B"),
    "keywords": ("Flying",),
}


def validate_shadrix_modes(
    seats: Sequence[str],
    selections: Sequence[tuple[str, str]],
) -> tuple[bool, str | None]:
    """Validate Shadrix Silverquill's 'choose two; different target players' contract.

    Per 2021-04-16 ruling, you may choose exactly 0 modes (decline) or 2 distinct modes.
    Choosing 1 mode is illegal, and both chosen modes must target different players.
    """
    if len(selections) == 0:
        return True, None
    if len(selections) != 2:
        return False, "must_choose_zero_or_two_modes"
    seen_modes: set[str] = set()
    seen_targets: set[str] = set()
    for mode, target_seat in selections:
        if mode not in SHADRIX_MODES:
            return False, f"invalid_mode:{mode}"
        if mode in seen_modes:
            return False, "duplicate_mode"
        if target_seat not in seats:
            return False, f"unknown_target_player:{target_seat}"
        if target_seat in seen_targets:
            return False, "targets_must_be_different_players"
        seen_modes.add(mode)
        seen_targets.add(target_seat)
    return True, None


def resolve_shadrix_trigger(
    seats: Sequence[str],
    selections: Sequence[tuple[str, str]],
    *,
    life_totals: Mapping[str, int] | None = None,
    creature_counts: Mapping[str, int] | None = None,
) -> tuple[bool, str | None, dict[str, Any]]:
    """Resolve Shadrix Silverquill's beginning-of-combat trigger."""
    ok, reason = validate_shadrix_modes(seats, selections)
    if not ok:
        return False, reason, {"outcomes": []}
    if not selections:
        return True, "declined", {"outcomes": []}

    updated_life = dict(life_totals or {})
    outcomes: list[dict[str, Any]] = []
    for mode, target_seat in selections:
        if mode == "inkling":
            outcomes.append(
                {
                    "mode": mode,
                    "target_player": target_seat,
                    "created_token": dict(SHADRIX_INKLING_TOKEN),
                }
            )
        elif mode == "draw_lose_life":
            if target_seat in updated_life:
                updated_life[target_seat] -= 1
            outcomes.append(
                {
                    "mode": mode,
                    "target_player": target_seat,
                    "cards_drawn": 1,
                    "life_lost": 1,
                    "new_life": updated_life.get(target_seat),
                }
            )
        elif mode == "counters":
            count = int((creature_counts or {}).get(target_seat, 0))
            outcomes.append(
                {
                    "mode": mode,
                    "target_player": target_seat,
                    "creatures_getting_counter": max(0, count),
                }
            )
    return True, "resolved", {"outcomes": outcomes, "life_totals": updated_life}


# ---------------------------------------------------------------------------
# TARDIS (Crew 2, Time Lord attack trigger -> cascade grant + planeswalk)
# ---------------------------------------------------------------------------

TARDIS_CREW_POWER = 2


def can_crew_tardis(
    creatures: Mapping[str, Mapping[str, Any]],
    crew_ids: Sequence[str],
    controller: str,
) -> tuple[bool, str | None]:
    """Validate Crew 2 payment: tap untapped creatures you control with total power >= 2."""
    if not crew_ids:
        return False, "no_crew_selected"
    seen: set[str] = set()
    total_power = 0
    for cid in crew_ids:
        if cid in seen:
            return False, "duplicate_crew_member"
        seen.add(cid)
        c = creatures.get(cid)
        if c is None:
            return False, f"unknown_creature:{cid}"
        if c.get("controller") != controller:
            return False, "not_controlled_by_player"
        if not c.get("is_creature", True):
            return False, "not_a_creature"
        if c.get("tapped", False):
            return False, "crew_already_tapped"
        total_power += max(0, int(c.get("power", 0)))
    if total_power < TARDIS_CREW_POWER:
        return False, "insufficient_crew_power"
    return True, None


def _controls_time_lord(
    creatures: Iterable[Mapping[str, Any]],
    controller: str,
) -> bool:
    for c in creatures:
        if c.get("controller") != controller:
            continue
        subtypes = {s.strip().casefold() for s in c.get("subtypes", ()) if isinstance(s, str)}
        if "time lord" in subtypes:
            return True
    return False


@dataclass(frozen=True, slots=True)
class TardisTurnGrant:
    """Tracks TARDIS's pending 'next spell you cast this turn has cascade' grant."""

    controller: str
    turn_number: int
    cascade_pending: bool = False
    planeswalked_on_resolve: bool = False


def resolve_tardis_attack_trigger(
    *,
    controller: str,
    turn_number: int,
    battlefield: Iterable[Mapping[str, Any]],
    planechase_enabled: bool = False,
    choose_planeswalk: bool = False,
) -> tuple[TardisTurnGrant, bool, str]:
    """Resolve TARDIS's intervening-if attack trigger.

    Per 2023-10-13 ruling:
    - You must control a Time Lord for the trigger to trigger/resolve.
    - Planeswalking (if chosen and in a Planechase game) occurs when this trigger resolves.
    - The next spell you cast this turn gains cascade.
    """
    if not _controls_time_lord(battlefield, controller):
        return (
            TardisTurnGrant(controller=controller, turn_number=turn_number),
            False,
            "intervening_if_failed_no_time_lord",
        )
    did_planeswalk = bool(planechase_enabled and choose_planeswalk)
    return (
        TardisTurnGrant(
            controller=controller,
            turn_number=turn_number,
            cascade_pending=True,
            planeswalked_on_resolve=did_planeswalk,
        ),
        True,
        "resolved",
    )


def consume_tardis_cascade_grant(
    grant: TardisTurnGrant,
    *,
    current_turn: int,
) -> tuple[TardisTurnGrant, bool]:
    """Consume TARDIS's cascade grant when ``controller`` casts their next spell this turn."""
    if not grant.cascade_pending or grant.turn_number != current_turn:
        return (
            TardisTurnGrant(
                controller=grant.controller,
                turn_number=grant.turn_number,
                cascade_pending=False,
                planeswalked_on_resolve=grant.planeswalked_on_resolve,
            ),
            False,
        )
    return (
        TardisTurnGrant(
            controller=grant.controller,
            turn_number=grant.turn_number,
            cascade_pending=False,
            planeswalked_on_resolve=grant.planeswalked_on_resolve,
        ),
        True,
    )


def resolve_cascade_exile(
    library: Sequence[Mapping[str, Any]],
    spell_mana_value: int,
    *,
    cast_chosen: bool = True,
    resulting_spell_mana_value: int | None = None,
) -> dict[str, Any]:
    """Resolve cascade with the 2021 rule checking both card MV and resulting spell MV."""
    exiled: list[dict[str, Any]] = []
    hit_card: dict[str, Any] | None = None
    remaining_index = len(library)

    for idx, card in enumerate(library):
        entry = dict(card)
        exiled.append(entry)
        is_land = bool(entry.get("is_land", False))
        card_mv = int(entry.get("mana_value", 0))
        if not is_land and card_mv < spell_mana_value:
            hit_card = entry
            remaining_index = idx + 1
            break

    rest = [dict(c) for c in library[remaining_index:]]
    cast_allowed = False
    if hit_card is not None:
        effective_mv = (
            int(hit_card.get("mana_value", 0))
            if resulting_spell_mana_value is None
            else int(resulting_spell_mana_value)
        )
        # Post-2021 cascade rule: resulting spell MV must also be strictly less than cascade spell MV.
        cast_allowed = effective_mv < spell_mana_value

    cast_card = hit_card if (hit_card is not None and cast_chosen and cast_allowed) else None
    bottom_cards = [c for c in exiled if c is not cast_card]
    return {
        "exiled_cards": exiled,
        "hit_card": hit_card,
        "cast_card": cast_card,
        "cast_allowed": cast_allowed,
        "x_value": 0 if cast_card is not None else None,
        "alternative_cost_allowed": False,
        "library_after": rest + bottom_cards,
    }


# ---------------------------------------------------------------------------
# Wrexial, the Risen Deep (landwalk + free graveyard instant/sorcery + exile)
# ---------------------------------------------------------------------------

WREXIAL_LANDWALK_SUBTYPES = frozenset({"island", "swamp"})


def wrexial_can_be_blocked(defender_land_subtypes: Iterable[str]) -> bool:
    """Enforce Islandwalk and Swampwalk against the defending player."""
    normalized = {s.strip().casefold() for s in defender_land_subtypes if isinstance(s, str)}
    return normalized.isdisjoint(WREXIAL_LANDWALK_SUBTYPES)


def validate_wrexial_target(
    card: Mapping[str, Any] | None,
    *,
    damaged_player: str,
) -> tuple[bool, str | None]:
    """Target must be an instant or sorcery card in the damaged player's graveyard."""
    if card is None:
        return False, "missing_target"
    if card.get("zone") != "graveyard":
        return False, "not_in_graveyard"
    if card.get("owner") != damaged_player:
        return False, "wrong_graveyard_owner"
    card_types = {t.strip().casefold() for t in card.get("types", ()) if isinstance(t, str)}
    if "instant" not in card_types and "sorcery" not in card_types:
        return False, "not_instant_or_sorcery"
    return True, None


def resolve_wrexial_cast(
    card: Mapping[str, Any] | None,
    *,
    damaged_player: str,
    choose_to_cast: bool = True,
    has_legal_targets: bool = True,
    non_type_restriction_met: bool = True,
    leave_stack_reason: str = "resolved",
) -> dict[str, Any]:
    """Resolve Wrexial's combat-damage trigger casting an instant/sorcery for free.

    Per 2010-03-01 rulings:
    - Timing restrictions based on card type (e.g. sorcery speed) are ignored.
    - Other cast restrictions are still enforced.
    - If unable to cast (no legal targets, etc.), card stays in its owner's graveyard.
    - If cast and it would be put into a graveyard from the stack for any reason
      (resolved, countered, etc.), it is exiled instead.
    """
    ok, reason = validate_wrexial_target(card, damaged_player=damaged_player)
    if not ok:
        return {"cast": False, "reason": reason, "destination": "unchanged"}
    if not choose_to_cast:
        return {"cast": False, "reason": "declined", "destination": "graveyard"}
    if not has_legal_targets:
        return {"cast": False, "reason": "no_legal_targets", "destination": "graveyard"}
    if not non_type_restriction_met:
        return {"cast": False, "reason": "cast_restriction_failed", "destination": "graveyard"}

    destination = "exile" if leave_stack_reason in {"resolved", "countered", "graveyard"} else leave_stack_reason
    return {
        "cast": True,
        "reason": "cast_without_paying_mana_cost",
        "ignored_type_timing": True,
        "alternative_cost_allowed": False,
        "additional_cost_allowed": True,
        "x_value": 0,
        "destination": destination,
    }


# ---------------------------------------------------------------------------
# Barret Wallace (attack trigger: damage == equipped creatures at resolution)
# ---------------------------------------------------------------------------


def count_equipped_creatures_controlled(
    battlefield: Iterable[Mapping[str, Any]],
    controller: str,
) -> int:
    """Count creatures controlled by ``controller`` that have >=1 Equipment attached."""
    total = 0
    for perm in battlefield:
        if perm.get("controller") != controller:
            continue
        if not perm.get("is_creature", False):
            continue
        equip_count = int(perm.get("attached_equipment_count", 0))
        if perm.get("is_equipped", False) or equip_count > 0:
            total += 1
    return total


def resolve_barret_wallace_attack_trigger(
    battlefield_at_resolution: Iterable[Mapping[str, Any]],
    *,
    controller: str,
    defending_player: str,
) -> dict[str, Any]:
    """Deal damage equal to equipped creatures controlled *at resolution* (2025-06-06 ruling)."""
    damage = count_equipped_creatures_controlled(battlefield_at_resolution, controller)
    return {
        "source_controller": controller,
        "defending_player": defending_player,
        "damage": damage,
        "counted_at": "resolution",
    }


# ---------------------------------------------------------------------------
# Battle Screech (2x 1/1 W Bird flyers + Flashback tap 3 untapped W creatures)
# ---------------------------------------------------------------------------

BATTLE_SCREECH_TOKEN_COUNT = 2
BATTLE_SCREECH_FLASHBACK_TAP_COUNT = 3

BATTLE_SCREECH_TOKEN: dict[str, Any] = {
    "name": "Bird",
    "type_line": "Token Creature — Bird",
    "power": 1,
    "toughness": 1,
    "colors": ("W",),
    "keywords": ("Flying",),
}


def can_pay_battle_screech_flashback(
    creatures: Mapping[str, Mapping[str, Any]],
    tap_ids: Sequence[str],
    caster: str,
) -> tuple[bool, str | None]:
    """Validate flashback cost: tap 3 distinct untapped white creatures you control.

    Per 2022-12-08 ruling, summoning sickness does NOT prevent tapping to pay this cost.
    """
    if len(tap_ids) != BATTLE_SCREECH_FLASHBACK_TAP_COUNT:
        return False, "must_tap_exactly_three_creatures"
    seen: set[str] = set()
    for cid in tap_ids:
        if cid in seen:
            return False, "duplicate_creature_selected"
        seen.add(cid)
        c = creatures.get(cid)
        if c is None:
            return False, f"unknown_creature:{cid}"
        if c.get("controller") != caster:
            return False, "not_controlled_by_caster"
        if not c.get("is_creature", True):
            return False, "not_a_creature"
        if c.get("tapped", False):
            return False, "creature_already_tapped"
        colors = {col.strip().upper() for col in c.get("colors", ()) if isinstance(col, str)}
        if "W" not in colors:
            return False, "creature_not_white"
    return True, None


def resolve_battle_screech(
    *,
    caster: str,
    from_flashback: bool = False,
    creatures: Mapping[str, Mapping[str, Any]] | None = None,
    tap_ids: Sequence[str] = (),
    leave_stack_reason: str = "resolved",
    is_main_phase: bool = True,
    is_active_player: bool = True,
    stack_empty: bool = True,
) -> dict[str, Any]:
    """Resolve Battle Screech cast normally or via flashback from graveyard."""
    if not (is_main_phase and is_active_player and stack_empty):
        return {"cast": False, "reason": "sorcery_timing_required", "tokens": [], "destination": "unchanged"}
    if from_flashback:
        ok, reason = can_pay_battle_screech_flashback(creatures or {}, tap_ids, caster)
        if not ok:
            return {"cast": False, "reason": reason, "tokens": [], "destination": "graveyard"}
        # Flashback always exiles the card whenever it would leave the stack for any reason.
        destination = "exile"
    else:
        destination = "graveyard" if leave_stack_reason in {"resolved", "countered"} else leave_stack_reason

    tokens = [dict(BATTLE_SCREECH_TOKEN) for _ in range(BATTLE_SCREECH_TOKEN_COUNT)] if leave_stack_reason == "resolved" else []
    return {
        "cast": True,
        "from_flashback": from_flashback,
        "caster": caster,
        "tokens": tokens,
        "destination": destination,
    }
