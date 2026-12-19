"""Shared-mechanic helpers for the ``p2-b43`` card batch.

Cards covered:
- Stick Together ({3}{W}{W} Sorcery — APNAP party choice, simultaneous sacrifice of the rest)
- Stitcher Geralf ({3}{U}{U} Legendary Creature — mill 3 each, exile up to 2 milled creatures, X/X blue Zombie)
- Stolen Goods ({3}{U} Sorcery — exile top until nonland, free cast until EOT, normal timing)
- Stolen Strategy ({4}{R} Enchantment — upkeep exile top of each opponent, cast spells EOT, any-color mana)
- Stoneshock Giant ({3}{R}{R} Creature — Monstrosity 3, trigger blocks nonflyers for opponents this turn)
- Storm of Souls ({4}{W}{W} Sorcery — reanimate all creature cards as 1/1 Spirit w/ flying, exile self)
- Strago and Relm ({2}{R} Legendary Creature — sorcery-speed Sketch and Lore exile-until-instant/sorcery/creature, immediate free cast ignoring type timing, creature gains haste + end-step sac)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b43"

FAMILY_CARDS = (
    "Stick Together",
    "Stitcher Geralf",
    "Stolen Goods",
    "Stolen Strategy",
    "Stoneshock Giant",
    "Storm of Souls",
    "Strago and Relm",
)

PARTY_TYPES: tuple[str, ...] = ("Cleric", "Rogue", "Warrior", "Wizard")

STITCHER_GERALF_ZOMBIE_TOKEN_TEMPLATE: dict[str, Any] = {
    "name": "Zombie",
    "characteristics": {
        "type_line": "Token Creature — Zombie",
        "colors": ["U"],
        "keywords": [],
    },
}

STRAGO_END_STEP_SACRIFICE_TEXT = "At the beginning of the end step, sacrifice this creature."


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


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _normalized_types(card: Mapping[str, Any]) -> set[str]:
    types: set[str] = set()
    for raw in card.get("types", ()):
        text = str(raw).strip().casefold()
        if text:
            types.add(text)
    for raw in card.get("subtypes", ()):
        text = str(raw).strip().casefold()
        if text:
            types.add(text)
    type_line = str(card.get("type_line", "")).strip()
    if type_line:
        for token in type_line.replace("—", " ").replace("-", " ").split():
            types.add(token.casefold())
    return types


def _is_creature_card(card: Mapping[str, Any]) -> bool:
    if "is_creature" in card:
        return bool(card["is_creature"])
    return "creature" in _normalized_types(card)


def _is_land_card(card: Mapping[str, Any]) -> bool:
    if "is_land" in card:
        return bool(card["is_land"])
    return "land" in _normalized_types(card)


# ---------------------------------------------------------------------------
# Stick Together ({3}{W}{W} Sorcery)
# ---------------------------------------------------------------------------


def creature_party_roles(creature: Mapping[str, Any]) -> tuple[str, ...]:
    """Return the party creature types a creature can satisfy (CR 700.8).

    Creatures with Changeling / ``all_creature_types=True`` satisfy all four roles.
    """
    if creature.get("all_creature_types", False) or creature.get("changeling", False):
        return PARTY_TYPES
    raw_keywords = {str(k).strip().casefold() for k in creature.get("keywords", ())}
    if "changeling" in raw_keywords:
        return PARTY_TYPES
    present = _normalized_types(creature)
    return tuple(role for role in PARTY_TYPES if role.casefold() in present)


def validate_party_choice(
    creatures: Sequence[Mapping[str, Any]],
    chosen_by_role: Mapping[str, str],
) -> tuple[bool, str | None]:
    """Validate a player's chosen party mapping ``{role: creature_id}``.

    Per CR 700.8:
    - Each role must be one of Cleric, Rogue, Warrior, Wizard.
    - A player may choose up to one creature for each role (0 to 4 total).
    - A single creature may only fill ONE role even if it has multiple party types.
    - Each chosen creature must exist among the player's creatures and have that role.
    """
    by_id = {str(c["id"]): c for c in creatures}
    used_creature_ids: set[str] = set()
    for role, cid in chosen_by_role.items():
        if role not in PARTY_TYPES:
            return False, f"invalid_party_role:{role}"
        cid_str = str(cid)
        if cid_str not in by_id:
            return False, f"creature_not_controlled:{cid_str}"
        if cid_str in used_creature_ids:
            return False, f"creature_reused_in_party:{cid_str}"
        if role not in creature_party_roles(by_id[cid_str]):
            return False, f"creature_lacks_role:{cid_str}:{role}"
        used_creature_ids.add(cid_str)
    return True, None


def resolve_stick_together(
    source_ref: str,
    seats: Sequence[str],
    active_seat: str,
    creatures_by_player: Mapping[str, Sequence[Mapping[str, Any]]],
    chooser: Callable[[str, tuple[dict[str, Any], ...]], Mapping[str, str]],
) -> dict[str, Any]:
    """Resolve Stick Together: each player chooses a party in APNAP order, then sacrifices the rest.

    All sacrifices happen simultaneously after every player has chosen their party.
    """
    order = apnap_order(seats, active_seat)
    kept_by_player: dict[str, tuple[dict[str, Any], ...]] = {}
    sacrificed_by_player: dict[str, tuple[dict[str, Any], ...]] = {}
    chosen_parties: dict[str, dict[str, str]] = {}

    # Phase 1: APNAP choices (no sacrifices occur yet).
    for seat in order:
        owned = tuple(dict(c) for c in creatures_by_player.get(seat, ()))
        choice = dict(chooser(seat, owned))
        ok, err = validate_party_choice(owned, choice)
        if not ok:
            raise ValueError(f"Illegal party choice for {seat}: {err}")
        chosen_parties[seat] = {role: str(cid) for role, cid in choice.items()}

    # Phase 2: Simultaneous sacrifice of all non-chosen creatures.
    for seat in order:
        owned = tuple(dict(c) for c in creatures_by_player.get(seat, ()))
        kept_ids = set(chosen_parties[seat].values())
        kept_by_player[seat] = tuple(c for c in owned if str(c["id"]) in kept_ids)
        sacrificed_by_player[seat] = tuple(c for c in owned if str(c["id"]) not in kept_ids)

    return {
        "source_ref": source_ref,
        "choice_order": order,
        "chosen_parties": chosen_parties,
        "kept_by_player": kept_by_player,
        "sacrificed_by_player": sacrificed_by_player,
        "simultaneous_sacrifice": True,
    }


# ---------------------------------------------------------------------------
# Stitcher Geralf ({3}{U}{U} Legendary Creature — Human Wizard)
# ---------------------------------------------------------------------------


def resolve_stitcher_geralf(
    source_ref: str,
    controller_seat: str,
    seats: Sequence[str],
    active_seat: str,
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    exile_ids: Sequence[str],
    *,
    replaced_to_exile_seats: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Stitcher Geralf's activated ability:
    ``{2}{U}, {T}: Each player mills three cards. Exile up to two creature cards
    put into graveyards this way. Create an X/X blue Zombie creature token, where
    X is the total power of the cards exiled this way.``

    Per ruling (2014-11-07): if a replacement effect (e.g. Rest in Peace /
    Leyline of the Void) exiles the milled cards instead of putting them into a
    graveyard, those cards were NOT put into graveyards this way and cannot be
    chosen for exile. In that case X can be 0, still creating a 0/0 Zombie token
    which dies to SBAs unless something boosts its toughness.
    """
    if controller_seat not in seats:
        raise ValueError(f"Unknown controller_seat {controller_seat!r}")
    if len(exile_ids) > 2:
        raise ValueError("Stitcher Geralf can exile at most two creature cards")
    if len(set(str(eid) for eid in exile_ids)) != len(exile_ids):
        raise ValueError("Duplicate card id in exile_ids")

    order = apnap_order(seats, active_seat)
    replaced_seats = set(replaced_to_exile_seats)

    new_libraries: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in libraries.get(seat, ())] for seat in seats
    }
    new_graveyards: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in graveyards.get(seat, ())] for seat in seats
    }
    replacement_exiled: list[dict[str, Any]] = []
    milled_to_graveyard: dict[str, tuple[str, dict[str, Any]]] = {}

    for seat in order:
        lib = new_libraries[seat]
        milled = lib[:3]
        del lib[:3]
        if seat in replaced_seats:
            replacement_exiled.extend(milled)
        else:
            for card in milled:
                new_graveyards[seat].append(card)
                milled_to_graveyard[str(card["id"])] = (seat, card)

    exiled_by_ability: list[dict[str, Any]] = []
    total_power = 0
    for raw_id in exile_ids:
        cid = str(raw_id)
        if cid not in milled_to_graveyard:
            raise ValueError(f"Card {cid!r} was not put into a graveyard by this mill")
        seat, card = milled_to_graveyard[cid]
        if not _is_creature_card(card):
            raise ValueError(f"Card {cid!r} is not a creature card")
        new_graveyards[seat] = [c for c in new_graveyards[seat] if str(c["id"]) != cid]
        exiled_by_ability.append(card)
        total_power += int(card.get("power", 0))

    token = {
        "name": STITCHER_GERALF_ZOMBIE_TOKEN_TEMPLATE["name"],
        "controller": controller_seat,
        "characteristics": {
            "type_line": STITCHER_GERALF_ZOMBIE_TOKEN_TEMPLATE["characteristics"]["type_line"],
            "power": str(total_power),
            "toughness": str(total_power),
            "colors": list(STITCHER_GERALF_ZOMBIE_TOKEN_TEMPLATE["characteristics"]["colors"]),
            "keywords": [],
        },
    }

    return {
        "source_ref": source_ref,
        "controller": controller_seat,
        "mill_order": order,
        "libraries": {seat: tuple(new_libraries[seat]) for seat in seats},
        "graveyards": {seat: tuple(new_graveyards[seat]) for seat in seats},
        "replacement_exiled": tuple(replacement_exiled),
        "exiled_by_ability": tuple(exiled_by_ability),
        "x_value": total_power,
        "token_created": token,
        "dies_to_sba_without_boost": total_power <= 0,
    }


# ---------------------------------------------------------------------------
# Stolen Goods ({3}{U} Sorcery)
# ---------------------------------------------------------------------------


def is_legal_stolen_goods_target(
    target_seat: str,
    caster_seat: str,
    seats: Sequence[str],
    *,
    has_hexproof: bool = False,
    has_shroud: bool = False,
) -> tuple[bool, str | None]:
    """Validate that ``target_seat`` is a legal target opponent for Stolen Goods."""
    if target_seat not in seats:
        return False, "unknown_player"
    if target_seat == caster_seat:
        return False, "target_must_be_opponent"
    if has_shroud:
        return False, "target_has_shroud"
    if has_hexproof:
        return False, "target_has_hexproof"
    return True, None


@dataclass(frozen=True, slots=True)
class StolenGoodsWindow:
    """Until-end-of-turn free-cast window created by Stolen Goods."""

    source_ref: str
    caster_seat: str
    target_opponent: str
    exiled_lands: tuple[dict[str, Any], ...]
    castable_card: dict[str, Any] | None
    cast_used: bool = False
    expired: bool = False
    expires_at: str = "end_of_turn"


def resolve_stolen_goods(
    source_ref: str,
    caster_seat: str,
    target_opponent: str,
    opponent_library: Sequence[Mapping[str, Any]],
) -> tuple[tuple[dict[str, Any], ...], StolenGoodsWindow]:
    """Exile cards from the top of ``target_opponent``'s library until a nonland card is exiled.

    Per rulings (2012-05-01):
    - If there are no nonland cards left, all cards are exiled and no castable card exists.
    - Each land card exiled this way remains exiled.
    """
    remaining = [dict(c) for c in opponent_library]
    exiled_lands: list[dict[str, Any]] = []
    castable: dict[str, Any] | None = None

    while remaining:
        top = remaining.pop(0)
        if _is_land_card(top):
            exiled_lands.append(top)
        else:
            castable = top
            break

    window = StolenGoodsWindow(
        source_ref=source_ref,
        caster_seat=caster_seat,
        target_opponent=target_opponent,
        exiled_lands=tuple(exiled_lands),
        castable_card=castable,
    )
    return tuple(remaining), window


def cast_from_stolen_goods_window(
    window: StolenGoodsWindow,
    *,
    timing_ok: bool = True,
    alternative_cost_chosen: bool = False,
    has_x_cost: bool = False,
    x_value: int | None = None,
    mandatory_additional_costs_paid: bool = True,
    optional_additional_costs_paid: bool = False,
) -> tuple[StolenGoodsWindow, bool, str | None]:
    """Attempt to cast the exiled nonland card without paying its mana cost.

    Enforces Stolen Goods rulings (2012-05-01):
    - Normal timing restrictions must be followed.
    - Alternative costs cannot be chosen.
    - ``X`` must be 0 if the spell has ``{X}`` in its mana cost.
    - Mandatory additional costs must be paid; optional additional costs are allowed.
    """
    if window.expired:
        return window, False, "window_expired"
    if window.castable_card is None:
        return window, False, "no_castable_card"
    if window.cast_used:
        return window, False, "already_cast"
    if not timing_ok:
        return window, False, "illegal_timing"
    if alternative_cost_chosen:
        return window, False, "alternative_cost_forbidden"
    if has_x_cost and (x_value is None or x_value != 0):
        return window, False, "x_must_be_zero"
    if not mandatory_additional_costs_paid:
        return window, False, "mandatory_additional_cost_unpaid"

    _ = optional_additional_costs_paid  # Allowed under free-cast rules.
    updated = StolenGoodsWindow(
        source_ref=window.source_ref,
        caster_seat=window.caster_seat,
        target_opponent=window.target_opponent,
        exiled_lands=window.exiled_lands,
        castable_card=window.castable_card,
        cast_used=True,
        expired=window.expired,
        expires_at=window.expires_at,
    )
    return updated, True, None


def expire_stolen_goods_window(window: StolenGoodsWindow) -> StolenGoodsWindow:
    """Expire the Stolen Goods cast window at end of turn; exiled cards remain exiled."""
    return StolenGoodsWindow(
        source_ref=window.source_ref,
        caster_seat=window.caster_seat,
        target_opponent=window.target_opponent,
        exiled_lands=window.exiled_lands,
        castable_card=window.castable_card,
        cast_used=window.cast_used,
        expired=True,
        expires_at=window.expires_at,
    )


# ---------------------------------------------------------------------------
# Stolen Strategy ({4}{R} Enchantment)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StolenStrategyTurnWindow:
    """Per-upkeep exile window created by Stolen Strategy."""

    source_ref: str
    controller_seat: str
    turn_number: int
    exiled_by_opponent: dict[str, dict[str, Any]]
    available_card_ids: tuple[str, ...]
    mana_as_any_color: bool = True
    expired: bool = False


def resolve_stolen_strategy_upkeep(
    source_ref: str,
    controller_seat: str,
    seats: Sequence[str],
    active_seat: str,
    step: str,
    turn_number: int,
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
) -> tuple[dict[str, tuple[dict[str, Any], ...]], StolenStrategyTurnWindow | None]:
    """Resolve Stolen Strategy's beginning-of-upkeep trigger.

    Exiles the top card of each opponent's library in APNAP order.
    """
    if active_seat != controller_seat or step.strip().casefold() != "upkeep":
        return {s: tuple(dict(c) for c in libraries.get(s, ())) for s in seats}, None

    order = apnap_order(seats, active_seat)
    new_libs: dict[str, list[dict[str, Any]]] = {
        seat: [dict(c) for c in libraries.get(seat, ())] for seat in seats
    }
    exiled_by_opp: dict[str, dict[str, Any]] = {}
    available: list[str] = []

    for seat in order:
        if seat == controller_seat:
            continue
        lib = new_libs[seat]
        if not lib:
            continue
        top = lib.pop(0)
        exiled_by_opp[seat] = top
        available.append(str(top["id"]))

    window = StolenStrategyTurnWindow(
        source_ref=source_ref,
        controller_seat=controller_seat,
        turn_number=turn_number,
        exiled_by_opponent=exiled_by_opp,
        available_card_ids=tuple(available),
    )
    return {s: tuple(new_libs[s]) for s in seats}, window


def cast_from_stolen_strategy_window(
    window: StolenStrategyTurnWindow,
    card_id: str,
    *,
    mana_value_required: int = 0,
    mana_paid_total: int = 0,
    timing_ok: bool = True,
) -> tuple[StolenStrategyTurnWindow, bool, str | None]:
    """Cast a spell from Stolen Strategy's exiled cards spending mana as any color.

    Per rulings (2018-06-08):
    - Lands cannot be cast/played.
    - Normal timing restrictions apply.
    - Casting removes the card from the window (leaves exile, cannot cast twice).
    - Uncast cards expire at end of turn and remain exiled.
    """
    if window.expired:
        return window, False, "window_expired"
    cid = str(card_id)
    if cid not in window.available_card_ids:
        return window, False, "not_in_exile_window"

    card = next(
        (c for c in window.exiled_by_opponent.values() if str(c["id"]) == cid),
        None,
    )
    if card is None:
        return window, False, "not_in_exile_window"
    if _is_land_card(card):
        return window, False, "cannot_cast_land"
    if not timing_ok:
        return window, False, "illegal_timing"
    if mana_paid_total < mana_value_required:
        return window, False, "insufficient_mana"

    remaining = tuple(x for x in window.available_card_ids if x != cid)
    updated = StolenStrategyTurnWindow(
        source_ref=window.source_ref,
        controller_seat=window.controller_seat,
        turn_number=window.turn_number,
        exiled_by_opponent=window.exiled_by_opponent,
        available_card_ids=remaining,
        mana_as_any_color=window.mana_as_any_color,
        expired=window.expired,
    )
    return updated, True, None


def expire_stolen_strategy_window(window: StolenStrategyTurnWindow) -> StolenStrategyTurnWindow:
    """Expire the Stolen Strategy cast window at end of turn; uncast cards remain exiled."""
    return StolenStrategyTurnWindow(
        source_ref=window.source_ref,
        controller_seat=window.controller_seat,
        turn_number=window.turn_number,
        exiled_by_opponent=window.exiled_by_opponent,
        available_card_ids=window.available_card_ids,
        mana_as_any_color=window.mana_as_any_color,
        expired=True,
    )


# ---------------------------------------------------------------------------
# Stoneshock Giant ({3}{R}{R} Creature — Giant, 5/4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StoneshockGiantState:
    """Persistent monstrous state for Stoneshock Giant."""

    source_ref: str
    controller_seat: str
    is_monstrous: bool = False
    plus_one_counters: int = 0
    base_power: int = 5
    base_toughness: int = 4
    on_battlefield: bool = True
    has_abilities: bool = True
    is_creature: bool = True

    @property
    def current_power(self) -> int:
        return self.base_power + self.plus_one_counters

    @property
    def current_toughness(self) -> int:
        return self.base_toughness + self.plus_one_counters


@dataclass(frozen=True, slots=True)
class NoNonflyingBlockRestriction:
    """Turn-scoped block restriction created when Stoneshock Giant becomes monstrous."""

    source_ref: str
    controller_seat: str
    turn_number: int
    active: bool = True


def resolve_stoneshock_monstrosity_3(
    state: StoneshockGiantState,
    turn_number: int,
) -> tuple[StoneshockGiantState, NoNonflyingBlockRestriction | None]:
    """Resolve ``{6}{R}{R}: Monstrosity 3`` on Stoneshock Giant.

    Per rulings (2013-09-15):
    - If not on the battlefield when resolving, nothing happens and no trigger fires.
    - If already monstrous, nothing happens and no trigger fires.
    - Otherwise puts three +1/+1 counters on it, sets monstrous=True, and triggers
      the turn-scoped block restriction.
    """
    if not state.on_battlefield or state.is_monstrous:
        return state, None

    updated = StoneshockGiantState(
        source_ref=state.source_ref,
        controller_seat=state.controller_seat,
        is_monstrous=True,
        plus_one_counters=state.plus_one_counters + 3,
        base_power=state.base_power,
        base_toughness=state.base_toughness,
        on_battlefield=state.on_battlefield,
        has_abilities=state.has_abilities,
        is_creature=state.is_creature,
    )
    restriction = NoNonflyingBlockRestriction(
        source_ref=state.source_ref,
        controller_seat=state.controller_seat,
        turn_number=turn_number,
        active=True,
    )
    return updated, restriction


def can_creature_block_under_stoneshock(
    restriction: NoNonflyingBlockRestriction,
    blocker: Mapping[str, Any],
    *,
    blocker_already_declared: bool = False,
) -> tuple[bool, str | None]:
    """Evaluate Stoneshock Giant's block restriction for ``blocker``.

    Per rulings (2013-09-15):
    - Already-declared blockers are NOT removed or undone.
    - Restriction checks current flying status dynamically (applies even to creatures
      that lost flying or entered after the ability resolved).
    - Only affects opponents' creatures.
    """
    if not restriction.active:
        return True, None
    if blocker_already_declared:
        return True, "already_declared"
    if blocker.get("controller") == restriction.controller_seat:
        return True, None
    keywords = {str(k).strip().casefold() for k in blocker.get("keywords", ())}
    if blocker.get("has_flying", False) or "flying" in keywords:
        return True, None
    return False, "cannot_block_without_flying"


# ---------------------------------------------------------------------------
# Storm of Souls ({4}{W}{W} Sorcery)
# ---------------------------------------------------------------------------


def resolve_storm_of_souls(
    source_ref: str,
    caster_seat: str,
    graveyard: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Storm of Souls:
    ``Return all creature cards from your graveyard to the battlefield. Each of
    them is a 1/1 Spirit with flying in addition to its other types. Exile Storm
    of Souls.``
    """
    returned: list[dict[str, Any]] = []
    remaining_gy: list[dict[str, Any]] = []

    for raw_card in graveyard:
        card = dict(raw_card)
        if not _is_creature_card(card):
            remaining_gy.append(card)
            continue

        subtypes = [str(s) for s in card.get("subtypes", ())]
        if all(s.casefold() != "spirit" for s in subtypes):
            subtypes.append("Spirit")
        keywords = [str(k) for k in card.get("keywords", ())]
        if all(k.casefold() != "flying" for k in keywords):
            keywords.append("Flying")

        permanent = {
            **card,
            "controller": caster_seat,
            "zone": "battlefield",
            "power": "1",
            "toughness": "1",
            "subtypes": subtypes,
            "keywords": keywords,
            "storm_of_souls_override": {
                "source_ref": source_ref,
                "base_power": 1,
                "base_toughness": 1,
                "added_subtypes": ["Spirit"],
                "added_keywords": ["Flying"],
            },
        }
        returned.append(permanent)

    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "returned_permanents": tuple(returned),
        "remaining_graveyard": tuple(remaining_gy),
        "storm_of_souls_destination": "exile",
        "exiled_source_ref": source_ref,
    }


# ---------------------------------------------------------------------------
# Strago and Relm ({2}{R} Legendary Creature — Human Wizard, 1/3)
# ---------------------------------------------------------------------------


def can_activate_strago_and_relm(
    *,
    is_active_player: bool,
    phase: str,
    stack_empty: bool,
    is_tapped: bool,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
) -> tuple[bool, str | None]:
    """Validate sorcery-speed + tap activation requirements for Strago and Relm."""
    if is_tapped:
        return False, "already_tapped"
    if has_summoning_sickness and not has_haste:
        return False, "summoning_sick"
    if not is_active_player:
        return False, "not_active_player"
    if phase.strip().casefold() not in ("main1", "main2", "precombat_main", "postcombat_main"):
        return False, "not_main_phase"
    if not stack_empty:
        return False, "stack_not_empty"
    return True, None


def is_strago_relm_hit(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is an instant, sorcery, or creature card."""
    types = _normalized_types(card)
    return bool(types & {"instant", "sorcery", "creature"}) or _is_creature_card(card)


def resolve_strago_and_relm(
    source_ref: str,
    caster_seat: str,
    target_opponent: str,
    opponent_library: Sequence[Mapping[str, Any]],
    *,
    cast_now: bool = False,
    alternative_cost_chosen: bool = False,
    has_x_cost: bool = False,
    x_value: int | None = None,
    mandatory_additional_costs_paid: bool = True,
    optional_additional_costs_paid: bool = False,
) -> dict[str, Any]:
    """Resolve Strago and Relm's ``Sketch and Lore`` activated ability.

    Per rulings (2025-06-06):
    - Exile from target opponent's library until instant, sorcery, or creature card.
    - Cast happens **immediately during resolution**; type-based timing restrictions
      are ignored, and you cannot wait to cast it later in the turn.
    - Alternative costs cannot be chosen; optional additional costs allowed;
      mandatory additional costs must be paid; ``X`` must be 0.
    - If a creature spell is cast this way, it gains haste and
      ``"At the beginning of the end step, sacrifice this creature."``
    """
    remaining = [dict(c) for c in opponent_library]
    exiled_skipped: list[dict[str, Any]] = []
    hit_card: dict[str, Any] | None = None

    while remaining:
        top = remaining.pop(0)
        if is_strago_relm_hit(top):
            hit_card = top
            break
        exiled_skipped.append(top)

    cast_succeeded = False
    cast_error: str | None = None
    creature_grant: dict[str, Any] | None = None
    remains_in_exile = hit_card is not None

    if hit_card is not None and cast_now:
        if alternative_cost_chosen:
            cast_error = "alternative_cost_forbidden"
        elif has_x_cost and (x_value is None or x_value != 0):
            cast_error = "x_must_be_zero"
        elif not mandatory_additional_costs_paid:
            cast_error = "mandatory_additional_cost_unpaid"
        else:
            _ = optional_additional_costs_paid
            cast_succeeded = True
            remains_in_exile = False
            if _is_creature_card(hit_card):
                creature_grant = {
                    "card_id": str(hit_card["id"]),
                    "controller": caster_seat,
                    "gains_haste": True,
                    "end_step_sacrifice_trigger": True,
                    "sacrifice_text": STRAGO_END_STEP_SACRIFICE_TEXT,
                    "source_ref": source_ref,
                }

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "target_opponent": target_opponent,
        "remaining_library": tuple(remaining),
        "exiled_skipped": tuple(exiled_skipped),
        "hit_card": hit_card,
        "timing_restrictions_ignored": True,
        "cast_attempted": cast_now,
        "cast_succeeded": cast_succeeded,
        "cast_error": cast_error,
        "hit_remains_in_exile": remains_in_exile,
        "creature_grant": creature_grant,
    }
