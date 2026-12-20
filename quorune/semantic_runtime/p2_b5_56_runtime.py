"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-236`` (``p2-b5-56``).

Cards covered:
1. Ruinous Waterbending (``7d3a0216-871b-4c1b-adb1-de99b832f577``)
   - ``As an additional cost to cast this spell, you may waterbend {4}. (While
     paying a waterbend cost, you can tap your artifacts and creatures to help.
     Each one pays for {1}.)``
   - ``All creatures get -2/-2 until end of turn. If this spell's additional
     cost was paid, whenever a creature dies this turn, you gain 1 life.``

2. Tui and La, Moon and Ocean (``781c9391-0322-40ad-8050-07151e2e6fc7``)
   - ``Whenever Tui and La become tapped, draw a card.``
   - ``Whenever Tui and La become untapped, put a +1/+1 counter on them.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RUINOUS_WATERBENDING_ORACLE_ID = "7d3a0216-871b-4c1b-adb1-de99b832f577"
RUINOUS_WATERBENDING_NAME = "Ruinous Waterbending"
RUINOUS_WATERBENDING_ADDITIONAL_COST_CAPABILITY = "casting.additional_cost.optional_waterbend_4"
RUINOUS_WATERBENDING_CAPABILITY = (
    "spell.ruinous_waterbending.all_creatures_minus_2_minus_2_conditional_dies_gain_life"
)
RUINOUS_WATERBENDING_ADDITIONAL_COST_TEMPLATE_ID = (
    "p2-b5-56-ruinous-waterbending-additional-cost-v1"
)
RUINOUS_WATERBENDING_TEMPLATE_ID = "p2-b5-56-ruinous-waterbending-v1"
RUINOUS_WATERBENDING_ADDITIONAL_COST_OP = "p2_b5_56_ruinous_waterbending_additional_cost"
RUINOUS_WATERBENDING_OP = "p2_b5_56_ruinous_waterbending"
RUINOUS_WATERBENDING_ADDITIONAL_COST_HANDLER_ID = (
    "choice.p2_b5_56.ruinous_waterbending_additional_cost.v1"
)
RUINOUS_WATERBENDING_HANDLER_ID = "choice.p2_b5_56.ruinous_waterbending.v1"
RUINOUS_WATERBENDING_ADDITIONAL_COST_EVENT = "p2.b5_56.ruinous_waterbending.additional_cost"
RUINOUS_WATERBENDING_EVENT = "p2.b5_56.ruinous_waterbending.resolved"
RUINOUS_WATERBENDING_DIES_LIFE_EVENT = "p2.b5_56.ruinous_waterbending.dies_life_gained"
RUINOUS_WATERBENDING_WATERBEND_GENERIC = 4
RUINOUS_WATERBENDING_POWER_DELTA = -2
RUINOUS_WATERBENDING_TOUGHNESS_DELTA = -2
RUINOUS_WATERBENDING_LIFE_GAIN = 1
RUINOUS_WATERBENDING_STATS_KEY = "p2_b5_56_ruinous_waterbending_additional_cost_paid"
RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY = "p2_b5_56_ruinous_waterbending_dies_riders"
RUINOUS_WATERBENDING_DEBUFF_ANNOTATION = "p2_b5_56_ruinous_waterbending_debuff"
RUINOUS_WATERBENDING_OPTION_DECLINE = "decline"
RUINOUS_WATERBENDING_OPTION_PAY = "pay"

TUI_AND_LA_ORACLE_ID = "781c9391-0322-40ad-8050-07151e2e6fc7"
TUI_AND_LA_NAME = "Tui and La, Moon and Ocean"
TUI_AND_LA_TAPPED_CAPABILITY = "trigger.tui_and_la.becomes_tapped_draw"
TUI_AND_LA_UNTAPPED_CAPABILITY = "trigger.tui_and_la.becomes_untapped_plus_one_counter"
TUI_AND_LA_TAPPED_TEMPLATE_ID = "p2-b5-56-tui-and-la-tapped-v1"
TUI_AND_LA_UNTAPPED_TEMPLATE_ID = "p2-b5-56-tui-and-la-untapped-v1"
TUI_AND_LA_TAPPED_OP = "p2_b5_56_tui_and_la_tapped"
TUI_AND_LA_UNTAPPED_OP = "p2_b5_56_tui_and_la_untapped"
TUI_AND_LA_TAPPED_HANDLER_ID = "choice.p2_b5_56.tui_and_la_tapped.v1"
TUI_AND_LA_UNTAPPED_HANDLER_ID = "choice.p2_b5_56.tui_and_la_untapped.v1"
TUI_AND_LA_TAPPED_EVENT = "p2.b5_56.tui_and_la.tapped_draw"
TUI_AND_LA_UNTAPPED_EVENT = "p2.b5_56.tui_and_la.untapped_counter"
TUI_AND_LA_DRAW_COUNT = 1
TUI_AND_LA_COUNTER_COUNT = 1

P2_B5_56_ORACLE_IDS: dict[str, str] = {
    RUINOUS_WATERBENDING_NAME: RUINOUS_WATERBENDING_ORACLE_ID,
    TUI_AND_LA_NAME: TUI_AND_LA_ORACLE_ID,
}

P2_B5_56_OPS: frozenset[str] = frozenset(
    {
        RUINOUS_WATERBENDING_ADDITIONAL_COST_OP,
        RUINOUS_WATERBENDING_OP,
        TUI_AND_LA_TAPPED_OP,
        TUI_AND_LA_UNTAPPED_OP,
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


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "artifact" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_artifact") is True:
        return True
    return False


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    if hasattr(sink, "log_event"):
        sink.log_event(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=f"evt_{len(events) + 1}",
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main") or "main"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def legal_waterbend_tap_candidates(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return sorted refs of untapped artifacts and creatures ``actor`` controls."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if not (_is_artifact(host_or_query, card) or _is_creature(host_or_query, card)):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def ruinous_waterbending_additional_cost_was_paid(
    host_or_query: Any,
    actor: str,
    source_ref: str,
) -> bool:
    """Read whether Ruinous Waterbending's optional waterbend {4} cost was paid."""
    if not source_ref:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        paid_map = stats.get(RUINOUS_WATERBENDING_STATS_KEY)
        if isinstance(paid_map, Mapping):
            return bool(paid_map.get(source_ref, False))
    return False


def _draw_one_card(sink: Any, actor: str) -> tuple[str | None, bool]:
    """Draw one card from ``actor``'s library to their hand (CR 121.1)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return None, True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, True
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return None, True

    top_id = library[-1]
    card = _card_by_object_id_or_ref(state, str(top_id))
    object_id = str(getattr(card, "object_id", top_id)) if card is not None else str(top_id)
    card_ref = str(getattr(card, "ref", object_id)) if card is not None else object_id

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "hand", controller=actor)
        return card_ref, False
    except Exception:
        pass

    library.pop()
    hand = zones.setdefault("hand", [])
    if isinstance(hand, list) and object_id not in hand:
        hand.append(object_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
        card.tapped = False
    return card_ref, False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RuinousWaterbendingAdditionalCostIntent:
    actor: str
    source_ref: str
    tap_refs: tuple[str, ...]
    mana_paid: int
    generic_cost: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class RuinousWaterbendingIntent:
    actor: str
    source_ref: str
    power_delta: int
    toughness_delta: int
    life_gain: int
    additional_cost_paid: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TuiAndLaTappedIntent:
    actor: str
    source_ref: str
    draw_count: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TuiAndLaUntappedIntent:
    actor: str
    source_ref: str
    counter_count: int
    turn_sequence: int


P2_B5_56_INTENT_TYPES: tuple[type[Any], ...] = (
    RuinousWaterbendingAdditionalCostIntent,
    RuinousWaterbendingIntent,
    TuiAndLaTappedIntent,
    TuiAndLaUntappedIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_56_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_56_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"{op} requires controller")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound: dict[str, Any] = dict(raw_effect)
    bound["controller"] = controller
    bound["player"] = controller
    bound["source_ref"] = source_ref
    bound["turn_sequence"] = int(
        raw_effect.get("turn_sequence")
        if isinstance(raw_effect.get("turn_sequence"), int)
        else _current_turn_sequence(host)
    )

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == RUINOUS_WATERBENDING_ADDITIONAL_COST_OP:
            for key in ("tap_refs", "mana_paid", "mode"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == RUINOUS_WATERBENDING_OP:
            if "additional_cost_paid" not in bound and "additional_cost_paid" in item_ctx:
                bound["additional_cost_paid"] = bool(item_ctx["additional_cost_paid"])
    return bound


# ---------------------------------------------------------------------------
# Delayed-trigger helper for Ruinous Waterbending
# ---------------------------------------------------------------------------

def resolve_ruinous_waterbending_dies_trigger(
    sink: Any,
    *,
    dying_ref: str,
    dying_is_creature: bool = True,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Fire any active Ruinous Waterbending delayed dies triggers for this turn."""
    if not dying_is_creature:
        return []
    state = _resolve_state(sink)
    current_turn = (
        int(turn_sequence)
        if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool)
        else _current_turn_sequence(state)
    )
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(getattr(state, "active_player", "") or "")

    from ..rules.p2_common import apnap_order

    ordered_seats = apnap_order(turn_order, active_seat) if active_seat in turn_order else turn_order
    fired: list[dict[str, Any]] = []

    for seat in ordered_seats:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, Mapping):
                continue
            if int(rider.get("turn_sequence", -1)) != current_turn:
                continue
            gain = int(rider.get("life_gain", RUINOUS_WATERBENDING_LIFE_GAIN))
            if gain <= 0:
                continue
            pstate.life = int(getattr(pstate, "life", 0)) + gain
            details = {
                "source_ref": str(rider.get("source_ref", "")),
                "dying_ref": dying_ref,
                "life_gained": gain,
                "turn_sequence": current_turn,
            }
            _log_event(
                sink,
                str(seat),
                RUINOUS_WATERBENDING_DIES_LIFE_EVENT,
                f"{RUINOUS_WATERBENDING_NAME}: gained {gain} life when {dying_ref} died",
                details,
            )
            fired.append({"actor": str(seat), **details})
    return fired


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ruinous_waterbending_additional_cost(
    sink: Any,
    intent: RuinousWaterbendingAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    from ..waterbend import FixedWaterbendCost

    state = _resolve_state(sink)
    actor = intent.actor
    cost = FixedWaterbendCost(generic=max(0, int(intent.generic_cost)))
    tapped_refs: list[str] = []
    seen: set[str] = set()
    valid_selection = True

    for ref in intent.tap_refs:
        if not ref or ref in seen:
            valid_selection = False
            break
        seen.add(ref)
        card = _card_by_object_id_or_ref(state, ref)
        if (
            card is None
            or not _on_battlefield(card)
            or _card_controller(card) != actor
            or bool(getattr(card, "tapped", False))
            or not (_is_artifact(sink, card) or _is_creature(sink, card))
        ):
            valid_selection = False
            break
        tapped_refs.append(ref)

    mana_paid = max(0, int(intent.mana_paid))
    paid = valid_selection and (len(tapped_refs) + mana_paid) >= cost.generic and (
        len(tapped_refs) > 0 or mana_paid > 0 or cost.generic == 0
    )

    if paid:
        for ref in tapped_refs:
            card = _card_by_object_id_or_ref(state, ref)
            if card is not None:
                card.tapped = True

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None and intent.source_ref:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        paid_map = stats.setdefault(RUINOUS_WATERBENDING_STATS_KEY, {})
        if isinstance(paid_map, dict):
            paid_map[intent.source_ref] = paid

    details = {
        "source_ref": intent.source_ref,
        "generic_cost": cost.generic,
        "tapped_refs": list(tapped_refs) if paid else [],
        "mana_paid": mana_paid if paid else 0,
        "additional_cost_paid": paid,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RUINOUS_WATERBENDING_NAME}: waterbent {{{cost.generic}}} "
        f"(tapped={len(tapped_refs)}, mana={mana_paid})"
        if paid
        else f"{RUINOUS_WATERBENDING_NAME}: declined optional waterbend {{{cost.generic}}}"
    )
    _log_event(sink, actor, RUINOUS_WATERBENDING_ADDITIONAL_COST_EVENT, summary, details)
    return actor, details


def _execute_ruinous_waterbending(
    sink: Any,
    intent: RuinousWaterbendingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []

    entry = {
        "source_ref": intent.source_ref,
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }

    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature(sink, card):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            card.annotations = ann
        bucket = ann.get(RUINOUS_WATERBENDING_DEBUFF_ANNOTATION)
        if not isinstance(bucket, list):
            bucket = []
            ann[RUINOUS_WATERBENDING_DEBUFF_ANNOTATION] = bucket
        bucket.append(dict(entry))
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
        if ref:
            affected_refs.append(ref)

    paid = intent.additional_cost_paid or ruinous_waterbending_additional_cost_was_paid(
        state, actor, intent.source_ref
    )
    delayed_registered = False
    if paid:
        players = getattr(state, "players", None) or {}
        pstate = players.get(actor)
        if pstate is not None:
            stats = getattr(pstate, "stats", None)
            if not isinstance(stats, dict):
                stats = {}
                pstate.stats = stats
            riders = stats.setdefault(RUINOUS_WATERBENDING_DELAYED_TRIGGER_STATS_KEY, [])
            if isinstance(riders, list):
                riders.append(
                    {
                        "source_ref": intent.source_ref,
                        "life_gain": int(intent.life_gain),
                        "turn_sequence": intent.turn_sequence,
                    }
                )
                delayed_registered = True

    details = {
        "source_ref": intent.source_ref,
        "affected_refs": sorted(affected_refs),
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "additional_cost_paid": paid,
        "delayed_trigger_registered": delayed_registered,
        "life_gain_per_death": int(intent.life_gain) if delayed_registered else 0,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RUINOUS_WATERBENDING_NAME}: gave {len(affected_refs)} creature(s) "
        f"{intent.power_delta:+d}/{intent.toughness_delta:+d} until end of turn"
        + ("; dies-gain-1-life rider active" if delayed_registered else "")
    )
    _log_event(sink, actor, RUINOUS_WATERBENDING_EVENT, summary, details)
    return actor, details


def _execute_tui_and_la_tapped(
    sink: Any,
    intent: TuiAndLaTappedIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    drawn_refs: list[str] = []
    empty_library = False
    count = max(0, int(intent.draw_count))

    for _ in range(count):
        drawn_ref, was_empty = _draw_one_card(sink, actor)
        if was_empty or drawn_ref is None:
            empty_library = True
            break
        drawn_refs.append(drawn_ref)

    details = {
        "source_ref": intent.source_ref,
        "drawn_refs": drawn_refs,
        "draw_count": len(drawn_refs),
        "empty_library": empty_library,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TUI_AND_LA_NAME}: drew {len(drawn_refs)} card(s)"
        if drawn_refs
        else f"{TUI_AND_LA_NAME}: library empty, could not draw"
    )
    _log_event(sink, actor, TUI_AND_LA_TAPPED_EVENT, summary, details)
    return actor, details


def _execute_tui_and_la_untapped(
    sink: Any,
    intent: TuiAndLaUntappedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(state, intent.source_ref)
    applied = False
    new_total = 0
    amount = max(0, int(intent.counter_count))

    if card is not None and _on_battlefield(card) and amount > 0:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
            new_total = counters["+1/+1"]
        else:
            card.counters = {"+1/+1": amount}
            new_total = amount
        applied = True

    details = {
        "source_ref": intent.source_ref,
        "counter_type": "+1/+1",
        "amount": amount if applied else 0,
        "new_total": new_total,
        "applied": applied,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TUI_AND_LA_NAME}: put {amount} +1/+1 counter(s) on {intent.source_ref} "
        f"(total={new_total})"
        if applied
        else f"{TUI_AND_LA_NAME}: source {intent.source_ref} not on battlefield"
    )
    _log_event(sink, actor, TUI_AND_LA_UNTAPPED_EVENT, summary, details)
    return actor, details


def execute_p2_b5_56_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RuinousWaterbendingAdditionalCostIntent):
        return _execute_ruinous_waterbending_additional_cost(sink, intent)
    if isinstance(intent, RuinousWaterbendingIntent):
        return _execute_ruinous_waterbending(sink, intent)
    if isinstance(intent, TuiAndLaTappedIntent):
        return _execute_tui_and_la_tapped(sink, intent)
    if isinstance(intent, TuiAndLaUntappedIntent):
        return _execute_tui_and_la_untapped(sink, intent)
    raise TypeError(f"Unsupported p2_b5_56 intent type: {type(intent).__name__}")
