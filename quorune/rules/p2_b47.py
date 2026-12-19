"""Shared-mechanic helpers for the ``p2-b47`` precon staple family.

Cards covered:
- Veteran Explorer ({G} Creature — Human Soldier Scout, 1/1)
  Death trigger: APNAP optional search for up to two basic land cards onto the
  battlefield (untapped), then APNAP shuffle for players who searched.
- Villainous Wealth ({X}{B}{G}{U} Sorcery)
  Target opponent exiles top X cards; caster casts any number of nonland spells
  with mana value <= X without paying mana costs during resolution (LIFO stack
  order, X=0 for {X} spells, no alternative costs, optional/mandatory
  additional costs preserved, non-type timing restrictions preserved).
- Volcanic Offering ({4}{R} Instant)
  Four target slots (2 nonbasic lands + 2 creatures not controlled by caster),
  with two opponent choices made on cast (opponents are not targeted); same
  opponent/targets allowed; partial fizzle revalidation on resolution.
- Volcanic Vision ({5}{R}{R} Sorcery)
  Target instant/sorcery in caster's graveyard -> return to hand, deal damage
  equal to its mana value (X=0 in graveyard) to each creature opponents control,
  then exile Volcanic Vision. Full fizzle if target becomes illegal.
- Wave of Vitriol ({5}{G}{G} Sorcery)
  Each player sacrifices all artifacts, enchantments, and nonbasic lands they
  control; for each land sacrificed this way, its controller may search for a
  basic land onto the battlefield tapped, then APNAP shuffle for searchers.
- Weathered Sentinels ({3} Artifact Creature — Wall, 2/5)
  Defender, reach, vigilance, trample; may attack players who attacked you
  during their last turn as though it didn't have defender; attack trigger
  gives +3/+3 and indestructible until end of turn.
- Wolfcaller's Howl ({3}{G} Enchantment)
  Beginning of controller's upkeep: create X 2/2 green Wolf creature tokens,
  where X is the number of opponents with four or more cards in hand at
  resolution time.

This module is pure and deterministic: it accepts plain mappings/sequences,
does not mutate caller inputs, and uses explicit seeded RNG for shuffles.
No locked engine/compiler/registry files are modified.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..errors import GameRuleError
from ..util import stable_json_bytes

FAMILY_ID = "p2-b47"

FAMILY_CARDS: tuple[str, ...] = (
    "Veteran Explorer",
    "Villainous Wealth",
    "Volcanic Offering",
    "Volcanic Vision",
    "Wave of Vitriol",
    "Weathered Sentinels",
    "Wolfcaller's Howl",
)

VETERAN_EXPLORER_CAPABILITY = "trigger.dies.veteran_explorer_apnap_basic_search"
VILLAINOUS_WEALTH_CAPABILITY = "spell.announced_x.villainous_wealth_exile_cast"
VOLCANIC_OFFERING_CAPABILITY = "spell.opponent_chosen_targets.volcanic_offering"
VOLCANIC_VISION_CAPABILITY = "spell.graveyard_return.volcanic_vision_sweep_exile"
WAVE_OF_VITRIOL_CAPABILITY = "spell.mass_sacrifice.wave_of_vitriol_basic_search"
WEATHERED_SENTINELS_CAPABILITY = "combat.defender_override.weathered_sentinels"
WOLFCALLERS_HOWL_CAPABILITY = "trigger.upkeep.wolfcallers_howl_tokens"

ALL_CAPABILITIES: tuple[str, ...] = (
    VETERAN_EXPLORER_CAPABILITY,
    VILLAINOUS_WEALTH_CAPABILITY,
    VOLCANIC_OFFERING_CAPABILITY,
    VOLCANIC_VISION_CAPABILITY,
    WAVE_OF_VITRIOL_CAPABILITY,
    WEATHERED_SENTINELS_CAPABILITY,
    WOLFCALLERS_HOWL_CAPABILITY,
)

WOLFCALLERS_HOWL_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Wolf",
    "characteristics": {
        "type_line": "Token Creature — Wolf",
        "power": "2",
        "toughness": "2",
        "colors": ["G"],
        "keywords": [],
    },
}

WEATHERED_SENTINELS_BASE_STATS: dict[str, Any] = {
    "name": "Weathered Sentinels",
    "type_line": "Artifact Creature — Wall",
    "mana_cost": "{3}",
    "mana_value": 3,
    "power": 2,
    "toughness": 5,
    "keywords": ("defender", "reach", "vigilance", "trample"),
}


# ---------------------------------------------------------------------------
# Shared deterministic helpers
# ---------------------------------------------------------------------------


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _require_seat(seat: Any, label: str = "seat") -> str:
    if type(seat) is not str or not seat:
        raise ValueError(f"{label} must be a non-empty string")
    return seat


def _is_basic_land(card: Mapping[str, Any]) -> bool:
    if card.get("is_basic_land") is True:
        return True
    if card.get("is_basic") is True and _is_land(card):
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "basic" in type_line and "land" in type_line:
        return True
    supertypes = {str(s).casefold() for s in card.get("supertypes", ())}
    types = {str(t).casefold() for t in card.get("types", ())}
    return "basic" in supertypes and "land" in types


def _is_land(card: Mapping[str, Any]) -> bool:
    if card.get("is_land") is True:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "land" in type_line:
        return True
    types = {str(t).casefold() for t in card.get("types", ())}
    return "land" in types


def _is_nonbasic_land(card: Mapping[str, Any]) -> bool:
    return _is_land(card) and not _is_basic_land(card)


def _is_artifact(card: Mapping[str, Any]) -> bool:
    if card.get("is_artifact") is True:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "artifact" in type_line:
        return True
    types = {str(t).casefold() for t in card.get("types", ())}
    return "artifact" in types


def _is_enchantment(card: Mapping[str, Any]) -> bool:
    if card.get("is_enchantment") is True:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "enchantment" in type_line:
        return True
    types = {str(t).casefold() for t in card.get("types", ())}
    return "enchantment" in types


def _is_creature(card: Mapping[str, Any]) -> bool:
    if card.get("is_creature") is True:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "creature" in type_line:
        return True
    types = {str(t).casefold() for t in card.get("types", ())}
    return "creature" in types


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    if card.get("is_instant") is True or card.get("is_sorcery") is True:
        return True
    type_line = str(card.get("type_line", "")).casefold()
    if "instant" in type_line or "sorcery" in type_line:
        return True
    types = {str(t).casefold() for t in card.get("types", ())}
    return "instant" in types or "sorcery" in types


def _effective_mana_value(card: Mapping[str, Any], *, x_as_zero: bool = True) -> int:
    """Return a card's mana value, treating {X} as 0 off the stack by default."""
    if "mana_value" in card:
        mv = card["mana_value"]
        if type(mv) is bool or not isinstance(mv, (int, float)):
            raise GameRuleError(f"invalid mana_value for card {card.get('id')!r}")
        if mv < 0:
            raise GameRuleError(f"negative mana_value for card {card.get('id')!r}")
        if x_as_zero and card.get("x_value_on_stack"):
            mv = max(0, int(mv) - int(card["x_value_on_stack"]))
        return int(mv)
    mv_alt = card.get("cmc", 0)
    if type(mv_alt) is bool or not isinstance(mv_alt, (int, float)) or mv_alt < 0:
        raise GameRuleError(f"invalid cmc for card {card.get('id')!r}")
    return int(mv_alt)


def _deterministic_shuffle(cards: list[dict[str, Any]], seed: int, seat: str) -> None:
    digest = hashlib.sha256(f"{seed}:{seat}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(cards)


def _search_and_put_basic_lands(
    *,
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    order: Sequence[str],
    quotas: Mapping[str, int],
    choices: Mapping[str, Sequence[str] | None],
    tapped: bool,
    rng_seed: int,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]], tuple[str, ...], tuple[str, ...]]:
    """Shared APNAP basic land search helper for Veteran Explorer & Wave of Vitriol.

    A player with ``choices.get(seat) is None`` declines to search and does not
    shuffle. A player who chooses to search (including choosing ``()`` to fail
    to find) shuffles after all players finish searching, in APNAP order.
    """
    new_libs: dict[str, list[dict[str, Any]]] = {
        seat: [deepcopy(dict(c)) for c in cards] for seat, cards in libraries.items()
    }
    found: dict[str, list[dict[str, Any]]] = {seat: [] for seat in order}
    search_order_taken: list[str] = []
    searched_seats: list[str] = []

    for seat in order:
        quota = quotas.get(seat, 0)
        if quota <= 0:
            continue
        raw_choice = choices.get(seat, None)
        if raw_choice is None:
            # Player declined to search -> does NOT shuffle.
            continue
        chosen_ids = tuple(raw_choice)
        if len(chosen_ids) > quota:
            raise GameRuleError(
                f"player {seat!r} chose {len(chosen_ids)} lands, exceeding quota {quota}"
            )
        if len(set(chosen_ids)) != len(chosen_ids):
            raise GameRuleError(f"player {seat!r} selected duplicate land ids")

        lib = new_libs.get(seat, [])
        by_id = {str(c.get("id")): i for i, c in enumerate(lib)}
        picked_indices: list[int] = []
        for cid in chosen_ids:
            if cid not in by_id:
                raise GameRuleError(f"card {cid!r} is not in {seat!r}'s library")
            idx = by_id[cid]
            if not _is_basic_land(lib[idx]):
                raise GameRuleError(f"card {cid!r} is not a basic land card")
            picked_indices.append(idx)

        for idx in sorted(picked_indices, reverse=True):
            card = lib.pop(idx)
            card["zone"] = "battlefield"
            card["controller"] = seat
            card["tapped"] = bool(tapped)
            found[seat].append(card)
        found[seat].reverse()
        search_order_taken.append(seat)
        searched_seats.append(seat)

    # All searches conclude before any player shuffles; then APNAP shuffles.
    for seat in searched_seats:
        _deterministic_shuffle(new_libs[seat], rng_seed, seat)

    return new_libs, found, tuple(search_order_taken), tuple(searched_seats)


# ---------------------------------------------------------------------------
# Veteran Explorer ({G} Creature — Human Soldier Scout, 1/1)
# ---------------------------------------------------------------------------


def should_trigger_veteran_explorer(event: Mapping[str, Any], source_id: str) -> bool:
    """Return True when ``source_id`` dies (moves from battlefield to graveyard)."""
    if str(event.get("card_id", event.get("id", ""))) != source_id:
        return False
    return (
        str(event.get("from_zone", "")).strip().casefold() == "battlefield"
        and str(event.get("to_zone", "")).strip().casefold() == "graveyard"
    )


def resolve_veteran_explorer(
    *,
    seats: Sequence[str],
    active_seat: str,
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    choices: Mapping[str, Sequence[str] | None],
    rng_seed: int = 0,
    source_ref: str = "veteran-explorer",
) -> dict[str, Any]:
    """Resolve Veteran Explorer's death trigger per ruling [2008-04-01]."""
    order = apnap_order(seats, active_seat)
    quotas = {seat: 2 for seat in order}
    new_libs, entered, search_order, shuffled_order = _search_and_put_basic_lands(
        libraries=libraries,
        order=order,
        quotas=quotas,
        choices=choices,
        tapped=False,
        rng_seed=rng_seed,
    )
    entered_ids = {seat: [str(c["id"]) for c in cards] for seat, cards in entered.items()}
    return {
        "source_ref": source_ref,
        "capability": VETERAN_EXPLORER_CAPABILITY,
        "apnap_order": order,
        "search_order": search_order,
        "shuffled_players": shuffled_order,
        "entered_untapped": entered,
        "entered_ids": entered_ids,
        "libraries": new_libs,
        "public_summary": {
            "source_ref": source_ref,
            "apnap_order": list(order),
            "entered_ids": entered_ids,
            "shuffled_players": list(shuffled_order),
            "library_counts": {seat: len(new_libs.get(seat, ())) for seat in order},
        },
    }


# ---------------------------------------------------------------------------
# Villainous Wealth ({X}{B}{G}{U} Sorcery)
# ---------------------------------------------------------------------------


def resolve_villainous_wealth(
    *,
    caster_seat: str,
    target_opponent: str,
    x_value: int,
    target_library: Sequence[Mapping[str, Any]],
    cast_choices: Sequence[Mapping[str, Any]] = (),
    target_is_legal: bool = True,
    source_ref: str = "villainous-wealth",
) -> dict[str, Any]:
    """Resolve Villainous Wealth per rulings [2024-04-12].

    Each entry in ``cast_choices`` may contain:
      - ``id`` (required): card id from among the exiled cards
      - ``use_alternative_cost`` (optional bool): forbidden (raises GameRuleError)
      - ``chosen_x`` (optional int): must be 0 for spells with {X} in mana cost
      - ``mandatory_additional_cost_paid`` (optional bool): required if card has one
      - ``additional_costs_paid`` (optional list[str]): allowed (e.g., kicker)
      - ``non_type_timing_ok`` (optional bool): must be True (e.g., combat-only)
      - ``targets`` (optional list[str]): chosen targets when putting on stack
    """
    _require_seat(caster_seat, "caster_seat")
    _require_seat(target_opponent, "target_opponent")
    if caster_seat == target_opponent:
        raise GameRuleError("Villainous Wealth must target an opponent")
    if type(x_value) is bool or not isinstance(x_value, int) or x_value < 0:
        raise GameRuleError("x_value must be a non-negative integer")

    if not target_is_legal:
        return {
            "source_ref": source_ref,
            "capability": VILLAINOUS_WEALTH_CAPABILITY,
            "fizzled": True,
            "exiled_cards": [],
            "remaining_library": [deepcopy(dict(c)) for c in target_library],
            "stack_cast_order": [],
            "stack_resolution_order": [],
            "remaining_in_exile": [],
        }

    lib_copy = [deepcopy(dict(c)) for c in target_library]
    exile_count = min(x_value, len(lib_copy))
    exiled = lib_copy[:exile_count]
    remaining_lib = lib_copy[exile_count:]
    for card in exiled:
        card["zone"] = "exile"

    exiled_by_id = {str(c["id"]): c for c in exiled}
    chosen_seen: set[str] = set()
    stack_cast_order: list[dict[str, Any]] = []

    for choice in cast_choices:
        cid = str(choice.get("id", ""))
        if cid not in exiled_by_id:
            raise GameRuleError(f"card {cid!r} was not exiled by Villainous Wealth")
        if cid in chosen_seen:
            raise GameRuleError(f"card {cid!r} cannot be cast more than once")
        card = exiled_by_id[cid]
        if _is_land(card):
            raise GameRuleError(f"land card {cid!r} cannot be cast with Villainous Wealth")

        mv = _effective_mana_value(card, x_as_zero=True)
        if mv > x_value:
            raise GameRuleError(
                f"card {cid!r} mana value {mv} exceeds Villainous Wealth X={x_value}"
            )
        if choice.get("use_alternative_cost", False):
            raise GameRuleError(
                f"alternative costs cannot be used when casting {cid!r} without paying its mana cost"
            )
        if card.get("has_x_in_mana_cost", False):
            chosen_x = choice.get("chosen_x", 0)
            if chosen_x != 0:
                raise GameRuleError(
                    f"spell {cid!r} with {{X}} in mana cost must choose X=0 when cast without paying"
                )
        if card.get("has_mandatory_additional_cost", False) and not choice.get(
            "mandatory_additional_cost_paid", False
        ):
            raise GameRuleError(
                f"mandatory additional cost must be paid to cast {cid!r}"
            )
        if not choice.get("non_type_timing_ok", True):
            raise GameRuleError(
                f"non-type timing restriction prevents casting {cid!r}"
            )

        chosen_seen.add(cid)
        stack_cast_order.append(
            {
                "id": cid,
                "name": card.get("name"),
                "controller": caster_seat,
                "mana_value": mv,
                "without_paying_mana_cost": True,
                "chosen_x": 0 if card.get("has_x_in_mana_cost", False) else None,
                "additional_costs_paid": list(choice.get("additional_costs_paid", ())),
                "targets": list(choice.get("targets", ())),
                "ignored_type_timing": True,
            }
        )

    remaining_in_exile = [c for c in exiled if str(c["id"]) not in chosen_seen]
    # LIFO stack order: last spell cast resolves first.
    resolution_order = list(reversed([entry["id"] for entry in stack_cast_order]))

    return {
        "source_ref": source_ref,
        "capability": VILLAINOUS_WEALTH_CAPABILITY,
        "fizzled": False,
        "x_value": x_value,
        "target_opponent": target_opponent,
        "exiled_cards": exiled,
        "remaining_library": remaining_lib,
        "stack_cast_order": stack_cast_order,
        "stack_resolution_order": resolution_order,
        "remaining_in_exile": remaining_in_exile,
    }


# ---------------------------------------------------------------------------
# Volcanic Offering ({4}{R} Instant)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VolcanicOfferingTargets:
    """Validated target selection for Volcanic Offering."""

    caster_seat: str
    land_opponent: str
    creature_opponent: str
    caster_land_target: str
    opponent_land_target: str
    caster_creature_target: str
    opponent_creature_target: str


def validate_volcanic_offering_targets(
    *,
    caster_seat: str,
    opponents: Sequence[str],
    land_opponent: str,
    creature_opponent: str,
    caster_land_target: str,
    opponent_land_target: str,
    caster_creature_target: str,
    opponent_creature_target: str,
    permanents: Mapping[str, Mapping[str, Any]],
) -> VolcanicOfferingTargets:
    """Validate cast-time choices for Volcanic Offering per rulings [2014-11-07]."""
    _require_seat(caster_seat, "caster_seat")
    opp_set = set(opponents)
    if land_opponent not in opp_set or land_opponent == caster_seat:
        raise GameRuleError("land_opponent must be an opponent of the caster")
    if creature_opponent not in opp_set or creature_opponent == caster_seat:
        raise GameRuleError("creature_opponent must be an opponent of the caster")

    for label, tid in (
        ("caster_land_target", caster_land_target),
        ("opponent_land_target", opponent_land_target),
    ):
        perm = permanents.get(tid)
        if perm is None:
            raise GameRuleError(f"{label} {tid!r} does not exist")
        if perm.get("controller") == caster_seat:
            raise GameRuleError(f"{label} {tid!r} cannot be controlled by caster")
        if not _is_nonbasic_land(perm):
            raise GameRuleError(f"{label} {tid!r} must be a nonbasic land")

    for label, tid in (
        ("caster_creature_target", caster_creature_target),
        ("opponent_creature_target", opponent_creature_target),
    ):
        perm = permanents.get(tid)
        if perm is None:
            raise GameRuleError(f"{label} {tid!r} does not exist")
        if perm.get("controller") == caster_seat:
            raise GameRuleError(f"{label} {tid!r} cannot be controlled by caster")
        if not _is_creature(perm):
            raise GameRuleError(f"{label} {tid!r} must be a creature")

    return VolcanicOfferingTargets(
        caster_seat=caster_seat,
        land_opponent=land_opponent,
        creature_opponent=creature_opponent,
        caster_land_target=caster_land_target,
        opponent_land_target=opponent_land_target,
        caster_creature_target=caster_creature_target,
        opponent_creature_target=opponent_creature_target,
    )


def resolve_volcanic_offering(
    targets: VolcanicOfferingTargets,
    permanents: Mapping[str, Mapping[str, Any]],
    *,
    illegal_targets: Iterable[str] = (),
    source_ref: str = "volcanic-offering",
) -> dict[str, Any]:
    """Resolve Volcanic Offering, revalidating each target slot independently."""
    illegal = set(illegal_targets)

    def _land_legal(tid: str) -> bool:
        if tid in illegal:
            return False
        perm = permanents.get(tid)
        return (
            perm is not None
            and perm.get("controller") != targets.caster_seat
            and _is_nonbasic_land(perm)
        )

    def _creature_legal(tid: str) -> bool:
        if tid in illegal:
            return False
        perm = permanents.get(tid)
        return (
            perm is not None
            and perm.get("controller") != targets.caster_seat
            and _is_creature(perm)
        )

    land_slots = [targets.caster_land_target, targets.opponent_land_target]
    creature_slots = [targets.caster_creature_target, targets.opponent_creature_target]
    legal_lands = [tid for tid in land_slots if _land_legal(tid)]
    legal_creatures = [tid for tid in creature_slots if _creature_legal(tid)]

    if not legal_lands and not legal_creatures:
        return {
            "source_ref": source_ref,
            "capability": VOLCANIC_OFFERING_CAPABILITY,
            "fizzled": True,
            "destroyed_lands": [],
            "damage_dealt": {},
        }

    # Preserve deterministic order; duplicate land targets destroy that land once.
    destroyed_lands: list[str] = []
    for tid in legal_lands:
        if tid not in destroyed_lands:
            destroyed_lands.append(tid)

    # Each legal creature target slot deals 7 damage (14 total if both target the same creature).
    damage_dealt: dict[str, int] = {}
    for tid in legal_creatures:
        damage_dealt[tid] = damage_dealt.get(tid, 0) + 7

    return {
        "source_ref": source_ref,
        "capability": VOLCANIC_OFFERING_CAPABILITY,
        "fizzled": False,
        "destroyed_lands": destroyed_lands,
        "damage_dealt": damage_dealt,
    }


# ---------------------------------------------------------------------------
# Volcanic Vision ({5}{R}{R} Sorcery)
# ---------------------------------------------------------------------------


def resolve_volcanic_vision(
    *,
    caster_seat: str,
    target_card_id: str,
    caster_graveyard: Sequence[Mapping[str, Any]],
    battlefield: Sequence[Mapping[str, Any]],
    target_is_legal: bool = True,
    source_ref: str = "volcanic-vision",
) -> dict[str, Any]:
    """Resolve Volcanic Vision per rulings [2015-02-25].

    If the target instant/sorcery is illegal on resolution, the spell fizzles:
    no return, no damage, and Volcanic Vision is NOT exiled.
    """
    _require_seat(caster_seat, "caster_seat")
    gy_copy = [deepcopy(dict(c)) for c in caster_graveyard]
    target_idx = next((i for i, c in enumerate(gy_copy) if str(c.get("id")) == target_card_id), None)

    if not target_is_legal or target_idx is None or not _is_instant_or_sorcery(gy_copy[target_idx]):
        return {
            "source_ref": source_ref,
            "capability": VOLCANIC_VISION_CAPABILITY,
            "fizzled": True,
            "returned_card": None,
            "remaining_graveyard": gy_copy,
            "damage_amount": 0,
            "damage_dealt": {},
            "self_destination": "graveyard",
        }

    returned_card = gy_copy.pop(target_idx)
    returned_card["zone"] = "hand"
    damage_amount = _effective_mana_value(returned_card, x_as_zero=True)

    damage_dealt: dict[str, int] = {}
    if damage_amount > 0:
        for perm in battlefield:
            if not _is_creature(perm):
                continue
            if perm.get("controller") == caster_seat:
                continue
            pid = str(perm["id"])
            damage_dealt[pid] = damage_amount

    return {
        "source_ref": source_ref,
        "capability": VOLCANIC_VISION_CAPABILITY,
        "fizzled": False,
        "returned_card": returned_card,
        "remaining_graveyard": gy_copy,
        "damage_amount": damage_amount,
        "damage_dealt": damage_dealt,
        "self_destination": "exile",
    }


# ---------------------------------------------------------------------------
# Wave of Vitriol ({5}{G}{G} Sorcery)
# ---------------------------------------------------------------------------


def _matches_wave_of_vitriol(perm: Mapping[str, Any]) -> bool:
    return _is_artifact(perm) or _is_enchantment(perm) or _is_nonbasic_land(perm)


def resolve_wave_of_vitriol(
    *,
    seats: Sequence[str],
    active_seat: str,
    battlefield: Sequence[Mapping[str, Any]],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    choices: Mapping[str, Sequence[str] | None],
    rng_seed: int = 0,
    source_ref: str = "wave-of-vitriol",
) -> dict[str, Any]:
    """Resolve Wave of Vitriol: mass sacrifice, then APNAP tapped basic search & shuffle."""
    order = apnap_order(seats, active_seat)
    survivors: list[dict[str, Any]] = []
    sacrificed: dict[str, list[dict[str, Any]]] = {seat: [] for seat in order}
    land_quotas: dict[str, int] = {seat: 0 for seat in order}

    for raw_perm in battlefield:
        perm = deepcopy(dict(raw_perm))
        controller = perm.get("controller")
        if controller in sacrificed and _matches_wave_of_vitriol(perm):
            perm["zone"] = "graveyard"
            sacrificed[controller].append(perm)
            if _is_land(perm):
                land_quotas[controller] += 1
        else:
            survivors.append(perm)

    new_libs, entered, search_order, shuffled_order = _search_and_put_basic_lands(
        libraries=libraries,
        order=order,
        quotas=land_quotas,
        choices=choices,
        tapped=True,
        rng_seed=rng_seed,
    )

    entered_ids = {seat: [str(c["id"]) for c in cards] for seat, cards in entered.items()}
    return {
        "source_ref": source_ref,
        "capability": WAVE_OF_VITRIOL_CAPABILITY,
        "apnap_order": order,
        "sacrificed": sacrificed,
        "sacrificed_ids": {seat: [str(p["id"]) for p in ps] for seat, ps in sacrificed.items()},
        "land_quotas": land_quotas,
        "survivors": survivors,
        "search_order": search_order,
        "shuffled_players": shuffled_order,
        "entered_tapped": entered,
        "entered_ids": entered_ids,
        "libraries": new_libs,
        "public_summary": {
            "source_ref": source_ref,
            "apnap_order": list(order),
            "land_quotas": dict(land_quotas),
            "entered_ids": entered_ids,
            "shuffled_players": list(shuffled_order),
            "library_counts": {seat: len(new_libs.get(seat, ())) for seat in order},
        },
    }


# ---------------------------------------------------------------------------
# Weathered Sentinels ({3} Artifact Creature — Wall, 2/5)
# ---------------------------------------------------------------------------


def can_weathered_sentinels_attack(
    *,
    controller_seat: str,
    defender_seat: str,
    attacked_you_last_turn: Iterable[str],
    defender_kind: str = "player",
    has_defender: bool = True,
) -> tuple[bool, str | None]:
    """Return ``(allowed, reason)`` for declaring Weathered Sentinels as an attacker."""
    _require_seat(controller_seat, "controller_seat")
    _require_seat(defender_seat, "defender_seat")
    if defender_seat == controller_seat:
        return False, "cannot_attack_self"
    if not has_defender:
        return True, None
    if defender_kind.strip().casefold() != "player":
        return False, "defender_blocks_nonplayer_attack"
    attackers_set = set(attacked_you_last_turn)
    if defender_seat in attackers_set:
        return True, None
    return False, "defender_did_not_attack_last_turn"


def resolve_weathered_sentinels_attack_trigger(
    creature: Mapping[str, Any],
    *,
    source_ref: str = "weathered-sentinels",
) -> dict[str, Any]:
    """Resolve Weathered Sentinels' attack trigger: +3/+3 and indestructible until EOT."""
    updated = deepcopy(dict(creature))
    base_power = int(updated.get("power", WEATHERED_SENTINELS_BASE_STATS["power"]))
    base_toughness = int(updated.get("toughness", WEATHERED_SENTINELS_BASE_STATS["toughness"]))
    keywords = list(updated.get("keywords", WEATHERED_SENTINELS_BASE_STATS["keywords"]))
    if "indestructible" not in {k.casefold() for k in keywords}:
        keywords.append("indestructible")
    updated["power"] = base_power + 3
    updated["toughness"] = base_toughness + 3
    updated["keywords"] = tuple(keywords)
    updated["eot_modifiers"] = list(updated.get("eot_modifiers", ())) + [
        {"power_delta": 3, "toughness_delta": 3, "grants_keyword": "indestructible", "duration": "end_of_turn"}
    ]
    return {
        "source_ref": source_ref,
        "capability": WEATHERED_SENTINELS_CAPABILITY,
        "creature": updated,
    }


# ---------------------------------------------------------------------------
# Wolfcaller's Howl ({3}{G} Enchantment)
# ---------------------------------------------------------------------------


def should_trigger_wolfcallers_howl(*, step: str, active_seat: str, controller_seat: str) -> bool:
    """Return True only at the beginning of ``controller_seat``'s upkeep."""
    return (
        step.strip().casefold() == "upkeep"
        and active_seat == controller_seat
    )


def resolve_wolfcallers_howl(
    *,
    controller_seat: str,
    hand_sizes_at_resolution: Mapping[str, int],
    source_ref: str = "wolfcallers-howl",
) -> dict[str, Any]:
    """Resolve Wolfcaller's Howl using opponent hand counts at resolution [2014-11-07]."""
    _require_seat(controller_seat, "controller_seat")
    qualifying_opponents = tuple(
        seat
        for seat, size in hand_sizes_at_resolution.items()
        if seat != controller_seat and int(size) >= 4
    )
    quantity = len(qualifying_opponents)
    return {
        "source_ref": source_ref,
        "capability": WOLFCALLERS_HOWL_CAPABILITY,
        "controller": controller_seat,
        "qualifying_opponents": qualifying_opponents,
        "quantity": quantity,
        "token": deepcopy(WOLFCALLERS_HOWL_TOKEN_DEFINITION),
    }


__all__ = [
    "ALL_CAPABILITIES",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "VETERAN_EXPLORER_CAPABILITY",
    "VILLAINOUS_WEALTH_CAPABILITY",
    "VOLCANIC_OFFERING_CAPABILITY",
    "VOLCANIC_VISION_CAPABILITY",
    "WAVE_OF_VITRIOL_CAPABILITY",
    "WEATHERED_SENTINELS_BASE_STATS",
    "WEATHERED_SENTINELS_CAPABILITY",
    "WOLFCALLERS_HOWL_CAPABILITY",
    "WOLFCALLERS_HOWL_TOKEN_DEFINITION",
    "VolcanicOfferingTargets",
    "apnap_order",
    "can_weathered_sentinels_attack",
    "resolve_veteran_explorer",
    "resolve_villainous_wealth",
    "resolve_volcanic_offering",
    "resolve_volcanic_vision",
    "resolve_wave_of_vitriol",
    "resolve_weathered_sentinels_attack_trigger",
    "resolve_wolfcallers_howl",
    "should_trigger_veteran_explorer",
    "should_trigger_wolfcallers_howl",
    "state_replay_hash",
    "validate_volcanic_offering_targets",
]
