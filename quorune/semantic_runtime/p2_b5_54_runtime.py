"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-234`` (``p2-b5-54``).

Cards covered:
1. Crashing Wave (``c8d3936f-4c08-4ffe-83c9-7ed26fb8f9cd``)
   - ``As an additional cost to cast this spell, waterbend {X}.``
   - ``Tap up to X target creatures, then distribute three stun counters among
     any number of tapped creatures your opponents control.``

2. Fatal Fissure (``202e45d6-8c7a-46db-85fb-634aa77b4097``)
   - ``Choose target creature. When that creature dies this turn, you
     earthbend 4.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CRASHING_WAVE_ORACLE_ID = "c8d3936f-4c08-4ffe-83c9-7ed26fb8f9cd"
CRASHING_WAVE_NAME = "Crashing Wave"
CRASHING_WAVE_WATERBEND_CAPABILITY = "casting.additional_cost.waterbend_x"
CRASHING_WAVE_CAPABILITY = "spell.crashing_wave.tap_up_to_x_distribute_stun_counters"
CRASHING_WAVE_WATERBEND_TEMPLATE_ID = "p2-b5-54-crashing-wave-waterbend-v1"
CRASHING_WAVE_TEMPLATE_ID = "p2-b5-54-crashing-wave-v1"
CRASHING_WAVE_WATERBEND_OP = "p2_b5_54_crashing_wave_waterbend"
CRASHING_WAVE_OP = "p2_b5_54_crashing_wave"
CRASHING_WAVE_STUN_OP = "p2_b5_54_crashing_wave_stun"
CRASHING_WAVE_WATERBEND_HANDLER_ID = "choice.p2_b5_54.crashing_wave_waterbend.v1"
CRASHING_WAVE_HANDLER_ID = "choice.p2_b5_54.crashing_wave.v1"
CRASHING_WAVE_STUN_HANDLER_ID = "choice.p2_b5_54.crashing_wave_stun.v1"
CRASHING_WAVE_WATERBEND_EVENT = "p2.b5_54.crashing_wave.waterbend_paid"
CRASHING_WAVE_TAP_EVENT = "p2.b5_54.crashing_wave.creatures_tapped"
CRASHING_WAVE_STUN_EVENT = "p2.b5_54.crashing_wave.stun_distributed"
CRASHING_WAVE_STUN_TOTAL = 3
CRASHING_WAVE_STATS_KEY = "p2_b5_54_crashing_wave_waterbend"
STUN_COUNTER_NAME = "stun"

FATAL_FISSURE_ORACLE_ID = "202e45d6-8c7a-46db-85fb-634aa77b4097"
FATAL_FISSURE_NAME = "Fatal Fissure"
FATAL_FISSURE_CAPABILITY = "spell.fatal_fissure.delayed_trigger_dies_earthbend_4"
FATAL_FISSURE_TEMPLATE_ID = "p2-b5-54-fatal-fissure-v1"
FATAL_FISSURE_OP = "p2_b5_54_fatal_fissure"
FATAL_FISSURE_EARTHBEND_OP = "p2_b5_54_fatal_fissure_earthbend"
FATAL_FISSURE_HANDLER_ID = "choice.p2_b5_54.fatal_fissure.v1"
FATAL_FISSURE_EARTHBEND_HANDLER_ID = "choice.p2_b5_54.fatal_fissure_earthbend.v1"
FATAL_FISSURE_EVENT = "p2.b5_54.fatal_fissure.delayed_trigger_registered"
FATAL_FISSURE_EARTHBEND_EVENT = "p2.b5_54.fatal_fissure.earthbend_applied"
FATAL_FISSURE_EARTHBEND_RETURN_EVENT = "p2.b5_54.fatal_fissure.earthbent_land_returned"
FATAL_FISSURE_EARTHBEND_AMOUNT = 4
FATAL_FISSURE_DELAYED_STATS_KEY = "p2_b5_54_fatal_fissure_delayed_triggers"
FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY = "p2_b5_54_earthbend_return_riders"

P2_B5_54_ORACLE_IDS: dict[str, str] = {
    CRASHING_WAVE_NAME: CRASHING_WAVE_ORACLE_ID,
    FATAL_FISSURE_NAME: FATAL_FISSURE_ORACLE_ID,
}

P2_B5_54_OPS: frozenset[str] = frozenset(
    {
        CRASHING_WAVE_WATERBEND_OP,
        CRASHING_WAVE_OP,
        CRASHING_WAVE_STUN_OP,
        FATAL_FISSURE_OP,
        FATAL_FISSURE_EARTHBEND_OP,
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


def _is_tapped(card: Any) -> bool:
    return bool(getattr(card, "tapped", False))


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
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
        added = annotations.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in added):
                return True
    return False


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "artifact" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_artifact") is True:
        return True
    return False


def _is_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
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


def _player_stats_dict(host_or_query: Any, seat: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_waterbend_helpers(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of untapped artifacts and creatures controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_tapped(card):
            continue
        if _is_artifact(host_or_query, card) or _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def crashing_wave_recorded_x(
    host_or_query: Any,
    actor: str,
    source_ref: str,
) -> int:
    """Read the waterbend {X} value recorded on PlayerState.stats."""
    if not source_ref:
        return 0
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        waterbend_map = stats.get(CRASHING_WAVE_STATS_KEY)
        if isinstance(waterbend_map, Mapping):
            entry = waterbend_map.get(source_ref)
            if isinstance(entry, Mapping):
                x_val = entry.get("x_value", 0)
                if isinstance(x_val, int) and not isinstance(x_val, bool):
                    return max(0, x_val)
            elif isinstance(entry, int) and not isinstance(entry, bool):
                return max(0, entry)
    return 0


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_tapped_opponent_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of tapped creatures on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == seat:
            continue
        if not _is_tapped(card):
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_controlled_lands(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Sorted refs of lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def trigger_fatal_fissure_if_died(
    host_or_query: Any,
    actor: str,
    died_identifier: str,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Check and mark matching Fatal Fissure delayed triggers for ``died_identifier``.

    Returns followup effect dicts for ``p2_b5_54_fatal_fissure_earthbend`` for each
    untriggered delayed trigger matching the dying creature during the same turn.
    """
    state = _resolve_state(host_or_query)
    current_turn = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    died_card = _card_by_object_id_or_ref(state, died_identifier)
    died_ref = str(getattr(died_card, "ref", "") or died_identifier)
    died_oid = str(getattr(died_card, "object_id", "") or died_identifier)

    stats = _player_stats_dict(state, actor)
    if stats is None:
        return []
    riders = stats.get(FATAL_FISSURE_DELAYED_STATS_KEY)
    if not isinstance(riders, list):
        return []

    followups: list[dict[str, Any]] = []
    for entry in riders:
        if not isinstance(entry, dict):
            continue
        if entry.get("triggered"):
            continue
        if int(entry.get("turn_sequence", -1)) != current_turn:
            continue
        entry_ref = str(entry.get("target_ref") or "")
        entry_oid = str(entry.get("target_object_id") or "")
        if died_ref in (entry_ref, entry_oid) or died_oid in (entry_ref, entry_oid):
            entry["triggered"] = True
            followups.append(
                {
                    "op": FATAL_FISSURE_EARTHBEND_OP,
                    "p2_b5_54_version": 1,
                    "_actor": actor,
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "earthbend_amount": int(
                        entry.get("earthbend_amount", FATAL_FISSURE_EARTHBEND_AMOUNT)
                    ),
                }
            )
    return followups


def return_earthbent_land_if_departed(
    sink: Any,
    actor: str,
    card_identifier: str,
) -> bool:
    """If an earthbent land with a rider died or was exiled, return it tapped."""
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(state, card_identifier)
    if card is None:
        return False
    zone = str(getattr(card, "zone", "") or "").lower()
    if zone not in ("graveyard", "exile"):
        return False

    stats = _player_stats_dict(state, actor)
    if stats is None:
        return False
    riders = stats.get(FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY)
    if not isinstance(riders, list):
        return False

    card_ref = str(getattr(card, "ref", "") or "")
    card_oid = str(getattr(card, "object_id", "") or "")
    matched: dict[str, Any] | None = None
    for entry in riders:
        if not isinstance(entry, dict) or entry.get("consumed"):
            continue
        if card_ref in (entry.get("land_ref"), entry.get("land_object_id")) or card_oid in (
            entry.get("land_ref"),
            entry.get("land_object_id"),
        ):
            matched = entry
            break
    if matched is None:
        return False

    matched["consumed"] = True
    owner = _card_owner(card) or actor
    moved = False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        zto = ZoneTransitionOwner(sink)
        zto.move_card(card_oid, "battlefield", controller=owner, tapped=True)
        moved = True
    except Exception:
        pass

    if not moved:
        players = getattr(state, "players", None) or {}
        for seat in dict.fromkeys((_card_controller(card), owner)):
            pstate = players.get(seat)
            if pstate is None:
                continue
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                src_list = zones.get(zone)
                if isinstance(src_list, list):
                    src_list[:] = [x for x in src_list if x not in (card_oid, card_ref)]
        dst_pstate = players.get(owner)
        if dst_pstate is not None:
            zones = getattr(dst_pstate, "zones", None)
            if isinstance(zones, dict):
                bf_list = zones.setdefault("battlefield", [])
                if isinstance(bf_list, list) and card_oid not in bf_list:
                    bf_list.append(card_oid)
        card.zone = "battlefield"
        card.controller = owner
        card.tapped = True

    _log_event(
        sink,
        actor,
        FATAL_FISSURE_EARTHBEND_RETURN_EVENT,
        f"{FATAL_FISSURE_NAME}: returned earthbent land {card_ref} to the battlefield tapped",
        {
            "source_ref": str(matched.get("source_ref") or ""),
            "land_ref": card_ref,
            "land_object_id": card_oid,
            "from_zone": zone,
            "owner": owner,
            "tapped": True,
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrashingWaveWaterbendIntent:
    actor: str
    source_ref: str
    x_value: int
    tapped_refs: tuple[str, ...]
    mana_paid: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CrashingWaveTapIntent:
    actor: str
    source_ref: str
    x_value: int
    target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CrashingWaveStunIntent:
    actor: str
    source_ref: str
    distribution: tuple[tuple[str, int], ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FatalFissureIntent:
    actor: str
    source_ref: str
    target_ref: str
    earthbend_amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FatalFissureEarthbendIntent:
    actor: str
    source_ref: str
    land_ref: str
    amount: int
    turn_sequence: int


P2_B5_54_INTENT_TYPES = (
    CrashingWaveWaterbendIntent,
    CrashingWaveTapIntent,
    CrashingWaveStunIntent,
    FatalFissureIntent,
    FatalFissureEarthbendIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_54_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_54_OPS:
        return None
    if raw_effect.get("p2_b5_54_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_54_version for {op}")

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
        if op == CRASHING_WAVE_WATERBEND_OP:
            for key in ("x_value", "tapped_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == CRASHING_WAVE_OP:
            for key in ("x_value", "target_refs", "stun_distribution", "stun_target_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == CRASHING_WAVE_STUN_OP:
            for key in ("stun_distribution", "target_refs", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == FATAL_FISSURE_OP:
            for key in ("target_ref", "earthbend_amount"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == FATAL_FISSURE_EARTHBEND_OP:
            for key in ("land_ref", "target_ref", "earthbend_amount"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_crashing_wave_waterbend(
    sink: Any,
    intent: CrashingWaveWaterbendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    tapped: list[str] = []

    for ref in intent.tapped_refs:
        if len(tapped) >= intent.x_value:
            break
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        if _card_controller(card) != actor or _is_tapped(card):
            continue
        if _is_artifact(sink, card) or _is_creature(sink, card):
            card.tapped = True
            tapped.append(str(getattr(card, "ref", ref)))

    mana_paid = max(0, intent.x_value - len(tapped))
    stats = _player_stats_dict(state, actor)
    if stats is not None and intent.source_ref:
        wb_map = stats.setdefault(CRASHING_WAVE_STATS_KEY, {})
        if isinstance(wb_map, dict):
            wb_map[intent.source_ref] = {
                "x_value": intent.x_value,
                "tapped_refs": list(tapped),
                "mana_paid": mana_paid,
                "turn_sequence": intent.turn_sequence,
            }

    details = {
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "tapped_refs": list(tapped),
        "mana_paid": mana_paid,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_WATERBEND_EVENT,
        f"{CRASHING_WAVE_NAME}: waterbent {{{intent.x_value}}} (tapped {len(tapped)}, mana {mana_paid})",
        details,
    )
    return actor, details


def _execute_crashing_wave_tap(
    sink: Any,
    intent: CrashingWaveTapIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    tapped: list[str] = []

    seen: set[str] = set()
    for ref in intent.target_refs:
        if len(tapped) >= intent.x_value:
            break
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        if not _is_creature(sink, card):
            continue
        cref = str(getattr(card, "ref", ref))
        if cref in seen:
            continue
        seen.add(cref)
        card.tapped = True
        tapped.append(cref)

    details = {
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "tapped_refs": list(tapped),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_TAP_EVENT,
        f"{CRASHING_WAVE_NAME}: tapped {len(tapped)} creature(s) (X={intent.x_value})",
        details,
    )
    return actor, details


def _execute_crashing_wave_stun(
    sink: Any,
    intent: CrashingWaveStunIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    applied: dict[str, int] = {}

    for ref, count in intent.distribution:
        if count <= 0:
            continue
        card = _card_by_object_id_or_ref(state, ref)
        if card is None or not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == actor:
            continue
        if not _is_tapped(card) or not _is_creature(sink, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            counters[STUN_COUNTER_NAME] = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + count
        else:
            card.counters = {STUN_COUNTER_NAME: count}
        cref = str(getattr(card, "ref", ref))
        applied[cref] = applied.get(cref, 0) + count

    total_placed = sum(applied.values())
    details = {
        "source_ref": intent.source_ref,
        "distribution": dict(applied),
        "total_stun_counters": total_placed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRASHING_WAVE_STUN_EVENT,
        f"{CRASHING_WAVE_NAME}: placed {total_placed} stun counter(s)",
        details,
    )
    return actor, details


def _execute_fatal_fissure(
    sink: Any,
    intent: FatalFissureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    registered = False
    target_ref = intent.target_ref
    target_oid = ""

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card) and _is_creature(sink, card):
            target_ref = str(getattr(card, "ref", target_ref))
            target_oid = str(getattr(card, "object_id", "") or "")
            stats = _player_stats_dict(state, actor)
            if stats is not None:
                riders = stats.setdefault(FATAL_FISSURE_DELAYED_STATS_KEY, [])
                if isinstance(riders, list):
                    riders.append(
                        {
                            "source_ref": intent.source_ref,
                            "target_ref": target_ref,
                            "target_object_id": target_oid,
                            "controller": actor,
                            "earthbend_amount": intent.earthbend_amount,
                            "turn_sequence": intent.turn_sequence,
                            "triggered": False,
                        }
                    )
                    registered = True

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "earthbend_amount": intent.earthbend_amount,
        "delayed_trigger_registered": registered,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{FATAL_FISSURE_NAME}: armed delayed earthbend {intent.earthbend_amount} trigger on {target_ref}"
        if registered
        else f"{FATAL_FISSURE_NAME}: target {target_ref} no longer legal"
    )
    _log_event(sink, actor, FATAL_FISSURE_EVENT, summary, details)
    return actor, details


def _execute_fatal_fissure_earthbend(
    sink: Any,
    intent: FatalFissureEarthbendIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    applied = False
    land_ref = intent.land_ref
    land_oid = ""

    if land_ref:
        card = _card_by_object_id_or_ref(state, land_ref)
        if (
            card is not None
            and _on_battlefield(card)
            and _card_controller(card) == actor
            and _is_land(sink, card)
        ):
            land_ref = str(getattr(card, "ref", land_ref))
            land_oid = str(getattr(card, "object_id", "") or "")

            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            ann["earthbent"] = True
            ann["is_creature"] = True
            ann["is_land"] = True
            ann["base_power"] = 0
            ann["base_toughness"] = 0
            added_types = ann.get("added_types")
            if isinstance(added_types, list):
                if "Creature" not in added_types:
                    added_types.append("Creature")
            else:
                ann["added_types"] = ["Creature"]
            kws = ann.get("keywords")
            if isinstance(kws, list):
                if "Haste" not in kws:
                    kws.append("Haste")
            else:
                ann["keywords"] = ["Haste"]

            counters = getattr(card, "counters", None)
            if isinstance(counters, dict):
                counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + intent.amount
            else:
                card.counters = {"+1/+1": intent.amount}

            stats = _player_stats_dict(state, actor)
            if stats is not None:
                riders = stats.setdefault(FATAL_FISSURE_EARTHBEND_RETURN_STATS_KEY, [])
                if isinstance(riders, list):
                    riders.append(
                        {
                            "source_ref": intent.source_ref,
                            "land_ref": land_ref,
                            "land_object_id": land_oid,
                            "controller": actor,
                            "consumed": False,
                            "turn_sequence": intent.turn_sequence,
                        }
                    )
            applied = True

    details = {
        "source_ref": intent.source_ref,
        "land_ref": land_ref,
        "land_object_id": land_oid,
        "amount": intent.amount if applied else 0,
        "applied": applied,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{FATAL_FISSURE_NAME}: earthbent {land_ref} with {intent.amount} +1/+1 counters"
        if applied
        else f"{FATAL_FISSURE_NAME}: land {land_ref} no longer legal for earthbend"
    )
    _log_event(sink, actor, FATAL_FISSURE_EARTHBEND_EVENT, summary, details)
    return actor, details


def execute_p2_b5_54_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CrashingWaveWaterbendIntent):
        return _execute_crashing_wave_waterbend(sink, intent)
    if isinstance(intent, CrashingWaveTapIntent):
        return _execute_crashing_wave_tap(sink, intent)
    if isinstance(intent, CrashingWaveStunIntent):
        return _execute_crashing_wave_stun(sink, intent)
    if isinstance(intent, FatalFissureIntent):
        return _execute_fatal_fissure(sink, intent)
    if isinstance(intent, FatalFissureEarthbendIntent):
        return _execute_fatal_fissure_earthbend(sink, intent)
    raise TypeError(f"Unsupported p2_b5_54 intent type: {type(intent).__name__}")
