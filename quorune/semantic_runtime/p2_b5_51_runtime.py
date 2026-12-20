"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-231`` (``p2-b5-51``).

Cards covered:
1. Tale of Katara and Toph (``7c376ea9-d50a-4cc3-ae40-7bac3a926f20``)
   - ``Creatures you control have "Whenever this creature becomes tapped for the
     first time during each of your turns, put a +1/+1 counter on it."``

2. Tale of Momo (``728157a3-fcd4-4295-85ff-1162dbb64f8a``)
   - ``This spell costs {2} less to cast if a creature left the battlefield
     under your control this turn.``
   - ``Search your library and/or graveyard for an Ally creature card, reveal it,
     and put it into your hand. If you search your library this way, shuffle.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KATARA_TOPH_ORACLE_ID = "7c376ea9-d50a-4cc3-ae40-7bac3a926f20"
KATARA_TOPH_NAME = "Tale of Katara and Toph"
KATARA_TOPH_CAPABILITY = "static.tale_of_katara_and_toph.grant_first_tap_counter_trigger"
KATARA_TOPH_TEMPLATE_ID = "p2-b5-51-tale-of-katara-and-toph-v1"
KATARA_TOPH_OP = "p2_b5_51_tale_of_katara_and_toph"
KATARA_TOPH_HANDLER_ID = "choice.p2_b5_51.tale_of_katara_and_toph.v1"
KATARA_TOPH_EVENT = "p2.b5_51.tale_of_katara_and_toph.resolved"
KATARA_TOPH_COUNTER_TYPE = "+1/+1"
KATARA_TOPH_COUNTER_AMOUNT = 1
KATARA_TOPH_TAPPED_STATS_KEY = "p2_b5_51_tapped_this_turn_by_creature"

TALE_OF_MOMO_ORACLE_ID = "728157a3-fcd4-4295-85ff-1162dbb64f8a"
TALE_OF_MOMO_NAME = "Tale of Momo"
TALE_OF_MOMO_COST_CAPABILITY = "casting.cost_reduction.tale_of_momo_creature_left_battlefield"
TALE_OF_MOMO_CAPABILITY = (
    "spell.tale_of_momo.search_library_or_graveyard_ally_creature_shuffle_if_library"
)
TALE_OF_MOMO_COST_TEMPLATE_ID = "p2-b5-51-tale-of-momo-cost-reduction-v1"
TALE_OF_MOMO_TEMPLATE_ID = "p2-b5-51-tale-of-momo-v1"
TALE_OF_MOMO_COST_OP = "p2_b5_51_tale_of_momo_cost_reduction"
TALE_OF_MOMO_OP = "p2_b5_51_tale_of_momo"
TALE_OF_MOMO_COST_HANDLER_ID = "choice.p2_b5_51.tale_of_momo_cost_reduction.v1"
TALE_OF_MOMO_HANDLER_ID = "choice.p2_b5_51.tale_of_momo.v1"
TALE_OF_MOMO_COST_EVENT = "p2.b5_51.tale_of_momo.cost_reduction"
TALE_OF_MOMO_EVENT = "p2.b5_51.tale_of_momo.resolved"
TALE_OF_MOMO_GENERIC_REDUCTION = 2
TALE_OF_MOMO_LEFT_BF_STATS_KEY = "p2_b5_51_creature_left_bf_turn"
TALE_OF_MOMO_SEARCH_MODES: tuple[str, ...] = (
    "library_and_graveyard",
    "library",
    "graveyard",
)

P2_B5_51_ORACLE_IDS: dict[str, str] = {
    KATARA_TOPH_NAME: KATARA_TOPH_ORACLE_ID,
    TALE_OF_MOMO_NAME: TALE_OF_MOMO_ORACLE_ID,
}

P2_B5_51_OPS: frozenset[str] = frozenset(
    {
        KATARA_TOPH_OP,
        TALE_OF_MOMO_COST_OP,
        TALE_OF_MOMO_OP,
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


def _active_player(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    return str(getattr(state, "active_player", "") or "")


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


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_ally_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _supertypes = type_parts(tl)
        if "creature" in types and "ally" in subtypes:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        is_c = annotations.get("is_creature") is True or (
            bool(tl) and "creature" in type_parts(tl)[0]
        )
        ann_subtypes = annotations.get("subtypes")
        if is_c and isinstance(ann_subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "ally" for st in ann_subtypes):
                return True
    return False


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _get_player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


def _move_card_to_hand(sink: Any, card: Any, owner_seat: str) -> bool:
    """Move ``card`` from library or graveyard to ``owner_seat``'s hand."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    if not object_id or not owner_seat:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=owner_seat)
        return True
    except Exception:
        pass

    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_owner, _card_controller(card), owner_seat)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone:
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != card_ref
                ]

    dst_pstate = players.get(owner_seat)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            hand_list = zones.setdefault("hand", [])
            if isinstance(hand_list, list) and object_id not in hand_list:
                hand_list.append(object_id)

    card.zone = "hand"
    card.controller = owner_seat
    card.tapped = False
    return True


def _shuffle_library(sink: Any, seat: str) -> bool:
    """Deterministically shuffle ``seat``'s library (CR 701.20)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False
    lib = zones.get("library")
    if not isinstance(lib, list):
        return False
    if len(lib) <= 1:
        return True

    rng = getattr(sink, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        config = getattr(state, "config", None)
        base_seed = getattr(config, "seed", 0) if config is not None else 0
        events = getattr(state, "events", None) or ()
        derived_seed = (
            int(base_seed or 0)
            + _current_turn_sequence(state) * 9973
            + len(events) * 31
            + hash(seat) % 997
        )
        local_rng = random.Random(derived_seed)
        local_rng.shuffle(lib)
    return True


def _card_in_player_zone(state: Any, card: Any, seat: str, zone: str) -> bool:
    if str(getattr(card, "zone", "") or "").lower() != zone:
        return False
    if _card_owner(card) != seat:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return True
    zlist = zones.get(zone)
    if not isinstance(zlist, list):
        return True
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    if not zlist:
        return False
    return oid in zlist or ref in zlist


# ---------------------------------------------------------------------------
# Public query & tracking helpers — Tale of Katara and Toph
# ---------------------------------------------------------------------------

def tale_of_katara_and_toph_on_battlefield(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of Tale of Katara and Toph controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        oid_match = str(getattr(card, "oracle_id", "") or "") == KATARA_TOPH_ORACLE_ID
        name_match = str(getattr(card, "printed_name", "") or "") == KATARA_TOPH_NAME
        if oid_match or name_match:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def creature_has_katara_toph_trigger(
    host_or_query: Any,
    creature_ref: str,
) -> bool:
    """Return True if ``creature_ref`` is a creature granted the tap trigger."""
    card = _card_by_object_id_or_ref(host_or_query, creature_ref)
    if card is None or not _on_battlefield(card):
        return False
    if not _is_creature(host_or_query, card):
        return False
    ctrl = _card_controller(card)
    return bool(tale_of_katara_and_toph_on_battlefield(host_or_query, ctrl))


def has_become_tapped_this_turn(
    host_or_query: Any,
    actor: str,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``creature_ref`` already became tapped during ``actor``'s turn."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    by_turn = stats.get(KATARA_TOPH_TAPPED_STATS_KEY)
    if not isinstance(by_turn, Mapping):
        return False
    tapped_refs = by_turn.get(str(turn_seq))
    if isinstance(tapped_refs, (list, tuple, set, frozenset)):
        return creature_ref in tapped_refs
    return False


def record_creature_became_tapped(
    sink: Any,
    actor: str,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Record that ``creature_ref`` became tapped.

    Returns True iff this is the FIRST time ``creature_ref`` became tapped
    during ``actor``'s own turn (and therefore eligible to trigger Tale of
    Katara and Toph). Tapping during an opponent's turn does NOT trigger and
    does NOT consume the player's own-turn first-tap flag.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    active = _active_player(state)
    if active and active != actor:
        return False
    stats = _get_player_stats(state, actor)
    if stats is None:
        return False
    by_turn = stats.setdefault(KATARA_TOPH_TAPPED_STATS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[KATARA_TOPH_TAPPED_STATS_KEY] = by_turn
    key = str(turn_seq)
    tapped_list = by_turn.get(key)
    if not isinstance(tapped_list, list):
        tapped_list = []
        by_turn[key] = tapped_list
    if creature_ref in tapped_list:
        return False
    tapped_list.append(creature_ref)
    return True


def trigger_tale_of_katara_and_toph_on_tap(
    sink: Any,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> list[TaleOfKataraAndTophIntent]:
    """Check and produce trigger intents when ``creature_ref`` becomes tapped."""
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(state, creature_ref)
    if card is None or not _on_battlefield(card) or not _is_creature(sink, card):
        return []
    ctrl = _card_controller(card)
    sources = tale_of_katara_and_toph_on_battlefield(state, ctrl)
    if not sources:
        return []
    canonical_ref = str(getattr(card, "ref", creature_ref))
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    is_first = record_creature_became_tapped(
        sink, ctrl, canonical_ref, turn_sequence=turn_seq
    )
    if not is_first:
        return []
    return [
        TaleOfKataraAndTophIntent(
            actor=ctrl,
            source_ref=source_ref,
            creature_ref=canonical_ref,
            counter_type=KATARA_TOPH_COUNTER_TYPE,
            amount=KATARA_TOPH_COUNTER_AMOUNT,
            turn_sequence=turn_seq,
        )
        for source_ref in sources
    ]


# ---------------------------------------------------------------------------
# Public query & tracking helpers — Tale of Momo
# ---------------------------------------------------------------------------

def record_creature_left_battlefield(
    sink: Any,
    seat: str,
    *,
    creature_ref: str = "",
    turn_sequence: int | None = None,
) -> None:
    """Record that a creature left the battlefield under ``seat``'s control."""
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    stats = _get_player_stats(state, seat)
    if stats is None:
        return
    by_turn = stats.setdefault(TALE_OF_MOMO_LEFT_BF_STATS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[TALE_OF_MOMO_LEFT_BF_STATS_KEY] = by_turn
    key = str(turn_seq)
    entries = by_turn.get(key)
    if not isinstance(entries, list):
        entries = []
        by_turn[key] = entries
    entries.append(creature_ref or "creature")


def creature_left_battlefield_this_turn(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a creature left the battlefield under ``seat``'s control this turn."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    by_turn = stats.get(TALE_OF_MOMO_LEFT_BF_STATS_KEY)
    if isinstance(by_turn, Mapping):
        entries = by_turn.get(str(turn_seq))
        if isinstance(entries, (list, tuple)) and len(entries) > 0:
            return True
        if isinstance(entries, int) and not isinstance(entries, bool) and entries > 0:
            return True
        if entries is True:
            return True
    return False


def tale_of_momo_cost_reduction(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return generic mana reduction for Tale of Momo (2 if a creature left BF, else 0)."""
    if creature_left_battlefield_this_turn(host_or_query, seat, turn_sequence=turn_sequence):
        return TALE_OF_MOMO_GENERIC_REDUCTION
    return 0


def legal_tale_of_momo_candidates(
    host_or_query: Any,
    seat: str,
    *,
    search_mode: str = "library_and_graveyard",
) -> tuple[str, ...]:
    """Return sorted refs of Ally creature cards in ``seat``'s searched zone(s)."""
    state = _resolve_state(host_or_query)
    mode = search_mode.strip().lower()
    if mode not in TALE_OF_MOMO_SEARCH_MODES:
        mode = "library_and_graveyard"
    zones_to_search: tuple[str, ...]
    if mode == "library":
        zones_to_search = ("library",)
    elif mode == "graveyard":
        zones_to_search = ("graveyard",)
    else:
        zones_to_search = ("library", "graveyard")

    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        zone = str(getattr(card, "zone", "") or "").lower()
        if zone not in zones_to_search:
            continue
        if not _card_in_player_zone(state, card, seat, zone):
            continue
        if not _is_ally_creature(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TaleOfKataraAndTophIntent:
    actor: str
    source_ref: str
    creature_ref: str
    counter_type: str
    amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TaleOfMomoCostReductionIntent:
    actor: str
    source_ref: str
    generic_reduction: int
    effective_mana_cost: str
    creature_left_bf: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TaleOfMomoIntent:
    actor: str
    source_ref: str
    target_ref: str
    search_mode: str
    searched_library: bool
    turn_sequence: int


P2_B5_51_INTENT_TYPES = (
    TaleOfKataraAndTophIntent,
    TaleOfMomoCostReductionIntent,
    TaleOfMomoIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_51_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_51_OPS:
        return None
    if raw_effect.get("p2_b5_51_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_51_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == KATARA_TOPH_OP:
            if "creature_ref" not in bound and "creature_ref" in item_ctx:
                bound["creature_ref"] = str(item_ctx.get("creature_ref") or "")
        elif op == TALE_OF_MOMO_OP:
            for key in ("target_ref", "search_mode", "searched_library"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_tale_of_katara_and_toph(
    sink: Any,
    intent: TaleOfKataraAndTophIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    counter_added = False
    creature_ref = intent.creature_ref
    new_count = 0

    if creature_ref:
        card = _card_by_object_id_or_ref(state, creature_ref)
        if card is not None and _on_battlefield(card):
            counters = getattr(card, "counters", None)
            if isinstance(counters, dict):
                new_count = int(counters.get(intent.counter_type, 0)) + intent.amount
                counters[intent.counter_type] = new_count
            else:
                new_count = intent.amount
                card.counters = {intent.counter_type: new_count}
            counter_added = True
            creature_ref = str(getattr(card, "ref", creature_ref))

    details = {
        "source_ref": intent.source_ref,
        "creature_ref": creature_ref,
        "counter_type": intent.counter_type,
        "amount": intent.amount if counter_added else 0,
        "new_count": new_count,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{KATARA_TOPH_NAME}: put {intent.amount} {intent.counter_type} counter on {creature_ref}"
        if counter_added
        else f"{KATARA_TOPH_NAME}: creature {creature_ref} no longer on battlefield"
    )
    _log_event(sink, actor, KATARA_TOPH_EVENT, summary, details)
    return actor, details


def _execute_tale_of_momo_cost_reduction(
    sink: Any,
    intent: TaleOfMomoCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "generic_reduction": intent.generic_reduction,
        "effective_mana_cost": intent.effective_mana_cost,
        "creature_left_bf": intent.creature_left_bf,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TALE_OF_MOMO_NAME}: costs {{{intent.generic_reduction}}} less "
        f"(effective {intent.effective_mana_cost})"
        if intent.creature_left_bf
        else f"{TALE_OF_MOMO_NAME}: no cost reduction (effective {intent.effective_mana_cost})"
    )
    _log_event(sink, intent.actor, TALE_OF_MOMO_COST_EVENT, summary, details)
    return intent.actor, details


def _execute_tale_of_momo(
    sink: Any,
    intent: TaleOfMomoIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    found = False
    revealed_ref = ""
    revealed_name = ""
    from_zone = ""
    target_ref = intent.target_ref
    search_mode = intent.search_mode if intent.search_mode in TALE_OF_MOMO_SEARCH_MODES else "library_and_graveyard"
    searched_library = bool(intent.searched_library)

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _is_ally_creature(sink, card):
            zone = str(getattr(card, "zone", "") or "").lower()
            allowed_zones = (
                ("library",)
                if search_mode == "library"
                else ("graveyard",)
                if search_mode == "graveyard"
                else ("library", "graveyard")
            )
            if zone in allowed_zones and _card_in_player_zone(state, card, actor, zone):
                from_zone = zone
                revealed_ref = str(getattr(card, "ref", target_ref))
                revealed_name = str(getattr(card, "printed_name", "") or "")
                found = _move_card_to_hand(sink, card, actor)

    shuffled = False
    if searched_library:
        shuffled = _shuffle_library(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "search_mode": search_mode,
        "searched_library": searched_library,
        "found": found,
        "revealed_ref": revealed_ref,
        "revealed_name": revealed_name,
        "from_zone": from_zone,
        "shuffled": shuffled,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TALE_OF_MOMO_NAME}: revealed {revealed_name or revealed_ref} from {from_zone} "
        f"into hand (shuffled={shuffled})"
        if found
        else f"{TALE_OF_MOMO_NAME}: no Ally creature card chosen (shuffled={shuffled})"
    )
    _log_event(sink, actor, TALE_OF_MOMO_EVENT, summary, details)
    return actor, details


def execute_p2_b5_51_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TaleOfKataraAndTophIntent):
        return _execute_tale_of_katara_and_toph(sink, intent)
    if isinstance(intent, TaleOfMomoCostReductionIntent):
        return _execute_tale_of_momo_cost_reduction(sink, intent)
    if isinstance(intent, TaleOfMomoIntent):
        return _execute_tale_of_momo(sink, intent)
    raise TypeError(f"Unsupported p2_b5_51 intent type: {type(intent).__name__}")
