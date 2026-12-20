"""Semantic runtime handlers for Searing Blaze (1 damage to target player or
planeswalker and 1 damage to target creature that player or that planeswalker's
controller controls; Landfall — 3 damage to each instead if a land entered
under your control this turn) and Stone Giant ({T}: target creature you
control with toughness less than this creature's power gains flying until end
of turn; destroy it at the beginning of the next end step).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SEARING_BLAZE_NAME = "Searing Blaze"
SEARING_BLAZE_ORACLE_ID = "74b08a70-b0bb-4340-98a0-b1d5b7c9d2cc"
SEARING_BLAZE_TEMPLATE_ID = "searing-blaze-landfall-burn-v1"
SEARING_BLAZE_OP = "searing_blaze_landfall_burn"
SEARING_BLAZE_HANDLER_ID = "choice.landfall_burn.searing_blaze.v1"
SEARING_BLAZE_CAPABILITY = "spell.landfall_burn_player_or_planeswalker_and_creature"
SEARING_BLAZE_EVENT = "landfall_burn.searing_blaze.resolved"
SEARING_BLAZE_STATS_KEY = "searing_blaze_records"
SEARING_BLAZE_LAND_ENTERED_KEY = "lands_entered_this_turn"
SEARING_BLAZE_BASE_DAMAGE = 1
SEARING_BLAZE_LANDFALL_DAMAGE = 3

STONE_GIANT_NAME = "Stone Giant"
STONE_GIANT_ORACLE_ID = "0b8e3f9b-a4da-49a3-8545-ce7a265e5856"
STONE_GIANT_TEMPLATE_ID = "stone-giant-fling-smaller-ally-v1"
STONE_GIANT_OP = "stone_giant_fling_smaller_ally"
STONE_GIANT_DELAYED_OP = "stone_giant_delayed_destroy"
STONE_GIANT_HANDLER_ID = "choice.fling_smaller_ally.stone_giant.v1"
STONE_GIANT_DELAYED_HANDLER_ID = "choice.fling_smaller_ally.stone_giant_delayed.v1"
STONE_GIANT_CAPABILITY = "activation.tap_fling_smaller_ally_flying_destroy_end_step"
STONE_GIANT_EVENT = "fling_smaller_ally.stone_giant.resolved"
STONE_GIANT_DELAYED_EVENT = "fling_smaller_ally.stone_giant.delayed_destroy"
STONE_GIANT_STATS_KEY = "stone_giant_records"
STONE_GIANT_FLYING_KEY = "stone_giant_flying_eot"
STONE_GIANT_DELAYED_KEY = "stone_giant_delayed_destroys"

LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS: frozenset[str] = frozenset(
    {
        SEARING_BLAZE_OP,
        STONE_GIANT_OP,
        STONE_GIANT_DELAYED_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SearingBlazeIntent:
    """Intent for Searing Blaze: deals 1 damage (or 3 with landfall) to target
    player or planeswalker and target creature controlled by that player or
    that planeswalker's controller.
    """

    controller: str
    source_ref: str
    primary_target_ref: str = ""
    primary_target_kind: str = ""  # "player" | "planeswalker" | ""
    primary_controller_seat: str = ""
    creature_target_ref: str = ""
    had_both_targets: bool = True
    primary_illegal: bool = False
    creature_illegal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class StoneGiantIntent:
    """Intent for Stone Giant's activated ability: target creature you control
    with toughness less than this creature's power gains flying until end of
    turn and is scheduled to be destroyed at the beginning of the next end step.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None
    activated_during_end_step: bool = False


@dataclass(frozen=True)
class StoneGiantDelayedDestroyIntent:
    """Intent for Stone Giant's delayed triggered ability: destroys the
    targeted permanent on the battlefield at the beginning of the scheduled
    end step regardless of its current card types, controller, or toughness.
    """

    controller: str
    source_ref: str
    target_ref: str
    trigger_turn_sequence: int | None = None


LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_INTENT_TYPES: tuple[type[Any], ...] = (
    SearingBlazeIntent,
    StoneGiantIntent,
    StoneGiantDelayedDestroyIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, state, targeting, and turn helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    if not seat:
        return None
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _iter_player_seats(host_or_query: Any) -> list[str]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return [str(seat) for seat in players.keys()]
    return []


def _current_turn_sequence(host_or_query: Any, override: int | None = None) -> int:
    if isinstance(override, int) and not isinstance(override, bool):
        return override
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return 0


def _is_end_step(host_or_query: Any) -> bool:
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    step = str(getattr(state, "step", "") or "").casefold()
    phase = str(getattr(state, "phase", "") or "").casefold()
    return step in {"end_step", "end", "beginning_of_end_step", "cleanup"} or phase in {
        "end_step",
        "ending",
        "end",
    }


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        eff = getattr(host_or_query, "_effective_card_data", None)
        if callable(eff):
            try:
                eff_data = eff(card)
                if isinstance(eff_data, Mapping):
                    type_line = str(eff_data.get("type_line") or "")
            except Exception:
                pass
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and str(getattr(card, "zone", "") or "") == "battlefield"
        and not _is_phased_out(card)
    )


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        raw_kws = getattr(rec, "keywords", None) or ()
        for k in raw_kws:
            if k:
                kws.add(str(k).casefold())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("keywords", "temp_keywords", "granted_keywords"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    if k:
                        kws.add(str(k).casefold())
        for flag in ("hexproof", "shroud", "indestructible", "flying"):
            if ann.get(flag):
                kws.add(flag)
    return kws


def _is_card_targetable_by(host_or_query: Any, card: Any, controller: str) -> bool:
    if not _is_on_battlefield(card):
        return False
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and _card_controller(card) != controller:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("untargetable"):
        return False
    return True


def _is_player_in_game(host_or_query: Any, seat: str) -> bool:
    pstate = _player_state(host_or_query, seat)
    if pstate is None:
        return False
    if bool(getattr(pstate, "eliminated", False)) or bool(getattr(pstate, "lost", False)):
        return False
    return True


def _is_player_targetable_by(host_or_query: Any, seat: str, controller: str) -> bool:
    if not _is_player_in_game(host_or_query, seat):
        return False
    pstate = _player_state(host_or_query, seat)
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        if stats.get("shroud"):
            return False
        if stats.get("hexproof") and seat != controller:
            return False
    return True


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_planeswalker_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "planeswalker" in types


def _parse_optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.lstrip("+-").isdigit():
            try:
                return int(text)
            except ValueError:
                return None
    return None


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    if isinstance(ann, Mapping):
        copied = dict(ann)
        setattr(card, "annotations", copied)
        return copied
    new_ann: dict[str, Any] = {}
    setattr(card, "annotations", new_ann)
    return new_ann


def _effective_pt(host_or_query: Any, card: Any) -> tuple[int, int]:
    """Compute effective (power, toughness) considering base stats, counters,
    and temporary/annotation modifiers.
    """
    base_p: int | None = None
    base_t: int | None = None

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if "power_override" in ann:
            base_p = _parse_optional_int(ann.get("power_override"))
        if "toughness_override" in ann:
            base_t = _parse_optional_int(ann.get("toughness_override"))
        if base_p is None and "power" in ann:
            base_p = _parse_optional_int(ann.get("power"))
        if base_t is None and "toughness" in ann:
            base_t = _parse_optional_int(ann.get("toughness"))

    if base_p is None or base_t is None:
        eff = getattr(host_or_query, "_effective_card_data", None)
        if callable(eff):
            try:
                eff_data = eff(card)
                if isinstance(eff_data, Mapping):
                    if base_p is None:
                        base_p = _parse_optional_int(eff_data.get("power"))
                    if base_t is None:
                        base_t = _parse_optional_int(eff_data.get("toughness"))
            except Exception:
                pass

    rec = _card_record_for(host_or_query, card)
    if base_p is None and rec is not None:
        base_p = _parse_optional_int(getattr(rec, "power", None))
    if base_t is None and rec is not None:
        base_t = _parse_optional_int(getattr(rec, "toughness", None))

    power = base_p if base_p is not None else 0
    toughness = base_t if base_t is not None else 0

    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = _parse_optional_int(counters.get("+1/+1")) or 0
        minus = _parse_optional_int(counters.get("-1/-1")) or 0
        power += plus - minus
        toughness += plus - minus

    if isinstance(ann, Mapping):
        power += _parse_optional_int(ann.get("temp_power_mod")) or 0
        toughness += _parse_optional_int(ann.get("temp_toughness_mod")) or 0
        mods = ann.get("temp_pt_mods")
        if isinstance(mods, (list, tuple)):
            for mod in mods:
                if isinstance(mod, Mapping):
                    power += _parse_optional_int(mod.get("power")) or 0
                    toughness += _parse_optional_int(mod.get("toughness")) or 0

    return power, toughness


def effective_power(host_or_query: Any, card: Any) -> int:
    return _effective_pt(host_or_query, card)[0]


def effective_toughness(host_or_query: Any, card: Any) -> int:
    return _effective_pt(host_or_query, card)[1]


def _move_permanent_to_graveyard(sink: Any, card: Any) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")
    if state is not None and oid:
        _remove_from_all_zones(state, oid)
    owner = _card_owner(card) or _card_controller(card)
    card.zone = "graveyard"
    if state is not None and owner:
        players = getattr(state, "players", None)
        if isinstance(players, Mapping):
            pstate = players.get(owner)
            zones = getattr(pstate, "zones", None) if pstate is not None else None
            if isinstance(zones, Mapping):
                gy = zones.get("graveyard")
                if isinstance(gy, list) and oid and oid not in gy:
                    gy.append(oid)


def _destroy_permanent(sink: Any, card: Any) -> str:
    """Destroy a permanent on the battlefield respecting indestructible and
    regeneration shields. Returns one of: 'destroyed', 'indestructible',
    'regenerated', 'not_on_battlefield'.
    """
    if not _is_on_battlefield(card):
        return "not_on_battlefield"
    kws = _card_keywords(sink, card)
    if "indestructible" in kws:
        return "indestructible"
    ann = _ensure_card_annotations(card)
    shields = _parse_optional_int(ann.get("regeneration_shields")) or 0
    if shields > 0:
        ann["regeneration_shields"] = shields - 1
        card.tapped = True
        card.marked_damage = 0
        return "regenerated"
    _move_permanent_to_graveyard(sink, card)
    return "destroyed"


# ---------------------------------------------------------------------------
# Searing Blaze helpers
# ---------------------------------------------------------------------------


def record_land_entered_this_turn(
    sink: Any,
    seat: str,
    *,
    turn_sequence: int | None = None,
    land_ref: str = "",
) -> dict[str, Any]:
    """Record that a land entered the battlefield under `seat`'s control on
    `turn_sequence`. Persists even if that land later leaves the battlefield,
    changes control, or ceases to be a land (Scryfall ruling 2024-11-08).
    """
    pstate = _player_state(sink, seat)
    turn_seq = _current_turn_sequence(sink, turn_sequence)
    entry = {
        "seat": seat,
        "turn_sequence": turn_seq,
        "land_ref": str(land_ref or ""),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, SEARING_BLAZE_LAND_ENTERED_KEY).append(entry)
    return entry


def player_had_land_enter_this_turn(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff `seat` had at least one land enter the battlefield under
    their control during `turn_sequence`. Checked at resolution, never cast.
    """
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    pstate = _player_state(host_or_query, seat)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            entries = stats.get(SEARING_BLAZE_LAND_ENTERED_KEY)
            if isinstance(entries, (list, tuple)):
                for entry in entries:
                    if isinstance(entry, Mapping):
                        et = _parse_optional_int(entry.get("turn_sequence"))
                        if et is None or et == turn_seq:
                            return True
                    elif isinstance(entry, int) and not isinstance(entry, bool):
                        if entry == turn_seq:
                            return True
            if stats.get("land_entered_this_turn"):
                recorded_turn = _parse_optional_int(stats.get("land_entered_turn_sequence"))
                if recorded_turn is None or recorded_turn == turn_seq:
                    return True
    state = _resolve_state(host_or_query)
    if state is not None:
        anns = getattr(state, "annotations", None)
        if isinstance(anns, (list, tuple)):
            for ann in anns:
                if not isinstance(ann, Mapping):
                    continue
                if ann.get("kind") == "land_entered_battlefield" and str(ann.get("seat") or "") == seat:
                    at = _parse_optional_int(ann.get("turn_sequence"))
                    if at is None or at == turn_seq:
                        return True
    return False


def legal_primary_targets_for_searing_blaze(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return legal primary targets (player seat IDs or planeswalker refs) for
    Searing Blaze.
    """
    targets: list[str] = []
    for seat in _iter_player_seats(host_or_query):
        if _is_player_targetable_by(host_or_query, seat, controller):
            targets.append(seat)
    for card in _iter_state_cards(host_or_query):
        if _is_planeswalker_on_battlefield(host_or_query, card) and _is_card_targetable_by(
            host_or_query, card, controller
        ):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref:
                targets.append(ref)
    return tuple(targets)


def primary_target_kind_and_controller(
    host_or_query: Any,
    primary_target_ref: str,
    fallback_controller: str = "",
) -> tuple[str, str]:
    """Return (kind, controller_seat) for a Searing Blaze primary target."""
    if not primary_target_ref:
        return "", fallback_controller
    if _player_state(host_or_query, primary_target_ref) is not None:
        return "player", primary_target_ref
    card = _card_by_ref(host_or_query, primary_target_ref)
    if card is not None and _is_planeswalker_on_battlefield(host_or_query, card):
        return "planeswalker", _card_controller(card) or fallback_controller
    return "", fallback_controller


def legal_creature_targets_for_primary(
    host_or_query: Any,
    controller: str,
    primary_target_ref: str,
    *,
    fallback_primary_controller: str = "",
) -> tuple[str, ...]:
    """Return legal creature target refs controlled by the primary target
    player or the primary target planeswalker's controller.
    """
    _kind, owner_seat = primary_target_kind_and_controller(
        host_or_query,
        primary_target_ref,
        fallback_controller=fallback_primary_controller,
    )
    if not owner_seat:
        return ()
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if (
            _is_creature_on_battlefield(host_or_query, card)
            and _card_controller(card) == owner_seat
            and _is_card_targetable_by(host_or_query, card, controller)
        ):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def can_cast_searing_blaze(host_or_query: Any, controller: str) -> bool:
    """Return True iff Searing Blaze can legally be cast (at least one legal
    primary target that has at least one legal creature target under that
    player's or planeswalker's controller's control).
    """
    for primary_ref in legal_primary_targets_for_searing_blaze(host_or_query, controller):
        if legal_creature_targets_for_primary(host_or_query, controller, primary_ref):
            return True
    return False


def _deal_damage_to_player(sink: Any, seat: str, amount: int) -> int:
    pstate = _player_state(sink, seat)
    if pstate is None or amount <= 0:
        return 0
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        if stats.get("damage_prevention_all"):
            return 0
        if stats.get("cant_lose_life"):
            return 0
    cur_life = getattr(pstate, "life", 0)
    if isinstance(cur_life, int) and not isinstance(cur_life, bool):
        pstate.life = cur_life - amount
    return amount


def _deal_damage_to_planeswalker(card: Any, amount: int) -> int:
    if card is None or amount <= 0:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        cur = _parse_optional_int(counters.get("loyalty")) or 0
        dealt = amount
        counters["loyalty"] = max(0, cur - amount)
        return dealt
    new_counters = dict(counters) if isinstance(counters, Mapping) else {}
    cur = _parse_optional_int(new_counters.get("loyalty")) or 0
    new_counters["loyalty"] = max(0, cur - amount)
    setattr(card, "counters", new_counters)
    return amount


def _deal_damage_to_creature(card: Any, amount: int) -> int:
    if card is None or amount <= 0:
        return 0
    cur = _parse_optional_int(getattr(card, "marked_damage", 0)) or 0
    setattr(card, "marked_damage", cur + amount)
    return amount


def _is_primary_target_still_legal(
    sink: Any,
    controller: str,
    primary_target_ref: str,
    primary_target_kind: str,
) -> tuple[bool, str, str]:
    """Recheck primary target legality at resolution.
    Returns (is_legal, kind, controller_seat).
    """
    if not primary_target_ref:
        return False, "", ""
    if primary_target_kind == "player" or _player_state(sink, primary_target_ref) is not None:
        return (
            _is_player_targetable_by(sink, primary_target_ref, controller),
            "player",
            primary_target_ref,
        )
    card = _card_by_ref(sink, primary_target_ref)
    if card is not None and _is_planeswalker_on_battlefield(sink, card):
        return (
            _is_card_targetable_by(sink, card, controller),
            "planeswalker",
            _card_controller(card),
        )
    return False, "planeswalker", ""


def _execute_searing_blaze_intent(sink: Any, intent: SearingBlazeIntent) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    pstate = _player_state(sink, intent.controller)

    if not intent.had_both_targets:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
            "fizzled": True,
            "reason": "missing_required_targets",
            "landfall": False,
            "damage_amount": 0,
            "primary_target_ref": intent.primary_target_ref,
            "primary_damage_dealt": 0,
            "creature_target_ref": intent.creature_target_ref,
            "creature_damage_dealt": 0,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, SEARING_BLAZE_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            SEARING_BLAZE_EVENT,
            f"{SEARING_BLAZE_NAME} fizzled (missing required targets)",
            record,
        )
        return record

    primary_legal, resolved_kind, resolved_owner = _is_primary_target_still_legal(
        sink,
        intent.controller,
        intent.primary_target_ref,
        intent.primary_target_kind,
    )
    if intent.primary_illegal:
        primary_legal = False

    effective_owner = resolved_owner or intent.primary_controller_seat
    creature_card = _card_by_ref(sink, intent.creature_target_ref) if intent.creature_target_ref else None
    creature_legal = (
        not intent.creature_illegal
        and creature_card is not None
        and _is_creature_on_battlefield(sink, creature_card)
        and _is_card_targetable_by(sink, creature_card, intent.controller)
        and (not effective_owner or _card_controller(creature_card) == effective_owner)
    )

    if not primary_legal and not creature_legal:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
            "fizzled": True,
            "reason": "all_targets_illegal",
            "landfall": False,
            "damage_amount": 0,
            "primary_target_ref": intent.primary_target_ref,
            "primary_target_kind": resolved_kind or intent.primary_target_kind,
            "primary_damage_dealt": 0,
            "creature_target_ref": intent.creature_target_ref,
            "creature_damage_dealt": 0,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, SEARING_BLAZE_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            SEARING_BLAZE_EVENT,
            f"{SEARING_BLAZE_NAME} fizzled (all targets illegal)",
            record,
        )
        return record

    # Landfall checked strictly at resolution (Scryfall ruling 2024-11-08).
    # Replaces normal 1 damage with 3 damage; multiple lands give no extra bonus.
    has_landfall = player_had_land_enter_this_turn(sink, intent.controller, turn_seq)
    amount = SEARING_BLAZE_LANDFALL_DAMAGE if has_landfall else SEARING_BLAZE_BASE_DAMAGE

    primary_damage = 0
    if primary_legal:
        if resolved_kind == "player":
            primary_damage = _deal_damage_to_player(sink, intent.primary_target_ref, amount)
        elif resolved_kind == "planeswalker":
            pw_card = _card_by_ref(sink, intent.primary_target_ref)
            primary_damage = _deal_damage_to_planeswalker(pw_card, amount)

    creature_damage = 0
    if creature_legal and creature_card is not None:
        creature_damage = _deal_damage_to_creature(creature_card, amount)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "fizzled": False,
        "landfall": has_landfall,
        "damage_amount": amount,
        "primary_target_ref": intent.primary_target_ref,
        "primary_target_kind": resolved_kind or intent.primary_target_kind,
        "primary_legal": primary_legal,
        "primary_damage_dealt": primary_damage,
        "creature_target_ref": intent.creature_target_ref,
        "creature_legal": creature_legal,
        "creature_damage_dealt": creature_damage,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, SEARING_BLAZE_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        SEARING_BLAZE_EVENT,
        f"{SEARING_BLAZE_NAME} dealt {amount} damage (landfall={has_landfall})",
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Stone Giant helpers
# ---------------------------------------------------------------------------


def legal_stone_giant_targets(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> tuple[str, ...]:
    """Return legal target creature refs controlled by `controller` whose
    effective toughness is strictly less than Stone Giant's effective power.
    May include Stone Giant itself if its toughness < its power (ruling 2008-08-01).
    """
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    if source_card is None or not _is_on_battlefield(source_card):
        return ()
    giant_power = effective_power(host_or_query, source_card)
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if (
            _is_creature_on_battlefield(host_or_query, card)
            and _card_controller(card) == controller
            and _is_card_targetable_by(host_or_query, card, controller)
            and effective_toughness(host_or_query, card) < giant_power
        ):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def is_legal_stone_giant_target(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    target_ref: str,
) -> bool:
    return bool(target_ref) and target_ref in legal_stone_giant_targets(
        host_or_query, controller, source_ref
    )


def stone_giant_target_has_flying_this_turn(
    host_or_query: Any,
    target_ref: str,
    turn_sequence: int | None = None,
) -> bool:
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    for seat in _iter_player_seats(host_or_query):
        pstate = _player_state(host_or_query, seat)
        stats = getattr(pstate, "stats", None) if pstate is not None else None
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(STONE_GIANT_FLYING_KEY)
        if not isinstance(entries, (list, tuple)):
            continue
        for entry in entries:
            if isinstance(entry, Mapping):
                if (
                    str(entry.get("target_ref") or "") == target_ref
                    and _parse_optional_int(entry.get("turn_sequence")) == turn_seq
                ):
                    return True
    return False


def stone_giant_flying_evasion_applies(
    host_or_query: Any,
    target_ref: str,
    *,
    already_blocked: bool = False,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff flying granted by Stone Giant provides evasion during
    declare blockers. Once a creature has become blocked, granting it flying
    does not change its blocked status (Scryfall ruling 2009-10-01).
    """
    if already_blocked:
        return False
    return stone_giant_target_has_flying_this_turn(host_or_query, target_ref, turn_sequence)


def _execute_stone_giant_intent(sink: Any, intent: StoneGiantIntent) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    pstate = _player_state(sink, intent.controller)
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if source_card is not None and not getattr(source_card, "tapped", False):
        source_card.tapped = True

    legal = (
        intent.had_target
        and not intent.target_illegal
        and bool(intent.target_ref)
        and is_legal_stone_giant_target(sink, intent.controller, intent.source_ref, intent.target_ref)
    )
    if not legal:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "turn_sequence": turn_seq,
            "fizzled": True,
            "flying_granted": False,
            "delayed_destroy_turn": None,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, STONE_GIANT_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            STONE_GIANT_EVENT,
            f"{STONE_GIANT_NAME} ability fizzled (illegal target)",
            record,
        )
        return record

    target_card = _card_by_ref(sink, intent.target_ref)
    if target_card is not None:
        ann = _ensure_card_annotations(target_card)
        tkws = ann.get("temp_keywords")
        if isinstance(tkws, list):
            if "flying" not in tkws:
                tkws.append("flying")
        else:
            ann["temp_keywords"] = ["flying"]

    during_end_step = intent.activated_during_end_step or _is_end_step(sink)
    delayed_turn = turn_seq + 1 if during_end_step else turn_seq

    if pstate is not None:
        _ensure_stats_list(pstate, STONE_GIANT_FLYING_KEY).append(
            {
                "controller": intent.controller,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "turn_sequence": turn_seq,
            }
        )
        _ensure_stats_list(pstate, STONE_GIANT_DELAYED_KEY).append(
            {
                "controller": intent.controller,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "scheduled_turn_sequence": delayed_turn,
                "resolved": False,
            }
        )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": turn_seq,
        "fizzled": False,
        "flying_granted": True,
        "activated_during_end_step": during_end_step,
        "delayed_destroy_turn": delayed_turn,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STONE_GIANT_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        STONE_GIANT_EVENT,
        f"{STONE_GIANT_NAME} granted flying to {intent.target_ref} (destroy on turn {delayed_turn} end step)",
        record,
    )
    return record


def _execute_stone_giant_delayed_destroy_intent(
    sink: Any,
    intent: StoneGiantDelayedDestroyIntent,
) -> dict[str, Any]:
    """Destroy the targeted permanent regardless of whether it is still a
    creature, still controlled by `intent.controller`, or still has toughness
    less than Stone Giant's power (Scryfall ruling 2009-10-01).
    """
    turn_seq = _current_turn_sequence(sink, intent.trigger_turn_sequence)
    pstate = _player_state(sink, intent.controller)
    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    outcome = _destroy_permanent(sink, target_card) if target_card is not None else "not_on_battlefield"

    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            pending = stats.get(STONE_GIANT_DELAYED_KEY)
            if isinstance(pending, list):
                for entry in pending:
                    if (
                        isinstance(entry, dict)
                        and not entry.get("resolved")
                        and str(entry.get("target_ref") or "") == intent.target_ref
                        and (
                            intent.trigger_turn_sequence is None
                            or _parse_optional_int(entry.get("scheduled_turn_sequence"))
                            == intent.trigger_turn_sequence
                        )
                    ):
                        entry["resolved"] = True
                        break

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": turn_seq,
        "outcome": outcome,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STONE_GIANT_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        STONE_GIANT_DELAYED_EVENT,
        f"{STONE_GIANT_NAME} delayed destroy on {intent.target_ref}: {outcome}",
        record,
    )
    return record


def resolve_pending_stone_giant_delayed_destroys(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Trigger and resolve all pending Stone Giant delayed destroys scheduled
    for `turn_sequence` (or earlier if unresolved).
    """
    turn_seq = _current_turn_sequence(sink, turn_sequence)
    to_resolve: list[StoneGiantDelayedDestroyIntent] = []
    for seat in _iter_player_seats(sink):
        pstate = _player_state(sink, seat)
        stats = getattr(pstate, "stats", None) if pstate is not None else None
        if not isinstance(stats, Mapping):
            continue
        pending = stats.get(STONE_GIANT_DELAYED_KEY)
        if not isinstance(pending, list):
            continue
        for entry in pending:
            if not isinstance(entry, Mapping) or entry.get("resolved"):
                continue
            sched = _parse_optional_int(entry.get("scheduled_turn_sequence"))
            if sched is None or sched <= turn_seq:
                to_resolve.append(
                    StoneGiantDelayedDestroyIntent(
                        controller=str(entry.get("controller") or seat),
                        source_ref=str(entry.get("source_ref") or ""),
                        target_ref=str(entry.get("target_ref") or ""),
                        trigger_turn_sequence=sched,
                    )
                )
    return [_execute_stone_giant_delayed_destroy_intent(sink, intent) for intent in to_resolve]


# ---------------------------------------------------------------------------
# Unified dispatcher and effect binder
# ---------------------------------------------------------------------------


def execute_landfall_player_creature_burn_and_fling_smaller_ally_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any] | None:
    if isinstance(intent, SearingBlazeIntent):
        return _execute_searing_blaze_intent(sink, intent)
    if isinstance(intent, StoneGiantIntent):
        return _execute_stone_giant_intent(sink, intent)
    if isinstance(intent, StoneGiantDelayedDestroyIntent):
        return _execute_stone_giant_delayed_destroy_intent(sink, intent)
    return None


def bind_landfall_player_creature_burn_and_fling_smaller_ally_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    item_ctx = getattr(item, "context", None)

    if op == SEARING_BLAZE_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "primary_target_ref",
                "primary_target_kind",
                "primary_controller_seat",
                "creature_target_ref",
                "had_both_targets",
                "primary_illegal",
                "creature_illegal",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        item_targets = getattr(item, "targets", None) or ()
        if "primary_target_ref" not in bound and len(item_targets) >= 1:
            bound["primary_target_ref"] = str(item_targets[0])
        if "creature_target_ref" not in bound and len(item_targets) >= 2:
            bound["creature_target_ref"] = str(item_targets[1])
        if bound.get("primary_target_ref") and not bound.get("primary_target_kind"):
            kind, owner = primary_target_kind_and_controller(
                host, str(bound["primary_target_ref"])
            )
            if kind:
                bound["primary_target_kind"] = kind
            if owner and not bound.get("primary_controller_seat"):
                bound["primary_controller_seat"] = owner
    elif op == STONE_GIANT_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_ref",
                "had_target",
                "target_illegal",
                "turn_sequence",
                "activated_during_end_step",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == STONE_GIANT_DELAYED_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "trigger_turn_sequence"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_INTENT_TYPES",
    "LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS",
    "SEARING_BLAZE_BASE_DAMAGE",
    "SEARING_BLAZE_CAPABILITY",
    "SEARING_BLAZE_EVENT",
    "SEARING_BLAZE_HANDLER_ID",
    "SEARING_BLAZE_LANDFALL_DAMAGE",
    "SEARING_BLAZE_LAND_ENTERED_KEY",
    "SEARING_BLAZE_NAME",
    "SEARING_BLAZE_OP",
    "SEARING_BLAZE_ORACLE_ID",
    "SEARING_BLAZE_STATS_KEY",
    "SEARING_BLAZE_TEMPLATE_ID",
    "STONE_GIANT_CAPABILITY",
    "STONE_GIANT_DELAYED_EVENT",
    "STONE_GIANT_DELAYED_HANDLER_ID",
    "STONE_GIANT_DELAYED_KEY",
    "STONE_GIANT_DELAYED_OP",
    "STONE_GIANT_EVENT",
    "STONE_GIANT_FLYING_KEY",
    "STONE_GIANT_HANDLER_ID",
    "STONE_GIANT_NAME",
    "STONE_GIANT_OP",
    "STONE_GIANT_ORACLE_ID",
    "STONE_GIANT_STATS_KEY",
    "STONE_GIANT_TEMPLATE_ID",
    "SearingBlazeIntent",
    "StoneGiantDelayedDestroyIntent",
    "StoneGiantIntent",
    "bind_landfall_player_creature_burn_and_fling_smaller_ally_effect",
    "can_cast_searing_blaze",
    "effective_power",
    "effective_toughness",
    "execute_landfall_player_creature_burn_and_fling_smaller_ally_intent",
    "is_legal_stone_giant_target",
    "legal_creature_targets_for_primary",
    "legal_primary_targets_for_searing_blaze",
    "legal_stone_giant_targets",
    "player_had_land_enter_this_turn",
    "primary_target_kind_and_controller",
    "record_land_entered_this_turn",
    "resolve_pending_stone_giant_delayed_destroys",
    "stone_giant_flying_evasion_applies",
    "stone_giant_target_has_flying_this_turn",
)
