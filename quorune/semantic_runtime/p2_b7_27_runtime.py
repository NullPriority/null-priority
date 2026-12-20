"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-327`` (``p2-b7-27``).

Cards covered:
1. Keral Keep Disciples (Creature — Human Monk)
   - ``Whenever you activate a loyalty ability of a Chandra planeswalker, this
     creature deals 1 damage to each opponent.``

2. Liliana's Scrounger (Creature — Human Wizard)
   - ``At the beginning of each end step, if a creature died this turn, you
     may put a loyalty counter on a Liliana planeswalker you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KERAL_KEEP_DISCIPLES_NAME = "Keral Keep Disciples"
KERAL_KEEP_DISCIPLES_TEMPLATE_ID = "p2-b7-27-keral-keep-disciples-v1"
KERAL_KEEP_DISCIPLES_OP = "p2_b7_27_keral_keep_disciples"
KERAL_KEEP_DISCIPLES_HANDLER_ID = "choice.p2_b7_27.keral_keep_disciples.v1"
KERAL_KEEP_DISCIPLES_CAPABILITY = (
    "trigger.keral_keep_disciples.chandra_loyalty_damage_each_opponent"
)
KERAL_KEEP_DISCIPLES_EVENT = "p2.b7_27.keral_keep_disciples.resolved"
KERAL_KEEP_DISCIPLES_STATS_KEY = "p2_b7_27_keral_keep_disciples_records"
KERAL_KEEP_DISCIPLES_DAMAGE = 1

LILIANAS_SCROUNGER_NAME = "Liliana's Scrounger"
LILIANAS_SCROUNGER_TEMPLATE_ID = "p2-b7-27-lilianas-scrounger-v1"
LILIANAS_SCROUNGER_OP = "p2_b7_27_lilianas_scrounger"
LILIANAS_SCROUNGER_HANDLER_ID = "choice.p2_b7_27.lilianas_scrounger.v1"
LILIANAS_SCROUNGER_CAPABILITY = (
    "trigger.lilianas_scrounger.end_step_morbid_liliana_loyalty_counter"
)
LILIANAS_SCROUNGER_EVENT = "p2.b7_27.lilianas_scrounger.resolved"
LILIANAS_SCROUNGER_STATS_KEY = "p2_b7_27_lilianas_scrounger_records"

P2_B7_27_OPS: frozenset[str] = frozenset(
    {KERAL_KEEP_DISCIPLES_OP, LILIANAS_SCROUNGER_OP}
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
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _active_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        seats = [str(s) for s in turn_order if str(s) in players]
    else:
        seats = [str(s) for s in players.keys()]
    opponents: list[str] = []
    for seat in seats:
        if seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True) is False:
            continue
        opponents.append(seat)
    return tuple(opponents)


def is_chandra_planeswalker(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a Chandra planeswalker."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types and "chandra" in subtypes


def is_liliana_planeswalker(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a Liliana planeswalker."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types and "liliana" in subtypes


def _resolve_activated_source(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> Any | None:
    context = getattr(item, "context", None)
    mappings: list[Mapping[str, Any]] = [effect]
    if isinstance(context, Mapping):
        mappings.append(context)
    for mapping in mappings:
        oid = mapping.get("planeswalker_object_id") or mapping.get(
            "activated_source_object_id"
        )
        if oid:
            card = _card_by_oid(host_or_query, str(oid))
            if card is not None:
                return card
        ref = mapping.get("planeswalker_ref") or mapping.get("activated_source_ref")
        if ref:
            card = _card_by_ref(host_or_query, str(ref))
            if card is not None:
                return card
    return None


def should_trigger_keral_keep_disciples(
    host_or_query: Any,
    *,
    controller: str,
    activator: str | None = None,
    activated_card: Any | None = None,
    is_loyalty_ability: bool = True,
) -> bool:
    """Return True when Keral Keep Disciples' triggered condition is met."""
    if not is_loyalty_ability:
        return False
    if activator is not None and str(activator) != str(controller):
        return False
    if activated_card is not None and not is_chandra_planeswalker(
        host_or_query, activated_card
    ):
        return False
    return True


def _keral_keep_disciples_skip_reason(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
    controller: str,
) -> str | None:
    context = getattr(item, "context", None)
    ctx_map: Mapping[str, Any] = context if isinstance(context, Mapping) else {}

    is_loyalty: Any = effect.get("is_loyalty_ability", ctx_map.get("is_loyalty_ability"))
    if is_loyalty is False:
        return "not_loyalty_ability"

    activator = effect.get("activator", ctx_map.get("activator"))
    if activator is not None and str(activator) != controller:
        return "not_controller_activation"

    has_source_spec = any(
        (key in effect and effect.get(key)) or (key in ctx_map and ctx_map.get(key))
        for key in (
            "planeswalker_object_id",
            "planeswalker_ref",
            "activated_source_object_id",
            "activated_source_ref",
        )
    )
    if has_source_spec:
        activated_card = _resolve_activated_source(host_or_query, effect, item)
        if activated_card is None or not is_chandra_planeswalker(
            host_or_query, activated_card
        ):
            return "not_chandra_planeswalker"
    return None


def creature_died_this_turn(
    host_or_query: Any,
    effect: Mapping[str, Any] | None = None,
    item: Any = None,
) -> bool:
    """CR 603.4 intervening-if check for Liliana's Scrounger."""
    if effect is not None and "creature_died_this_turn" in effect:
        return bool(effect.get("creature_died_this_turn"))
    context = getattr(item, "context", None) if item is not None else None
    if isinstance(context, Mapping) and "creature_died_this_turn" in context:
        return bool(context.get("creature_died_this_turn"))

    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(host_or_query)

    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        if stats.get("creature_died_this_turn") is True:
            return True
        died_count = stats.get("creatures_died_this_turn")
        if isinstance(died_count, int) and not isinstance(died_count, bool) and died_count > 0:
            return True

    events = getattr(state, "events", None) or ()
    for ev in events:
        ev_turn = getattr(ev, "turn_sequence", None)
        if isinstance(ev_turn, int) and turn_seq > 0 and ev_turn != turn_seq:
            continue
        code = str(getattr(ev, "code", "") or "").lower()
        details = getattr(ev, "details", None)
        if code in ("creature.died", "permanent.died", "card.died"):
            if isinstance(details, Mapping):
                tl = str(details.get("type_line", "") or "")
                if tl:
                    types, _sub, _sup = type_parts(tl)
                    if "creature" in types:
                        return True
                    continue
                is_creature = details.get("is_creature")
                if is_creature is False:
                    continue
            return True
        if code == "zone.move" and isinstance(details, Mapping):
            from_zone = str(details.get("from_zone", "") or "").lower()
            to_zone = str(details.get("to_zone", "") or "").lower()
            if from_zone == "battlefield" and to_zone == "graveyard":
                tl = str(details.get("type_line", "") or "")
                if tl:
                    types, _sub, _sup = type_parts(tl)
                    if "creature" in types:
                        return True
                elif details.get("is_creature") is True:
                    return True
    return False


def _liliana_planeswalker_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        if is_liliana_planeswalker(host_or_query, card):
            refs.append(str(getattr(card, "ref", "")))
    return tuple(sorted(r for r in refs if r))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KeralKeepDisciplesDamageIntent:
    controller: str
    source_ref: str
    source_object_id: str
    opponents: tuple[str, ...]
    damage: int = KERAL_KEEP_DISCIPLES_DAMAGE
    skip_reason: str | None = None


@dataclass(frozen=True, slots=True)
class LilianasScroungerCounterIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str | None
    applied: bool
    reason: str


P2_B7_27_INTENT_TYPES: tuple[type, ...] = (
    KeralKeepDisciplesDamageIntent,
    LilianasScroungerCounterIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_keral_keep_disciples_damage(
    sink: Any,
    intent: KeralKeepDisciplesDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"Unknown controller for {KERAL_KEEP_DISCIPLES_NAME}: {intent.controller!r}"
        )

    damage_by_seat: dict[str, int] = {}
    opponents_damaged: list[str] = []
    if intent.skip_reason is None and intent.damage > 0:
        for seat in intent.opponents:
            if seat == intent.controller:
                continue
            opp = players.get(seat)
            if opp is None or getattr(opp, "in_game", True) is False:
                continue
            opp.life = int(getattr(opp, "life", 0)) - intent.damage
            damage_by_seat[seat] = intent.damage
            opponents_damaged.append(seat)

    details: dict[str, Any] = {
        "card_name": KERAL_KEEP_DISCIPLES_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "damage": intent.damage if intent.skip_reason is None else 0,
        "opponents_damaged": opponents_damaged,
        "damage_by_seat": damage_by_seat,
        "skip_reason": intent.skip_reason,
    }
    _ensure_stats_list(controller_state, KERAL_KEEP_DISCIPLES_STATS_KEY).append(
        dict(details)
    )
    _log_event(
        sink,
        intent.controller,
        KERAL_KEEP_DISCIPLES_EVENT,
        (
            f"{KERAL_KEEP_DISCIPLES_NAME}: dealt {intent.damage} damage to "
            f"{len(opponents_damaged)} opponent(s)"
            if intent.skip_reason is None
            else f"{KERAL_KEEP_DISCIPLES_NAME}: skipped ({intent.skip_reason})"
        ),
        details,
    )
    return intent.controller, details


def _execute_lilianas_scrounger_counter(
    sink: Any,
    intent: LilianasScroungerCounterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"Unknown controller for {LILIANAS_SCROUNGER_NAME}: {intent.controller!r}"
        )

    applied = False
    reason = intent.reason
    new_loyalty: int | None = None
    target_oid: str | None = None

    if intent.applied and intent.target_ref:
        target_card = _card_by_ref(sink, intent.target_ref)
        if target_card is None:
            reason = "target_missing"
        elif getattr(target_card, "zone", None) != "battlefield":
            reason = "target_not_on_battlefield"
        elif str(getattr(target_card, "controller", "") or "") != intent.controller:
            reason = "target_not_controlled"
        elif not is_liliana_planeswalker(sink, target_card):
            reason = "target_not_liliana_planeswalker"
        else:
            counters = getattr(target_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                target_card.counters = counters
            new_loyalty = int(counters.get("loyalty", 0) or 0) + 1
            counters["loyalty"] = new_loyalty
            target_oid = str(getattr(target_card, "object_id", "") or "")
            applied = True
            reason = "added_loyalty_counter"

    details: dict[str, Any] = {
        "card_name": LILIANAS_SCROUNGER_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": target_oid,
        "applied": applied,
        "reason": reason,
        "new_loyalty": new_loyalty,
    }
    _ensure_stats_list(controller_state, LILIANAS_SCROUNGER_STATS_KEY).append(
        dict(details)
    )
    _log_event(
        sink,
        intent.controller,
        LILIANAS_SCROUNGER_EVENT,
        (
            f"{LILIANAS_SCROUNGER_NAME}: put a loyalty counter on {intent.target_ref} "
            f"(now {new_loyalty})"
            if applied
            else f"{LILIANAS_SCROUNGER_NAME}: no loyalty counter placed ({reason})"
        ),
        details,
    )
    return intent.controller, details


def execute_p2_b7_27_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KeralKeepDisciplesDamageIntent):
        return _execute_keral_keep_disciples_damage(sink, intent)
    if isinstance(intent, LilianasScroungerCounterIntent):
        return _execute_lilianas_scrounger_counter(sink, intent)
    raise TypeError(f"Unsupported p2_b7_27 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_27_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    if op == LILIANAS_SCROUNGER_OP:
        bound["creature_died_this_turn"] = creature_died_this_turn(
            host, raw_effect, item
        )
    return bound
