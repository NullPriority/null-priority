"""Shared-mechanic helpers for the ``p2-b37`` spell/trigger/library-cast precon family.

Cards covered:
- Magma Opus (divided 4 damage + tap 2 distinct permanents + 4/4 U/R Elemental + draw 2; Treasure discard ability)
- Mana-Charged Dragon (Join forces attack/block trigger, APNAP mana payments -> +X/+0 until EOT)
- Manaform Hellkite (noncreature spell cast trigger -> X/X red Dragon Illusion flyer/haste from actual mana spent, exile next EOT)
- Manifold Insights (reveal top 10, opponents in turn order pick distinct nonlands, rest random bottom)
- Marshland Bloodcaster ({1}{B}, {T}: next spell this turn may pay life equal to mana value instead of mana cost)
- Marvo, Deep Operative (attack clash with defending player; win-clash draw + free cast MV <= 8 from hand)
- Melek, Izzet Paragon (revealed top card, timing-restricted instant/sorcery library cast, copy trigger)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b37"

FAMILY_CARDS = (
    "Magma Opus",
    "Mana-Charged Dragon",
    "Manaform Hellkite",
    "Manifold Insights",
    "Marshland Bloodcaster",
    "Marvo, Deep Operative",
    "Melek, Izzet Paragon",
)

# ---------------------------------------------------------------------------
# Shared turn-order & replay helpers
# ---------------------------------------------------------------------------


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def opponents_in_turn_order(seats: Sequence[str], controller_seat: str) -> tuple[str, ...]:
    """Return opponents starting with the next opponent after ``controller_seat`` in turn order."""
    return tuple(seat for seat in apnap_order(seats, controller_seat) if seat != controller_seat)


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _is_land(card: Mapping[str, Any]) -> bool:
    if "is_land" in card:
        return bool(card["is_land"])
    type_line = str(card.get("type_line", ""))
    return "land" in type_line.casefold().split()


def _is_creature_type(card: Mapping[str, Any]) -> bool:
    if "is_creature" in card:
        return bool(card["is_creature"])
    type_line = str(card.get("type_line", ""))
    return "creature" in type_line.casefold()


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    type_line = str(card.get("type_line", "")).casefold()
    return "instant" in type_line or "sorcery" in type_line


def _is_sorcery(card: Mapping[str, Any]) -> bool:
    return "sorcery" in str(card.get("type_line", "")).casefold()


# ---------------------------------------------------------------------------
# Magma Opus ({6}{U}{R} Instant)
# ---------------------------------------------------------------------------

MAGMA_OPUS_ELEMENTAL_TOKEN: dict[str, Any] = {
    "name": "Elemental",
    "characteristics": {
        "type_line": "Token Creature — Elemental",
        "power": "4",
        "toughness": "4",
        "colors": ["U", "R"],
        "keywords": [],
    },
}

TREASURE_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Treasure",
    "characteristics": {
        "type_line": "Token Artifact — Treasure",
        "colors": [],
        "keywords": [],
        "activated_abilities": ["{T}, Sacrifice this artifact: Add one mana of any color."],
    },
}

MAGMA_OPUS_DISCARD_COSTS: frozenset[tuple[str, str]] = frozenset(
    {("U", "U"), ("U", "R"), ("R", "U"), ("R", "R")}
)


def validate_magma_opus_targets(
    damage_division: Mapping[str, int],
    tap_targets: Sequence[str],
) -> tuple[bool, str | None]:
    """Validate cast-time targets and damage division for Magma Opus.

    Per rulings (2021-04-16):
    - Damage targets: 1 to 4 distinct targets, each assigned >= 1 integer damage, sum == 4.
    - Tap targets: exactly 2 distinct target permanents.
    - A permanent may appear in both the damage group and the tap group.
    """
    if not damage_division:
        return False, "damage_targets_required"
    if len(damage_division) > 4:
        return False, "too_many_damage_targets"
    total = 0
    for target_ref, amount in damage_division.items():
        if type(target_ref) is not str or not target_ref:
            return False, "invalid_damage_target_ref"
        if type(amount) is not int or isinstance(amount, bool) or amount < 1:
            return False, "damage_must_be_positive_int"
        total += amount
    if total != 4:
        return False, "damage_must_total_4"
    if len(tap_targets) != 2:
        return False, "must_choose_two_tap_targets"
    if any(type(t) is not str or not t for t in tap_targets):
        return False, "invalid_tap_target_ref"
    if len(set(tap_targets)) != 2:
        return False, "tap_targets_must_be_distinct"
    return True, None


def resolve_magma_opus(
    source_ref: str,
    caster_seat: str,
    damage_division: Mapping[str, int],
    tap_targets: Sequence[str],
    legal_damage_targets: Iterable[str],
    legal_tap_targets: Iterable[str],
) -> dict[str, Any]:
    """Resolve Magma Opus, preserving original damage split and checking full fizzle.

    If ALL targets across both groups are illegal on resolution, the spell fizzles
    and creates neither the Elemental token nor the two card draws.
    """
    ok, reason = validate_magma_opus_targets(damage_division, tap_targets)
    if not ok:
        raise ValueError(f"Invalid Magma Opus targets: {reason}")
    legal_dmg = set(legal_damage_targets)
    legal_tap = set(legal_tap_targets)
    dealt = {t: amt for t, amt in damage_division.items() if t in legal_dmg}
    tapped = [t for t in tap_targets if t in legal_tap]
    if not dealt and not tapped:
        return {
            "source_ref": source_ref,
            "controller": caster_seat,
            "fizzled": True,
            "damage_dealt": {},
            "tapped_permanents": [],
            "tokens_created": [],
            "cards_drawn": 0,
        }
    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "fizzled": False,
        "damage_dealt": dealt,
        "tapped_permanents": tapped,
        "tokens_created": [dict(MAGMA_OPUS_ELEMENTAL_TOKEN)],
        "cards_drawn": 2,
    }


def activate_magma_opus_treasure(
    source_ref: str,
    controller_seat: str,
    zone: str,
    mana_paid: Sequence[str],
) -> dict[str, Any]:
    """Activate Magma Opus's '{U/R}{U/R}, Discard this card: Create a Treasure token.' ability."""
    if zone.strip().casefold() != "hand":
        raise ValueError("Magma Opus discard ability can only be activated from hand")
    colors = tuple(c.upper() for c in mana_paid)
    if colors not in MAGMA_OPUS_DISCARD_COSTS:
        raise ValueError("Must pay {U/R}{U/R} (two mana of U and/or R)")
    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "discarded_from": "hand",
        "discarded_to": "graveyard",
        "mana_paid": list(colors),
        "tokens_created": [dict(TREASURE_TOKEN_DEFINITION)],
    }


# ---------------------------------------------------------------------------
# Mana-Charged Dragon ({4}{R}{R} Creature — Dragon, 5/5)
# ---------------------------------------------------------------------------


def resolve_mana_charged_dragon_trigger(
    source_ref: str,
    controller_seat: str,
    seats: Sequence[str],
    event_kind: str,
    payments: Mapping[str, int],
    available_mana: Mapping[str, int] | None = None,
    base_power: int = 5,
    base_toughness: int = 5,
) -> dict[str, Any]:
    """Resolve Mana-Charged Dragon's Join forces attack/block trigger."""
    kind = event_kind.strip().casefold()
    if kind not in {"attack", "block"}:
        return {
            "source_ref": source_ref,
            "triggered": False,
            "reason": "not_attack_or_block",
            "power_bonus": 0,
            "payments_in_order": [],
        }
    order = apnap_order(seats, controller_seat)
    payments_in_order: list[dict[str, Any]] = []
    total_paid = 0
    for seat in order:
        amt = payments.get(seat, 0)
        if type(amt) is not int or isinstance(amt, bool) or amt < 0:
            raise ValueError(f"Payment for {seat!r} must be a non-negative integer")
        if available_mana is not None and amt > available_mana.get(seat, 0):
            raise ValueError(f"Payment {amt} exceeds available mana for {seat!r}")
        payments_in_order.append({"seat": seat, "mana_paid": amt})
        total_paid += amt
    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "triggered": True,
        "event_kind": kind,
        "payments_in_order": payments_in_order,
        "power_bonus": total_paid,
        "toughness_bonus": 0,
        "resulting_power": base_power + total_paid,
        "resulting_toughness": base_toughness,
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# Manaform Hellkite ({2}{R}{R} Creature — Dragon, 4/4)
# ---------------------------------------------------------------------------


def resolve_manaform_hellkite_trigger(
    source_ref: str,
    controller_seat: str,
    spell_caster: str,
    spell_card: Mapping[str, Any],
    *,
    actual_mana_spent: int,
    was_cast: bool = True,
    token_id: str | None = None,
    current_turn: int = 1,
) -> dict[str, Any]:
    """Resolve Manaform Hellkite's noncreature spell cast trigger.

    Per ruling (2021-11-19): token P/T equals actual mana spent to cast the
    spell, NOT its mana value. Free casts produce a 0/0 Dragon Illusion token.
    """
    if not was_cast:
        return {"source_ref": source_ref, "triggered": False, "reason": "not_cast"}
    if spell_caster != controller_seat:
        return {"source_ref": source_ref, "triggered": False, "reason": "not_controller"}
    if _is_creature_type(spell_card):
        return {"source_ref": source_ref, "triggered": False, "reason": "creature_spell"}
    if type(actual_mana_spent) is not int or isinstance(actual_mana_spent, bool) or actual_mana_spent < 0:
        raise ValueError("actual_mana_spent must be a non-negative integer")
    resolved_token_id = token_id or f"{source_ref}:illusion:{current_turn}:{actual_mana_spent}"
    token = {
        "token_id": resolved_token_id,
        "name": "Dragon Illusion",
        "characteristics": {
            "type_line": "Token Creature — Dragon Illusion",
            "power": str(actual_mana_spent),
            "toughness": str(actual_mana_spent),
            "colors": ["R"],
            "keywords": ["flying", "haste"],
        },
        "dies_to_zero_toughness_sba": actual_mana_spent == 0,
    }
    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "triggered": True,
        "token": token,
        "delayed_trigger": {
            "action": "exile_token",
            "token_id": resolved_token_id,
            "step": "beginning_of_next_end_step",
            "scheduled_turn": current_turn,
        },
    }


def resolve_manaform_end_step_exile(
    delayed_trigger: Mapping[str, Any],
    battlefield_token_ids: Iterable[str],
    current_step: str,
) -> dict[str, Any]:
    """Resolve the delayed exile trigger created by Manaform Hellkite."""
    if current_step.strip().casefold() not in {"end_step", "beginning_of_end_step"}:
        return {"fired": False, "exiled_token_id": None, "reason": "not_end_step"}
    target_id = delayed_trigger.get("token_id")
    if target_id in set(battlefield_token_ids):
        return {"fired": True, "exiled_token_id": target_id}
    return {"fired": True, "exiled_token_id": None, "reason": "token_not_on_battlefield"}


# ---------------------------------------------------------------------------
# Manifold Insights ({2}{U} Sorcery)
# ---------------------------------------------------------------------------


def resolve_manifold_insights(
    source_ref: str,
    caster_seat: str,
    seats: Sequence[str],
    library_top_down: Sequence[Mapping[str, Any]],
    opponent_choices: Mapping[str, str],
    *,
    rng_seed: int = 0,
) -> dict[str, Any]:
    """Resolve Manifold Insights.

    Per rulings (2016-11-08):
    - Reveal top min(10, len(library)) cards.
    - Starting with the next opponent in turn order, each opponent chooses a
      different nonland card from among them.
    - If fewer nonland cards exist than opponents, all nonland cards go to hand.
    - Remaining revealed cards go to the bottom of the library in random order.
    """
    reveal_count = min(10, len(library_top_down))
    revealed = list(library_top_down[:reveal_count])
    remainder_library = list(library_top_down[reveal_count:])
    opp_order = opponents_in_turn_order(seats, caster_seat)

    nonland_by_id: dict[str, Mapping[str, Any]] = {}
    for card in revealed:
        if not _is_land(card):
            cid = str(card["id"])
            if cid in nonland_by_id:
                raise ValueError(f"Duplicate card id {cid!r} in revealed cards")
            nonland_by_id[cid] = card

    chosen_ids: list[str] = []
    chosen_set: set[str] = set()
    choices_recorded: list[dict[str, Any]] = []

    if len(nonland_by_id) <= len(opp_order):
        # Ruling: not enough nonlands -> all nonlands go to caster's hand.
        chosen_ids = list(nonland_by_id.keys())
        chosen_set = set(chosen_ids)
        for opp in opp_order:
            choices_recorded.append({"opponent": opp, "card_id": None, "auto_all_nonlands": True})
    else:
        for opp in opp_order:
            available = [cid for cid in nonland_by_id if cid not in chosen_set]
            pick = opponent_choices.get(opp)
            if pick is None:
                raise ValueError(f"Missing choice from opponent {opp!r}")
            if pick not in nonland_by_id:
                raise ValueError(f"Opponent {opp!r} chose {pick!r}, which is not a revealed nonland card")
            if pick in chosen_set:
                raise ValueError(f"Opponent {opp!r} chose already-chosen card {pick!r}")
            if pick not in available:
                raise ValueError(f"Invalid choice {pick!r} by opponent {opp!r}")
            chosen_ids.append(pick)
            chosen_set.add(pick)
            choices_recorded.append({"opponent": opp, "card_id": pick, "auto_all_nonlands": False})

    to_hand = [card for card in revealed if str(card["id"]) in chosen_set]
    to_bottom = [card for card in revealed if str(card["id"]) not in chosen_set]
    rng = random.Random(rng_seed)
    rng.shuffle(to_bottom)

    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "revealed_count": reveal_count,
        "revealed_ids": [str(c["id"]) for c in revealed],
        "opponent_order": list(opp_order),
        "choices": choices_recorded,
        "to_hand_ids": [str(c["id"]) for c in to_hand],
        "to_bottom_ids": [str(c["id"]) for c in to_bottom],
        "new_library_ids": [str(c["id"]) for c in remainder_library] + [str(c["id"]) for c in to_bottom],
        "resolution_atomic": True,
    }


# ---------------------------------------------------------------------------
# Marshland Bloodcaster ({4}{B} Creature — Vampire Warlock, 3/5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MarshlandBloodcasterEffect:
    """One-shot next-spell life-payment replacement effect for Marshland Bloodcaster."""

    source_ref: str
    controller: str
    turn_number: int
    active: bool = True

    def end_turn_reset(self) -> MarshlandBloodcasterEffect:
        return MarshlandBloodcasterEffect(
            source_ref=self.source_ref,
            controller=self.controller,
            turn_number=self.turn_number,
            active=False,
        )


def activate_marshland_bloodcaster(
    source_ref: str,
    controller: str,
    turn_number: int,
    *,
    is_tapped: bool = False,
    has_summoning_sickness: bool = False,
    mana_paid: Sequence[str] = ("1", "B"),
) -> MarshlandBloodcasterEffect:
    """Activate '{1}{B}, {T}' to register the next-spell life-payment option for this turn."""
    if is_tapped:
        raise ValueError("Marshland Bloodcaster is already tapped")
    if has_summoning_sickness:
        raise ValueError("Marshland Bloodcaster has summoning sickness")
    if len(mana_paid) != 2 or "B" not in [m.upper() for m in mana_paid]:
        raise ValueError("Must pay {1}{B} to activate Marshland Bloodcaster")
    return MarshlandBloodcasterEffect(
        source_ref=source_ref,
        controller=controller,
        turn_number=turn_number,
        active=True,
    )


def apply_marshland_bloodcaster_on_cast(
    effect: MarshlandBloodcasterEffect,
    caster: str,
    spell_mana_value: int,
    current_life: int,
    *,
    use_life_payment: bool,
    has_x_in_cost: bool = False,
    using_other_alternative_cost: bool = False,
    additional_cost_paid: bool = True,
    turn_number: int | None = None,
) -> tuple[MarshlandBloodcasterEffect, dict[str, Any]]:
    """Consume Marshland Bloodcaster's one-shot effect when its controller casts a spell.

    Per rulings (2021-04-16):
    - Choosing NOT to pay life still consumes the effect for the next spell.
    - If {X} is in the mana cost and life is paid, X must be 0.
    - Cannot combine with another alternative cost; mandatory additional costs must still be paid.
    """
    if turn_number is not None and turn_number != effect.turn_number:
        effect = effect.end_turn_reset()
    if not effect.active or caster != effect.controller:
        return effect, {
            "applied": False,
            "reason": "inactive_or_wrong_caster",
            "life_paid": 0,
        }
    consumed = MarshlandBloodcasterEffect(
        source_ref=effect.source_ref,
        controller=effect.controller,
        turn_number=effect.turn_number,
        active=False,
    )
    if not use_life_payment:
        return consumed, {
            "applied": False,
            "consumed": True,
            "reason": "declined_life_payment",
            "life_paid": 0,
        }
    if using_other_alternative_cost:
        raise ValueError("Cannot combine Marshland Bloodcaster life payment with another alternative cost")
    if not additional_cost_paid:
        raise ValueError("Mandatory additional costs must still be paid")
    if type(spell_mana_value) is not int or isinstance(spell_mana_value, bool) or spell_mana_value < 0:
        raise ValueError("spell_mana_value must be a non-negative integer")
    if spell_mana_value > current_life:
        raise ValueError("Cannot pay more life than current life total")
    return consumed, {
        "applied": True,
        "consumed": True,
        "life_paid": spell_mana_value,
        "remaining_life": current_life - spell_mana_value,
        "forced_x_zero": bool(has_x_in_cost),
    }


# ---------------------------------------------------------------------------
# Marvo, Deep Operative ({3}{U}{B} Legendary Creature — Octopus Rogue, 1/8)
# ---------------------------------------------------------------------------


def resolve_clash(
    attacker_seat: str,
    defender_seat: str,
    attacker_library_top_down: Sequence[Mapping[str, Any]],
    defender_library_top_down: Sequence[Mapping[str, Any]],
    *,
    attacker_placement: str = "top",
    defender_placement: str = "top",
) -> dict[str, Any]:
    """Resolve a clash between two players (CR 701.30)."""
    for label, pos in (("attacker_placement", attacker_placement), ("defender_placement", defender_placement)):
        if pos not in {"top", "bottom"}:
            raise ValueError(f"{label} must be 'top' or 'bottom'")

    atk_card = attacker_library_top_down[0] if attacker_library_top_down else None
    def_card = defender_library_top_down[0] if defender_library_top_down else None
    atk_mv = int(atk_card["mana_value"]) if atk_card is not None else None
    def_mv = int(def_card["mana_value"]) if def_card is not None else None

    if atk_mv is not None and def_mv is None:
        winner: str | None = attacker_seat
    elif def_mv is not None and atk_mv is None:
        winner = defender_seat
    elif atk_mv is not None and def_mv is not None:
        if atk_mv > def_mv:
            winner = attacker_seat
        elif def_mv > atk_mv:
            winner = defender_seat
        else:
            winner = None
    else:
        winner = None

    def _reorder(lib: Sequence[Mapping[str, Any]], pos: str) -> list[str]:
        if not lib:
            return []
        ids = [str(c["id"]) for c in lib]
        if pos == "top":
            return ids
        return ids[1:] + [ids[0]]

    return {
        "attacker_seat": attacker_seat,
        "defender_seat": defender_seat,
        "attacker_revealed": str(atk_card["id"]) if atk_card is not None else None,
        "attacker_mana_value": atk_mv,
        "defender_revealed": str(def_card["id"]) if def_card is not None else None,
        "defender_mana_value": def_mv,
        "winner": winner,
        "attacker_placement": attacker_placement if atk_card is not None else None,
        "defender_placement": defender_placement if def_card is not None else None,
        "attacker_library_ids": _reorder(attacker_library_top_down, attacker_placement),
        "defender_library_ids": _reorder(defender_library_top_down, defender_placement),
    }


def resolve_marvo_win_clash_trigger(
    source_ref: str,
    controller_seat: str,
    clash_winner: str | None,
    hand_cards: Sequence[Mapping[str, Any]],
    *,
    cast_card_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Marvo's 'Whenever you win a clash, draw a card. Then you may cast a spell from your hand with mana value 8 or less without paying its mana cost.'"""
    if clash_winner != controller_seat:
        return {
            "source_ref": source_ref,
            "triggered": False,
            "cards_drawn": 0,
            "free_cast": None,
        }
    free_cast: dict[str, Any] | None = None
    if cast_card_id is not None:
        match = next((c for c in hand_cards if str(c["id"]) == cast_card_id), None)
        if match is None:
            raise ValueError(f"Card {cast_card_id!r} is not in hand")
        if _is_land(match):
            raise ValueError("Cannot cast a land card with Marvo's trigger")
        mv = int(match.get("mana_value", 0))
        if mv > 8:
            raise ValueError(f"Cannot cast card with mana value {mv} > 8 with Marvo's trigger")
        free_cast = {
            "card_id": cast_card_id,
            "name": match.get("name"),
            "mana_value": mv,
            "alternative_cost": "without_paying_mana_cost",
        }
    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "triggered": True,
        "cards_drawn": 1,
        "free_cast": free_cast,
    }


# ---------------------------------------------------------------------------
# Melek, Izzet Paragon ({4}{U}{R} Legendary Creature — Weird Wizard, 2/4)
# ---------------------------------------------------------------------------


def melek_public_top_card(library_top_down: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Return the revealed top card of the library under Melek (or None if empty)."""
    if not library_top_down:
        return None
    top = library_top_down[0]
    return {"id": str(top["id"]), "name": top.get("name"), "type_line": top.get("type_line")}


def can_cast_from_top_with_melek(
    card: Mapping[str, Any],
    *,
    is_controller_turn: bool,
    phase: str,
    stack_empty: bool,
    has_priority: bool,
    action: str = "cast",
) -> tuple[bool, str | None]:
    """Check whether Melek permits casting the top card of the library.

    Per rulings (2013-04-15):
    - Only instants and sorceries may be cast.
    - Normal timing rules still apply (sorceries require main phase, own turn, empty stack).
    - Top card is NOT in hand, so discard/cycle/suspend/hand-abilities are disallowed.
    """
    if action.strip().casefold() != "cast":
        return False, "not_in_hand_cannot_perform_action"
    if not _is_instant_or_sorcery(card):
        return False, "not_instant_or_sorcery"
    if not has_priority:
        return False, "no_priority"
    if _is_sorcery(card) and not bool(card.get("has_flash", False)):
        if not is_controller_turn:
            return False, "sorcery_requires_own_turn"
        if phase.strip().casefold() not in {"main", "main_1", "main_2", "precombat_main", "postcombat_main"}:
            return False, "sorcery_requires_main_phase"
        if not stack_empty:
            return False, "sorcery_requires_empty_stack"
    return True, None


def resolve_melek_copy_trigger(
    source_ref: str,
    controller_seat: str,
    spell_card: Mapping[str, Any],
    *,
    cast_from_zone: str,
    original_targets: Sequence[str] = (),
    new_targets: Sequence[str | None] | None = None,
    legal_target_set: Iterable[str] | None = None,
    x_value: int | None = None,
    modes: Sequence[str] = (),
    additional_costs_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve Melek's trigger to copy an instant or sorcery cast from the library.

    Per rulings (2013-04-15):
    - Does NOT trigger for spells cast from hand (including miracle) or non-instant/sorcery spells.
    - Copy is created on the stack (not cast; does not re-trigger Melek).
    - Copy preserves X, modes, and effects of paid additional costs.
    - For each target slot, may choose a new legal target; otherwise keeps original target.
    """
    if cast_from_zone.strip().casefold() != "library":
        return {"source_ref": source_ref, "triggered": False, "reason": "not_cast_from_library"}
    if not _is_instant_or_sorcery(spell_card):
        return {"source_ref": source_ref, "triggered": False, "reason": "not_instant_or_sorcery"}

    legal = set(legal_target_set) if legal_target_set is not None else None
    resolved_targets: list[str] = []
    if new_targets is not None:
        if len(new_targets) != len(original_targets):
            raise ValueError("new_targets length must match original_targets length")
        for orig, cand in zip(original_targets, new_targets):
            if cand is not None and (legal is None or cand in legal):
                resolved_targets.append(cand)
            else:
                resolved_targets.append(orig)
    else:
        resolved_targets = list(original_targets)

    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "triggered": True,
        "copy_created_on_stack": True,
        "copy_is_cast": False,
        "spell_name": spell_card.get("name"),
        "targets": resolved_targets,
        "x_value": x_value,
        "modes": list(modes),
        "additional_costs_snapshot": dict(additional_costs_snapshot or {}),
    }
