"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-332`` (``p2-b7-32``).

Cards covered:
1. Gruesome Menagerie (Sorcery, ``{3}{B}{B}``)
   - ``Choose a creature card with mana value 1 in your graveyard, then do the
     same for creature cards with mana value 2 and 3. Return those cards to the
     battlefield.``

2. Engulf the Shore (Instant, ``{3}{U}``)
   - ``Return to their owners' hands all creatures with toughness less than or
     equal to the number of Islands you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRUESOME_MENAGERIE_NAME = "Gruesome Menagerie"
GRUESOME_MENAGERIE_TEMPLATE_ID = "p2-b7-32-gruesome-menagerie-v1"
GRUESOME_MENAGERIE_OP = "p2_b7_32_gruesome_menagerie"
GRUESOME_MENAGERIE_HANDLER_ID = "choice.p2_b7_32.gruesome_menagerie.v1"
GRUESOME_MENAGERIE_CAPABILITY = "spell.gruesome_menagerie.reanimate_mv_1_2_3_creatures"
GRUESOME_MENAGERIE_EVENT = "p2.b7_32.gruesome_menagerie.resolved"
GRUESOME_MENAGERIE_STATS_KEY = "p2_b7_32_gruesome_menagerie_records"
GRUESOME_MENAGERIE_MANA_VALUES: tuple[int, ...] = (1, 2, 3)

ENGULF_THE_SHORE_NAME = "Engulf the Shore"
ENGULF_THE_SHORE_TEMPLATE_ID = "p2-b7-32-engulf-the-shore-v1"
ENGULF_THE_SHORE_OP = "p2_b7_32_engulf_the_shore"
ENGULF_THE_SHORE_HANDLER_ID = "choice.p2_b7_32.engulf_the_shore.v1"
ENGULF_THE_SHORE_CAPABILITY = "spell.engulf_the_shore.bounce_creatures_toughness_lte_islands"
ENGULF_THE_SHORE_EVENT = "p2.b7_32.engulf_the_shore.resolved"
ENGULF_THE_SHORE_STATS_KEY = "p2_b7_32_engulf_the_shore_records"

P2_B7_32_OPS: frozenset[str] = frozenset(
    {
        GRUESOME_MENAGERIE_OP,
        ENGULF_THE_SHORE_OP,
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
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


def _card_mana_value(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        mv = ann.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    mv_attr = getattr(card, "mana_value", None)
    if isinstance(mv_attr, (int, float)) and not isinstance(mv_attr, bool):
        return int(mv_attr)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return int(rec_mv)
    return None


def _parse_int_stat(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _card_toughness(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness"):
            parsed = _parse_int_stat(ann.get(key))
            if parsed is not None:
                return parsed
        base = _parse_int_stat(ann.get("base_toughness"))
    else:
        base = None

    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, "toughness", None))
    if base is None:
        return None

    modifier = 0
    if isinstance(ann, Mapping):
        mod = _parse_int_stat(ann.get("toughness_modifier"))
        if mod is not None:
            modifier += mod
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        modifier += int(counters.get("+1/+1", 0) or 0)
        modifier -= int(counters.get("-1/-1", 0) or 0)
        modifier += int(counters.get("+0/+1", 0) or 0)
        modifier -= int(counters.get("-0/-1", 0) or 0)
        modifier += int(counters.get("+1/+2", 0) or 0) * 2
        modifier -= int(counters.get("-0/-2", 0) or 0) * 2
    return base + modifier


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


def _remove_from_all_zones(state: Any, object_id: str) -> None:
    for pstate in (getattr(state, "players", None) or {}).values():
        zones = getattr(pstate, "zones", None)
        if not isinstance(zones, Mapping):
            continue
        for zone_list in zones.values():
            if isinstance(zone_list, list) and object_id in zone_list:
                zone_list.remove(object_id)


# ---------------------------------------------------------------------------
# Gruesome Menagerie helpers
# ---------------------------------------------------------------------------

def gruesome_menagerie_candidates(
    host_or_query: Any,
    controller: str,
    mana_value: int,
    *,
    excluded_refs: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Return legal creature card refs in ``controller``'s graveyard with ``mana_value``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    graveyard = (getattr(pstate, "zones", None) or {}).get("graveyard") or ()
    cards = getattr(state, "cards", None) or {}
    excluded = set(excluded_refs)
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in excluded:
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" not in types:
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv == int(mana_value):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Engulf the Shore helpers
# ---------------------------------------------------------------------------

def count_controlled_islands(host_or_query: Any, controller: str) -> int:
    """Return the number of Islands on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "island" in subtypes:
            count += 1
    return count


def engulf_the_shore_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[int, tuple[str, ...]]:
    """Return ``(island_count, creature_refs_to_bounce)`` for Engulf the Shore."""
    island_count = count_controlled_islands(host_or_query, controller)
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" not in types:
            continue
        toughness = _card_toughness(host_or_query, card)
        if toughness is not None and toughness <= island_count:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return island_count, tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GruesomeMenagerieIntent:
    controller: str
    source_ref: str
    chosen_refs: tuple[str, ...] = ()
    capability: str = GRUESOME_MENAGERIE_CAPABILITY


@dataclass(frozen=True)
class EngulfTheShoreIntent:
    controller: str
    source_ref: str
    capability: str = ENGULF_THE_SHORE_CAPABILITY


P2_B7_32_INTENT_TYPES = (
    GruesomeMenagerieIntent,
    EngulfTheShoreIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_gruesome_menagerie(
    sink: Any,
    intent: GruesomeMenagerieIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    returned_refs: list[str] = []
    returned_oids: list[str] = []
    skipped_refs: list[str] = []

    if pstate is not None:
        seen_oids: set[str] = set()
        for ref in intent.chosen_refs:
            card = _card_by_ref(sink, ref)
            if card is None or getattr(card, "zone", None) != "graveyard":
                skipped_refs.append(ref)
                continue
            if str(getattr(card, "owner", "") or "") != intent.controller:
                skipped_refs.append(ref)
                continue
            types, _ = _card_types_and_subtypes(sink, card)
            if "creature" not in types:
                skipped_refs.append(ref)
                continue
            oid = str(card.object_id)
            if oid in seen_oids:
                continue
            seen_oids.add(oid)
            returned_oids.append(oid)
            returned_refs.append(ref)

        if returned_oids:
            if callable(getattr(sink, "active_seats", None)):
                from ..zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(sink).move_cards_simultaneously(
                    [(oid, "battlefield") for oid in returned_oids],
                    reason="gruesome_menagerie_return_to_battlefield",
                    destination_controllers={oid: intent.controller for oid in returned_oids},
                )
            else:
                cards = getattr(state, "cards", None) or {}
                bf = pstate.zones.setdefault("battlefield", [])
                for oid in returned_oids:
                    _remove_from_all_zones(state, oid)
                    bf.append(oid)
                    card = cards.get(oid)
                    if card is not None:
                        card.zone = "battlefield"
                        card.controller = intent.controller

    reason = (
        f"returned_{len(returned_refs)}_cards"
        if returned_refs
        else "no_eligible_creatures_chosen"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "chosen_refs": list(intent.chosen_refs),
        "returned_refs": returned_refs,
        "skipped_refs": skipped_refs,
        "returned_count": len(returned_refs),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GRUESOME_MENAGERIE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GRUESOME_MENAGERIE_EVENT,
        f"{GRUESOME_MENAGERIE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_engulf_the_shore(
    sink: Any,
    intent: EngulfTheShoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    island_count, bounce_refs = engulf_the_shore_targets(sink, intent.controller)
    bounced_oids: list[str] = []
    bounced_refs: list[str] = []
    bounced_owners: dict[str, str] = {}

    for ref in bounce_refs:
        card = _card_by_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        oid = str(card.object_id)
        owner = str(getattr(card, "owner", "") or "")
        owner_state = (getattr(state, "players", None) or {}).get(owner)
        if owner_state is None:
            continue
        bounced_oids.append(oid)
        bounced_refs.append(ref)
        bounced_owners[ref] = owner

    if bounced_oids:
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_cards_simultaneously(
                [(oid, "hand") for oid in bounced_oids],
                reason="engulf_the_shore_return_to_hand",
            )
        else:
            cards = getattr(state, "cards", None) or {}
            players = getattr(state, "players", None) or {}
            for oid in bounced_oids:
                card = cards.get(oid)
                if card is None:
                    continue
                owner = str(getattr(card, "owner", "") or "")
                owner_state = players.get(owner)
                if owner_state is None:
                    continue
                _remove_from_all_zones(state, oid)
                owner_state.zones.setdefault("hand", []).append(oid)
                card.zone = "hand"
                card.controller = owner
                if isinstance(getattr(card, "annotations", None), dict):
                    card.annotations.pop("attacking", None)

    reason = (
        f"bounced_{len(bounced_refs)}_creatures"
        if bounced_refs
        else "no_creatures_matched"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "island_count": island_count,
        "bounced_refs": bounced_refs,
        "bounced_owners": bounced_owners,
        "bounced_count": len(bounced_refs),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ENGULF_THE_SHORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ENGULF_THE_SHORE_EVENT,
        f"{ENGULF_THE_SHORE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GruesomeMenagerieIntent):
        return _execute_gruesome_menagerie(sink, intent)
    if isinstance(intent, EngulfTheShoreIntent):
        return _execute_engulf_the_shore(sink, intent)
    raise TypeError(f"Unsupported p2_b7_32 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_32_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op == GRUESOME_MENAGERIE_OP:
        bound.setdefault("mv_step", 1)
        chosen = bound.get("chosen_refs")
        if chosen is None:
            bound["chosen_refs"] = ()
        elif not isinstance(chosen, tuple):
            bound["chosen_refs"] = tuple(str(r) for r in chosen if r)
    return bound
