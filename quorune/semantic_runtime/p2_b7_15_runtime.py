"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-315`` (``p2-b7-15``).

Cards covered:
1. Starnheim Unleashed (Sorcery, {2}{W}{W})
   - ``Create a 4/4 white Angel Warrior creature token with flying and
     vigilance. If this spell was foretold, create X of those tokens instead.``
   - ``Foretell {X}{X}{W}`` (handled via fixed cast lifecycle).

2. Stonebinder's Familiar (Creature — Spirit Dog, {W}, 1/1)
   - ``Whenever one or more cards are put into exile during your turn, put a
     +1/+1 counter on this creature. This ability triggers only once each turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..model import CardInstance
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STARNHEIM_UNLEASHED_NAME = "Starnheim Unleashed"
STARNHEIM_UNLEASHED_TEMPLATE_ID = "p2-b7-15-starnheim-unleashed-v1"
STARNHEIM_UNLEASHED_OP = "p2_b7_15_starnheim_unleashed"
STARNHEIM_UNLEASHED_HANDLER_ID = "choice.p2_b7_15.starnheim_unleashed.v1"
STARNHEIM_UNLEASHED_CAPABILITY = (
    "spell.starnheim_unleashed.create_angel_warrior_tokens_foretold_x"
)
STARNHEIM_UNLEASHED_EVENT = "p2.b7_15.starnheim_unleashed.resolved"
STARNHEIM_UNLEASHED_STATS_KEY = "p2_b7_15_starnheim_unleashed_records"
STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY = "p2_b7_15_token_seq"
ANGEL_WARRIOR_TOKEN_SPEC: dict[str, Any] = {
    "printed_name": "Angel Warrior",
    "type_line": "Token Creature — Angel Warrior",
    "types": ("Creature",),
    "subtypes": ("Angel", "Warrior"),
    "colors": ("W",),
    "power": 4,
    "toughness": 4,
    "keywords": ("flying", "vigilance"),
    "token_kind": "angel_warrior_4_4",
}

STONEBINDERS_FAMILIAR_NAME = "Stonebinder's Familiar"
STONEBINDERS_FAMILIAR_TEMPLATE_ID = "p2-b7-15-stonebinders-familiar-v1"
STONEBINDERS_FAMILIAR_OP = "p2_b7_15_stonebinders_familiar"
STONEBINDERS_FAMILIAR_HANDLER_ID = "choice.p2_b7_15.stonebinders_familiar.v1"
STONEBINDERS_FAMILIAR_CAPABILITY = (
    "trigger.stonebinders_familiar.exile_during_turn_once_counter"
)
STONEBINDERS_FAMILIAR_EVENT = "p2.b7_15.stonebinders_familiar.resolved"
STONEBINDERS_FAMILIAR_STATS_KEY = "p2_b7_15_stonebinders_familiar_records"
STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY = (
    "p2_b7_15_stonebinders_familiar_triggered_turns"
)

P2_B7_15_OPS: frozenset[str] = frozenset(
    {
        STARNHEIM_UNLEASHED_OP,
        STONEBINDERS_FAMILIAR_OP,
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


def _active_player(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    val = getattr(state, "active_player", None)
    if isinstance(val, str) and val:
        return val
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        cp = getattr(current_turn, "active_player", None)
        if isinstance(cp, str) and cp:
            return cp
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


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def _next_token_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    current = int(stats.get(STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY, 0) or 0) + 1
    stats[STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY] = current
    return current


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


def _create_angel_warrior_token(sink: Any, controller: str) -> str:
    """Create a 4/4 white Angel Warrior creature token with flying and vigilance."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ""
    seq = _next_token_seq(pstate)
    turn_seq = _current_turn_sequence(sink)
    token_kind = ANGEL_WARRIOR_TOKEN_SPEC["token_kind"]
    object_id = f"token-p2-b7-15-{controller}-{token_kind}-{seq}"
    ref = f"ref:{object_id}"
    annotations: dict[str, Any] = {
        "type_line": ANGEL_WARRIOR_TOKEN_SPEC["type_line"],
        "types": list(ANGEL_WARRIOR_TOKEN_SPEC["types"]),
        "subtypes": list(ANGEL_WARRIOR_TOKEN_SPEC["subtypes"]),
        "colors": list(ANGEL_WARRIOR_TOKEN_SPEC["colors"]),
        "keywords": list(ANGEL_WARRIOR_TOKEN_SPEC["keywords"]),
        "power": ANGEL_WARRIOR_TOKEN_SPEC["power"],
        "toughness": ANGEL_WARRIOR_TOKEN_SPEC["toughness"],
        "token_kind": token_kind,
        "created_by": STARNHEIM_UNLEASHED_NAME,
    }
    token = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"token:{token_kind}",
        printed_name=ANGEL_WARRIOR_TOKEN_SPEC["printed_name"],
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[object_id] = token
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        battlefield = zones.get("battlefield")
        if not isinstance(battlefield, list):
            battlefield = []
            zones["battlefield"] = battlefield
        battlefield.append(object_id)
    return ref


# ---------------------------------------------------------------------------
# Starnheim Unleashed helpers
# ---------------------------------------------------------------------------

def starnheim_was_foretold(
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> bool:
    """Return True iff Starnheim Unleashed was cast using foretell."""
    if "was_foretold" in effect:
        return bool(effect["was_foretold"])
    if "foretold" in effect:
        return bool(effect["foretold"])
    for key in ("cast_mode", "cast_lifecycle", "alternative_cost"):
        val = effect.get(key)
        if isinstance(val, str) and val.strip().lower() == "foretell":
            return True
    item_ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(item_ctx, Mapping):
        if "was_foretold" in item_ctx:
            return bool(item_ctx["was_foretold"])
        if "foretold" in item_ctx:
            return bool(item_ctx["foretold"])
        for key in ("cast_mode", "cast_lifecycle", "alternative_cost"):
            val = item_ctx.get(key)
            if isinstance(val, str) and val.strip().lower() == "foretell":
                return True
    if item is not None:
        cast_mode = getattr(item, "cast_mode", None)
        if isinstance(cast_mode, str) and cast_mode.strip().lower() == "foretell":
            return True
    return False


def starnheim_x_value(
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> int:
    """Extract the chosen X value (clamped to >= 0)."""
    for key in ("x_value", "chosen_x", "x"):
        if key in effect and effect[key] is not None:
            try:
                return max(0, int(effect[key]))
            except (TypeError, ValueError):
                return 0
    item_ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(item_ctx, Mapping):
        for key in ("x_value", "chosen_x", "x"):
            if key in item_ctx and item_ctx[key] is not None:
                try:
                    return max(0, int(item_ctx[key]))
                except (TypeError, ValueError):
                    return 0
    if item is not None:
        for attr in ("x_value", "chosen_x"):
            val = getattr(item, attr, None)
            if val is not None:
                try:
                    return max(0, int(val))
                except (TypeError, ValueError):
                    return 0
    return 0


def starnheim_token_count(*, was_foretold: bool, x_value: int) -> int:
    """Compute the number of Angel Warrior tokens to create."""
    if was_foretold:
        return max(0, int(x_value))
    return 1


# ---------------------------------------------------------------------------
# Stonebinder's Familiar helpers
# ---------------------------------------------------------------------------

def stonebinders_familiar_has_triggered_this_turn(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``source_ref`` has already triggered during ``turn_sequence``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    history = stats.get(STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY)
    if not isinstance(history, Mapping):
        return False
    turns = history.get(source_ref)
    if not isinstance(turns, list):
        return False
    tseq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    return tseq in turns


def stonebinders_familiar_count_exiled_cards(
    host_or_query: Any,
    exiled_refs: Sequence[str] = (),
    *,
    exiled_card_count: int | None = None,
) -> int:
    """Count non-token cards exiled in the event (CR 111.6: tokens are not cards)."""
    if exiled_refs:
        count = 0
        for ref in exiled_refs:
            card = _card_by_ref(host_or_query, str(ref))
            if card is None:
                # Unknown ref treated as a card only if not prefixed as token.
                if not str(ref).startswith("ref:token-"):
                    count += 1
                continue
            if getattr(card, "is_token", False):
                continue
            if not getattr(card, "is_card_object", True):
                continue
            count += 1
        return count
    if exiled_card_count is not None:
        try:
            return max(0, int(exiled_card_count))
        except (TypeError, ValueError):
            return 0
    return 0


def stonebinders_familiar_should_trigger(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    *,
    exiled_refs: Sequence[str] = (),
    exiled_card_count: int | None = None,
    active_player: str = "",
    turn_sequence: int | None = None,
) -> tuple[bool, str]:
    """Return ``(should_trigger, reason)`` for Stonebinder's Familiar."""
    if not controller:
        return False, "missing_controller"
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False, "source_not_on_battlefield"
    if str(getattr(source_card, "controller", "") or "") != controller:
        return False, "controller_mismatch"
    eff_active = active_player or _active_player(host_or_query)
    if eff_active and eff_active != controller:
        return False, "not_controllers_turn"
    card_count = stonebinders_familiar_count_exiled_cards(
        host_or_query,
        exiled_refs,
        exiled_card_count=exiled_card_count,
    )
    if card_count <= 0:
        return False, "no_cards_exiled"
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    if stonebinders_familiar_has_triggered_this_turn(
        host_or_query, controller, source_ref, turn_sequence=tseq
    ):
        return False, "already_triggered_this_turn"
    return True, "triggered"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StarnheimUnleashedIntent:
    controller: str
    source_ref: str
    was_foretold: bool
    x_value: int
    token_count: int


@dataclass(frozen=True)
class StonebindersFamiliarIntent:
    controller: str
    source_ref: str
    exiled_refs: tuple[str, ...]
    exiled_card_count: int
    turn_sequence: int
    active_player: str
    qualifying: bool
    reason: str


P2_B7_15_INTENT_TYPES: tuple[type, ...] = (
    StarnheimUnleashedIntent,
    StonebindersFamiliarIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_starnheim_unleashed(
    sink: Any,
    intent: StarnheimUnleashedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    count = starnheim_token_count(
        was_foretold=intent.was_foretold,
        x_value=intent.x_value,
    )
    created_refs: list[str] = []
    if pstate is not None:
        for _ in range(count):
            ref = _create_angel_warrior_token(sink, intent.controller)
            if ref:
                created_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "was_foretold": bool(intent.was_foretold),
        "x_value": int(intent.x_value),
        "requested_count": count,
        "created_count": len(created_refs),
        "created_refs": created_refs,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STARNHEIM_UNLEASHED_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        STARNHEIM_UNLEASHED_EVENT,
        f"{STARNHEIM_UNLEASHED_NAME}: created {len(created_refs)} Angel Warrior token(s)"
        + (" (foretold)" if intent.was_foretold else ""),
        details,
    )
    return intent.controller, details


def _execute_stonebinders_familiar(
    sink: Any,
    intent: StonebindersFamiliarIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    tseq = int(intent.turn_sequence)

    counter_added = False
    counters_after = 0
    reason = intent.reason

    if intent.qualifying:
        source_card = _card_by_ref(sink, intent.source_ref)
        if source_card is None or getattr(source_card, "zone", None) != "battlefield":
            reason = "source_left_battlefield"
        elif stonebinders_familiar_has_triggered_this_turn(
            sink, intent.controller, intent.source_ref, turn_sequence=tseq
        ):
            reason = "already_triggered_this_turn"
        else:
            counters = getattr(source_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                setattr(source_card, "counters", counters)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            counters_after = counters["+1/+1"]
            counter_added = True
            reason = "counter_added"
            if pstate is not None:
                history = _ensure_stats_dict(
                    pstate, STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY
                )
                turns = history.get(intent.source_ref)
                if not isinstance(turns, list):
                    turns = []
                    history[intent.source_ref] = turns
                if tseq not in turns:
                    turns.append(tseq)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": tseq,
        "active_player": intent.active_player,
        "exiled_refs": list(intent.exiled_refs),
        "exiled_card_count": int(intent.exiled_card_count),
        "qualifying": bool(intent.qualifying),
        "counter_added": counter_added,
        "counters_after": counters_after,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STONEBINDERS_FAMILIAR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        STONEBINDERS_FAMILIAR_EVENT,
        f"{STONEBINDERS_FAMILIAR_NAME}: "
        + ("put a +1/+1 counter on itself" if counter_added else f"no counter ({reason})"),
        details,
    )
    return intent.controller, details


def execute_p2_b7_15_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StarnheimUnleashedIntent):
        return _execute_starnheim_unleashed(sink, intent)
    if isinstance(intent, StonebindersFamiliarIntent):
        return _execute_stonebinders_familiar(sink, intent)
    raise TypeError(f"Unsupported p2_b7_15 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_15_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_15_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == STARNHEIM_UNLEASHED_OP:
            for key in (
                "was_foretold",
                "foretold",
                "cast_mode",
                "cast_lifecycle",
                "alternative_cost",
                "x_value",
                "chosen_x",
                "x",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == STONEBINDERS_FAMILIAR_OP:
            for key in (
                "exiled_refs",
                "exiled_card_count",
                "active_player",
                "turn_sequence",
                "qualifying",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
