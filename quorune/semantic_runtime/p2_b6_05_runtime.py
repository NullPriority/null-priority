"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-245`` (``p2-b6-05``).

Cards covered:
1. Play with Fire (``5ffc1e77-152b-4a82-8ea8-2c79cc31d5ef``)
   - ``Play with Fire deals 2 damage to any target. If a player is dealt damage
     this way, scry 1.``

2. Stolen Vitality (``bd7454f3-57bc-44f4-bd58-54e883c699fd``)
   - ``Target creature gets +3/+1 until end of turn. If it's your turn, that
     creature gains trample until end of turn. Otherwise, it gains first strike
     until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PLAY_WITH_FIRE_ORACLE_ID = "5ffc1e77-152b-4a82-8ea8-2c79cc31d5ef"
PLAY_WITH_FIRE_NAME = "Play with Fire"
PLAY_WITH_FIRE_TEMPLATE_ID = "p2-b6-05-play-with-fire-v1"
PLAY_WITH_FIRE_OP = "p2_b6_05_play_with_fire"
PLAY_WITH_FIRE_SCRY_OP = "p2_b6_05_play_with_fire_scry"
PLAY_WITH_FIRE_HANDLER_ID = "choice.p2_b6_05.play_with_fire.v1"
PLAY_WITH_FIRE_SCRY_HANDLER_ID = "choice.p2_b6_05.play_with_fire_scry.v1"
PLAY_WITH_FIRE_CAPABILITY = "spell.play_with_fire.deal_2_any_target_conditional_scry_1"
PLAY_WITH_FIRE_EVENT = "p2.b6_05.play_with_fire.resolved"
PLAY_WITH_FIRE_SCRY_EVENT = "p2.b6_05.play_with_fire.scried"
PLAY_WITH_FIRE_DAMAGE = 2
PLAYER_TARGET_PREFIX = "player:"
SCRY_TOP = "top"
SCRY_BOTTOM = "bottom"

STOLEN_VITALITY_ORACLE_ID = "bd7454f3-57bc-44f4-bd58-54e883c699fd"
STOLEN_VITALITY_NAME = "Stolen Vitality"
STOLEN_VITALITY_TEMPLATE_ID = "p2-b6-05-stolen-vitality-v1"
STOLEN_VITALITY_OP = "p2_b6_05_stolen_vitality"
STOLEN_VITALITY_HANDLER_ID = "choice.p2_b6_05.stolen_vitality.v1"
STOLEN_VITALITY_CAPABILITY = "spell.stolen_vitality.pump_3_1_turn_conditional_keyword"
STOLEN_VITALITY_EVENT = "p2.b6_05.stolen_vitality.resolved"
STOLEN_VITALITY_PUMP_ANNOTATION = "p2_b6_05_stolen_vitality_pump"
STOLEN_VITALITY_STATS_KEY = "p2_b6_05_stolen_vitality_riders"
STOLEN_VITALITY_POWER_DELTA = 3
STOLEN_VITALITY_TOUGHNESS_DELTA = 1

P2_B6_05_ORACLE_IDS: dict[str, str] = {
    PLAY_WITH_FIRE_NAME: PLAY_WITH_FIRE_ORACLE_ID,
    STOLEN_VITALITY_NAME: STOLEN_VITALITY_ORACLE_ID,
}

P2_B6_05_OPS: frozenset[str] = frozenset(
    {
        PLAY_WITH_FIRE_OP,
        PLAY_WITH_FIRE_SCRY_OP,
        STOLEN_VITALITY_OP,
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


def _active_player_seat(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        seat = getattr(current_turn, "active_player", None)
        if isinstance(seat, str) and seat:
            return seat
    for attr in ("active_player", "last_normal_turn_player"):
        seat = getattr(state, attr, None)
        if isinstance(seat, str) and seat:
            return seat
    return ""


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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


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
                active_player=_active_player_seat(sink),
                phase="",
                step="",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _in_game_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    order = tuple(getattr(state, "turn_order", None) or players.keys())
    seats: list[str] = []
    for seat in order:
        player = players.get(seat)
        if player is not None and getattr(player, "in_game", True):
            seats.append(str(seat))
    return tuple(seats)


def legal_any_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal targets for Play with Fire (CR 115.4: any player, creature, planeswalker, or battle)."""
    state = _resolve_state(host_or_query)
    targets: list[str] = [f"{PLAYER_TARGET_PREFIX}{seat}" for seat in _in_game_seats(host_or_query)]
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types = _card_types(host_or_query, card)
        if types & {"creature", "planeswalker", "battle"}:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                targets.append(ref)
    return tuple(sorted(set(targets)))


def parse_any_target(host_or_query: Any, raw_target: str) -> tuple[str, str]:
    """Parse a raw target string into ``(target_kind, target_id)``."""
    raw = str(raw_target or "")
    if raw.startswith(PLAYER_TARGET_PREFIX):
        return "player", raw[len(PLAYER_TARGET_PREFIX):]
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if raw in players:
        return "player", raw
    card = _card_by_object_id_or_ref(host_or_query, raw)
    if card is not None:
        return "permanent", str(getattr(card, "ref", "") or raw)
    return "permanent", raw


def legal_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if "creature" in _card_types(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def library_top_ref(host_or_query: Any, seat: str) -> str | None:
    """Return the ref of the top card of ``seat``'s library, or ``None`` if empty."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    library = list(getattr(player, "zones", {}).get("library", ()) or ())
    if not library:
        return None
    top_oid = str(library[-1])
    card = _card_by_object_id_or_ref(host_or_query, top_oid)
    if card is not None:
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            return ref
    return top_oid


def can_scry_after_damage(host_or_query: Any, controller: str, target_kind: str, damage: int) -> bool:
    """Play with Fire scries 1 iff a player is dealt damage (> 0) and library is non-empty."""
    if target_kind != "player" or damage <= 0:
        return False
    return library_top_ref(host_or_query, controller) is not None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlayWithFireIntent:
    controller: str
    source_ref: str
    target_kind: str
    target_id: str
    damage: int = PLAY_WITH_FIRE_DAMAGE


@dataclass(frozen=True)
class PlayWithFireScryIntent:
    controller: str
    source_ref: str
    card_ref: str
    position: str  # "top" or "bottom"


@dataclass(frozen=True)
class StolenVitalityIntent:
    controller: str
    source_ref: str
    target_ref: str
    power_delta: int = STOLEN_VITALITY_POWER_DELTA
    toughness_delta: int = STOLEN_VITALITY_TOUGHNESS_DELTA


P2_B6_05_INTENT_TYPES: tuple[type, ...] = (
    PlayWithFireIntent,
    PlayWithFireScryIntent,
    StolenVitalityIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_play_with_fire(sink: Any, intent: PlayWithFireIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    damage = max(0, int(intent.damage))

    if intent.target_kind == "player":
        players = getattr(state, "players", None) or {}
        player = players.get(intent.target_id)
        if player is None or not getattr(player, "in_game", True):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_kind": "player",
                "target_id": intent.target_id,
                "damage_dealt": 0,
                "fizzled": True,
                "scry_triggered": False,
            }
            _log_event(
                sink,
                actor,
                PLAY_WITH_FIRE_EVENT,
                f"{PLAY_WITH_FIRE_NAME}: target player {intent.target_id} is no longer in the game",
                details,
            )
            return actor, details

        old_life = int(getattr(player, "life", 40))
        player.life = old_life - damage
        scry_triggered = damage > 0
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_kind": "player",
            "target_id": intent.target_id,
            "damage_dealt": damage,
            "old_life": old_life,
            "new_life": int(player.life),
            "scry_triggered": scry_triggered,
        }
        _log_event(
            sink,
            actor,
            PLAY_WITH_FIRE_EVENT,
            f"{PLAY_WITH_FIRE_NAME} dealt {damage} damage to player {intent.target_id}",
            details,
        )
        return actor, details

    # Permanent target: creature, planeswalker, or battle
    target = _card_by_object_id_or_ref(sink, intent.target_id)
    if target is None or getattr(target, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_kind": "permanent",
            "target_id": intent.target_id,
            "damage_dealt": 0,
            "fizzled": True,
            "scry_triggered": False,
        }
        _log_event(
            sink,
            actor,
            PLAY_WITH_FIRE_EVENT,
            f"{PLAY_WITH_FIRE_NAME}: target permanent {intent.target_id} is no longer on the battlefield",
            details,
        )
        return actor, details

    types = _card_types(sink, target)
    if not (types & {"creature", "planeswalker", "battle"}):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_kind": "permanent",
            "target_id": str(getattr(target, "ref", intent.target_id)),
            "damage_dealt": 0,
            "fizzled": True,
            "scry_triggered": False,
        }
        _log_event(
            sink,
            actor,
            PLAY_WITH_FIRE_EVENT,
            f"{PLAY_WITH_FIRE_NAME}: target {intent.target_id} is not a legal damage target",
            details,
        )
        return actor, details

    applied: dict[str, Any] = {}
    if "creature" in types:
        old_marked = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = old_marked + damage
        applied["marked_damage"] = int(target.marked_damage)
    elif "planeswalker" in types:
        counters = getattr(target, "counters", None)
        if isinstance(counters, dict) and "loyalty" in counters:
            counters["loyalty"] = max(0, int(counters["loyalty"]) - damage)
            applied["loyalty_counters"] = counters["loyalty"]
        elif getattr(target, "loyalty", None) is not None:
            new_loy = max(0, int(target.loyalty) - damage)
            target.loyalty = new_loy
            applied["loyalty"] = new_loy
        else:
            old_marked = int(getattr(target, "marked_damage", 0) or 0)
            target.marked_damage = old_marked + damage
            applied["marked_damage"] = int(target.marked_damage)
    elif "battle" in types:
        counters = getattr(target, "counters", None)
        if isinstance(counters, dict) and "defense" in counters:
            counters["defense"] = max(0, int(counters["defense"]) - damage)
            applied["defense_counters"] = counters["defense"]
        else:
            old_marked = int(getattr(target, "marked_damage", 0) or 0)
            target.marked_damage = old_marked + damage
            applied["marked_damage"] = int(target.marked_damage)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_kind": "permanent",
        "target_id": str(getattr(target, "ref", intent.target_id)),
        "damage_dealt": damage,
        "scry_triggered": False,
        **applied,
    }
    _log_event(
        sink,
        actor,
        PLAY_WITH_FIRE_EVENT,
        f"{PLAY_WITH_FIRE_NAME} dealt {damage} damage to {details['target_id']}",
        details,
    )
    return actor, details


def _execute_play_with_fire_scry(sink: Any, intent: PlayWithFireScryIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    players = getattr(state, "players", None) or {}
    player = players.get(actor)
    position = intent.position if intent.position in (SCRY_TOP, SCRY_BOTTOM) else SCRY_TOP

    if player is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "card_ref": intent.card_ref,
            "position": position,
            "moved": False,
        }
        return actor, details

    library = player.zones.setdefault("library", [])
    if not library:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "card_ref": intent.card_ref,
            "position": position,
            "moved": False,
            "empty_library": True,
        }
        _log_event(
            sink,
            actor,
            PLAY_WITH_FIRE_SCRY_EVENT,
            f"{PLAY_WITH_FIRE_NAME}: library empty during scry 1",
            details,
        )
        return actor, details

    top_oid = library[-1]
    moved = False
    if position == SCRY_BOTTOM and len(library) >= 1:
        library.pop()
        library.insert(0, top_oid)
        moved = True

    top_card = _card_by_object_id_or_ref(sink, str(top_oid))
    resolved_ref = str(getattr(top_card, "ref", top_oid)) if top_card is not None else str(top_oid)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "card_ref": resolved_ref,
        "position": position,
        "moved": moved,
    }
    _log_event(
        sink,
        actor,
        PLAY_WITH_FIRE_SCRY_EVENT,
        f"{PLAY_WITH_FIRE_NAME}: scry 1 put {resolved_ref} on {position}",
        details,
    )
    return actor, details


def _execute_stolen_vitality(sink: Any, intent: StolenVitalityIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield" or "creature" not in _card_types(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            STOLEN_VITALITY_EVENT,
            f"{STOLEN_VITALITY_NAME}: target creature {intent.target_ref} is no longer legal",
            details,
        )
        return actor, details

    turn_seq = _current_turn_sequence(sink)
    active_seat = _active_player_seat(sink)
    is_controllers_turn = bool(active_seat) and active_seat == actor
    granted_keyword = "trample" if is_controllers_turn else "first strike"

    ann = getattr(target, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        target.annotations = ann

    pump_entries = ann.get(STOLEN_VITALITY_PUMP_ANNOTATION)
    if not isinstance(pump_entries, list):
        pump_entries = []
        ann[STOLEN_VITALITY_PUMP_ANNOTATION] = pump_entries
    pump_entries.append(
        {
            "source_ref": intent.source_ref,
            "controller": actor,
            "power_delta": int(intent.power_delta),
            "toughness_delta": int(intent.toughness_delta),
            "granted_keyword": granted_keyword,
            "expires": "end_of_turn",
            "turn_sequence": turn_seq,
        }
    )

    granted = ann.get("granted_keywords")
    if not isinstance(granted, list):
        granted = []
        ann["granted_keywords"] = granted
    if granted_keyword not in granted:
        granted.append(granted_keyword)

    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        state_ann.append(
            {
                "kind": STOLEN_VITALITY_PUMP_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": str(target.ref),
                "controller": actor,
                "power_delta": int(intent.power_delta),
                "toughness_delta": int(intent.toughness_delta),
                "granted_keywords": [granted_keyword],
                "expires": "end_of_turn",
                "turn_sequence": turn_seq,
            }
        )

    players = getattr(state, "players", None) or {}
    ctrl_player = players.get(actor)
    if ctrl_player is not None and isinstance(getattr(ctrl_player, "stats", None), dict):
        riders = ctrl_player.stats.setdefault(STOLEN_VITALITY_STATS_KEY, [])
        if isinstance(riders, list):
            riders.append(
                {
                    "source_ref": intent.source_ref,
                    "target_ref": str(target.ref),
                    "power_delta": int(intent.power_delta),
                    "toughness_delta": int(intent.toughness_delta),
                    "granted_keyword": granted_keyword,
                    "is_controllers_turn": is_controllers_turn,
                    "turn_sequence": turn_seq,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "granted_keyword": granted_keyword,
        "is_controllers_turn": is_controllers_turn,
        "active_player": active_seat,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        STOLEN_VITALITY_EVENT,
        f"{STOLEN_VITALITY_NAME}: {target.ref} gets +{intent.power_delta}/+{intent.toughness_delta} and gains {granted_keyword} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b6_05_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PlayWithFireIntent):
        return _execute_play_with_fire(sink, intent)
    if isinstance(intent, PlayWithFireScryIntent):
        return _execute_play_with_fire_scry(sink, intent)
    if isinstance(intent, StolenVitalityIntent):
        return _execute_stolen_vitality(sink, intent)
    raise TypeError(f"Unsupported p2_b6_05 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_05_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
