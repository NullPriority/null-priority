"""Shared-mechanic helpers for the ``p2-b26-fly-etb2`` flying/ETB/token precon family.

Cards covered:
- Bloodlord of Vaasgoth (reuses ``quorune.bloodthirst.BloodthirstSpec`` & ``quorune.turn_history``)
- Celes, Rune Knight (ETB discard-N/draw-(N+1) + batch other-creature graveyard-entry counters)
- Ebony Fly (reuses ``quorune.rules.die_roll_occurrence.plan_fixed_die_roll``; enters tapped, animate d6, attack flying)
- Esix, Fractal Bloom (first-time-each-turn token-creation replacement with creature copy, pre-entry-modifier)
- Estinien Varlineau (noncreature cast trigger +1/+1 & flying; second main draw/lose life per Dragon/self combat hit)
- Felisa, Fang of Silverquill (Mentor with last-known power; reuses ``COMBAT_CALLIGRAPHER_TOKEN_DEFINITION`` for Inkling death tokens)
- Guardian Scalelord (Backup 1 printed-bundle snapshot + attack reanimate MV <= power; references ``temporary_ability_grant`` constants)
- Harper Recruiter (attack look top 4, party-slot reveal to hand, random bottom non-shuffle)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
import random
from typing import Any

from ..bloodthirst import (
    BLOODTHIRST_CONDITION,
    BLOODTHIRST_COUNTER,
    BloodthirstSpec,
)
from ..turn_history import opponent_was_dealt_damage_this_turn
from .die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .p2_flyers_a import (
    COMBAT_CALLIGRAPHER_TOKEN_DEFINITION,
    apnap_order,
    state_replay_hash,
)
from .temporary_ability_grant import (
    BACKUP_CAPABILITY,
    BACKUP_CONTEXT,
    BACKUP_COVERAGE,
)

FAMILY_ID = "p2-b26-fly-etb2"

FAMILY_CARDS = (
    "Bloodlord of Vaasgoth",
    "Celes, Rune Knight",
    "Ebony Fly",
    "Esix, Fractal Bloom",
    "Estinien Varlineau",
    "Felisa, Fang of Silverquill",
    "Guardian Scalelord",
    "Harper Recruiter",
)

REUSED_CAPABILITIES = (
    "counter.producer.bloodthirst",
    "counter.producer.mentor",
    BACKUP_CAPABILITY,
    "random.die.controller_extra_ignore_lowest",
)

PARTY_TYPES = ("cleric", "rogue", "warrior", "wizard")
PERMANENT_CARD_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
NONLAND_PERMANENT_TYPES = PERMANENT_CARD_TYPES - {"land"}


def _norm_set(values: Iterable[Any] | None) -> set[str]:
    if not values:
        return set()
    return {str(v).strip().casefold() for v in values if isinstance(v, str) and v.strip()}


def _require_non_bool_int(value: Any, *, field: str, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an exact integer")
    if minimum is not None and value < minimum:
        raise ValueError(f"{field} must be >= {minimum}")
    return value


def _add_counters(permanent: dict[str, Any], counter_kind: str, amount: int) -> None:
    _require_non_bool_int(amount, field="amount", minimum=0)
    counters = dict(permanent.get("counters") or {})
    counters[counter_kind] = int(counters.get(counter_kind, 0)) + amount
    permanent["counters"] = counters


def _grant_keyword_eot(permanent: dict[str, Any], keyword: str) -> None:
    existing = list(permanent.get("granted_keywords_eot") or ())
    if keyword not in existing:
        existing.append(keyword)
    permanent["granted_keywords_eot"] = existing


# ---------------------------------------------------------------------------
# Bloodlord of Vaasgoth ({3}{B}{B}, 3/3 Vampire Warrior — Bloodthirst 3, Flying)
# ---------------------------------------------------------------------------

BLOODLORD_BLOODTHIRST = BloodthirstSpec(3)


def bloodlord_opponent_damaged_from_history(
    history: Any,
    *,
    turn_sequence: int,
    player: str,
    active_players: Iterable[str],
) -> bool:
    """Delegate CR 702.54a look-back check to ``quorune.turn_history``."""
    return opponent_was_dealt_damage_this_turn(
        history,
        turn_sequence=turn_sequence,
        player=player,
        active_players=active_players,
    )


def bloodlord_grants_bloodthirst(
    bloodlord_controller: str,
    event: Mapping[str, Any],
) -> bool:
    """Return True if ``event`` is a Vampire creature spell cast by ``bloodlord_controller``.

    Per rulings (2011-09-22):
    - Spells like Phantasmal Image that may enter as a copy of a Vampire are NOT
      Vampire creature spells on the stack.
    - Tokens and Vampire creatures put directly onto the battlefield without
      being cast do NOT gain bloodthirst 3.
    """
    if event.get("controller") != bloodlord_controller:
        return False
    if not event.get("cast", False):
        return False
    if event.get("is_token", False):
        return False
    types = _norm_set(event.get("types"))
    is_creature = bool(event.get("is_creature", "creature" in types))
    if not is_creature:
        return False
    subtypes = _norm_set(event.get("subtypes"))
    return "vampire" in subtypes


def resolve_bloodlord_bloodthirst_entry(
    source_ref: str,
    existing_instances: Iterable[BloodthirstSpec | int],
    *,
    opponent_damaged: bool,
    bloodlord_grants: int = 0,
) -> dict[str, Any]:
    """Compute cumulative CR 702.54a +1/+1 counters on entry.

    Per ruling (2011-09-22): multiple instances of bloodthirst are cumulative.
    """
    _require_non_bool_int(bloodlord_grants, field="bloodlord_grants", minimum=0)
    specs: list[BloodthirstSpec] = []
    for item in existing_instances:
        if isinstance(item, BloodthirstSpec):
            specs.append(item)
        else:
            specs.append(BloodthirstSpec(_require_non_bool_int(item, field="bloodthirst_amount", minimum=1)))
    for _ in range(bloodlord_grants):
        specs.append(BLOODLORD_BLOODTHIRST)

    counters = sum(spec.entry_amount(None) for spec in specs) if opponent_damaged else 0
    return {
        "source_ref": source_ref,
        "condition": BLOODTHIRST_CONDITION,
        "opponent_damaged": bool(opponent_damaged),
        "counter_name": BLOODTHIRST_COUNTER,
        "instances": tuple(spec.amount for spec in specs),
        "counters_placed": counters,
        "handlers": tuple(spec.handler_descriptor() for spec in specs),
        "capability": BLOODLORD_BLOODTHIRST.capabilities[0],
    }


# ---------------------------------------------------------------------------
# Celes, Rune Knight ({1}{R}{W}{B}, 4/4 Human Wizard Knight)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CelesEtbResult:
    """Immutable result of Celes, Rune Knight's enters-the-battlefield trigger."""

    source_ref: str
    discarded_cards: tuple[dict[str, Any], ...]
    remaining_hand: tuple[dict[str, Any], ...]
    drawn_cards: tuple[dict[str, Any], ...]
    remaining_library: tuple[dict[str, Any], ...]
    draw_attempted: int
    failed_draws: int


def resolve_celes_etb(
    source_ref: str,
    hand: Sequence[Mapping[str, Any]],
    discard_ids: Sequence[str],
    library: Sequence[Mapping[str, Any]],
) -> CelesEtbResult:
    """Discard any number of chosen cards (0 allowed), then draw that many plus one.

    Per ruling (2025-06-06): you choose how many cards to discard as the
    ability resolves, and may choose to discard zero cards and draw one.
    """
    if len(set(discard_ids)) != len(discard_ids):
        raise ValueError("discard_ids must not contain duplicates")
    hand_map = {str(card["id"]): dict(card) for card in hand}
    discard_set = set(discard_ids)
    missing = discard_set - set(hand_map)
    if missing:
        raise ValueError(f"Cannot discard cards not in hand: {sorted(missing)}")

    discarded = tuple(hand_map[cid] for cid in discard_ids)
    remaining_hand = [dict(card) for card in hand if str(card["id"]) not in discard_set]
    lib_list = [dict(card) for card in library]

    draw_count = len(discarded) + 1
    actual = min(draw_count, len(lib_list))
    drawn = tuple(lib_list[:actual])
    remaining_library = tuple(lib_list[actual:])
    remaining_hand.extend(deepcopy(card) for card in drawn)

    return CelesEtbResult(
        source_ref=source_ref,
        discarded_cards=discarded,
        remaining_hand=tuple(remaining_hand),
        drawn_cards=drawn,
        remaining_library=remaining_library,
        draw_attempted=draw_count,
        failed_draws=draw_count - actual,
    )


def celes_graveyard_entry_triggers(
    celes_id: str,
    controller_seat: str,
    entering_creatures: Iterable[Mapping[str, Any]],
) -> tuple[bool, tuple[str, ...]]:
    """Return ``(triggers_once, qualifying_ids)`` for a batch of entering permanents.

    Triggers once per batch when one or more *other* creatures controlled by
    ``controller_seat`` entered from a graveyard or were cast from a graveyard.
    """
    qualifying: list[str] = []
    for entry in entering_creatures:
        eid = str(entry["id"])
        if eid == celes_id:
            continue
        if entry.get("controller") != controller_seat:
            continue
        types = _norm_set(entry.get("types"))
        if not bool(entry.get("is_creature", "creature" in types)):
            continue
        from_zone = str(entry.get("from_zone", "")).strip().casefold()
        cast_from_zone = str(entry.get("cast_from_zone", "")).strip().casefold()
        if from_zone == "graveyard" or cast_from_zone == "graveyard":
            qualifying.append(eid)
    return (bool(qualifying), tuple(qualifying))


def resolve_celes_counter_trigger(
    source_ref: str,
    controller_seat: str,
    battlefield_creatures: Sequence[Mapping[str, Any]],
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...]]:
    """Put one +1/+1 counter on each creature controlled by ``controller_seat``."""
    updated: list[dict[str, Any]] = []
    affected: list[str] = []
    for creature in battlefield_creatures:
        copy = deepcopy(dict(creature))
        types = _norm_set(copy.get("types"))
        is_creature = bool(copy.get("is_creature", "creature" in types))
        if is_creature and copy.get("controller") == controller_seat:
            _add_counters(copy, "+1/+1", 1)
            affected.append(str(copy["id"]))
        updated.append(copy)
    return tuple(updated), tuple(affected)


# ---------------------------------------------------------------------------
# Ebony Fly ({2} Artifact)
# ---------------------------------------------------------------------------


def ebony_fly_entry_state(permanent: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of Ebony Fly entering the battlefield tapped."""
    copy = deepcopy(dict(permanent))
    copy["tapped"] = True
    return copy


@dataclass(frozen=True, slots=True)
class EbonyFlyAnimateResult:
    """Immutable result of Ebony Fly's ``{4}: Roll a d6`` activation."""

    source_ref: str
    roll: FixedDieRollOccurrence
    natural_result: int
    modified_result: int
    accepted: bool
    became_creature: bool
    updated_permanent: dict[str, Any]
    priority_window_after_roll: bool = False
    can_animate_later_without_reactivating: bool = False
    expires_at: str | None = None


def resolve_ebony_fly_animate(
    source_ref: str,
    seat: str,
    seed: Any,
    instruction_key: str,
    permanent: Mapping[str, Any],
    *,
    accept_animate: bool,
    extra_rolls: int = 0,
    ignore_lowest: int = 0,
    result_modifier: int = 0,
) -> EbonyFlyAnimateResult:
    """Resolve Ebony Fly's d6 roll using ``plan_fixed_die_roll``.

    Per rulings (2021-07-23):
    - Choice to animate happens as the ability resolves, after seeing the roll.
    - Declining means it cannot become a creature later without reactivating.
    - No priority window occurs between rolling and choosing to animate.
    - ``result_modifier`` shifts the post-modification ``result`` while leaving
      ``natural_result`` equal to the retained die face.
    """
    _require_non_bool_int(result_modifier, field="result_modifier")
    roll = plan_fixed_die_roll(
        6,
        seed=seed,
        instruction_key=instruction_key,
        seat=seat,
        rolls=1,
        extra_rolls=extra_rolls,
        ignore_lowest=ignore_lowest,
    )
    natural_result = roll.single_result
    modified_result = natural_result + result_modifier
    updated = deepcopy(dict(permanent))
    if accept_animate:
        types = list(updated.get("types") or [])
        for t in ("artifact", "creature"):
            if t not in _norm_set(types):
                types.append(t)
        subtypes = list(updated.get("subtypes") or [])
        if "insect" not in _norm_set(subtypes):
            subtypes.append("Insect")
        updated["types"] = types
        updated["subtypes"] = subtypes
        updated["is_creature"] = True
        updated["base_power"] = modified_result
        updated["base_toughness"] = modified_result
        _grant_keyword_eot(updated, "Flying")
        expires_at: str | None = "end_of_turn"
    else:
        expires_at = None

    return EbonyFlyAnimateResult(
        source_ref=source_ref,
        roll=roll,
        natural_result=natural_result,
        modified_result=modified_result,
        accepted=bool(accept_animate),
        became_creature=bool(accept_animate),
        updated_permanent=updated,
        priority_window_after_roll=False,
        can_animate_later_without_reactivating=False,
        expires_at=expires_at,
    )


def is_legal_ebony_fly_attack_target(
    source_id: str,
    target: Mapping[str, Any] | None,
    *,
    caster_seat: str | None = None,
) -> tuple[bool, str | None]:
    """Validate 'another target attacking creature' for Ebony Fly's attack trigger."""
    if target is None:
        return False, "missing_target"
    if str(target.get("id")) == source_id:
        return False, "cannot_target_self"
    types = _norm_set(target.get("types"))
    if not bool(target.get("is_creature", "creature" in types)):
        return False, "target_not_creature"
    if not target.get("attacking", False):
        return False, "target_not_attacking"
    if target.get("shroud", False):
        return False, "target_has_shroud"
    if caster_seat is not None and target.get("hexproof", False) and target.get("controller") != caster_seat:
        return False, "target_has_hexproof"
    return True, None


def resolve_ebony_fly_attack_trigger(
    source_id: str,
    target_id: str,
    creatures: Mapping[str, Mapping[str, Any]],
    *,
    caster_seat: str | None = None,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Revalidate target on resolution and grant Flying until end of turn."""
    updated = {cid: deepcopy(dict(data)) for cid, data in creatures.items()}
    ok, reason = is_legal_ebony_fly_attack_target(
        source_id,
        updated.get(target_id),
        caster_seat=caster_seat,
    )
    if not ok:
        return updated, f"fizzled:{reason}"
    _grant_keyword_eot(updated[target_id], "Flying")
    return updated, "resolved"


# ---------------------------------------------------------------------------
# Esix, Fractal Bloom ({4}{G}{U}, 4/4 Fractal — Flying)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EsixTurnState:
    """Per-turn tracking for Esix, Fractal Bloom's replacement effect."""

    controller_seat: str
    turn_number: int
    tokens_created_before_esix: bool = False
    replacement_offered_this_turn: bool = False


def record_token_created_before_esix(
    state: EsixTurnState,
    *,
    active_seat: str,
    creator_seat: str,
    token_quantity: int,
) -> EsixTurnState:
    """Mark that tokens were already created this turn before Esix entered."""
    _require_non_bool_int(token_quantity, field="token_quantity", minimum=0)
    if active_seat == state.controller_seat and creator_seat == state.controller_seat and token_quantity >= 1:
        return EsixTurnState(
            controller_seat=state.controller_seat,
            turn_number=state.turn_number,
            tokens_created_before_esix=True,
            replacement_offered_this_turn=state.replacement_offered_this_turn,
        )
    return state


def can_apply_esix_replacement(
    state: EsixTurnState,
    *,
    active_seat: str,
    creator_seat: str,
    token_quantity: int,
) -> bool:
    """Return True if Esix's first-time replacement may be applied right now."""
    _require_non_bool_int(token_quantity, field="token_quantity", minimum=0)
    return (
        active_seat == state.controller_seat
        and creator_seat == state.controller_seat
        and token_quantity >= 1
        and not state.tokens_created_before_esix
        and not state.replacement_offered_this_turn
    )


def resolve_esix_token_creation(
    state: EsixTurnState,
    *,
    active_seat: str,
    creator_seat: str,
    token_quantity: int,
    original_token: Mapping[str, Any],
    esix_id: str,
    chosen_creature: Mapping[str, Any] | None = None,
    accept: bool = False,
) -> dict[str, Any]:
    """Apply Esix's replacement before entry modifiers if eligible and accepted.

    Per rulings (2021-04-16):
    - Consumes the turn's first-time window even if declined.
    - Works on any token (e.g., Treasure), not just creature tokens.
    - Copies preserve legendary status (legend rule applies via SBAs).
    - Applies before anything modifying how tokens enter the battlefield.
    - Tokens created before Esix entered block it for the rest of that turn.
    """
    _require_non_bool_int(token_quantity, field="token_quantity", minimum=0)
    eligible = can_apply_esix_replacement(
        state,
        active_seat=active_seat,
        creator_seat=creator_seat,
        token_quantity=token_quantity,
    )
    if not eligible:
        return {
            "state": state,
            "offered": False,
            "applied": False,
            "applies_before_entry_modifiers": False,
            "legend_rule_check_required": False,
            "tokens": tuple(deepcopy(dict(original_token)) for _ in range(token_quantity)),
        }

    consumed_state = EsixTurnState(
        controller_seat=state.controller_seat,
        turn_number=state.turn_number,
        tokens_created_before_esix=state.tokens_created_before_esix,
        replacement_offered_this_turn=True,
    )
    if not accept:
        return {
            "state": consumed_state,
            "offered": True,
            "applied": False,
            "applies_before_entry_modifiers": False,
            "legend_rule_check_required": False,
            "tokens": tuple(deepcopy(dict(original_token)) for _ in range(token_quantity)),
        }

    if chosen_creature is None:
        raise ValueError("chosen_creature is required when accepting Esix replacement")
    chosen_id = str(chosen_creature["id"])
    if chosen_id == esix_id:
        raise ValueError("Esix cannot choose itself as the creature to copy")
    types = _norm_set(chosen_creature.get("types"))
    if not bool(chosen_creature.get("is_creature", "creature" in types)):
        raise ValueError("Esix can only choose a creature to copy")

    is_legendary = bool(chosen_creature.get("is_legendary", "legendary" in _norm_set(chosen_creature.get("supertypes"))))
    template: dict[str, Any] = {
        "name": chosen_creature.get("name"),
        "type_line": chosen_creature.get("type_line"),
        "supertypes": list(chosen_creature.get("supertypes") or ()),
        "types": list(chosen_creature.get("types") or ()),
        "subtypes": list(chosen_creature.get("subtypes") or ()),
        "colors": list(chosen_creature.get("colors") or ()),
        "power": chosen_creature.get("power"),
        "toughness": chosen_creature.get("toughness"),
        "keywords": list(chosen_creature.get("keywords") or ()),
        "is_legendary": is_legendary,
        "is_creature": True,
        "is_token": True,
        "copied_from_id": chosen_id,
    }
    return {
        "state": consumed_state,
        "offered": True,
        "applied": True,
        "applies_before_entry_modifiers": True,
        "legend_rule_check_required": is_legendary,
        "tokens": tuple(deepcopy(template) for _ in range(token_quantity)),
    }


# ---------------------------------------------------------------------------
# Estinien Varlineau ({2}{W}{B}, 3/3 Elf Warrior)
# ---------------------------------------------------------------------------


def estinien_noncreature_cast_triggers(
    estinien_controller: str,
    spell: Mapping[str, Any],
) -> bool:
    """Return True if ``spell`` is a noncreature spell cast by ``estinien_controller``."""
    if spell.get("controller") != estinien_controller:
        return False
    types = _norm_set(spell.get("types"))
    return not bool(spell.get("is_creature", "creature" in types))


def resolve_estinien_cast_trigger(
    source_ref: str,
    estinien_state: Mapping[str, Any],
    *,
    triggering_spell_countered: bool = False,
) -> dict[str, Any]:
    """Put a +1/+1 counter on Estinien and grant flying until EOT.

    Per ruling (2025-06-06): resolves before the triggering spell, even if
    that spell is countered or otherwise leaves the stack.
    """
    updated = deepcopy(dict(estinien_state))
    _add_counters(updated, "+1/+1", 1)
    _grant_keyword_eot(updated, "Flying")
    return {
        "source_ref": source_ref,
        "updated_permanent": updated,
        "resolves_before_spell": True,
        "triggering_spell_countered": bool(triggering_spell_countered),
    }


def estinien_second_main_count(
    estinien_id: str,
    controller_seat: str,
    seats: Sequence[str],
    combat_damage_events: Iterable[Mapping[str, Any]],
) -> tuple[int, tuple[str, ...]]:
    """Count distinct opponents dealt combat damage by Estinien or a Dragon this turn."""
    if controller_seat not in seats:
        raise ValueError(f"Unknown controller_seat {controller_seat!r}")
    opponents = set(seats) - {controller_seat}
    hit_opponents: set[str] = set()
    for event in combat_damage_events:
        if not event.get("is_combat", False):
            continue
        amount = _require_non_bool_int(event.get("amount", 0), field="amount", minimum=0)
        if amount <= 0:
            continue
        recipient = event.get("target_player")
        if recipient not in opponents:
            continue
        source_id = str(event.get("source_id", ""))
        subtypes = _norm_set(event.get("source_subtypes"))
        if source_id == estinien_id or "dragon" in subtypes:
            hit_opponents.add(str(recipient))
    ordered = tuple(seat for seat in seats if seat in hit_opponents)
    return len(ordered), ordered


def resolve_estinien_second_main(
    source_ref: str,
    estinien_id: str,
    controller_seat: str,
    active_seat: str,
    phase_kind: str,
    seats: Sequence[str],
    combat_damage_events: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Estinien's second-main-phase draw-X / lose-X-life trigger."""
    if phase_kind.strip().casefold() != "second_main":
        return {"source_ref": source_ref, "triggered": False, "reason": "not_second_main", "draw_cards": 0, "lose_life": 0, "opponents_hit": ()}
    if active_seat != controller_seat:
        return {"source_ref": source_ref, "triggered": False, "reason": "not_controllers_turn", "draw_cards": 0, "lose_life": 0, "opponents_hit": ()}
    count, hit = estinien_second_main_count(estinien_id, controller_seat, seats, combat_damage_events)
    return {
        "source_ref": source_ref,
        "triggered": True,
        "reason": None,
        "draw_cards": count,
        "lose_life": count,
        "opponents_hit": hit,
    }


# ---------------------------------------------------------------------------
# Felisa, Fang of Silverquill ({2}{W}{B}, 3/2 Vampire Wizard — Flying, Mentor)
# ---------------------------------------------------------------------------

MENTOR_CAPABILITY = "counter.producer.mentor"
FELISA_INKLING_TOKEN_DEFINITION: dict[str, Any] = deepcopy(COMBAT_CALLIGRAPHER_TOKEN_DEFINITION)


def felisa_mentor_can_target(
    mentor_id: str,
    mentor_power: int,
    target_creature: Mapping[str, Any] | None,
) -> tuple[bool, str | None]:
    """Validate Mentor targeting condition (attacking creature with lesser power)."""
    _require_non_bool_int(mentor_power, field="mentor_power")
    if target_creature is None:
        return False, "missing_target"
    if str(target_creature.get("id")) == mentor_id:
        return False, "cannot_target_self"
    types = _norm_set(target_creature.get("types"))
    if not bool(target_creature.get("is_creature", "creature" in types)):
        return False, "target_not_creature"
    if not target_creature.get("attacking", False):
        return False, "target_not_attacking"
    target_power = _require_non_bool_int(target_creature.get("power"), field="target_power")
    if target_power >= mentor_power:
        return False, "target_power_not_less"
    return True, None


def resolve_felisa_mentor(
    source_ref: str,
    mentor_id: str,
    *,
    mentor_current_power: int | None,
    mentor_last_known_power: int,
    target_creature: Mapping[str, Any] | None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """Resolve Mentor using current power or last-known power if source left battlefield.

    Per rulings (2021-04-16):
    - If mentor leaves the battlefield with the trigger on the stack, use its
      last-known power.
    - Relative power is rechecked on resolution; if target's power is no longer
      less than mentor's power, no +1/+1 counter is placed.
    """
    _require_non_bool_int(mentor_last_known_power, field="mentor_last_known_power")
    if mentor_current_power is not None:
        _require_non_bool_int(mentor_current_power, field="mentor_current_power")
        effective_power = mentor_current_power
        used_last_known = False
    else:
        effective_power = mentor_last_known_power
        used_last_known = True

    ok, reason = felisa_mentor_can_target(mentor_id, effective_power, target_creature)
    meta = {
        "source_ref": source_ref,
        "capability": MENTOR_CAPABILITY,
        "effective_mentor_power": effective_power,
        "used_last_known_power": used_last_known,
    }
    if not ok or target_creature is None:
        return (deepcopy(dict(target_creature)) if target_creature is not None else None), f"fizzled:{reason}", meta
    updated = deepcopy(dict(target_creature))
    _add_counters(updated, "+1/+1", 1)
    return updated, "resolved", meta


def felisa_total_counters(creature: Mapping[str, Any]) -> int:
    """Sum counters of ALL kinds on ``creature`` (per ruling 2021-04-16)."""
    counters = creature.get("counters") or {}
    if not isinstance(counters, Mapping):
        raise ValueError("counters must be a mapping")
    total = 0
    for kind, count in counters.items():
        if not isinstance(kind, str) or not kind:
            raise ValueError("counter kind must be a non-empty string")
        total += _require_non_bool_int(count, field=f"counters[{kind!r}]", minimum=0)
    return total


def resolve_felisa_death_trigger(
    source_ref: str,
    controller_seat: str,
    dying_creature: Mapping[str, Any],
) -> dict[str, Any]:
    """Create X tapped 2/1 W/B Inkling tokens with flying for a dying nontoken creature with counters."""
    types = _norm_set(dying_creature.get("types"))
    is_creature = bool(dying_creature.get("is_creature", "creature" in types))
    is_token = bool(dying_creature.get("is_token", False))
    total_counters = felisa_total_counters(dying_creature)
    triggers = (
        is_creature
        and not is_token
        and dying_creature.get("controller") == controller_seat
        and total_counters > 0
    )
    if not triggers:
        return {
            "source_ref": source_ref,
            "triggered": False,
            "quantity": 0,
            "tapped": True,
            "token": None,
        }
    return {
        "source_ref": source_ref,
        "triggered": True,
        "quantity": total_counters,
        "tapped": True,
        "token": deepcopy(FELISA_INKLING_TOKEN_DEFINITION),
    }


# ---------------------------------------------------------------------------
# Guardian Scalelord ({4}{W}, 3/4 Dragon — Backup 1, Flying)
# ---------------------------------------------------------------------------

GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP = (
    "Flying",
    "attack_reanimate_nonland_mv_le_power",
)


@dataclass(frozen=True, slots=True)
class ScalelordBackupSnapshot:
    """Printed-below-Backup bundle pinned once when Backup triggers."""

    source_id: str
    backup_amount: int = 1
    printed_abilities: tuple[str, ...] = GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP
    capability: str = BACKUP_CAPABILITY
    context: str = BACKUP_CONTEXT
    coverage: str = BACKUP_COVERAGE


def snapshot_guardian_scalelord_backup(
    source_id: str,
    *,
    backup_amount: int = 1,
    gained_abilities_ignored: Iterable[str] = (),
) -> ScalelordBackupSnapshot:
    """Capture Guardian Scalelord's printed abilities below Backup once at trigger time.

    Per rulings (2023-04-14):
    - Only abilities printed below Backup are conferred; gained abilities are ignored.
    - Losing abilities after trigger time does not alter this snapshot.
    """
    _ = gained_abilities_ignored  # Explicitly ignored per CR 702.165 / ruling 2023-04-14
    _require_non_bool_int(backup_amount, field="backup_amount", minimum=1)
    return ScalelordBackupSnapshot(source_id=source_id, backup_amount=backup_amount)


def resolve_guardian_scalelord_backup(
    snapshot: ScalelordBackupSnapshot,
    target_creature: Mapping[str, Any],
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Place backup +1/+1 counter(s); grant snapshot abilities only if another creature."""
    updated = deepcopy(dict(target_creature))
    _add_counters(updated, "+1/+1", snapshot.backup_amount)
    if str(updated["id"]) == snapshot.source_id:
        return updated, ()
    granted_eot = list(updated.get("granted_abilities_eot") or ())
    added: list[str] = []
    for ability in snapshot.printed_abilities:
        if ability not in granted_eot:
            granted_eot.append(ability)
            added.append(ability)
    updated["granted_abilities_eot"] = granted_eot
    return updated, tuple(added)


def is_legal_scalelord_reanimate_target(
    card: Mapping[str, Any] | None,
    *,
    attacker_power: int,
    owner_seat: str,
) -> tuple[bool, str | None]:
    """Validate nonland permanent card in graveyard with mana value <= attacker_power."""
    _require_non_bool_int(attacker_power, field="attacker_power")
    if card is None:
        return False, "missing_target"
    if card.get("owner") != owner_seat:
        return False, "not_your_graveyard"
    if str(card.get("zone", "graveyard")).strip().casefold() != "graveyard":
        return False, "not_in_graveyard"
    types = _norm_set(card.get("types"))
    if "land" in types:
        return False, "target_is_land"
    if not (types & NONLAND_PERMANENT_TYPES):
        return False, "target_not_permanent_card"
    mv = _require_non_bool_int(card.get("mana_value"), field="mana_value", minimum=0)
    if mv > attacker_power:
        return False, "mana_value_exceeds_power"
    return True, None


def resolve_scalelord_attack_reanimate(
    source_ref: str,
    attacker_id: str,
    *,
    attacker_power: int,
    owner_seat: str,
    graveyard: Sequence[Mapping[str, Any]],
    target_card_id: str,
) -> dict[str, Any]:
    """Return target nonland permanent card (MV <= attacker power) from graveyard to battlefield."""
    gy_list = [deepcopy(dict(c)) for c in graveyard]
    target = next((c for c in gy_list if str(c["id"]) == target_card_id), None)
    ok, reason = is_legal_scalelord_reanimate_target(target, attacker_power=attacker_power, owner_seat=owner_seat)
    if not ok or target is None:
        return {
            "source_ref": source_ref,
            "attacker_id": attacker_id,
            "status": f"fizzled:{reason}",
            "returned_card": None,
            "remaining_graveyard": tuple(gy_list),
        }
    remaining = tuple(c for c in gy_list if str(c["id"]) != target_card_id)
    target["zone"] = "battlefield"
    target["controller"] = owner_seat
    return {
        "source_ref": source_ref,
        "attacker_id": attacker_id,
        "status": "resolved",
        "returned_card": target,
        "remaining_graveyard": remaining,
    }


# ---------------------------------------------------------------------------
# Harper Recruiter ({2}{W}, 3/1 Human Warrior — Flying)
# ---------------------------------------------------------------------------


def validate_harper_recruiter_picks(
    looked_cards: Sequence[Mapping[str, Any]],
    picks: Mapping[str, str],
) -> tuple[bool, str | None]:
    """Validate at most one distinct card per party type (Cleric/Rogue/Warrior/Wizard)."""
    looked_map = {str(card["id"]): card for card in looked_cards}
    used_ids: set[str] = set()
    for raw_type, card_id in picks.items():
        ptype = raw_type.strip().casefold()
        if ptype not in PARTY_TYPES:
            return False, f"invalid_party_type:{raw_type}"
        if card_id not in looked_map:
            return False, f"card_not_in_looked:{card_id}"
        if card_id in used_ids:
            return False, f"duplicate_card_pick:{card_id}"
        subtypes = _norm_set(looked_map[card_id].get("subtypes"))
        if ptype not in subtypes:
            return False, f"card_missing_subtype:{card_id}:{ptype}"
        used_ids.add(card_id)
    return True, None


@dataclass(frozen=True, slots=True)
class HarperRecruiterResult:
    """Immutable result of Harper Recruiter's attack trigger."""

    source_ref: str
    looked_cards: tuple[dict[str, Any], ...]
    revealed_to_hand: tuple[dict[str, Any], ...]
    bottomed_cards: tuple[dict[str, Any], ...]
    remaining_library: tuple[dict[str, Any], ...]
    is_shuffle_event: bool = False


def resolve_harper_recruiter_attack(
    source_ref: str,
    library: Sequence[Mapping[str, Any]],
    picks: Mapping[str, str],
    *,
    rng: random.Random | None = None,
) -> HarperRecruiterResult:
    """Look at top 4; reveal up to one Cleric, Rogue, Warrior, and/or Wizard to hand; random bottom."""
    lib_list = [deepcopy(dict(c)) for c in library]
    looked = lib_list[:4]
    untouched = lib_list[4:]

    ok, reason = validate_harper_recruiter_picks(looked, picks)
    if not ok:
        raise ValueError(f"Invalid Harper Recruiter picks: {reason}")

    picked_ids = list(picks.values())
    picked_set = set(picked_ids)
    revealed = tuple(c for c in looked if str(c["id"]) in picked_set)
    rest = [c for c in looked if str(c["id"]) not in picked_set]

    shuffler = rng if rng is not None else random.Random(0)
    shuffler.shuffle(rest)

    return HarperRecruiterResult(
        source_ref=source_ref,
        looked_cards=tuple(looked),
        revealed_to_hand=revealed,
        bottomed_cards=tuple(rest),
        remaining_library=tuple(untouched + rest),
        is_shuffle_event=False,
    )


__all__ = [
    "BLOODLORD_BLOODTHIRST",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FELISA_INKLING_TOKEN_DEFINITION",
    "GUARDIAN_SCALELORD_PRINTED_BELOW_BACKUP",
    "MENTOR_CAPABILITY",
    "PARTY_TYPES",
    "REUSED_CAPABILITIES",
    "CelesEtbResult",
    "EbonyFlyAnimateResult",
    "EsixTurnState",
    "HarperRecruiterResult",
    "ScalelordBackupSnapshot",
    "apnap_order",
    "bloodlord_grants_bloodthirst",
    "bloodlord_opponent_damaged_from_history",
    "can_apply_esix_replacement",
    "celes_graveyard_entry_triggers",
    "ebony_fly_entry_state",
    "estinien_noncreature_cast_triggers",
    "estinien_second_main_count",
    "felisa_mentor_can_target",
    "felisa_total_counters",
    "is_legal_ebony_fly_attack_target",
    "is_legal_scalelord_reanimate_target",
    "record_token_created_before_esix",
    "resolve_bloodlord_bloodthirst_entry",
    "resolve_celes_counter_trigger",
    "resolve_celes_etb",
    "resolve_ebony_fly_animate",
    "resolve_ebony_fly_attack_trigger",
    "resolve_esix_token_creation",
    "resolve_estinien_cast_trigger",
    "resolve_estinien_second_main",
    "resolve_felisa_death_trigger",
    "resolve_felisa_mentor",
    "resolve_guardian_scalelord_backup",
    "resolve_harper_recruiter_attack",
    "resolve_scalelord_attack_reanimate",
    "snapshot_guardian_scalelord_backup",
    "state_replay_hash",
    "validate_harper_recruiter_picks",
]
