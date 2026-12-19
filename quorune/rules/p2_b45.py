"""Shared-mechanic rules helpers for batch ``p2-b45``.

Cards covered (7):
- Surge to Victory ({4}{R}{R} Sorcery)
- Sword of Hours ({2} Artifact — Equipment)
- Tempt with Glory ({5}{W} Sorcery)
- Temur War Shaman ({4}{G}{G} Creature — Human Shaman, 4/5)
- Thancred Waters ({4}{W} Legendary Creature — Human Warrior, 3/5)
- The Warring Triad ({3} Legendary Artifact Creature — God, 5/5)
- Theoretical Duplication ({2}{U} Instant)

Pure-Python, deterministic helpers with zero modifications to locked
engine, compiler, or registry files.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b45"

FAMILY_CARDS = (
    "Surge to Victory",
    "Sword of Hours",
    "Tempt with Glory",
    "Temur War Shaman",
    "Thancred Waters",
    "The Warring Triad",
    "Theoretical Duplication",
)

VALID_MANA_COLORS = ("W", "U", "B", "R", "G")


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP turn order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _normalize_types(type_line: str) -> set[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return {part.strip().casefold() for part in left.split() if part.strip()}


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    types = _normalize_types(str(card.get("type_line", "")))
    return "instant" in types or "sorcery" in types


def _is_creature_card(card: Mapping[str, Any]) -> bool:
    if card.get("is_creature") is True:
        return True
    types = _normalize_types(str(card.get("type_line", "")))
    return "creature" in types


# ---------------------------------------------------------------------------
# Surge to Victory ({4}{R}{R} Sorcery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SurgeDelayedTrigger:
    """Turn-scoped delayed trigger created by resolving Surge to Victory."""

    source_ref: str
    caster_seat: str
    turn_number: int
    exiled_card_id: str
    card_name: str
    mana_value: int
    has_x_cost: bool
    type_line: str
    mandatory_additional_costs: tuple[str, ...] = ()
    optional_additional_costs: tuple[str, ...] = ()


def is_legal_surge_target(
    card: Mapping[str, Any],
    caster_seat: str,
) -> tuple[bool, str | None]:
    """Validate that ``card`` is an instant or sorcery in ``caster_seat``'s graveyard."""
    if str(card.get("zone", "")).strip().casefold() != "graveyard":
        return False, "not_in_graveyard"
    if card.get("owner") != caster_seat:
        return False, "not_owned_by_caster"
    if not _is_instant_or_sorcery(card):
        return False, "not_instant_or_sorcery"
    return True, None


def resolve_surge_to_victory(
    source_ref: str,
    caster_seat: str,
    turn_number: int,
    target_card: Mapping[str, Any],
    creatures_controlled: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], SurgeDelayedTrigger]:
    """Resolve Surge to Victory.

    Exiles ``target_card`` from ``caster_seat``'s graveyard, gives each creature
    ``caster_seat`` controls +X/+0 until end of turn (where X is the exiled
    card's mana value), and returns the delayed combat-damage-to-player trigger.
    """
    ok, reason = is_legal_surge_target(target_card, caster_seat)
    if not ok:
        raise ValueError(f"illegal Surge to Victory target: {reason}")
    mana_value = int(target_card.get("mana_value", 0))
    if mana_value < 0:
        raise ValueError("mana_value cannot be negative")
    mana_cost = str(target_card.get("mana_cost", ""))
    has_x_cost = bool(target_card.get("has_x_cost", "{X}" in mana_cost.upper()))
    buffs = [
        {
            "permanent_id": creature["id"],
            "power_bonus": mana_value,
            "toughness_bonus": 0,
            "duration": "end_of_turn",
        }
        for creature in creatures_controlled
    ]
    exiled_card_id = str(target_card["id"])
    trigger = SurgeDelayedTrigger(
        source_ref=source_ref,
        caster_seat=caster_seat,
        turn_number=turn_number,
        exiled_card_id=exiled_card_id,
        card_name=str(target_card.get("name", "")),
        mana_value=mana_value,
        has_x_cost=has_x_cost,
        type_line=str(target_card.get("type_line", "")),
        mandatory_additional_costs=tuple(target_card.get("mandatory_additional_costs", ())),
        optional_additional_costs=tuple(target_card.get("optional_additional_costs", ())),
    )
    return (
        {
            "source_ref": source_ref,
            "controller": caster_seat,
            "exiled_card_id": exiled_card_id,
            "exiled_zone": "exile",
            "power_bonus": mana_value,
            "buffed_creatures": buffs,
        },
        trigger,
    )


def trigger_surge_combat_damage(
    trigger: SurgeDelayedTrigger,
    damage_events: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return copy-and-cast offers for each matching combat damage event.

    Per rulings (2021-04-16):
    - Fires only for combat damage dealt to a player by a creature controlled
      by ``trigger.caster_seat`` during ``trigger.turn_number``.
    - Copying does not trigger magecraft; casting the copy does.
    - Copies are cast during resolution ignoring card-type timing restrictions.
    """
    offers: list[dict[str, Any]] = []
    for event in damage_events:
        if int(event.get("turn_number", -1)) != trigger.turn_number:
            continue
        if not event.get("is_combat_damage", False):
            continue
        if event.get("damage_target_kind") != "player":
            continue
        if event.get("source_controller") != trigger.caster_seat:
            continue
        if int(event.get("amount", 0)) <= 0:
            continue
        offers.append(
            {
                "source_ref": trigger.source_ref,
                "caster_seat": trigger.caster_seat,
                "damaging_creature_id": event.get("source_id"),
                "damaged_player": event.get("target_id"),
                "exiled_card_id": trigger.exiled_card_id,
                "card_name": trigger.card_name,
                "copy_created": True,
                "triggers_magecraft_on_copy": False,
                "triggers_magecraft_on_cast": True,
                "ignore_card_type_timing": True,
                "without_paying_mana_cost": True,
                "forced_x": 0 if trigger.has_x_cost else None,
                "allow_alternative_costs": False,
                "allow_optional_additional_costs": True,
                "mandatory_additional_costs": list(trigger.mandatory_additional_costs),
            }
        )
    return offers


def cast_surge_copy(
    trigger: SurgeDelayedTrigger,
    *,
    cast: bool = True,
    chosen_x: int | None = None,
    alternative_cost: str | None = None,
    paid_mandatory_costs: Iterable[str] = (),
    paid_optional_costs: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve the optional free cast of a copy created by Surge to Victory."""
    if not cast:
        return {
            "cast": False,
            "exiled_card_id": trigger.exiled_card_id,
            "card_name": trigger.card_name,
            "triggers_magecraft": False,
        }
    if alternative_cost is not None:
        raise ValueError("cannot pay alternative costs when casting without paying mana cost")
    if trigger.has_x_cost:
        effective_x = 0 if chosen_x is None else chosen_x
        if effective_x != 0:
            raise ValueError("X must be 0 when casting a spell without paying its mana cost")
    else:
        effective_x = None
    paid_mandatory = set(paid_mandatory_costs)
    missing_mandatory = [c for c in trigger.mandatory_additional_costs if c not in paid_mandatory]
    if missing_mandatory:
        raise ValueError(f"missing mandatory additional costs: {missing_mandatory}")
    allowed_optional = set(trigger.optional_additional_costs)
    paid_optional = list(paid_optional_costs)
    for cost in paid_optional:
        if allowed_optional and cost not in allowed_optional:
            raise ValueError(f"unknown optional additional cost: {cost!r}")
    return {
        "cast": True,
        "exiled_card_id": trigger.exiled_card_id,
        "card_name": trigger.card_name,
        "mana_cost_paid": False,
        "chosen_x": effective_x,
        "paid_mandatory_costs": list(trigger.mandatory_additional_costs),
        "paid_optional_costs": paid_optional,
        "ignore_card_type_timing": True,
        "triggers_magecraft": True,
    }


# ---------------------------------------------------------------------------
# Sword of Hours ({2} Artifact — Equipment)
# ---------------------------------------------------------------------------


def can_equip_sword_of_hours(
    target_creature: Mapping[str, Any],
    controller_seat: str,
    *,
    is_sorcery_timing: bool,
) -> tuple[bool, str | None]:
    """Validate Equip {2} activation for Sword of Hours."""
    if not is_sorcery_timing:
        return False, "not_sorcery_timing"
    if str(target_creature.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False, "not_on_battlefield"
    if target_creature.get("controller") != controller_seat:
        return False, "not_controlled_by_player"
    if not _is_creature_card(target_creature):
        return False, "not_a_creature"
    return True, None


def resolve_sword_attack_trigger(
    equipped_creature: Mapping[str, Any],
    *,
    counter_multiplier: int = 1,
) -> dict[str, Any]:
    """Put a +1/+1 counter on equipped creature when it attacks."""
    if counter_multiplier < 0:
        raise ValueError("counter_multiplier cannot be negative")
    before = int(equipped_creature.get("plus_one_counters", 0))
    added = 1 * counter_multiplier
    return {
        "permanent_id": equipped_creature["id"],
        "counters_before": before,
        "counters_added": added,
        "counters_after": before + added,
    }


def roll_sword_d12(
    rng: random.Random | None = None,
    *,
    advantage_dice: int = 1,
    result_modifier: int = 0,
    fixed_rolls: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Roll a fair d12 with optional extra-dice replacement and modifier.

    Per rulings (2021-07-23): ignored extra rolls (e.g. Pixie Guide,
    Barbarian Class) are discarded before comparisons or die-roll triggers.
    """
    if advantage_dice < 1:
        raise ValueError("advantage_dice must be >= 1")
    if fixed_rolls is not None:
        if len(fixed_rolls) != advantage_dice:
            raise ValueError("fixed_rolls length must equal advantage_dice")
        rolls = [int(r) for r in fixed_rolls]
    else:
        gen = rng if rng is not None else random.Random(0)
        rolls = [gen.randint(1, 12) for _ in range(advantage_dice)]
    for r in rolls:
        if r < 1 or r > 12:
            raise ValueError(f"d12 roll out of range: {r}")
    kept_index = max(range(len(rolls)), key=lambda i: rolls[i])
    natural_result = rolls[kept_index]
    ignored_rolls = [rolls[i] for i in range(len(rolls)) if i != kept_index]
    return {
        "sides": 12,
        "natural_result": natural_result,
        "modified_result": natural_result + result_modifier,
        "result_modifier": result_modifier,
        "kept_rolls": [natural_result],
        "ignored_rolls": ignored_rolls,
    }


def resolve_sword_combat_damage_trigger(
    equipped_creature: Mapping[str, Any],
    damage_dealt: int,
    *,
    creature_survived: bool = True,
    rng: random.Random | None = None,
    advantage_dice: int = 1,
    result_modifier: int = 0,
    fixed_rolls: Sequence[int] | None = None,
    counter_multiplier: int = 1,
) -> dict[str, Any]:
    """Resolve Sword of Hours' combat-damage trigger.

    Per rulings (2021-07-23):
    - Even if the equipped creature died to simultaneous lethal damage, the d12
      is still rolled (so die-roll triggers fire), though counters cannot be doubled.
    - Doubles if ``modified_result > damage_dealt`` or ``modified_result == 12``.
    """
    if damage_dealt < 0:
        raise ValueError("damage_dealt cannot be negative")
    if counter_multiplier < 0:
        raise ValueError("counter_multiplier cannot be negative")
    roll = roll_sword_d12(
        rng,
        advantage_dice=advantage_dice,
        result_modifier=result_modifier,
        fixed_rolls=fixed_rolls,
    )
    condition_met = roll["modified_result"] > damage_dealt or roll["modified_result"] == 12
    before = int(equipped_creature.get("plus_one_counters", 0))
    on_battlefield = (
        creature_survived
        and str(equipped_creature.get("zone", "battlefield")).strip().casefold() == "battlefield"
    )
    counters_added = before * counter_multiplier if (condition_met and on_battlefield) else 0
    return {
        "permanent_id": equipped_creature["id"],
        "damage_dealt": damage_dealt,
        "roll": roll,
        "die_rolled": True,
        "condition_met": condition_met,
        "creature_on_battlefield": on_battlefield,
        "counters_before": before,
        "counters_added": counters_added,
        "counters_after": before + counters_added,
    }


# ---------------------------------------------------------------------------
# Tempt with Glory ({5}{W} Sorcery)
# ---------------------------------------------------------------------------


def tempt_opponent_order(seats: Sequence[str], caster_seat: str) -> tuple[str, ...]:
    """Return opponents in turn order starting with the opponent to caster's left."""
    return apnap_order(seats, caster_seat)[1:]


def resolve_tempt_with_glory(
    source_ref: str,
    seats: Sequence[str],
    caster_seat: str,
    creatures_by_seat: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    decisions: Mapping[str, bool] | None = None,
    decision_fn: Callable[[str, tuple[tuple[str, bool], ...]], bool] | None = None,
    counter_multiplier_by_seat: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Resolve Tempt with Glory's tempting offer.

    Per rulings (2013-10-17):
    - Caster puts a +1/+1 counter on each creature they control.
    - Opponents decide sequentially in turn order starting to the caster's left,
      each seeing prior opponents' decisions.
    - The effect happens simultaneously for all opponents who accepted.
    - Then it happens again for the caster once per opponent who accepted.
    """
    opp_order = tempt_opponent_order(seats, caster_seat)
    mults = counter_multiplier_by_seat or {}
    prior: list[tuple[str, bool]] = []
    for opp in opp_order:
        if decision_fn is not None:
            accepted = bool(decision_fn(opp, tuple(prior)))
        elif decisions is not None:
            accepted = bool(decisions.get(opp, False))
        else:
            accepted = False
        prior.append((opp, accepted))

    accepted_opponents = [opp for opp, ok in prior if ok]
    caster_mult = int(mults.get(caster_seat, 1))
    initial_caster_added = 1 * caster_mult
    bonus_events = len(accepted_opponents)
    bonus_caster_added = bonus_events * (1 * caster_mult)
    total_caster_added = initial_caster_added + bonus_caster_added

    per_seat_counters: dict[str, int] = {
        caster_seat: total_caster_added,
    }
    for opp in opp_order:
        opp_mult = int(mults.get(opp, 1))
        per_seat_counters[opp] = (1 * opp_mult) if opp in accepted_opponents else 0

    creature_updates: dict[str, list[dict[str, Any]]] = {}
    for seat in seats:
        added = per_seat_counters[seat]
        creature_updates[seat] = [
            {
                "permanent_id": c["id"],
                "counters_added": added,
                "counters_after": int(c.get("plus_one_counters", 0)) + added,
            }
            for c in creatures_by_seat.get(seat, ())
        ]

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "opponent_decision_order": list(opp_order),
        "decisions": [{"seat": s, "accepted": ok} for s, ok in prior],
        "accepted_opponents": accepted_opponents,
        "caster_initial_counters_per_creature": initial_caster_added,
        "caster_bonus_events": bonus_events,
        "caster_total_counters_per_creature": total_caster_added,
        "opponent_resolution_simultaneous": True,
        "creature_updates": creature_updates,
    }


# ---------------------------------------------------------------------------
# Temur War Shaman ({4}{G}{G} Creature — Human Shaman, 4/5)
# ---------------------------------------------------------------------------


def manifest_top_card(
    controller_seat: str,
    top_card: Mapping[str, Any],
    *,
    entry_ordinal: int,
) -> dict[str, Any]:
    """Manifest ``top_card`` onto the battlefield face down as a 2/2 creature."""
    return {
        "id": top_card["id"],
        "controller": controller_seat,
        "owner": top_card.get("owner", controller_seat),
        "zone": "battlefield",
        "face_down": True,
        "manifested": True,
        "entry_ordinal": entry_ordinal,
        "tapped": False,
        "abilities_removed": False,
        "attached_ids": [],
        "actual_card": dict(top_card),
        "characteristics": {
            "name": "",
            "mana_cost": "",
            "mana_value": 0,
            "type_line": "Creature",
            "colors": [],
            "power": 2,
            "toughness": 2,
            "abilities": [],
        },
    }


def manifest_public_view(
    permanent: Mapping[str, Any],
    viewer_seat: str,
) -> dict[str, Any]:
    """Return a privacy-safe view of a face-down manifested permanent."""
    if not permanent.get("face_down", False) or viewer_seat == permanent.get("controller"):
        return dict(permanent)
    redacted = {
        "id": permanent["id"],
        "controller": permanent["controller"],
        "owner": permanent["owner"],
        "zone": permanent["zone"],
        "face_down": True,
        "manifested": permanent.get("manifested", False),
        "entry_ordinal": permanent.get("entry_ordinal"),
        "tapped": permanent.get("tapped", False),
        "attached_ids": list(permanent.get("attached_ids", ())),
        "characteristics": dict(permanent["characteristics"]),
    }
    return redacted


def can_turn_manifest_face_up(
    permanent: Mapping[str, Any],
    *,
    payment_method: str = "mana_cost",
    has_priority: bool = True,
) -> tuple[bool, str | None]:
    """Check whether a face-down manifested permanent can be turned face up.

    Per rulings (2014-11-24):
    - Special action: requires priority, does not use the stack.
    - Manifested creature cards can be turned face up even after losing abilities.
    - Morph cost works only if the face-up card has morph.
    """
    if not has_priority:
        return False, "no_priority"
    if not permanent.get("face_down", False):
        return False, "already_face_up"
    actual = permanent.get("actual_card", {})
    if payment_method == "morph":
        if not actual.get("morph_cost"):
            return False, "no_morph_ability"
        return True, None
    if payment_method == "mana_cost":
        if not permanent.get("manifested", False):
            return False, "not_manifested"
        if not _is_creature_card(actual):
            return False, "not_a_creature_card"
        return True, None
    return False, "unknown_payment_method"


def turn_permanent_face_up(
    permanent: Mapping[str, Any],
    *,
    shaman_controller: str,
) -> dict[str, Any]:
    """Attempt to turn ``permanent`` face up and report Temur War Shaman trigger.

    Per rulings (2014-11-24):
    - Instant/sorcery cards are revealed and stay face down; no trigger fires.
    - Tapped state and attachments are preserved; ETB triggers do not fire.
    - Double-faced cards turn face up on their front face.
    """
    actual = permanent.get("actual_card", {})
    if _is_instant_or_sorcery(actual):
        return {
            "permanent": dict(permanent),
            "turned_face_up": False,
            "revealed_to_all": True,
            "reason": "instant_or_sorcery_stays_face_down",
            "triggers_etb": False,
            "triggers_shaman": False,
        }
    updated = dict(permanent)
    updated["face_down"] = False
    updated["tapped"] = bool(permanent.get("tapped", False))
    updated["attached_ids"] = list(permanent.get("attached_ids", ()))
    updated["characteristics"] = {
        "name": actual.get("name", ""),
        "mana_cost": actual.get("mana_cost", ""),
        "mana_value": int(actual.get("mana_value", 0)),
        "type_line": actual.get("type_line", ""),
        "colors": list(actual.get("colors", ())),
        "power": int(actual.get("power", 0)) if _is_creature_card(actual) else None,
        "toughness": int(actual.get("toughness", 0)) if _is_creature_card(actual) else None,
    }
    is_creature = _is_creature_card(actual)
    triggers_shaman = is_creature and updated.get("controller") == shaman_controller
    return {
        "permanent": updated,
        "turned_face_up": True,
        "revealed_to_all": True,
        "reason": None,
        "uses_stack": False,
        "triggers_etb": False,
        "triggers_shaman": triggers_shaman,
    }


def resolve_shaman_fight_trigger(
    fighter: Mapping[str, Any],
    target: Mapping[str, Any],
    *,
    shaman_controller: str,
    choose_to_fight: bool = True,
) -> dict[str, Any]:
    """Resolve Temur War Shaman's optional fight trigger."""
    if not choose_to_fight:
        return {"fought": False, "reason": "declined"}
    if target.get("controller") == shaman_controller:
        raise ValueError("target creature must not be controlled by Shaman's controller")
    fighter_valid = (
        str(fighter.get("zone", "battlefield")).strip().casefold() == "battlefield"
        and _is_creature_card(fighter.get("characteristics", fighter))
    )
    target_valid = (
        str(target.get("zone", "battlefield")).strip().casefold() == "battlefield"
        and _is_creature_card(target.get("characteristics", target))
    )
    if not fighter_valid or not target_valid:
        return {"fought": False, "reason": "creature_left_battlefield_or_not_creature"}
    f_power = int(fighter.get("characteristics", fighter).get("power", 0))
    t_power = int(target.get("characteristics", target).get("power", 0))
    return {
        "fought": True,
        "fighter_id": fighter["id"],
        "target_id": target["id"],
        "damage_to_target": max(0, f_power),
        "damage_to_fighter": max(0, t_power),
        "simultaneous": True,
    }


# ---------------------------------------------------------------------------
# Thancred Waters ({4}{W} Legendary Creature — Human Warrior, 3/5)
# ---------------------------------------------------------------------------


def is_legal_royal_guard_target(
    permanent: Mapping[str, Any],
    thancred_id: str,
    controller_seat: str,
) -> tuple[bool, str | None]:
    """Validate target for Thancred Waters's Royal Guard ETB trigger."""
    if permanent.get("id") == thancred_id:
        return False, "cannot_target_self"
    if str(permanent.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False, "not_on_battlefield"
    if permanent.get("controller") != controller_seat:
        return False, "not_controlled_by_player"
    types = _normalize_types(str(permanent.get("type_line", "")))
    if "legendary" not in types and not permanent.get("is_legendary", False):
        return False, "not_legendary"
    return True, None


def resolve_royal_guard_trigger(
    thancred_state: Mapping[str, Any],
    target_permanent: Mapping[str, Any],
    controller_seat: str,
) -> dict[str, Any]:
    """Resolve Royal Guard.

    Per ruling (2025-06-06): if Thancred Waters leaves the battlefield or you
    lose control of it before the trigger resolves, the target does NOT gain
    indestructible at all.
    """
    if (
        str(thancred_state.get("zone", "")).strip().casefold() != "battlefield"
        or thancred_state.get("controller") != controller_seat
    ):
        return {
            "granted": False,
            "reason": "thancred_left_or_control_lost",
            "target_id": target_permanent["id"],
        }
    ok, reason = is_legal_royal_guard_target(
        target_permanent, str(thancred_state["id"]), controller_seat
    )
    if not ok:
        return {
            "granted": False,
            "reason": reason,
            "target_id": target_permanent["id"],
        }
    return {
        "granted": True,
        "source_id": thancred_state["id"],
        "controller_seat": controller_seat,
        "target_id": target_permanent["id"],
        "keyword": "indestructible",
        "duration": "while_you_control_thancred",
    }


def has_royal_guard_indestructible(
    grant: Mapping[str, Any],
    thancred_state: Mapping[str, Any],
) -> bool:
    """Check whether a Royal Guard indestructible grant is still active."""
    if not grant.get("granted", False):
        return False
    return (
        thancred_state.get("id") == grant.get("source_id")
        and str(thancred_state.get("zone", "")).strip().casefold() == "battlefield"
        and thancred_state.get("controller") == grant.get("controller_seat")
    )


def trigger_thancred_noncreature_cast(
    spell: Mapping[str, Any],
    caster_seat: str,
    thancred_controller: str,
) -> bool:
    """Return True if casting ``spell`` triggers Thancred Waters's last ability."""
    if caster_seat != thancred_controller:
        return False
    return not _is_creature_card(spell)


def resolve_thancred_noncreature_trigger(
    thancred_state: Mapping[str, Any],
    *,
    spell_countered: bool = False,
) -> dict[str, Any]:
    """Grant Thancred Waters indestructible until EOT.

    Per ruling (2025-06-06): resolves before the triggering spell and even if
    that spell was countered or otherwise left the stack.
    """
    if str(thancred_state.get("zone", "")).strip().casefold() != "battlefield":
        return {"granted": False, "reason": "thancred_not_on_battlefield"}
    return {
        "granted": True,
        "target_id": thancred_state["id"],
        "keyword": "indestructible",
        "duration": "end_of_turn",
        "spell_countered": spell_countered,
    }


# ---------------------------------------------------------------------------
# The Warring Triad ({3} Legendary Artifact Creature — God, 5/5)
# ---------------------------------------------------------------------------


def warring_triad_characteristics(
    zone: str,
    graveyard_count: int,
    *,
    abilities_removed: bool = False,
) -> dict[str, Any]:
    """Compute The Warring Triad's characteristics in ``zone``.

    Per rulings (2025-06-06):
    - The type-changing ability applies only on the battlefield.
    - While fewer than 8 cards are in your graveyard on the battlefield, it
      loses Creature and God and stays a Legendary Artifact.
    - Still applies even if an effect causes it to lose all abilities.
    """
    norm_zone = zone.strip().casefold()
    is_creature = norm_zone != "battlefield" or graveyard_count >= 8
    types = ["Legendary", "Artifact"]
    subtypes: list[str] = []
    if is_creature:
        types.append("Creature")
        subtypes.append("God")
    keywords = [] if abilities_removed else ["flying", "trample", "haste"]
    return {
        "zone": norm_zone,
        "is_creature": is_creature,
        "types": types,
        "subtypes": subtypes,
        "type_line": " ".join(types) + (f" — {' '.join(subtypes)}" if subtypes else ""),
        "power": 5 if is_creature else None,
        "toughness": 5 if is_creature else None,
        "keywords": keywords,
        "abilities_removed": abilities_removed,
    }


def warring_triad_is_creature_on_entry(graveyard_count: int) -> bool:
    """Return whether The Warring Triad enters as a creature (for ETB replacements/triggers)."""
    return graveyard_count >= 8


def update_warring_triad_combat_state(
    permanent: Mapping[str, Any],
    graveyard_count: int,
) -> dict[str, Any]:
    """Remove The Warring Triad from combat if it stops being a creature.

    Per ruling (2025-06-06): it does NOT rejoin combat if it later becomes a
    creature again during that same combat.
    """
    updated = dict(permanent)
    if graveyard_count < 8 and (updated.get("attacking") or updated.get("blocking")):
        updated["attacking"] = False
        updated["blocking"] = False
        updated["removed_from_combat"] = True
    return updated


def can_activate_warring_triad(
    permanent: Mapping[str, Any],
    library_size: int,
) -> tuple[bool, str | None]:
    """Check whether ``{T}, Mill a card: Target player adds one mana of any color`` can activate.

    Functions regardless of whether The Warring Triad is currently a creature.
    """
    if str(permanent.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False, "not_on_battlefield"
    if permanent.get("abilities_removed", False):
        return False, "abilities_removed"
    if permanent.get("tapped", False):
        return False, "already_tapped"
    chars = warring_triad_characteristics(
        "battlefield",
        int(permanent.get("graveyard_count", 0)),
        abilities_removed=bool(permanent.get("abilities_removed", False)),
    )
    if chars["is_creature"] and permanent.get("summoning_sick", False) and "haste" not in chars["keywords"]:
        return False, "summoning_sick"
    if library_size < 1:
        return False, "empty_library"
    return True, None


def activate_warring_triad(
    permanent: Mapping[str, Any],
    target_player: str,
    chosen_color: str,
    milled_card_id: str,
) -> dict[str, Any]:
    """Activate The Warring Triad's non-mana stack ability."""
    color = chosen_color.strip().upper()
    if color not in VALID_MANA_COLORS:
        raise ValueError(f"invalid mana color: {chosen_color!r}")
    return {
        "source_id": permanent["id"],
        "tapped_as_cost": True,
        "milled_card_id": milled_card_id,
        "target_player": target_player,
        "mana_added": color,
        "is_mana_ability": False,
        "uses_stack": True,
        "timing": "instant",
    }


# ---------------------------------------------------------------------------
# Theoretical Duplication ({2}{U} Instant)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TheoreticalDuplicationWatcher:
    """Turn-scoped delayed trigger watcher for Theoretical Duplication."""

    source_ref: str
    caster_seat: str
    turn_number: int


def create_theoretical_duplication_watcher(
    source_ref: str,
    caster_seat: str,
    turn_number: int,
) -> TheoreticalDuplicationWatcher:
    """Create the turn-scoped watcher installed when Theoretical Duplication resolves."""
    return TheoreticalDuplicationWatcher(
        source_ref=source_ref,
        caster_seat=caster_seat,
        turn_number=turn_number,
    )


def theoretical_duplication_triggers_on(
    watcher: TheoreticalDuplicationWatcher,
    event: Mapping[str, Any],
) -> tuple[bool, str | None]:
    """Return whether an ETB ``event`` triggers Theoretical Duplication."""
    if int(event.get("turn_number", -1)) != watcher.turn_number:
        return False, "wrong_turn"
    if not event.get("is_creature", False):
        return False, "not_a_creature"
    if event.get("is_token", False):
        return False, "is_a_token"
    if event.get("controller") == watcher.caster_seat:
        return False, "not_opponent_controlled"
    return True, None


def resolve_theoretical_duplication_trigger(
    watcher: TheoreticalDuplicationWatcher,
    event: Mapping[str, Any],
) -> dict[str, Any]:
    """Create a token copy of the entering nontoken opponent creature."""
    ok, reason = theoretical_duplication_triggers_on(watcher, event)
    if not ok:
        raise ValueError(f"Theoretical Duplication does not trigger: {reason}")
    return {
        "source_ref": watcher.source_ref,
        "controller": watcher.caster_seat,
        "is_token": True,
        "copy_of_permanent_id": event["permanent_id"],
        "token_name": event.get("name", ""),
        "characteristics": dict(event.get("characteristics", {})),
    }


__all__ = [
    "FAMILY_CARDS",
    "FAMILY_ID",
    "SurgeDelayedTrigger",
    "TheoreticalDuplicationWatcher",
    "activate_warring_triad",
    "apnap_order",
    "can_activate_warring_triad",
    "can_equip_sword_of_hours",
    "can_turn_manifest_face_up",
    "cast_surge_copy",
    "create_theoretical_duplication_watcher",
    "has_royal_guard_indestructible",
    "is_legal_royal_guard_target",
    "is_legal_surge_target",
    "manifest_public_view",
    "manifest_top_card",
    "resolve_royal_guard_trigger",
    "resolve_shaman_fight_trigger",
    "resolve_surge_to_victory",
    "resolve_sword_attack_trigger",
    "resolve_sword_combat_damage_trigger",
    "resolve_tempt_with_glory",
    "resolve_thancred_noncreature_trigger",
    "resolve_theoretical_duplication_trigger",
    "roll_sword_d12",
    "state_replay_hash",
    "tempt_opponent_order",
    "theoretical_duplication_triggers_on",
    "trigger_surge_combat_damage",
    "trigger_thancred_noncreature_cast",
    "turn_permanent_face_up",
    "update_warring_triad_combat_state",
    "warring_triad_characteristics",
    "warring_triad_is_creature_on_entry",
]
