"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-171`` (``p2-b4-51``).

Cards covered:
1. From the Ashes (``3e229329-65e4-4240-959a-b97b26908c0e``)
   - ``Destroy all nonbasic lands. For each land destroyed this way, its
     controller may search their library for a basic land card and put it
     onto the battlefield. Then each player who searched their library this
     way shuffles.``

2. Magus of the Arena (``44865261-16f8-42d2-a388-a57173142eb0``)
   - ``{3}, {T}: Tap target creature you control and target creature of an
     opponent's choice they control. Those creatures fight each other.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FROM_THE_ASHES_ORACLE_ID = "3e229329-65e4-4240-959a-b97b26908c0e"
FROM_THE_ASHES_NAME = "From the Ashes"
FROM_THE_ASHES_CAPABILITY = "spell.from_the_ashes.destroy_nonbasic_lands_basic_search"
FROM_THE_ASHES_TEMPLATE_ID = "p2-b4-51-from-the-ashes-v1"
FROM_THE_ASHES_OP = "p2_b4_51_from_the_ashes"
FROM_THE_ASHES_SEARCH_OP = "p2_b4_51_from_the_ashes_search"
FROM_THE_ASHES_SHUFFLE_OP = "p2_b4_51_from_the_ashes_shuffle"
FROM_THE_ASHES_HANDLER_ID = "choice.p2_b4_51.from_the_ashes.v1"
FROM_THE_ASHES_SEARCH_HANDLER_ID = "choice.p2_b4_51.from_the_ashes_search.v1"
FROM_THE_ASHES_SHUFFLE_HANDLER_ID = "choice.p2_b4_51.from_the_ashes_shuffle.v1"
FROM_THE_ASHES_DESTROYED_EVENT = "p2.b4_51.from_the_ashes.destroyed"
FROM_THE_ASHES_SEARCHED_EVENT = "p2.b4_51.from_the_ashes.searched"
FROM_THE_ASHES_SHUFFLED_EVENT = "p2.b4_51.from_the_ashes.shuffled"
FROM_THE_ASHES_DESTROY_STATS_KEY = "p2_b4_51_from_the_ashes_destroyed"
FROM_THE_ASHES_SEARCH_STATS_KEY = "p2_b4_51_from_the_ashes_searches"
FROM_THE_ASHES_SHUFFLE_STATS_KEY = "p2_b4_51_from_the_ashes_shuffles"

MAGUS_OF_THE_ARENA_ORACLE_ID = "44865261-16f8-42d2-a388-a57173142eb0"
MAGUS_OF_THE_ARENA_NAME = "Magus of the Arena"
MAGUS_OF_THE_ARENA_CAPABILITY = "activated.magus_of_the_arena.tap_and_fight"
MAGUS_OF_THE_ARENA_TEMPLATE_ID = "p2-b4-51-magus-of-the-arena-v1"
MAGUS_OF_THE_ARENA_OP = "p2_b4_51_magus_of_the_arena"
MAGUS_OF_THE_ARENA_HANDLER_ID = "choice.p2_b4_51.magus_of_the_arena.v1"
MAGUS_OF_THE_ARENA_FIGHT_EVENT = "p2.b4_51.magus_of_the_arena.fight"
MAGUS_OF_THE_ARENA_FIZZLED_EVENT = "p2.b4_51.magus_of_the_arena.fizzled"
MAGUS_OF_THE_ARENA_STATS_KEY = "p2_b4_51_magus_of_the_arena_fights"

P2_B4_51_ORACLE_IDS: dict[str, str] = {
    FROM_THE_ASHES_NAME: FROM_THE_ASHES_ORACLE_ID,
    MAGUS_OF_THE_ARENA_NAME: MAGUS_OF_THE_ARENA_ORACLE_ID,
}

P2_B4_51_OPS: frozenset[str] = frozenset(
    {
        FROM_THE_ASHES_OP,
        FROM_THE_ASHES_SEARCH_OP,
        FROM_THE_ASHES_SHUFFLE_OP,
        MAGUS_OF_THE_ARENA_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _active_player_seat(host_or_query: Any, fallback: str = "") -> str:
    state = _resolve_state(host_or_query)
    for attr in ("active_player", "active_seat", "turn_player"):
        val = getattr(state, attr, None)
        if isinstance(val, str) and val:
            return val
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    if turn_order:
        return str(turn_order[0])
    return fallback


def _apnap_players(host_or_query: Any, seats: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()))
    if not turn_order:
        turn_order = tuple(str(s) for s in (getattr(state, "players", None) or {}).keys())
    seat_set = {str(s) for s in seats}
    if not turn_order:
        return tuple(str(s) for s in seats)
    active = _active_player_seat(host_or_query, turn_order[0])
    if active not in turn_order:
        active = turn_order[0]
    ordered = apnap_order(turn_order, active)
    return tuple(s for s in ordered if s in seat_set)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("by_oracle_id", oracle_id),
        ("get_by_oracle_id", oracle_id),
        ("lookup", name),
        ("by_name", name),
        ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
    return None


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _emit_event(sink: Any, code: str, summary: str, details: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            log_fn(str(details.get("controller") or details.get("actor") or ""), code, summary, dict(details))
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..model import Event

            events.append(
                Event(
                    code=code,
                    summary=summary,
                    details=dict(details),
                    turn_sequence=int(details.get("turn_sequence") or _current_turn_sequence(sink)),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": code, "summary": summary, "details": dict(details)})


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    return isinstance(anns, Mapping) and anns.get("is_land") is True


def _is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, supertypes = type_parts(tl)
    return "land" in types and "basic" in supertypes


def _is_nonbasic_land_card(host_or_query: Any, card: Any) -> bool:
    return _is_land_card(host_or_query, card) and not _is_basic_land_card(host_or_query, card)


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    return isinstance(anns, Mapping) and anns.get("is_creature") is True


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("indestructible") is True:
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).lower() == "indestructible" for k in kws_attr):
            return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in rec_kws):
                return True
    return False


def _move_card(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    dest_l = dest.lower()
    engine = getattr(sink, "engine", None)
    move_fn = getattr(engine, "move_card", None) if engine is not None else getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            kwargs: dict[str, Any] = {}
            if controller is not None:
                kwargs["controller"] = controller
            if tapped is not None:
                kwargs["tapped"] = tapped
            move_fn(object_id, dest_l, **kwargs)
            return str(getattr(card, "zone", "") or "").lower() == dest_l
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest_l, controller=controller)
                else:
                    move_fn(object_id, dest_l)
                return str(getattr(card, "zone", "") or "").lower() == dest_l
            except Exception:
                pass
    if prev_zone == dest_l:
        return False
    owner_seat = _card_owner(card)
    players = getattr(state, "players", None) or {}
    if owner_seat in players:
        pstate = players[owner_seat]
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            prev_list = zones.get(prev_zone)
            if isinstance(prev_list, list) and object_id in prev_list:
                prev_list.remove(object_id)
            dest_list = zones.get(dest_l)
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    setattr(card, "zone", dest_l)
    if controller is not None:
        setattr(card, "controller", controller)
    if tapped is not None:
        setattr(card, "tapped", bool(tapped))
    return True


def _move_cards_simultaneously_to_graveyard(sink: Any, object_ids: list[str]) -> list[str]:
    if not object_ids:
        return []
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    dest_controllers: dict[str, str] = {}
    for oid in object_ids:
        card = cards.get(oid)
        if card is not None:
            dest_controllers[oid] = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            changes = [(oid, "graveyard") for oid in object_ids if oid in cards]
            sink.move_cards_simultaneously(
                changes,
                destination_controllers=dest_controllers,
            )
            return [
                oid
                for oid in object_ids
                if oid in cards and str(getattr(cards[oid], "zone", "") or "").lower() == "graveyard"
            ]
        engine = getattr(sink, "engine", None)
        if engine is not None and hasattr(engine, "move_cards_simultaneously"):
            changes = [(oid, "graveyard") for oid in object_ids if oid in cards]
            engine.move_cards_simultaneously(
                changes,
                destination_controllers=dest_controllers,
            )
            return [
                oid
                for oid in object_ids
                if oid in cards and str(getattr(cards[oid], "zone", "") or "").lower() == "graveyard"
            ]
    except Exception:
        pass
    moved: list[str] = []
    for oid in object_ids:
        card = cards.get(oid)
        if card is None:
            continue
        if _move_card(sink, oid, "graveyard", controller=_card_owner(card)):
            moved.append(oid)
    return moved


def _shuffle_library(sink: Any, seat: str) -> bool:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, Mapping):
        return False
    library = zones.get("library")
    if not isinstance(library, list):
        return False
    engine = getattr(sink, "engine", None)
    shuffle_fn = getattr(engine, "shuffle_library", None) if engine is not None else getattr(sink, "shuffle_library", None)
    if callable(shuffle_fn):
        try:
            shuffle_fn(seat)
            return True
        except Exception:
            pass
    rng = getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(library)
    else:
        random.Random(f"p2-b4-51:{seat}:{_current_turn_sequence(sink)}").shuffle(library)
    return True


def _effective_creature_power(host_or_query: Any, card: Any) -> int:
    engine = getattr(host_or_query, "engine", None) or host_or_query
    eff_fn = getattr(engine, "effective_power", None)
    if callable(eff_fn):
        for arg in (card, getattr(card, "object_id", None)):
            if arg is None:
                continue
            try:
                val = eff_fn(arg, _maximum_layer=None)
                if isinstance(val, int) and not isinstance(val, bool):
                    return max(0, val)
            except TypeError:
                try:
                    val = eff_fn(arg)
                    if isinstance(val, int) and not isinstance(val, bool):
                        return max(0, val)
                except Exception:
                    continue
            except Exception:
                continue
    power: int | None = None
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("power") is not None:
        raw = anns["power"]
        if isinstance(raw, int) and not isinstance(raw, bool):
            power = raw
        elif str(raw).lstrip("-").isdigit():
            power = int(str(raw))
    if power is None:
        raw = getattr(card, "power", None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            power = raw
        elif raw is not None and str(raw).lstrip("-").isdigit():
            power = int(str(raw))
    if power is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None and getattr(rec, "power", None) is not None:
            s = str(rec.power).strip()
            if s.lstrip("-").isdigit():
                power = int(s)
    if power is None:
        power = 0
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        power += int(counters.get("+1/+1", 0) or 0)
        power -= int(counters.get("-1/-1", 0) or 0)
    return max(0, power)


def _player_in_game(pstate: Any) -> bool:
    return bool(getattr(pstate, "in_game", True))


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def destroyable_nonbasic_lands_by_controller(
    host_or_query: Any,
) -> dict[str, tuple[str, ...]]:
    """Return ``{controller_seat: (object_id, ...)}`` for nonbasic lands that
    can be destroyed (excluding indestructible lands)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    grouped: dict[str, list[str]] = {}
    for oid, card in cards.items():
        if not _on_battlefield(card):
            continue
        if not _is_nonbasic_land_card(host_or_query, card):
            continue
        if _is_indestructible(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        grouped.setdefault(ctrl, []).append(str(oid))
    return {ctrl: tuple(oids) for ctrl, oids in grouped.items()}


def basic_land_refs_in_library(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of all basic land cards in ``seat``'s library."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None)
    library = zones.get("library") if isinstance(zones, Mapping) else None
    if not isinstance(library, list):
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for oid in library:
        card = cards.get(oid)
        if card is None:
            continue
        if not _is_basic_land_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


def legal_creatures_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by ``seat``.
    Tapped creatures are legal targets for Magus of the Arena (ruling 2007-02-01).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            refs.append(ref)
    return tuple(refs)


def legal_opponents_for(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or players.keys()))
    return tuple(
        seat
        for seat in turn_order
        if seat != controller and seat in players and _player_in_game(players[seat])
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromTheAshesDestroyIntent:
    controller: str
    source_ref: str
    source_object_id: str
    destroyed_counts: tuple[tuple[str, int], ...] = ()
    target_object_ids: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class FromTheAshesSearchIntent:
    controller: str
    source_ref: str
    source_object_id: str
    max_search: int = 0
    selected_refs: tuple[str, ...] = ()
    did_search: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class FromTheAshesShuffleIntent:
    controller: str
    source_ref: str
    source_object_id: str
    affected_players: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MagusOfTheArenaFightIntent:
    controller: str
    source_ref: str
    source_object_id: str
    own_target_ref: str = ""
    own_target_object_id: str = ""
    opponent_seat: str = ""
    opponent_target_ref: str = ""
    opponent_target_object_id: str = ""
    turn_sequence: int = 0


P2_B4_51_INTENT_TYPES = (
    FromTheAshesDestroyIntent,
    FromTheAshesSearchIntent,
    FromTheAshesShuffleIntent,
    MagusOfTheArenaFightIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_from_the_ashes_destroy(sink: Any, intent: FromTheAshesDestroyIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    cards = getattr(state, "cards", None) or {}

    if intent.target_object_ids:
        candidate_ids = [
            oid
            for oid in intent.target_object_ids
            if oid in cards
            and _on_battlefield(cards[oid])
            and _is_nonbasic_land_card(sink, cards[oid])
            and not _is_indestructible(sink, cards[oid])
        ]
    else:
        grouped = destroyable_nonbasic_lands_by_controller(sink)
        candidate_ids = [oid for oids in grouped.values() for oid in oids]

    controller_by_oid = {oid: _card_controller(cards[oid]) for oid in candidate_ids if oid in cards}
    destroyed_oids = _move_cards_simultaneously_to_graveyard(sink, candidate_ids)
    counts: dict[str, int] = {}
    for oid in destroyed_oids:
        ctrl = controller_by_oid.get(oid, "")
        if ctrl:
            counts[ctrl] = counts.get(ctrl, 0) + 1

    players = getattr(state, "players", None) or {}
    for ctrl, count in counts.items():
        pstate = players.get(ctrl)
        if pstate is not None:
            _ensure_stats_list(pstate, FROM_THE_ASHES_DESTROY_STATS_KEY).append(
                {
                    "source_object_id": intent.source_object_id,
                    "source_ref": intent.source_ref,
                    "destroyed_count": count,
                    "turn_sequence": turn_seq,
                }
            )

    details = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "destroyed_object_ids": list(destroyed_oids),
        "destroyed_counts": dict(counts),
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        FROM_THE_ASHES_DESTROYED_EVENT,
        f"From the Ashes destroyed {len(destroyed_oids)} nonbasic land(s)",
        details,
    )
    return {"status": "destroyed", **details}


def _execute_from_the_ashes_search(sink: Any, intent: FromTheAshesSearchIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)

    moved_oids: list[str] = []
    if intent.did_search:
        for ref in intent.selected_refs[: max(0, intent.max_search)]:
            card = _card_by_ref(state, ref)
            if card is None:
                continue
            if str(getattr(card, "zone", "") or "").lower() != "library":
                continue
            if _card_owner(card) != intent.controller:
                continue
            if not _is_basic_land_card(sink, card):
                continue
            oid = str(getattr(card, "object_id", ""))
            if _move_card(sink, oid, "battlefield", controller=intent.controller):
                moved_oids.append(oid)

    if pstate is not None:
        _ensure_stats_list(pstate, FROM_THE_ASHES_SEARCH_STATS_KEY).append(
            {
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "did_search": bool(intent.did_search),
                "found_object_ids": list(moved_oids),
                "turn_sequence": turn_seq,
            }
        )

    details = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "did_search": bool(intent.did_search),
        "found_object_ids": list(moved_oids),
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        FROM_THE_ASHES_SEARCHED_EVENT,
        (
            f"{intent.controller} searched library for {len(moved_oids)} basic land(s)"
            if intent.did_search
            else f"{intent.controller} declined to search"
        ),
        details,
    )
    return {"status": "searched" if intent.did_search else "declined", **details}


def _execute_from_the_ashes_shuffle(sink: Any, intent: FromTheAshesShuffleIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    shuffled: list[str] = []

    for seat in intent.affected_players:
        pstate = players.get(seat)
        if pstate is None:
            continue
        records = (getattr(pstate, "stats", None) or {}).get(FROM_THE_ASHES_SEARCH_STATS_KEY) or []
        did_search = any(
            isinstance(rec, Mapping)
            and rec.get("source_object_id") == intent.source_object_id
            and rec.get("did_search") is True
            for rec in records
        )
        if not did_search:
            continue
        if _shuffle_library(sink, seat):
            shuffled.append(seat)
            _ensure_stats_list(pstate, FROM_THE_ASHES_SHUFFLE_STATS_KEY).append(
                {
                    "source_object_id": intent.source_object_id,
                    "source_ref": intent.source_ref,
                    "turn_sequence": turn_seq,
                }
            )

    details = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "shuffled_players": list(shuffled),
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        FROM_THE_ASHES_SHUFFLED_EVENT,
        f"Shuffled {len(shuffled)} library(ies) after From the Ashes",
        details,
    )
    return {"status": "shuffled", **details}


def _execute_magus_of_the_arena_fight(sink: Any, intent: MagusOfTheArenaFightIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    own_card = _card_by_object_id_or_ref(state, intent.own_target_object_id or intent.own_target_ref)
    opp_card = _card_by_object_id_or_ref(state, intent.opponent_target_object_id or intent.opponent_target_ref)

    own_legal = (
        own_card is not None
        and _on_battlefield(own_card)
        and (not intent.own_target_object_id or str(getattr(own_card, "object_id", "")) == intent.own_target_object_id)
        and _card_controller(own_card) == intent.controller
        and _is_creature_card(sink, own_card)
    )
    opp_legal = (
        opp_card is not None
        and _on_battlefield(opp_card)
        and (
            not intent.opponent_target_object_id
            or str(getattr(opp_card, "object_id", "")) == intent.opponent_target_object_id
        )
        and (not intent.opponent_seat or _card_controller(opp_card) == intent.opponent_seat)
        and _is_creature_card(sink, opp_card)
    )

    if not own_legal and not opp_legal:
        details = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "own_target_ref": intent.own_target_ref,
            "opponent_seat": intent.opponent_seat,
            "opponent_target_ref": intent.opponent_target_ref,
            "reason": "both_targets_illegal",
            "turn_sequence": turn_seq,
        }
        _emit_event(
            sink,
            MAGUS_OF_THE_ARENA_FIZZLED_EVENT,
            "Magus of the Arena ability fizzled (both targets illegal)",
            details,
        )
        return {"status": "fizzled", "fought": False, **details}

    tapped_oids: list[str] = []
    if own_legal and own_card is not None:
        if not bool(getattr(own_card, "tapped", False)):
            setattr(own_card, "tapped", True)
            tapped_oids.append(str(getattr(own_card, "object_id", "")))
    if opp_legal and opp_card is not None:
        if not bool(getattr(opp_card, "tapped", False)):
            setattr(opp_card, "tapped", True)
            tapped_oids.append(str(getattr(opp_card, "object_id", "")))

    own_damage_dealt = 0
    opp_damage_dealt = 0
    fought = False

    if own_legal and opp_legal and own_card is not None and opp_card is not None:
        # Compute effective power simultaneously (Layer 7c included) before marking damage.
        own_power = _effective_creature_power(sink, own_card)
        opp_power = _effective_creature_power(sink, opp_card)
        own_damage_dealt = own_power
        opp_damage_dealt = opp_power
        if own_power > 0:
            setattr(opp_card, "marked_damage", int(getattr(opp_card, "marked_damage", 0) or 0) + own_power)
        if opp_power > 0:
            setattr(own_card, "marked_damage", int(getattr(own_card, "marked_damage", 0) or 0) + opp_power)
        fought = True

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MAGUS_OF_THE_ARENA_STATS_KEY).append(
            {
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "own_target_ref": intent.own_target_ref,
                "opponent_seat": intent.opponent_seat,
                "opponent_target_ref": intent.opponent_target_ref,
                "own_legal": own_legal,
                "opp_legal": opp_legal,
                "tapped_object_ids": list(tapped_oids),
                "fought": fought,
                "own_damage_dealt": own_damage_dealt,
                "opp_damage_dealt": opp_damage_dealt,
                "turn_sequence": turn_seq,
            }
        )

    details = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "own_target_ref": intent.own_target_ref,
        "opponent_seat": intent.opponent_seat,
        "opponent_target_ref": intent.opponent_target_ref,
        "own_legal": own_legal,
        "opp_legal": opp_legal,
        "tapped_object_ids": list(tapped_oids),
        "fought": fought,
        "own_damage_dealt": own_damage_dealt,
        "opp_damage_dealt": opp_damage_dealt,
        "turn_sequence": turn_seq,
    }
    _emit_event(
        sink,
        MAGUS_OF_THE_ARENA_FIGHT_EVENT,
        (
            f"Magus of the Arena fight: {own_damage_dealt} vs {opp_damage_dealt}"
            if fought
            else "Magus of the Arena tapped remaining legal target (no fight)"
        ),
        details,
    )
    return {"status": "fought" if fought else "partial_tap_only", **details}


def execute_p2_b4_51_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, FromTheAshesDestroyIntent):
        return _execute_from_the_ashes_destroy(sink, intent)
    if isinstance(intent, FromTheAshesSearchIntent):
        return _execute_from_the_ashes_search(sink, intent)
    if isinstance(intent, FromTheAshesShuffleIntent):
        return _execute_from_the_ashes_shuffle(sink, intent)
    if isinstance(intent, MagusOfTheArenaFightIntent):
        return _execute_magus_of_the_arena_fight(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_51 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_51_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_51_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in (
            "max_search",
            "selected_refs",
            "did_search",
            "affected_players",
            "own_target_ref",
            "own_target_object_id",
            "opponent_seat",
            "opponent_target_ref",
            "opponent_target_object_id",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "FROM_THE_ASHES_CAPABILITY",
    "FROM_THE_ASHES_DESTROY_STATS_KEY",
    "FROM_THE_ASHES_DESTROYED_EVENT",
    "FROM_THE_ASHES_HANDLER_ID",
    "FROM_THE_ASHES_NAME",
    "FROM_THE_ASHES_OP",
    "FROM_THE_ASHES_ORACLE_ID",
    "FROM_THE_ASHES_SEARCH_HANDLER_ID",
    "FROM_THE_ASHES_SEARCH_OP",
    "FROM_THE_ASHES_SEARCH_STATS_KEY",
    "FROM_THE_ASHES_SEARCHED_EVENT",
    "FROM_THE_ASHES_SHUFFLE_HANDLER_ID",
    "FROM_THE_ASHES_SHUFFLE_OP",
    "FROM_THE_ASHES_SHUFFLE_STATS_KEY",
    "FROM_THE_ASHES_SHUFFLED_EVENT",
    "FROM_THE_ASHES_TEMPLATE_ID",
    "FromTheAshesDestroyIntent",
    "FromTheAshesSearchIntent",
    "FromTheAshesShuffleIntent",
    "MAGUS_OF_THE_ARENA_CAPABILITY",
    "MAGUS_OF_THE_ARENA_FIGHT_EVENT",
    "MAGUS_OF_THE_ARENA_FIZZLED_EVENT",
    "MAGUS_OF_THE_ARENA_HANDLER_ID",
    "MAGUS_OF_THE_ARENA_NAME",
    "MAGUS_OF_THE_ARENA_OP",
    "MAGUS_OF_THE_ARENA_ORACLE_ID",
    "MAGUS_OF_THE_ARENA_STATS_KEY",
    "MAGUS_OF_THE_ARENA_TEMPLATE_ID",
    "MagusOfTheArenaFightIntent",
    "P2_B4_51_INTENT_TYPES",
    "P2_B4_51_OPS",
    "P2_B4_51_ORACLE_IDS",
    "basic_land_refs_in_library",
    "bind_p2_b4_51_effect",
    "destroyable_nonbasic_lands_by_controller",
    "execute_p2_b4_51_intent",
    "legal_creatures_controlled_by",
    "legal_opponents_for",
]
