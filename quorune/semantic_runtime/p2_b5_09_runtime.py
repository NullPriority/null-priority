"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-189`` (``p2-b5-09``).

Cards covered:
1. Shields Up! (``0e14940b-87e1-4139-8f30-3629b3ad3a59``)
   - ``Target artifact or creature you control gains hexproof and indestructible
     until end of turn. If it's a creature, put a +1/+1 counter on it.``

2. Support Mission (``59a4c4cf-07b4-4009-bbea-7da7b31f09a1``)
   - ``Whenever a creature you control enters, put a quest counter on this
     enchantment. Put a +1/+1 counter on that creature. If this enchantment
     has five or more quest counters on it, instead put two +1/+1 counters on
     that creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SHIELDS_UP_ORACLE_ID = "0e14940b-87e1-4139-8f30-3629b3ad3a59"
SHIELDS_UP_NAME = "Shields Up!"
SHIELDS_UP_CAPABILITY = "spell.shields_up.grant_hexproof_indestructible_creature_counter"
SHIELDS_UP_TEMPLATE_ID = "p2-b5-09-shields-up-v1"
SHIELDS_UP_OP = "p2_b5_09_shields_up"
SHIELDS_UP_HANDLER_ID = "choice.p2_b5_09.shields_up.v1"
SHIELDS_UP_EVENT = "p2.b5_09.shields_up.resolved"
SHIELDS_UP_EXPIRE_EVENT = "p2.b5_09.shields_up.expired"
SHIELDS_UP_STATS_KEY = "p2_b5_09_shields_up_riders"
SHIELDS_UP_ANNOTATION = "p2_b5_09_shields_up"

SUPPORT_MISSION_ORACLE_ID = "59a4c4cf-07b4-4009-bbea-7da7b31f09a1"
SUPPORT_MISSION_NAME = "Support Mission"
SUPPORT_MISSION_CAPABILITY = "trigger.etb.support_mission_quest_counter_and_plus_counters"
SUPPORT_MISSION_TEMPLATE_ID = "p2-b5-09-support-mission-v1"
SUPPORT_MISSION_OP = "p2_b5_09_support_mission"
SUPPORT_MISSION_HANDLER_ID = "choice.p2_b5_09.support_mission.v1"
SUPPORT_MISSION_EVENT = "p2.b5_09.support_mission.resolved"
SUPPORT_MISSION_ANNOTATION = "p2_b5_09_support_mission"
SUPPORT_MISSION_QUEST_THRESHOLD = 5

P2_B5_09_ORACLE_IDS: dict[str, str] = {
    SHIELDS_UP_NAME: SHIELDS_UP_ORACLE_ID,
    SUPPORT_MISSION_NAME: SUPPORT_MISSION_ORACLE_ID,
}

P2_B5_09_OPS: frozenset[str] = frozenset(
    {
        SHIELDS_UP_OP,
        SUPPORT_MISSION_OP,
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
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "artifact" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_artifact") is True:
            return True
        if ann.get("token_types") and "artifact" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    for field in ("keywords", "temporary_keywords"):
        raw_kws = getattr(card, field, None)
        if raw_kws:
            for k in raw_kws:
                kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_shields_up(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud and protection from white/instants/everything.
    Note: hexproof does NOT prevent targeting a permanent you control."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if "protection from white" in kws or "protection from instants" in kws:
        return False
    if "protection from everything" in kws:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"white", "w", "instant", "instants", "everything"}:
                return False
    return True


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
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
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", None) or actor or None,
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor or None,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _grant_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    kw = keyword.strip().lower()
    # Update dataclass field if present.
    model_temp = getattr(card, "temporary_keywords", None)
    if isinstance(model_temp, list):
        if kw not in model_temp:
            model_temp.append(kw)
    # Mirror in annotations with source attribution for clean expiration.
    anns = _ensure_card_annotations_dict(card)
    temp_kws = anns.get("temporary_keywords")
    if not isinstance(temp_kws, list):
        temp_kws = list(temp_kws) if isinstance(temp_kws, (tuple, set, frozenset)) else []
    if kw not in temp_kws:
        temp_kws.append(kw)
    anns["temporary_keywords"] = temp_kws

    granted = anns.get("granted_keyword_sources")
    if not isinstance(granted, list):
        granted = []
    entry = {"keyword": kw, "source_tag": tag, "duration": "until_end_of_turn"}
    if entry not in granted:
        granted.append(entry)
    anns["granted_keyword_sources"] = granted


def _revoke_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    kw = keyword.strip().lower()
    anns = _ensure_card_annotations_dict(card)
    granted = anns.get("granted_keyword_sources")
    if isinstance(granted, list):
        remaining = [
            e
            for e in granted
            if not (
                isinstance(e, Mapping)
                and e.get("keyword") == kw
                and e.get("source_tag") == tag
            )
        ]
        anns["granted_keyword_sources"] = remaining
        still_granted = any(
            isinstance(e, Mapping) and e.get("keyword") == kw for e in remaining
        )
    else:
        still_granted = False
    if not still_granted:
        temp_kws = anns.get("temporary_keywords")
        if isinstance(temp_kws, list) and kw in temp_kws:
            anns["temporary_keywords"] = [k for k in temp_kws if k != kw]
        model_temp = getattr(card, "temporary_keywords", None)
        if isinstance(model_temp, list) and kw in model_temp:
            card.temporary_keywords = [k for k in model_temp if k != kw]


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_shields_up_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of artifacts or creatures controlled by ``actor`` on the
    battlefield that are legal targets for Shields Up!."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not (_is_artifact(host_or_query, card) or _is_creature(host_or_query, card)):
            continue
        if not _is_targetable_by_shields_up(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def support_mission_triggers_for_entry(
    host_or_query: Any,
    entering_card: Any,
) -> tuple[str, ...]:
    """Return refs of battlefield Support Mission enchantments controlled by the
    entering creature's controller (empty if the entering permanent isn't a
    creature)."""
    if entering_card is None or not _is_creature(host_or_query, entering_card):
        return ()
    controller = _card_controller(entering_card)
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if (
            str(getattr(card, "oracle_id", "") or "") == SUPPORT_MISSION_ORACLE_ID
            or str(getattr(card, "printed_name", "") or "") == SUPPORT_MISSION_NAME
        ):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ShieldsUpIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class SupportMissionIntent:
    actor: str
    source_ref: str = ""
    entering_ref: str = ""
    last_known_quest_counters: int | None = None
    turn_sequence: int = 0


P2_B5_09_INTENT_TYPES = (
    ShieldsUpIntent,
    SupportMissionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_09_OPS:
        return None
    if raw_effect.get("p2_b5_09_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_09_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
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
        if op == SHIELDS_UP_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = str(item_ctx["target_ref"] or "")
        if op == SUPPORT_MISSION_OP:
            if "entering_ref" not in bound and item_ctx.get("entering_ref") is not None:
                bound["entering_ref"] = str(item_ctx["entering_ref"] or "")
            if (
                "last_known_quest_counters" not in bound
                and item_ctx.get("last_known_quest_counters") is not None
            ):
                bound["last_known_quest_counters"] = int(
                    item_ctx["last_known_quest_counters"]
                )

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers
# ---------------------------------------------------------------------------

def _execute_shields_up(
    sink: Any,
    intent: ShieldsUpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, SHIELDS_UP_EVENT, f"{SHIELDS_UP_NAME} had no target", details)
        return SHIELDS_UP_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not on battlefield)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    if _card_controller(card) != actor:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_controlled_by_actor",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (illegal controller)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    is_creature = _is_creature(sink, card)
    is_artifact = _is_artifact(sink, card)
    if not (is_artifact or is_creature):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_artifact_or_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not an artifact or creature)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    if not _is_targetable_by_shields_up(sink, card, actor):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            SHIELDS_UP_EVENT,
            f"{SHIELDS_UP_NAME} fizzled (not targetable)",
            details,
        )
        return SHIELDS_UP_EVENT, details

    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = (
        f"{SHIELDS_UP_ANNOTATION}:{source_oid or intent.source_ref}:{target_oid}:{turn_seq}"
    )
    _grant_temp_keyword(card, "hexproof", source_tag)
    _grant_temp_keyword(card, "indestructible", source_tag)

    counters_added = 0
    if is_creature:
        counters = _ensure_counters_dict(card)
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
        counters_added = 1

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "controller": actor,
        "granted_keywords": ["hexproof", "indestructible"],
        "source_tag": source_tag,
        "layer": 6,
        "duration": "until_end_of_turn",
        "counters_added": counters_added,
        "turn_sequence": turn_seq,
        "active": True,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, SHIELDS_UP_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": SHIELDS_UP_ANNOTATION,
            **rider,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "is_artifact": is_artifact,
        "is_creature": is_creature,
        "granted_keywords": ["hexproof", "indestructible"],
        "plus_counters_added": counters_added,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        SHIELDS_UP_EVENT,
        f"{SHIELDS_UP_NAME} granted hexproof and indestructible to {card.ref}",
        details,
    )
    return SHIELDS_UP_EVENT, details


def expire_shields_up_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active Shields Up! temporary hexproof/indestructible grants at
    cleanup (CR 514.2). Any +1/+1 counter placed on a creature remains."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(SHIELDS_UP_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(sink, target_ref)
            source_tag = str(rider.get("source_tag") or "")
            controller = str(rider.get("controller") or seat)

            if (
                card is None
                or not _on_battlefield(card)
                or str(getattr(card, "object_id", "") or "") != target_oid
            ):
                rider["active"] = False
                rider["ended_reason"] = "left_battlefield"
                results.append(
                    {
                        "target_ref": target_ref,
                        "ended_reason": "left_battlefield",
                        "revoked": False,
                    }
                )
                continue

            _revoke_temp_keyword(card, "hexproof", source_tag)
            _revoke_temp_keyword(card, "indestructible", source_tag)
            rider["active"] = False
            rider["ended_reason"] = "cleanup"

            expire_details = {
                "target_ref": str(card.ref),
                "target_object_id": target_oid,
                "controller": controller,
                "revoked_keywords": ["hexproof", "indestructible"],
                "ended_reason": "cleanup",
                "revoked": True,
                "turn_sequence": rider.get("turn_sequence", 0),
            }
            _log_event(
                sink,
                controller,
                SHIELDS_UP_EXPIRE_EVENT,
                f"{SHIELDS_UP_NAME} ended at cleanup for {card.ref}",
                expire_details,
            )
            results.append(expire_details)

    return results


def _execute_support_mission(
    sink: Any,
    intent: SupportMissionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    entering = _card_by_ref(sink, intent.entering_ref) if intent.entering_ref else None
    entering_oid = str(getattr(entering, "object_id", "") or "") if entering is not None else ""

    quest_counter_added = False
    quest_count = (
        int(intent.last_known_quest_counters)
        if intent.last_known_quest_counters is not None
        else 0
    )

    # Step 1: put a quest counter on this enchantment (if still on battlefield).
    if source is not None and _on_battlefield(source):
        src_counters = _ensure_counters_dict(source)
        quest_count = int(src_counters.get("quest", 0)) + 1
        src_counters["quest"] = quest_count
        quest_counter_added = True

    # Step 2: check whether it has 5+ quest counters (including the one just added).
    counters_to_put = 2 if quest_count >= SUPPORT_MISSION_QUEST_THRESHOLD else 1

    # Step 3: put +1/+1 counter(s) on that creature (if still on battlefield).
    plus_counters_added = 0
    if entering is not None and _on_battlefield(entering) and _is_creature(sink, entering):
        ent_counters = _ensure_counters_dict(entering)
        ent_counters["+1/+1"] = int(ent_counters.get("+1/+1", 0)) + counters_to_put
        plus_counters_added = counters_to_put

    _ensure_annotations_list(state).append(
        {
            "kind": SUPPORT_MISSION_ANNOTATION,
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "entering_object_id": entering_oid,
            "entering_ref": intent.entering_ref,
            "controller": actor,
            "quest_counter_added": quest_counter_added,
            "quest_counters_after": quest_count,
            "plus_counters_added": plus_counters_added,
            "turn_sequence": turn_seq,
        }
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "entering_ref": intent.entering_ref,
        "entering_object_id": entering_oid,
        "controller": actor,
        "quest_counter_added": quest_counter_added,
        "quest_counters_after": quest_count,
        "threshold_met": quest_count >= SUPPORT_MISSION_QUEST_THRESHOLD,
        "plus_counters_added": plus_counters_added,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        SUPPORT_MISSION_EVENT,
        f"{SUPPORT_MISSION_NAME} placed {plus_counters_added} +1/+1 counter(s) (quest={quest_count})",
        details,
    )
    return SUPPORT_MISSION_EVENT, details


def execute_p2_b5_09_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ShieldsUpIntent):
        return _execute_shields_up(sink, intent)
    if isinstance(intent, SupportMissionIntent):
        return _execute_support_mission(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_09 intent: {type(intent).__name__}")
