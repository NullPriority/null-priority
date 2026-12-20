"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-273`` (``p2-b6-33``).

Cards covered:
1. Uglúk of the White Hand (Legendary Creature — Orc Soldier)
   - ``Whenever another creature you control dies, put a +1/+1 counter on
     Uglúk. If that creature was a Goblin or Orc, put two +1/+1 counters on
     Uglúk instead.``

2. You Cannot Pass! (Instant)
   - ``Destroy target creature that blocked or was blocked by a legendary
     creature this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

UGLUK_NAME = "Uglúk of the White Hand"
UGLUK_TEMPLATE_ID = "p2-b6-33-ugluk-of-the-white-hand-v1"
UGLUK_OP = "p2_b6_33_ugluk_dies"
UGLUK_HANDLER_ID = "choice.p2_b6_33.ugluk_dies.v1"
UGLUK_CAPABILITY = "trigger.dies.ugluk_another_creature_counters_goblin_orc"
UGLUK_EVENT = "p2.b6_33.ugluk_of_the_white_hand.resolved"
UGLUK_STATS_KEY = "p2_b6_33_ugluk_records"

YOU_CANNOT_PASS_NAME = "You Cannot Pass!"
YOU_CANNOT_PASS_TEMPLATE_ID = "p2-b6-33-you-cannot-pass-v1"
YOU_CANNOT_PASS_OP = "p2_b6_33_you_cannot_pass"
YOU_CANNOT_PASS_HANDLER_ID = "choice.p2_b6_33.you_cannot_pass.v1"
YOU_CANNOT_PASS_CAPABILITY = "spell.you_cannot_pass.destroy_blocked_by_legendary"
YOU_CANNOT_PASS_EVENT = "p2.b6_33.you_cannot_pass.resolved"
YOU_CANNOT_PASS_STATS_KEY = "p2_b6_33_you_cannot_pass_records"
YOU_CANNOT_PASS_COMBAT_KEY = "p2_b6_33_block_events"

P2_B6_33_OPS: frozenset[str] = frozenset(
    {
        UGLUK_OP,
        YOU_CANNOT_PASS_OP,
    }
)

_BONUS_SUBTYPES: frozenset[str] = frozenset({"goblin", "orc"})


# ---------------------------------------------------------------------------
# Helpers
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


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


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_legendary_creature_type_line(type_line: str) -> bool:
    if not type_line:
        return False
    types, _, supertypes = type_parts(type_line)
    return "creature" in types and "legendary" in supertypes


def _is_legendary_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    return _is_legendary_creature_type_line(_card_type_line(host_or_query, card))


def _is_goblin_or_orc_type_line(type_line: str) -> bool:
    if not type_line:
        return False
    _, subtypes, _ = type_parts(type_line)
    return bool(_BONUS_SUBTYPES.intersection(subtypes))


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    target_kw = keyword.strip().lower()
    if not target_kw or card is None:
        return False
    temp_kws = getattr(card, "temporary_keywords", None) or ()
    for kw in temp_kws:
        if isinstance(kw, str) and kw.strip().lower() == target_kw:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kws = ann.get("keywords") or ()
        if isinstance(ann_kws, str):
            if ann_kws.strip().lower() == target_kw:
                return True
        else:
            for kw in ann_kws:
                if isinstance(kw, str) and kw.strip().lower() == target_kw:
                    return True
        if ann.get(target_kw) is True:
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None) or ()
        for kw in rec_kws:
            if isinstance(kw, str) and kw.strip().lower() == target_kw:
                return True
    return False


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    dest_controller: str,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, destination, controller=dest_controller
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = destination
    card.controller = dest_controller
    card.tapped = False


def _add_plus_one_counters(card: Any, count: int) -> int:
    if count <= 0:
        return int((getattr(card, "counters", None) or {}).get("+1/+1", 0))
    counters = getattr(card, "counters", None)
    if counters is None or not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_total = int(counters.get("+1/+1", 0) or 0) + count
    counters["+1/+1"] = new_total
    return new_total


# ---------------------------------------------------------------------------
# Combat pairing helpers for You Cannot Pass!
# ---------------------------------------------------------------------------

def record_block_event(
    host_or_state: Any,
    blocker_ref: str,
    attacker_ref: str,
    *,
    blocker_is_legendary: bool | None = None,
    attacker_is_legendary: bool | None = None,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Record a block pairing for the current turn so You Cannot Pass! can
    determine whether a creature blocked or was blocked by a legendary creature
    this turn (CR 509.1, even if either creature later left combat).
    """
    state = _resolve_state(host_or_state)
    seq = _current_turn_sequence(host_or_state) if turn_sequence is None else int(turn_sequence)
    blocker = _card_by_object_id_or_ref(host_or_state, blocker_ref)
    attacker = _card_by_object_id_or_ref(host_or_state, attacker_ref)
    if blocker_is_legendary is None:
        blocker_is_legendary = _is_legendary_creature_card(host_or_state, blocker)
    if attacker_is_legendary is None:
        attacker_is_legendary = _is_legendary_creature_card(host_or_state, attacker)

    record = {
        "turn_sequence": seq,
        "blocker_ref": str(getattr(blocker, "ref", None) or blocker_ref),
        "blocker_object_id": str(getattr(blocker, "object_id", None) or ""),
        "attacker_ref": str(getattr(attacker, "ref", None) or attacker_ref),
        "attacker_object_id": str(getattr(attacker, "object_id", None) or ""),
        "blocker_is_legendary": bool(blocker_is_legendary),
        "attacker_is_legendary": bool(attacker_is_legendary),
    }

    players = getattr(state, "players", {}) or {}
    if players:
        seat = (
            getattr(blocker, "controller", None)
            or getattr(attacker, "controller", None)
            or next(iter(players.keys()))
        )
        pstate = players.get(seat) or next(iter(players.values()))
        _ensure_stats_list(pstate, YOU_CANNOT_PASS_COMBAT_KEY).append(dict(record))
    return record


def _iter_block_records_for_turn(host_or_query: Any, turn_sequence: int) -> list[Mapping[str, Any]]:
    state = _resolve_state(host_or_query)
    records: list[Mapping[str, Any]] = []
    players = getattr(state, "players", {}) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None) or {}
        bucket = stats.get(YOU_CANNOT_PASS_COMBAT_KEY)
        if not isinstance(bucket, (list, tuple)):
            continue
        for rec in bucket:
            if isinstance(rec, Mapping) and rec.get("turn_sequence") == turn_sequence:
                records.append(rec)
    return records


def _card_blocked_or_blocked_by_legendary_this_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    if card is None:
        return False
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    ref = str(getattr(card, "ref", "") or "")
    oid = str(getattr(card, "object_id", "") or "")

    # 1. Explicit stats records for this turn (survives leaving combat / LKI).
    for rec in _iter_block_records_for_turn(host_or_query, seq):
        b_ref = str(rec.get("blocker_ref") or "")
        b_oid = str(rec.get("blocker_object_id") or "")
        a_ref = str(rec.get("attacker_ref") or "")
        a_oid = str(rec.get("attacker_object_id") or "")
        is_blocker = (ref and ref == b_ref) or (oid and oid == b_oid)
        is_attacker = (ref and ref == a_ref) or (oid and oid == a_oid)
        if is_blocker and rec.get("attacker_is_legendary") is True:
            return True
        if is_attacker and rec.get("blocker_is_legendary") is True:
            return True

    # 2. Direct annotations stamped for the current turn.
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in (
            "blocked_legendary_turn",
            "blocked_by_legendary_turn",
            "blocked_or_blocked_by_legendary_turn",
        ):
            if ann.get(key) == seq:
                return True

    # 3. Live combat state pairings (if present).
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        blockers_map = getattr(combat, "blockers", None)
        if isinstance(blockers_map, Mapping):
            for attacker_id, blocker_ids in blockers_map.items():
                attacker_card = _card_by_object_id_or_ref(host_or_query, str(attacker_id))
                attacker_leg = _is_legendary_creature_card(host_or_query, attacker_card)
                blocker_list = blocker_ids if isinstance(blocker_ids, (list, tuple, set)) else (blocker_ids,)
                is_att = (oid and oid == str(attacker_id)) or (ref and ref == str(attacker_id))
                for bid in blocker_list:
                    b_card = _card_by_object_id_or_ref(host_or_query, str(bid))
                    b_leg = _is_legendary_creature_card(host_or_query, b_card)
                    is_blk = (oid and oid == str(bid)) or (ref and ref == str(bid))
                    if is_blk and attacker_leg:
                        return True
                    if is_att and b_leg:
                        return True

    return False


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_you_cannot_pass_targets(
    host_or_query: Any,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures that blocked or were blocked
    by a legendary creature this turn.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and _card_blocked_or_blocked_by_legendary_this_turn(host_or_query, card, seq)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UglukDiesIntent:
    controller: str
    source_ref: str
    dying_ref: str
    dying_type_line: str = ""
    dying_controller: str = ""
    counter_count: int = 1
    capability: str = UGLUK_CAPABILITY


@dataclass(frozen=True)
class YouCannotPassIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int = 0
    capability: str = YOU_CANNOT_PASS_CAPABILITY


P2_B6_33_INTENT_TYPES = (
    UglukDiesIntent,
    YouCannotPassIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_ugluk_dies(
    sink: Any,
    intent: UglukDiesIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    dying_card = _card_by_object_id_or_ref(sink, intent.dying_ref)

    # Guard: must be ANOTHER creature controlled by Uglúk's controller.
    dying_controller = intent.dying_controller or (
        str(getattr(dying_card, "controller", "") or "") if dying_card is not None else ""
    )
    is_self = False
    if intent.dying_ref and intent.source_ref and intent.dying_ref == intent.source_ref:
        is_self = True
    if (
        source_card is not None
        and dying_card is not None
        and str(getattr(source_card, "object_id", "")) == str(getattr(dying_card, "object_id", ""))
    ):
        is_self = True

    dying_tl = intent.dying_type_line or (
        _card_type_line(sink, dying_card) if dying_card is not None else ""
    )
    is_bonus = _is_goblin_or_orc_type_line(dying_tl)
    expected_counters = 2 if is_bonus else 1

    if is_self:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "applied": False,
            "reason": "self_death_does_not_trigger",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: ignored self death", details)
        return actor, details

    if dying_controller and dying_controller != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "dying_controller": dying_controller,
            "applied": False,
            "reason": "not_controlled_by_source_controller",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: ignored opponent creature death", details)
        return actor, details

    if (
        source_card is None
        or getattr(source_card, "zone", None) != "battlefield"
        or getattr(source_card, "phased_out", False)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "applied": False,
            "reason": "source_not_on_battlefield",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: source left battlefield before resolution", details)
        return actor, details

    new_total = _add_plus_one_counters(source_card, expected_counters)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "dying_ref": intent.dying_ref,
        "dying_type_line": dying_tl,
        "applied": True,
        "is_goblin_or_orc": is_bonus,
        "counters_added": expected_counters,
        "total_plus_one_counters": new_total,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        UGLUK_EVENT,
        f"{UGLUK_NAME}: added {expected_counters} +1/+1 counter(s) (total {new_total})",
        details,
    )
    return actor, details


def _execute_you_cannot_pass(
    sink: Any,
    intent: YouCannotPassIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    target_card = _card_by_object_id_or_ref(sink, intent.target_ref)

    if not _is_battlefield_creature(sink, target_card):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "reason": "target_not_battlefield_creature",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target illegal (not a battlefield creature)", details)
        return actor, details

    if not _card_blocked_or_blocked_by_legendary_this_turn(sink, target_card, turn_seq):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "reason": "target_did_not_block_or_was_not_blocked_by_legendary",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target illegal (no legendary block this turn)", details)
        return actor, details

    if _has_keyword(sink, target_card, "indestructible"):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": str(target_card.ref),
            "destroyed": False,
            "reason": "indestructible",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target is indestructible", details)
        return actor, details

    owner = str(getattr(target_card, "owner", None) or getattr(target_card, "controller", actor))
    _move_card_to_zone(sink, target_card, "graveyard", owner)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target_card.ref),
        "target_owner": owner,
        "destroyed": True,
        "turn_sequence": turn_seq,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        YOU_CANNOT_PASS_EVENT,
        f"{YOU_CANNOT_PASS_NAME}: destroyed {target_card.ref}",
        details,
    )
    return actor, details


def execute_p2_b6_33_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UglukDiesIntent):
        return _execute_ugluk_dies(sink, intent)
    if isinstance(intent, YouCannotPassIntent):
        return _execute_you_cannot_pass(sink, intent)
    raise TypeError(f"Unsupported p2_b6_33 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_33_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == UGLUK_OP:
        ctx = getattr(item, "context", None) or {}
        if not bound.get("dying_ref") and ctx.get("dying_ref"):
            bound["dying_ref"] = str(ctx["dying_ref"])
        if not bound.get("dying_type_line") and ctx.get("dying_type_line"):
            bound["dying_type_line"] = str(ctx["dying_type_line"])
        if not bound.get("dying_controller") and ctx.get("dying_controller"):
            bound["dying_controller"] = str(ctx["dying_controller"])
    return bound
