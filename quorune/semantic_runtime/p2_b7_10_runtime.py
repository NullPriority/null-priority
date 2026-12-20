"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-310`` (``p2-b7-10``).

Cards covered:
1. Emergent Sequence (Sorcery, {1}{G})
   - ``Search your library for a basic land card, put it onto the battlefield
     tapped, then shuffle. That land becomes a 0/0 green and blue Fractal
     creature that's still a land. Put a +1/+1 counter on it for each land you
     had enter the battlefield under your control this turn.``

2. Exponential Growth (Sorcery, {X}{X}{G}{G})
   - ``Until end of turn, double target creature's power X times.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

EMERGENT_SEQUENCE_NAME = "Emergent Sequence"
EMERGENT_SEQUENCE_TEMPLATE_ID = "p2-b7-10-emergent-sequence-v1"
EMERGENT_SEQUENCE_OP = "p2_b7_10_emergent_sequence"
EMERGENT_SEQUENCE_HANDLER_ID = "choice.p2_b7_10.emergent_sequence.v1"
EMERGENT_SEQUENCE_CAPABILITY = "spell.emergent_sequence.search_basic_land_animate_fractal"
EMERGENT_SEQUENCE_EVENT = "p2.b7_10.emergent_sequence.resolved"
EMERGENT_SEQUENCE_STATS_KEY = "p2_b7_10_emergent_sequence_records"
EMERGENT_SEQUENCE_ANIM_KEY = "p2_b7_10_emergent_sequence_animation"

EXPONENTIAL_GROWTH_NAME = "Exponential Growth"
EXPONENTIAL_GROWTH_TEMPLATE_ID = "p2-b7-10-exponential-growth-v1"
EXPONENTIAL_GROWTH_OP = "p2_b7_10_exponential_growth"
EXPONENTIAL_GROWTH_HANDLER_ID = "choice.p2_b7_10.exponential_growth.v1"
EXPONENTIAL_GROWTH_CAPABILITY = "spell.exponential_growth.double_target_creature_power_x_times"
EXPONENTIAL_GROWTH_EVENT = "p2.b7_10.exponential_growth.resolved"
EXPONENTIAL_GROWTH_STATS_KEY = "p2_b7_10_exponential_growth_records"
EXPONENTIAL_GROWTH_BONUS_KEY = "p2_b7_10_exponential_growth_bonus"

P2_B7_10_OPS: frozenset[str] = frozenset(
    {EMERGENT_SEQUENCE_OP, EXPONENTIAL_GROWTH_OP}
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
    return 0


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


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_db(host_or_query: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    return card_db


def _card_db_entry(host_or_query: Any, card: Any) -> Any | None:
    card_db = _card_db(host_or_query)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            return lookup(str(oracle_id))
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        tl = getattr(entry, "type_line", None)
        if not tl and isinstance(entry, Mapping):
            tl = entry.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[set[str], set[str], set[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set(), set(), set()
    types, subtypes, supertypes = type_parts(tl)
    return set(types), set(subtypes), set(supertypes)


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, supertypes = _card_type_parts(host_or_query, card)
    return "basic" in supertypes and "land" in types


def _is_land(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _legal_basic_land_library_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library_oids = list(zones.get("library") or ())
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in library_oids:
        card = cards.get(oid)
        if card is None:
            continue
        if _is_basic_land(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def _legal_creature_battlefield_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if str(getattr(card, "zone", "")) != "battlefield":
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(refs))


def _ensure_annotations_dict(card: Any) -> dict[str, Any]:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = dict(annotations) if isinstance(annotations, Mapping) else {}
        card.annotations = annotations
    return annotations


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def _move_card_to_battlefield_tapped(
    sink: Any,
    card: Any,
    controller: str,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        mover(oid, "battlefield", controller=controller, tapped=True)
        return
    engine = getattr(sink, "engine", None)
    engine_mover = getattr(engine, "move_card", None) if engine is not None else None
    if callable(engine_mover):
        engine_mover(oid, "battlefield", controller=controller, tapped=True)
        return
    # Fallback for minimal unit-test fakes that expose only GameState.
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    prev_zone = str(getattr(card, "zone", ""))
    owner = str(getattr(card, "owner", controller))
    if owner in players and prev_zone in players[owner].zones:
        zone_list = players[owner].zones[prev_zone]
        if oid in zone_list:
            zone_list.remove(oid)
    if controller in players:
        bf_list = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf_list:
            bf_list.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = True
    card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)


def _shuffle_library(sink: Any, controller: str) -> None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return
    library = pstate.zones.get("library")
    if not isinstance(library, list) or len(library) <= 1:
        return
    rng = getattr(sink, "rng", None)
    if rng is None:
        engine = getattr(sink, "engine", None)
        rng = getattr(engine, "rng", None) if engine is not None else None
    if rng is not None and callable(getattr(rng, "shuffle", None)):
        rng.shuffle(library)
        return
    seed = f"{getattr(state, 'game_id', 'game')}:{controller}:{_current_turn_sequence(sink)}:{len(library)}"
    random.Random(seed).shuffle(library)


def _lands_entered_this_turn_count(
    sink: Any,
    controller: str,
    just_entered_oid: str | None = None,
) -> int:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    seen_oids: set[str] = set()
    cards = getattr(state, "cards", None) or {}

    for oid, card in cards.items():
        if str(getattr(card, "zone", "")) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        if not _is_land(sink, card):
            continue
        entered_seq = getattr(card, "entered_battlefield_turn_sequence", None)
        if entered_seq == turn_seq and turn_seq >= 0:
            # Guard against default 0 on fixtures where turn_sequence is also 0
            # unless the object is the one that just entered or explicitly stamped.
            if turn_seq > 0 or oid == just_entered_oid:
                seen_oids.add(str(oid))

    if just_entered_oid:
        seen_oids.add(str(just_entered_oid))

    # Include any recorded land ETB events for this turn if present.
    events = getattr(state, "events", None) or ()
    for ev in events:
        if getattr(ev, "turn_sequence", None) != turn_seq:
            continue
        code = str(getattr(ev, "code", "") or "")
        if code not in ("zone.enter_battlefield", "land.entered", "permanent.entered"):
            continue
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        if str(details.get("controller", "")) != controller:
            continue
        if details.get("is_land") is True:
            ev_oid = str(details.get("object_id") or "")
            if ev_oid:
                seen_oids.add(ev_oid)

    count = len(seen_oids)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            for key in ("lands_entered_this_turn", "p2_b7_10_lands_entered_this_turn"):
                val = stats.get(key)
                if isinstance(val, int) and not isinstance(val, bool) and val > count:
                    count = val
    return count


def _creature_current_power(host_or_query: Any, card: Any) -> int:
    annotations = getattr(card, "annotations", None)
    base_power: int | None = None
    if isinstance(annotations, Mapping):
        for key in ("p2_b7_10_base_power", "base_power", "power"):
            raw = annotations.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base_power = raw
                break
            if isinstance(raw, str):
                try:
                    base_power = int(raw)
                    break
                except ValueError:
                    pass
    if base_power is None:
        entry = _card_db_entry(host_or_query, card)
        if entry is not None:
            raw = getattr(entry, "power", None)
            if raw is None and isinstance(entry, Mapping):
                raw = entry.get("power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                base_power = raw
            elif isinstance(raw, str):
                try:
                    base_power = int(raw)
                except ValueError:
                    base_power = 0
    if base_power is None:
        base_power = 0

    counters = getattr(card, "counters", None) or {}
    plus_counters = int(counters.get("+1/+1", 0) or 0)
    minus_counters = int(counters.get("-1/-1", 0) or 0)

    bonus = 0
    if isinstance(annotations, Mapping):
        raw_bonus = annotations.get(EXPONENTIAL_GROWTH_BONUS_KEY)
        if isinstance(raw_bonus, int) and not isinstance(raw_bonus, bool):
            bonus += raw_bonus
        raw_pt = annotations.get("power_bonus")
        if isinstance(raw_pt, int) and not isinstance(raw_pt, bool):
            bonus += raw_pt
    return base_power + plus_counters - minus_counters + bonus


def _animate_land_as_fractal(host_or_query: Any, card: Any) -> str:
    original_tl = _card_type_line(host_or_query, card)
    types, subtypes, supertypes = type_parts(original_tl) if original_tl else ((), (), ())
    new_supertypes = [s.capitalize() for s in supertypes]
    new_types_set = set(types) | {"land", "creature"}
    new_types = [t.capitalize() for t in ("land", "creature") if t in new_types_set]
    for t in types:
        if t not in ("land", "creature"):
            new_types.append(t.capitalize())
    new_subtypes_list = [st.capitalize() for st in subtypes]
    if "fractal" not in {st.lower() for st in subtypes}:
        new_subtypes_list.append("Fractal")
    left = " ".join([*new_supertypes, *new_types])
    animated_tl = f"{left} — {' '.join(new_subtypes_list)}" if new_subtypes_list else left

    annotations = _ensure_annotations_dict(card)
    annotations["type_line"] = animated_tl
    annotations["colors"] = ["G", "U"]
    annotations["p2_b7_10_base_power"] = 0
    annotations["p2_b7_10_base_toughness"] = 0
    annotations[EMERGENT_SEQUENCE_ANIM_KEY] = {
        "original_type_line": original_tl,
        "animated_type_line": animated_tl,
        "colors": ["G", "U"],
        "base_power": 0,
        "base_toughness": 0,
        "subtypes_added": ["Fractal"],
        "still_a_land": True,
    }
    return animated_tl


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EmergentSequenceResolveIntent:
    controller: str
    source_ref: str
    selected_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ExponentialGrowthResolveIntent:
    controller: str
    source_ref: str
    target_ref: str
    x_value: int = 0


P2_B7_10_INTENT_TYPES: tuple[type, ...] = (
    EmergentSequenceResolveIntent,
    ExponentialGrowthResolveIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binders
# ---------------------------------------------------------------------------

def bind_p2_b7_10_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_10_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    source_ref = str(getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == EXPONENTIAL_GROWTH_OP:
        x_val = getattr(item, "x_value", None)
        if x_val is None:
            ctx = getattr(item, "context", None)
            if isinstance(ctx, Mapping):
                x_val = ctx.get("x_value")
        if isinstance(x_val, int) and not isinstance(x_val, bool):
            bound["x_value"] = max(0, x_val)
        else:
            bound["x_value"] = 0
        targets = getattr(item, "targets", None) or ()
        if targets:
            bound["target_ref"] = str(targets[0])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_emergent_sequence(
    sink: Any,
    intent: EmergentSequenceResolveIntent,
) -> tuple[str, dict[str, Any]]:
    controller = intent.controller
    selected_ref = intent.selected_ref
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)

    entered_oid: str | None = None
    entered_ref: str | None = None
    animated_tl: str | None = None
    counters_added = 0

    if selected_ref:
        card = _card_by_ref(sink, selected_ref)
        if card is None:
            raise SemanticNodeError(
                f"{EMERGENT_SEQUENCE_NAME}: selected card {selected_ref!r} not found"
            )
        if str(getattr(card, "zone", "")) != "library":
            raise SemanticNodeError(
                f"{EMERGENT_SEQUENCE_NAME}: selected card {selected_ref!r} is not in library"
            )
        if str(getattr(card, "owner", "")) != controller:
            raise SemanticNodeError(
                f"{EMERGENT_SEQUENCE_NAME}: selected card {selected_ref!r} is not owned by {controller!r}"
            )
        if not _is_basic_land(sink, card):
            raise SemanticNodeError(
                f"{EMERGENT_SEQUENCE_NAME}: selected card {selected_ref!r} is not a basic land"
            )
        _move_card_to_battlefield_tapped(sink, card, controller)
        card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)
        entered_oid = str(getattr(card, "object_id", ""))
        entered_ref = str(getattr(card, "ref", ""))
        _shuffle_library(sink, controller)
        animated_tl = _animate_land_as_fractal(sink, card)
        counters_added = _lands_entered_this_turn_count(
            sink, controller, just_entered_oid=entered_oid
        )
        counters = _ensure_counters_dict(card)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + counters_added
    else:
        _shuffle_library(sink, controller)

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "selected_ref": entered_ref,
        "object_id": entered_oid,
        "animated_type_line": animated_tl,
        "counters_added": counters_added,
        "turn_sequence": _current_turn_sequence(sink),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, EMERGENT_SEQUENCE_STATS_KEY).append(record)
    _log_event(
        sink,
        controller,
        EMERGENT_SEQUENCE_EVENT,
        f"{EMERGENT_SEQUENCE_NAME} resolved for {controller}.",
        record,
    )
    return controller, record


def _execute_exponential_growth(
    sink: Any,
    intent: ExponentialGrowthResolveIntent,
) -> tuple[str, dict[str, Any]]:
    controller = intent.controller
    target_ref = intent.target_ref
    x_value = max(0, int(intent.x_value)) if isinstance(intent.x_value, int) and not isinstance(intent.x_value, bool) else 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)

    card = _card_by_ref(sink, target_ref)
    if card is None or str(getattr(card, "zone", "")) != "battlefield":
        record = {
            "source_ref": intent.source_ref,
            "controller": controller,
            "target_ref": target_ref,
            "x_value": x_value,
            "skipped": True,
            "reason": "target_left_battlefield",
            "turn_sequence": _current_turn_sequence(sink),
        }
        if pstate is not None:
            _ensure_stats_list(pstate, EXPONENTIAL_GROWTH_STATS_KEY).append(record)
        return controller, record

    if not _is_creature(sink, card):
        raise SemanticNodeError(
            f"{EXPONENTIAL_GROWTH_NAME}: target {target_ref!r} is not a creature"
        )

    starting_power = _creature_current_power(sink, card)
    current_power = starting_power
    total_bonus = 0
    for _ in range(x_value):
        delta = current_power
        total_bonus += delta
        current_power += delta

    annotations = _ensure_annotations_dict(card)
    prev_bonus = annotations.get(EXPONENTIAL_GROWTH_BONUS_KEY, 0)
    if not isinstance(prev_bonus, int) or isinstance(prev_bonus, bool):
        prev_bonus = 0
    annotations[EXPONENTIAL_GROWTH_BONUS_KEY] = prev_bonus + total_bonus

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "target_ref": target_ref,
        "object_id": str(getattr(card, "object_id", "")),
        "x_value": x_value,
        "starting_power": starting_power,
        "power_bonus_added": total_bonus,
        "final_power": current_power,
        "duration": "until_end_of_turn",
        "turn_sequence": _current_turn_sequence(sink),
    }
    if pstate is not None:
        _ensure_stats_list(pstate, EXPONENTIAL_GROWTH_STATS_KEY).append(record)
    _log_event(
        sink,
        controller,
        EXPONENTIAL_GROWTH_EVENT,
        f"{EXPONENTIAL_GROWTH_NAME} doubled {target_ref} power {x_value} time(s).",
        record,
    )
    return controller, record


def execute_p2_b7_10_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, EmergentSequenceResolveIntent):
        return _execute_emergent_sequence(sink, intent)
    if isinstance(intent, ExponentialGrowthResolveIntent):
        return _execute_exponential_growth(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b7_10 intent: {type(intent).__name__}")
