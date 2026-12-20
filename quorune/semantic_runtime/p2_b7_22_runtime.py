"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-322`` (``p2-b7-22``).

Cards covered:
1. Wildwood Tracker (Creature — Elf Warrior)
   - ``Whenever this creature attacks or blocks, if you control another
     non-Human creature, this creature gets +1/+1 until end of turn.``

2. Exhume (Sorcery)
   - ``Each player puts a creature card from their graveyard onto the
     battlefield.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WILDWOOD_TRACKER_NAME = "Wildwood Tracker"
WILDWOOD_TRACKER_TEMPLATE_ID = "p2-b7-22-wildwood-tracker-v1"
WILDWOOD_TRACKER_OP = "p2_b7_22_wildwood_tracker"
WILDWOOD_TRACKER_HANDLER_ID = "choice.p2_b7_22.wildwood_tracker.v1"
WILDWOOD_TRACKER_CAPABILITY = (
    "trigger.wildwood_tracker.attacks_or_blocks_non_human_pump"
)
WILDWOOD_TRACKER_EVENT = "p2.b7_22.wildwood_tracker.resolved"
WILDWOOD_TRACKER_STATS_KEY = "p2_b7_22_wildwood_tracker_records"

EXHUME_NAME = "Exhume"
EXHUME_TEMPLATE_ID = "p2-b7-22-exhume-v1"
EXHUME_OP = "p2_b7_22_exhume"
EXHUME_HANDLER_ID = "choice.p2_b7_22.exhume.v1"
EXHUME_CAPABILITY = "spell.exhume.each_player_reanimate_creature"
EXHUME_EVENT = "p2.b7_22.exhume.resolved"
EXHUME_STATS_KEY = "p2_b7_22_exhume_records"

P2_B7_22_OPS: frozenset[str] = frozenset(
    {
        WILDWOOD_TRACKER_OP,
        EXHUME_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(
                str(t).strip().lower() for t in added_types if str(t).strip()
            )
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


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
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


# ---------------------------------------------------------------------------
# Wildwood Tracker helpers
# ---------------------------------------------------------------------------

def controls_another_non_human_creature(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> bool:
    """Return True iff ``controller`` controls another non-Human creature on the battlefield."""
    if not controller:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    source_oid = str(getattr(source_card, "object_id", "") or "")

    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        card_ref = str(getattr(card, "ref", "") or "")
        card_oid = str(getattr(card, "object_id", "") or "")
        if source_ref and card_ref == source_ref:
            continue
        if source_oid and card_oid == source_oid:
            continue
        types, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "creature" in types and "human" not in subtypes:
            return True
    return False


def wildwood_tracker_should_trigger(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> bool:
    """Evaluate Wildwood Tracker's intervening-if condition (CR 603.4)."""
    return controls_another_non_human_creature(host_or_query, controller, source_ref)


# ---------------------------------------------------------------------------
# Exhume helpers
# ---------------------------------------------------------------------------

def exhume_seat_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats in APNAP order starting with the active player."""
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    if not turn_order:
        return (controller,) if controller else ()
    active_seat = str(getattr(state, "active_player", "") or "")
    if active_seat not in turn_order:
        active_seat = controller if controller in turn_order else turn_order[0]
    ordered = apnap_order(turn_order, active_seat)
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def exhume_graveyard_creature_refs(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return refs of all creature cards currently in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    graveyard = pstate.zones.get("graveyard") or ()
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is None:
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" in types:
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WildwoodTrackerPumpIntent:
    controller: str
    source_ref: str
    condition_met: bool = True
    capability: str = WILDWOOD_TRACKER_CAPABILITY


@dataclass(frozen=True)
class ExhumeIntent:
    controller: str
    source_ref: str
    selections: tuple[tuple[str, str], ...] = ()
    capability: str = EXHUME_CAPABILITY


P2_B7_22_INTENT_TYPES = (
    WildwoodTrackerPumpIntent,
    ExhumeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wildwood_tracker(
    sink: Any,
    intent: WildwoodTrackerPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    pumped = False
    reason = ""

    if not intent.condition_met:
        reason = "intervening_if_not_met"
    elif source_card is None or getattr(source_card, "zone", None) != "battlefield":
        reason = "source_not_on_battlefield"
    else:
        # Re-check intervening-if at resolution time (CR 603.4).
        if not controls_another_non_human_creature(
            sink, intent.controller, intent.source_ref
        ):
            reason = "intervening_if_not_met_on_resolution"
        else:
            ann = getattr(source_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = {}
                setattr(source_card, "annotations", ann)
            mods = ann.get("temp_pt_mods")
            if not isinstance(mods, list):
                mods = []
                ann["temp_pt_mods"] = mods
            mods.append(
                {
                    "power": 1,
                    "toughness": 1,
                    "expires": "end_of_turn",
                    "source_ref": intent.source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            pumped = True
            reason = "pumped_plus_1_plus_1_until_eot"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "condition_met": bool(intent.condition_met),
        "pumped": pumped,
        "power_delta": 1 if pumped else 0,
        "toughness_delta": 1 if pumped else 0,
        "expires": "end_of_turn" if pumped else None,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, WILDWOOD_TRACKER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WILDWOOD_TRACKER_EVENT,
        f"{WILDWOOD_TRACKER_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_exhume(
    sink: Any,
    intent: ExhumeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}

    moves: list[tuple[str, str]] = []
    dest_controllers: dict[str, str] = {}
    putting_players: dict[str, str] = {}
    moved_entries: list[dict[str, str]] = []
    seen_oids: set[str] = set()

    for seat, card_ref in intent.selections:
        pstate = players.get(seat)
        if pstate is None:
            continue
        graveyard = pstate.zones.get("graveyard") or ()
        card = _card_by_ref(sink, card_ref)
        if card is None:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if not oid or oid in seen_oids or oid not in graveyard:
            continue
        types, _ = _card_types_and_subtypes(sink, card)
        if "creature" not in types:
            continue
        seen_oids.add(oid)
        moves.append((oid, "battlefield"))
        dest_controllers[oid] = seat
        putting_players[oid] = seat
        moved_entries.append(
            {
                "seat": seat,
                "object_id": oid,
                "card_ref": str(getattr(card, "ref", card_ref)),
            }
        )

    if moves:
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_cards_simultaneously(
                moves,
                reason="exhume_put_onto_battlefield",
                destination_controllers=dest_controllers,
                putting_players=putting_players,
            )
        else:
            for entry in moved_entries:
                seat = entry["seat"]
                oid = entry["object_id"]
                pstate = players[seat]
                gy = pstate.zones.get("graveyard")
                if isinstance(gy, list) and oid in gy:
                    gy.remove(oid)
                bf = pstate.zones.setdefault("battlefield", [])
                if oid not in bf:
                    bf.append(oid)
                card = cards.get(oid)
                if card is not None:
                    card.zone = "battlefield"
                    card.controller = seat

    reason = (
        "reanimated_simultaneously"
        if moved_entries
        else "no_creature_cards_in_graveyards"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "moved_count": len(moved_entries),
        "moved": moved_entries,
        "reason": reason,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, EXHUME_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        EXHUME_EVENT,
        f"{EXHUME_NAME}: {reason} ({len(moved_entries)} moved)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_22_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WildwoodTrackerPumpIntent):
        return _execute_wildwood_tracker(sink, intent)
    if isinstance(intent, ExhumeIntent):
        return _execute_exhume(sink, intent)
    raise TypeError(f"Unsupported p2_b7_22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_22_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == WILDWOOD_TRACKER_OP:
            if "condition_met" not in bound and "condition_met" in item_ctx:
                bound["condition_met"] = bool(item_ctx["condition_met"])
        elif op == EXHUME_OP:
            for key in ("_seat_order", "_remaining_seats", "_selections"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
