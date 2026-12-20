"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-256`` (``p2-b6-16``).

Cards covered:
1. Curator of Sun's Creation (Creature — Human Artificer)
   - ``Whenever you discover, discover again for the same value. This ability
     triggers only once each turn.``

2. Deepfathom Echo (Creature — Merfolk Spirit)
   - ``At the beginning of combat on your turn, this creature explores. Then
     you may have it become a copy of another creature you control until end
     of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CURATOR_NAME = "Curator of Sun's Creation"
CURATOR_TEMPLATE_ID = "p2-b6-16-curator-of-suns-creation-v1"
CURATOR_OP = "p2_b6_16_curator_discover_again"
CURATOR_HANDLER_ID = "choice.p2_b6_16.curator_of_suns_creation.v1"
CURATOR_CAPABILITY = "trigger.curator_of_suns_creation.discover_again_once_per_turn"
CURATOR_EVENT = "p2.b6_16.curator_of_suns_creation.resolved"
CURATOR_TRIGGER_STATS_KEY = "p2_b6_16_curator_discover_triggers"
CURATOR_DECISION_CAST = "cast"
CURATOR_DECISION_HAND = "hand"
CURATOR_DECISION_NONE = "none"

DEEPFATHOM_NAME = "Deepfathom Echo"
DEEPFATHOM_TEMPLATE_ID = "p2-b6-16-deepfathom-echo-v1"
DEEPFATHOM_EXPLORE_OP = "p2_b6_16_deepfathom_echo"
DEEPFATHOM_COPY_OP = "p2_b6_16_deepfathom_echo_copy"
DEEPFATHOM_EXPLORE_HANDLER_ID = "choice.p2_b6_16.deepfathom_echo.explore.v1"
DEEPFATHOM_COPY_HANDLER_ID = "choice.p2_b6_16.deepfathom_echo.copy.v1"
DEEPFATHOM_CAPABILITY = "trigger.deepfathom_echo.explore_then_optional_copy"
DEEPFATHOM_EXPLORE_EVENT = "p2.b6_16.deepfathom_echo.explore_resolved"
DEEPFATHOM_COPY_EVENT = "p2.b6_16.deepfathom_echo.copy_resolved"
DEEPFATHOM_COPY_STATS_KEY = "p2_b6_16_deepfathom_echo_copy_riders"
DEEPFATHOM_COPY_ANNOTATION = "p2_b6_16_copy_rider"
DEEPFATHOM_PLACEMENT_TOP = "top"
DEEPFATHOM_PLACEMENT_GRAVEYARD = "graveyard"
DEEPFATHOM_PLACEMENT_HAND = "hand"
DEEPFATHOM_PLACEMENT_NONE = "none"
DEEPFATHOM_DECLINE = "decline"

P2_B6_16_OPS: frozenset[str] = frozenset(
    {
        CURATOR_OP,
        DEEPFATHOM_EXPLORE_OP,
        DEEPFATHOM_COPY_OP,
    }
)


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
    oid = getattr(card, "oracle_id", None)
    if oid and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oid)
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


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        val = ann.get("mana_value")
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        val = getattr(rec, "mana_value", None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    return 0


def _card_stat(host_or_query: Any, card: Any, field: str) -> Any:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and field in ann and ann[field] is not None:
        return ann[field]
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        val = getattr(rec, field, None)
        if val is not None:
            return val
    return None


def _card_keywords(host_or_query: Any, card: Any) -> tuple[str, ...]:
    if card is None:
        return ()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            return tuple(str(k) for k in kws)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            return tuple(str(k) for k in kws)
    return ()


def _is_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "land" in types


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if stats is None:
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if not isinstance(ann, list):
        ann = []
        try:
            setattr(state, "annotations", ann)
        except Exception:
            pass
    return ann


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


def _library_ids(state: Any, controller: str) -> list[str]:
    pstate = getattr(state, "players", {}).get(controller)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None) or {}
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return []


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    to_bottom: bool = False,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    target_controller = controller or str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn) and not to_bottom:
        try:
            move_fn(oid, destination, controller=target_controller)
            return
        except Exception:
            pass

    old_zone = getattr(card, "zone", None)
    owner = str(getattr(card, "owner", "") or target_controller)
    players = getattr(state, "players", {}) or {}
    if old_zone and owner in players:
        old_list = players[owner].zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_owner = owner if destination in ("library", "hand", "graveyard", "exile") else target_controller
    if dest_owner in players:
        dest_list = players[dest_owner].zones.setdefault(destination, [])
        if isinstance(dest_list, list):
            if oid in dest_list:
                dest_list.remove(oid)
            if to_bottom:
                dest_list.insert(0, oid)
            else:
                dest_list.append(oid)
    card.zone = destination
    if destination == "battlefield" and target_controller:
        card.controller = target_controller


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_val = int(counters.get("+1/+1", 0)) + amount
    counters["+1/+1"] = new_val
    return new_val


# ---------------------------------------------------------------------------
# Curator of Sun's Creation helpers
# ---------------------------------------------------------------------------

def extract_discover_value(item: Any, effect: Mapping[str, Any]) -> int:
    for source in (effect, getattr(item, "context", None) or {}):
        if isinstance(source, Mapping):
            for key in ("discover_value", "value", "amount", "n"):
                raw = source.get(key)
                if isinstance(raw, int) and not isinstance(raw, bool):
                    return max(0, raw)
    return 0


def curator_source_key(item: Any, effect: Mapping[str, Any]) -> str:
    raw = (
        effect.get("source_object_id")
        or getattr(item, "source_object_id", None)
        or effect.get("source_ref")
        or getattr(item, "ref", None)
        or ""
    )
    return str(raw)


def curator_can_trigger_this_turn(
    host_or_query: Any,
    controller: str,
    source_key: str,
    turn_sequence: int,
) -> bool:
    state = _resolve_state(host_or_query)
    pstate = getattr(state, "players", {}).get(controller)
    if pstate is None:
        return True
    stats = getattr(pstate, "stats", None) or {}
    records = stats.get(CURATOR_TRIGGER_STATS_KEY)
    if not isinstance(records, list):
        return True
    for rec in records:
        if (
            isinstance(rec, Mapping)
            and rec.get("source_key") == source_key
            and rec.get("turn_sequence") == turn_sequence
        ):
            return False
    return True


def scan_discover_library(
    host_or_query: Any,
    controller: str,
    discover_value: int,
) -> tuple[str | None, tuple[str, ...]]:
    """Return ``(hit_ref, skipped_exiled_refs)`` scanning from the top of library.

    In Quorune's library representation, the top of the library is the end of
    ``player.zones["library"]`` (index ``-1``).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    lib = _library_ids(state, controller)
    limit = max(0, int(discover_value))
    skipped: list[str] = []
    for oid in reversed(lib):
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", oid))
        if not _is_land(host_or_query, card) and _card_mana_value(host_or_query, card) <= limit:
            return ref, tuple(skipped)
        skipped.append(ref)
    return None, tuple(skipped)


# ---------------------------------------------------------------------------
# Deepfathom Echo helpers
# ---------------------------------------------------------------------------

def peek_top_library_card(host_or_query: Any, controller: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    lib = _library_ids(state, controller)
    if not lib:
        return None
    return cards.get(lib[-1])


def legal_other_controlled_creatures(
    host_or_query: Any,
    controller: str,
    source_ident: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    source = _card_by_object_id_or_ref(host_or_query, source_ident)
    source_oid = str(getattr(source, "object_id", "") or "")
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid, card in cards.items():
        if not _is_battlefield_creature(host_or_query, card):
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        if source_oid and str(oid) == source_oid:
            continue
        if source_ident and str(getattr(card, "ref", "") or "") == source_ident:
            continue
        refs.append(str(getattr(card, "ref", oid)))
    return tuple(sorted(refs))


def make_deepfathom_copy_effect(
    controller: str,
    source_ref: str,
    source_object_id: str,
    turn_sequence: int,
) -> dict[str, Any]:
    return {
        "op": DEEPFATHOM_COPY_OP,
        "p2_b6_16_version": 1,
        "controller": controller,
        "player": controller,
        "source_ref": source_ref,
        "source_object_id": source_object_id,
        "turn_sequence": turn_sequence,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CuratorDiscoverAgainIntent:
    controller: str
    source_ref: str
    source_key: str
    discover_value: int
    decision: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DeepfathomEchoExploreIntent:
    controller: str
    source_ref: str
    source_object_id: str
    placement: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DeepfathomEchoCopyIntent:
    controller: str
    source_ref: str
    source_object_id: str
    copy_target_ref: str
    turn_sequence: int


P2_B6_16_INTENT_TYPES = (
    CuratorDiscoverAgainIntent,
    DeepfathomEchoExploreIntent,
    DeepfathomEchoCopyIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_curator_discover_again(
    sink: Any,
    intent: CuratorDiscoverAgainIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_key = intent.source_key or intent.source_ref
    turn_seq = int(intent.turn_sequence)
    discover_value = max(0, int(intent.discover_value))

    if not curator_can_trigger_this_turn(sink, actor, source_key, turn_seq):
        details = {
            "source_ref": intent.source_ref,
            "source_key": source_key,
            "controller": actor,
            "discover_value": discover_value,
            "turn_sequence": turn_seq,
            "skipped": True,
            "reason": "already_triggered_this_turn",
            "hit_ref": "",
            "decision": CURATOR_DECISION_NONE,
            "bottomed_refs": [],
        }
        _log_event(
            sink,
            actor,
            CURATOR_EVENT,
            f"{CURATOR_NAME}: skipped (already triggered this turn for {source_key})",
            details,
        )
        return actor, details

    hit_ref, skipped_refs = scan_discover_library(sink, actor, discover_value)
    skipped_cards = [
        c for r in skipped_refs if (c := _card_by_object_id_or_ref(sink, r)) is not None
    ]
    for card in skipped_cards:
        _move_card_to_zone(sink, card, "exile", controller=actor)

    actual_decision = CURATOR_DECISION_NONE
    hit_card = _card_by_object_id_or_ref(sink, hit_ref) if hit_ref else None
    if hit_card is not None:
        _move_card_to_zone(sink, hit_card, "exile", controller=actor)
        if intent.decision == CURATOR_DECISION_CAST:
            _move_card_to_zone(sink, hit_card, "stack", controller=actor)
            actual_decision = CURATOR_DECISION_CAST
        else:
            _move_card_to_zone(sink, hit_card, "hand", controller=actor)
            actual_decision = CURATOR_DECISION_HAND

    bottomed_refs: list[str] = []
    for card in skipped_cards:
        _move_card_to_zone(sink, card, "library", controller=actor, to_bottom=True)
        bottomed_refs.append(str(getattr(card, "ref", "")))

    record = {
        "source_key": source_key,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "discover_value": discover_value,
        "hit_ref": hit_ref or "",
        "decision": actual_decision,
        "bottomed_count": len(bottomed_refs),
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, CURATOR_TRIGGER_STATS_KEY).append(record)

    details = {
        "source_ref": intent.source_ref,
        "source_key": source_key,
        "controller": actor,
        "discover_value": discover_value,
        "turn_sequence": turn_seq,
        "skipped": False,
        "hit_ref": hit_ref or "",
        "decision": actual_decision,
        "bottomed_refs": bottomed_refs,
    }
    _log_event(
        sink,
        actor,
        CURATOR_EVENT,
        f"{CURATOR_NAME}: discovered {discover_value} again (hit={hit_ref or 'none'}, decision={actual_decision})",
        details,
    )
    return actor, details


def _execute_deepfathom_explore(
    sink: Any,
    intent: DeepfathomEchoExploreIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_object_id or intent.source_ref)
    top_card = peek_top_library_card(sink, actor)

    if top_card is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "explored_ref": "",
            "is_land": False,
            "placement": DEEPFATHOM_PLACEMENT_NONE,
            "counter_added": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DEEPFATHOM_EXPLORE_EVENT,
            f"{DEEPFATHOM_NAME}: library empty, explore produced no revealed card",
            details,
        )
        return actor, details

    explored_ref = str(getattr(top_card, "ref", ""))
    is_land = _is_land(sink, top_card)
    counter_added = False
    if is_land:
        _move_card_to_zone(sink, top_card, "hand", controller=actor)
        placement = DEEPFATHOM_PLACEMENT_HAND
    else:
        if source is not None and getattr(source, "zone", None) == "battlefield":
            _add_plus_one_counter(source, 1)
            counter_added = True
        if intent.placement == DEEPFATHOM_PLACEMENT_GRAVEYARD:
            _move_card_to_zone(sink, top_card, "graveyard", controller=actor)
            placement = DEEPFATHOM_PLACEMENT_GRAVEYARD
        else:
            placement = DEEPFATHOM_PLACEMENT_TOP

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "explored_ref": explored_ref,
        "is_land": is_land,
        "placement": placement,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DEEPFATHOM_EXPLORE_EVENT,
        f"{DEEPFATHOM_NAME}: explored {explored_ref} (land={is_land}, placement={placement}, counter={counter_added})",
        details,
    )
    return actor, details


def _execute_deepfathom_copy(
    sink: Any,
    intent: DeepfathomEchoCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_object_id or intent.source_ref)

    if not intent.copy_target_ref or intent.copy_target_ref == DEEPFATHOM_DECLINE:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "copy_target_ref": "",
            "copied": False,
            "declined": True,
            "fizzled": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DEEPFATHOM_COPY_EVENT,
            f"{DEEPFATHOM_NAME}: declined optional copy effect",
            details,
        )
        return actor, details

    if source is None or getattr(source, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "copy_target_ref": intent.copy_target_ref,
            "copied": False,
            "declined": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DEEPFATHOM_COPY_EVENT,
            f"{DEEPFATHOM_NAME}: copy skipped (source no longer on battlefield)",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(sink, intent.copy_target_ref)
    if (
        not _is_battlefield_creature(sink, target)
        or str(getattr(target, "controller", "") or "") != actor
        or str(getattr(target, "object_id", "") or "") == str(getattr(source, "object_id", "") or "")
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "copy_target_ref": intent.copy_target_ref,
            "copied": False,
            "declined": False,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DEEPFATHOM_COPY_EVENT,
            f"{DEEPFATHOM_NAME}: copy fizzled (target {intent.copy_target_ref} is not another creature you control)",
            details,
        )
        return actor, details

    copied_name = str(getattr(target, "printed_name", "") or "")
    copied_type_line = _card_type_line(sink, target)
    copied_power = _card_stat(sink, target, "power")
    copied_toughness = _card_stat(sink, target, "toughness")
    copied_keywords = list(_card_keywords(sink, target))
    copied_oracle_id = str(getattr(target, "oracle_id", "") or "")

    rider = {
        "kind": DEEPFATHOM_COPY_ANNOTATION,
        "source_ref": str(getattr(source, "ref", intent.source_ref)),
        "source_object_id": str(getattr(source, "object_id", intent.source_object_id)),
        "controller": actor,
        "copy_target_ref": str(getattr(target, "ref", intent.copy_target_ref)),
        "copy_target_object_id": str(getattr(target, "object_id", "")),
        "copied_name": copied_name,
        "copied_type_line": copied_type_line,
        "copied_power": copied_power,
        "copied_toughness": copied_toughness,
        "copied_keywords": copied_keywords,
        "copied_oracle_id": copied_oracle_id,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, DEEPFATHOM_COPY_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    src_ann = getattr(source, "annotations", None)
    if not isinstance(src_ann, dict):
        src_ann = {}
        try:
            source.annotations = src_ann
        except Exception:
            pass
    if isinstance(src_ann, dict):
        src_ann[DEEPFATHOM_COPY_ANNOTATION] = dict(rider)

    details = {
        "source_ref": str(getattr(source, "ref", intent.source_ref)),
        "controller": actor,
        "copy_target_ref": str(getattr(target, "ref", intent.copy_target_ref)),
        "copied_name": copied_name,
        "copied_type_line": copied_type_line,
        "copied_power": copied_power,
        "copied_toughness": copied_toughness,
        "copied": True,
        "declined": False,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DEEPFATHOM_COPY_EVENT,
        f"{DEEPFATHOM_NAME}: became a copy of {copied_name or target.ref} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b6_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CuratorDiscoverAgainIntent):
        return _execute_curator_discover_again(sink, intent)
    if isinstance(intent, DeepfathomEchoExploreIntent):
        return _execute_deepfathom_explore(sink, intent)
    if isinstance(intent, DeepfathomEchoCopyIntent):
        return _execute_deepfathom_copy(sink, intent)
    raise TypeError(f"Unsupported p2_b6_16 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_16_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    bound.setdefault("turn_sequence", _current_turn_sequence(host))
    if op == CURATOR_OP and "discover_value" not in bound:
        bound["discover_value"] = extract_discover_value(item, raw_effect)
    return bound
