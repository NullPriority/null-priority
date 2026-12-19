"""Rules helpers for the Stage A ``sa-71`` Commander precon cards.

Cards covered by new capabilities (5 cards, 7 residual nodes):
1. Council's Judgment — Will of the council voting in turn order starting with you
   for nonland permanents you don't control (no targeting); exiles all permanents
   tied for the most votes.
2. Crackling Spellslinger — ETB intervening-if ("if you cast it"): grants storm to
   the next instant or sorcery spell you cast this turn.
3. Dead Before Sunrise — Until end of turn, outlaw creatures you control get +1/+0
   and gain "{T}: This creature deals damage equal to its power to target creature."
4. Discreet Retreat — (a) Enchanted land gains "{T}: Add two mana of any one color.
   Spend this mana only to cast outlaw spells or activate abilities of outlaw sources."
   (b) Whenever you cast your first outlaw spell each turn, draw a card and lose 1 life.
5. Dune Chanter — (a) Lands you control and land cards you own that aren't on the
   battlefield are Deserts in addition to their other types. (b) "{T}: Mill two cards.
   You gain 1 life for each land card milled this way."

Note: ``Charred Graverobber`` is already 100% exact with 0 residuals in the base
compiler and is intentionally not registered or modified here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# Capability IDs
CAP_COUNCILS_JUDGMENT = "spell.vote.will_of_the_council_exile_most_votes"
CAP_CRACKLING_SPELLSLINGER = "trigger.etb.if_cast_next_instant_sorcery_storm"
CAP_DEAD_BEFORE_SUNRISE = "spell.grant.outlaw_creatures_pump_and_tap_power_damage"
CAP_DISCREET_RETREAT_MANA = "continuous.aura.enchanted_land_two_mana_outlaw_only"
CAP_DISCREET_RETREAT_TRIGGER = "trigger.cast.first_outlaw_spell_draw_lose_life"
CAP_DUNE_CHANTER_DESERT = "continuous.type.controlled_lands_and_owned_land_cards_are_deserts"
CAP_DUNE_CHANTER_MILL = "activated.tap.mill_two_gain_life_per_land"

COUNCILS_JUDGMENT_DEPS = (
    CAP_COUNCILS_JUDGMENT,
    "zone.move.fixed_public_set",
)
CRACKLING_SPELLSLINGER_DEPS = (
    CAP_CRACKLING_SPELLSLINGER,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "trigger.keyword.storm",
    "stack.copy.additional_spell_copy",
)
DEAD_BEFORE_SUNRISE_DEPS = (
    CAP_DEAD_BEFORE_SUNRISE,
    "damage.amount.positive",
    "continuous.ability.fixed_query_keyword_grant",
)
DISCREET_RETREAT_MANA_DEPS = (
    CAP_DISCREET_RETREAT_MANA,
    "mana.activated.color_set",
)
DISCREET_RETREAT_TRIGGER_DEPS = (
    CAP_DISCREET_RETREAT_TRIGGER,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
DUNE_CHANTER_DESERT_DEPS = (
    CAP_DUNE_CHANTER_DESERT,
    "continuous.ability.fixed_query_keyword_grant",
)
DUNE_CHANTER_MILL_DEPS = (
    CAP_DUNE_CHANTER_MILL,
    "activation.library_mill.fixed_cost",
)

OUTLAW_CREATURE_TYPES: frozenset[str] = frozenset(
    {"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}
)


def is_outlaw_object(obj: Mapping[str, Any]) -> bool:
    """Return True iff ``obj`` has at least one outlaw subtype (CR 700.12).

    "Outlaw" is not itself a creature type; Assassins, Mercenaries, Pirates,
    Rogues, and Warlocks are outlaws regardless of how many of those types apply.
    """
    subtypes = {str(s) for s in obj.get("subtypes", ())}
    return bool(subtypes & OUTLAW_CREATURE_TYPES)


# ---------------------------------------------------------------------------
# 1. Council's Judgment
# ---------------------------------------------------------------------------


def resolve_councils_judgment_vote(
    *,
    controller: str,
    turn_order_players: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
    votes_by_player: Mapping[str, str],
) -> dict[str, Any]:
    """Resolve Council's Judgment (CR 207.2c, 608.2g, 701.13a).

    Candidates are nonland permanents controlled by players other than
    ``controller``. None of the candidates are targeted (protection, shroud,
    and hexproof do not prevent voting). Players vote in turn order starting
    with ``controller`` and cannot abstain if any candidate exists. If no
    candidates exist, nothing is exiled.
    """
    if not controller:
        raise ValueError("controller must be non-empty")
    players = [str(p) for p in turn_order_players]
    if str(controller) not in players:
        raise ValueError(f"controller {controller!r} must be in turn_order_players")

    start = players.index(str(controller))
    voting_order = tuple(players[start:] + players[:start])

    candidates = [
        str(p["id"])
        for p in permanents
        if str(p.get("controller")) != str(controller)
        and "land" not in {str(t).casefold() for t in p.get("types", ())}
    ]
    candidate_set = set(candidates)

    if not candidates:
        return {
            "voting_order": voting_order,
            "candidates": (),
            "votes": {},
            "tallies": {},
            "exiled_ids": (),
            "targeted": False,
        }

    recorded_votes: dict[str, str] = {}
    tallies: dict[str, int] = {}
    for player in voting_order:
        if player not in votes_by_player or votes_by_player[player] is None:
            raise ValueError(f"Player {player!r} must vote for a candidate permanent (cannot abstain)")
        choice = str(votes_by_player[player])
        if choice not in candidate_set:
            raise ValueError(
                f"Player {player!r} voted for invalid permanent {choice!r}; must be a nonland permanent not controlled by {controller!r}"
            )
        recorded_votes[player] = choice
        tallies[choice] = tallies.get(choice, 0) + 1

    max_votes = max(tallies.values()) if tallies else 0
    exiled_ids = tuple(cid for cid in candidates if tallies.get(cid, 0) == max_votes and max_votes > 0)

    return {
        "voting_order": voting_order,
        "candidates": tuple(candidates),
        "votes": recorded_votes,
        "tallies": tallies,
        "exiled_ids": exiled_ids,
        "targeted": False,
    }


# ---------------------------------------------------------------------------
# 2. Crackling Spellslinger
# ---------------------------------------------------------------------------


def resolve_crackling_spellslinger_etb(
    *,
    was_cast: bool,
    cast_from_zone: str | None = None,
) -> dict[str, Any]:
    """Evaluate Crackling Spellslinger's intervening-if ETB (CR 603.2, 603.4, 603.6a).

    Triggers if cast from any zone; does not trigger if put onto the battlefield
    without being cast.
    """
    if not was_cast:
        return {
            "triggered": False,
            "grants_storm_to_next_instant_or_sorcery": False,
            "cast_from_zone": cast_from_zone,
        }
    return {
        "triggered": True,
        "grants_storm_to_next_instant_or_sorcery": True,
        "cast_from_zone": cast_from_zone,
    }


def resolve_crackling_spellslinger_storm(
    *,
    storm_pending: bool,
    spell_types: Iterable[str],
    spells_cast_before_this_turn: int,
) -> dict[str, Any]:
    """Apply the granted storm ability to the next instant or sorcery cast (CR 702.40a, 707.10).

    Copies created by storm are put directly onto the stack (they are not cast
    and do not increment the storm count for later spells). Each copy is an
    independent spell object.
    """
    types = {str(t).casefold() for t in spell_types}
    is_instant_or_sorcery = "instant" in types or "sorcery" in types
    if not storm_pending or not is_instant_or_sorcery:
        return {
            "consumed_storm_grant": False,
            "storm_copies_created": 0,
            "copies_are_cast": False,
            "storm_pending_after": bool(storm_pending),
        }
    count = int(spells_cast_before_this_turn)
    if count < 0:
        raise ValueError("spells_cast_before_this_turn cannot be negative")
    return {
        "consumed_storm_grant": True,
        "storm_copies_created": count,
        "copies_are_cast": False,
        "storm_pending_after": False,
    }


# ---------------------------------------------------------------------------
# 3. Dead Before Sunrise
# ---------------------------------------------------------------------------


def apply_dead_before_sunrise(
    *,
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Apply Dead Before Sunrise until end of turn (CR 205.3m, 613.1f, 613.4c, 700.12).

    Only outlaw creatures currently controlled by ``controller`` on the
    battlefield get +1/+0 and gain the "{T}: deals damage equal to its power
    to target creature" activated ability.
    """
    affected_ids: list[str] = []
    updated: dict[str, dict[str, Any]] = {}
    for perm in permanents:
        entry = dict(perm)
        pid = str(entry["id"])
        types = {str(t).casefold() for t in entry.get("types", ())}
        is_controlled_outlaw_creature = (
            str(entry.get("controller")) == str(controller)
            and "creature" in types
            and is_outlaw_object(entry)
        )
        if is_controlled_outlaw_creature:
            entry["power"] = int(entry.get("power", 0)) + 1
            granted = list(entry.get("granted_abilities", ()))
            granted.append("tap_deal_power_damage_to_target_creature")
            entry["granted_abilities"] = tuple(granted)
            affected_ids.append(pid)
        updated[pid] = entry
    return {
        "affected_ids": tuple(affected_ids),
        "updated_permanents": updated,
        "duration": "until_end_of_turn",
    }


def resolve_dead_before_sunrise_ping(
    *,
    source_on_battlefield: bool,
    current_power: int,
    last_known_power: int | None = None,
    target_creature_id: str,
) -> dict[str, Any]:
    """Resolve the granted tap damage ability using LKI if source left (CR 120.3a, 608.2h)."""
    if not target_creature_id:
        raise ValueError("target_creature_id must be non-empty")
    if source_on_battlefield:
        damage = max(0, int(current_power))
        used_lki = False
    else:
        if last_known_power is None:
            raise ValueError("last_known_power is required when source has left the battlefield")
        damage = max(0, int(last_known_power))
        used_lki = True
    return {
        "target_creature_id": str(target_creature_id),
        "damage": damage,
        "used_last_known_information": used_lki,
    }


# ---------------------------------------------------------------------------
# 4. Discreet Retreat
# ---------------------------------------------------------------------------


def can_spend_discreet_retreat_mana(
    *,
    action_kind: str,
    target_object: Mapping[str, Any],
) -> bool:
    """Return True iff Discreet Retreat's restricted mana may be spent here (CR 106.6, 700.12a).

    May be spent only to cast outlaw spells or activate abilities of outlaw
    sources (including outlaw cards in hand, graveyard, or battlefield).
    """
    kind = str(action_kind).casefold()
    if kind not in {"cast_spell", "activate_ability"}:
        return False
    return is_outlaw_object(target_object)


def resolve_discreet_retreat_trigger(
    *,
    is_controller: bool,
    spell_obj: Mapping[str, Any],
    outlaw_spells_cast_this_turn: int,
) -> dict[str, Any]:
    """Evaluate Discreet Retreat's first-outlaw-spell cast trigger (CR 119.3, 121.1, 603.2)."""
    if not is_controller or not is_outlaw_object(spell_obj):
        return {
            "triggered": False,
            "cards_drawn": 0,
            "life_lost": 0,
        }
    if int(outlaw_spells_cast_this_turn) != 1:
        return {
            "triggered": False,
            "cards_drawn": 0,
            "life_lost": 0,
        }
    return {
        "triggered": True,
        "cards_drawn": 1,
        "life_lost": 1,
    }


# ---------------------------------------------------------------------------
# 5. Dune Chanter
# ---------------------------------------------------------------------------


def apply_dune_chanter_desert_layer(
    *,
    controller: str,
    objects: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Add the Desert subtype without removing other types (CR 205.3i, 305.7, 613.1d).

    Applies to lands ``controller`` controls on the battlefield and land cards
    ``controller`` owns in any zone other than the battlefield.
    """
    desert_ids: list[str] = []
    updated: dict[str, dict[str, Any]] = {}
    for obj in objects:
        entry = dict(obj)
        oid = str(entry["id"])
        zone = str(entry.get("zone", "battlefield")).casefold()
        types = {str(t).casefold() for t in entry.get("types", ())}
        is_land = "land" in types
        applies = is_land and (
            (zone == "battlefield" and str(entry.get("controller")) == str(controller))
            or (zone != "battlefield" and str(entry.get("owner")) == str(controller))
        )
        if applies:
            subtypes = list(entry.get("subtypes", ()))
            if "Desert" not in subtypes:
                subtypes.append("Desert")
            entry["subtypes"] = tuple(subtypes)
            desert_ids.append(oid)
        updated[oid] = entry
    return {
        "desert_ids": tuple(desert_ids),
        "updated_objects": updated,
    }


def resolve_dune_chanter_mill(
    *,
    library_top_first: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Dune Chanter's "{T}: Mill two cards. Gain 1 life per land milled." (CR 119.3, 602.2, 701.17a)."""
    milled = [dict(c) for c in library_top_first[:2]]
    remaining = [dict(c) for c in library_top_first[2:]]
    lands_milled = sum(
        1 for c in milled if "land" in {str(t).casefold() for t in c.get("types", ())}
    )
    return {
        "milled_ids": tuple(str(c["id"]) for c in milled),
        "remaining_library": tuple(remaining),
        "lands_milled": lands_milled,
        "life_gained": lands_milled,
    }


__all__ = [
    "CAP_COUNCILS_JUDGMENT",
    "CAP_CRACKLING_SPELLSLINGER",
    "CAP_DEAD_BEFORE_SUNRISE",
    "CAP_DISCREET_RETREAT_MANA",
    "CAP_DISCREET_RETREAT_TRIGGER",
    "CAP_DUNE_CHANTER_DESERT",
    "CAP_DUNE_CHANTER_MILL",
    "COUNCILS_JUDGMENT_DEPS",
    "CRACKLING_SPELLSLINGER_DEPS",
    "DEAD_BEFORE_SUNRISE_DEPS",
    "DISCREET_RETREAT_MANA_DEPS",
    "DISCREET_RETREAT_TRIGGER_DEPS",
    "DUNE_CHANTER_DESERT_DEPS",
    "DUNE_CHANTER_MILL_DEPS",
    "OUTLAW_CREATURE_TYPES",
    "apply_dead_before_sunrise",
    "apply_dune_chanter_desert_layer",
    "can_spend_discreet_retreat_mana",
    "is_outlaw_object",
    "resolve_councils_judgment_vote",
    "resolve_crackling_spellslinger_etb",
    "resolve_crackling_spellslinger_storm",
    "resolve_dead_before_sunrise_ping",
    "resolve_discreet_retreat_trigger",
    "resolve_dune_chanter_mill",
]
