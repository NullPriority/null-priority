"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-172`` (``p2-b4-52``).

Cards covered:
1. Marath, Will of the Wild (``fae87115-8749-4d25-a594-7139dd01a034``)
   - ``Marath enters with a number of +1/+1 counters on it equal to the amount
     of mana spent to cast it.``
   - ``{X}, Remove X +1/+1 counters from Marath: Choose one —
     • Put X +1/+1 counters on target creature. X can't be 0.
     • Marath deals X damage to any target. X can't be 0.
     • Create an X/X green Elemental creature token. X can't be 0.``

2. Mayael the Anima (``7f546d54-584d-4bec-8fbb-1ea2f8ab277e``)
   - ``{3}{R}{G}{W}, {T}: Look at the top five cards of your library. You may
     put a creature card with power 5 or greater from among them onto the
     battlefield. Put the rest on the bottom of your library in any order.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARATH_ORACLE_ID = "fae87115-8749-4d25-a594-7139dd01a034"
MARATH_NAME = "Marath, Will of the Wild"

MARATH_ETB_CAPABILITY = "static.etb.marath_counters_equal_mana_spent"
MARATH_ETB_TEMPLATE_ID = "p2-b4-52-marath-etb-counters-v1"
MARATH_ETB_OP = "p2_b4_52_marath_etb_counters"
MARATH_ETB_HANDLER_ID = "choice.p2_b4_52.marath_etb_counters.v1"
MARATH_ETB_EVENT = "p2.b4_52.marath.etb_counters"
MARATH_ETB_STATS_KEY = "p2_b4_52_marath_etb_records"

MARATH_ACT_CAPABILITY = "activated.marath_remove_x_counters_modal"
MARATH_ACT_TEMPLATE_ID = "p2-b4-52-marath-activated-v1"
MARATH_ACT_OP = "p2_b4_52_marath_activated"
MARATH_ACT_HANDLER_ID = "choice.p2_b4_52.marath_activated.v1"
MARATH_ACT_EVENT = "p2.b4_52.marath.activated"
MARATH_ACT_STATS_KEY = "p2_b4_52_marath_activated_records"
MARATH_MODES: tuple[str, ...] = ("counters", "damage", "token")

MAYAEL_ORACLE_ID = "7f546d54-584d-4bec-8fbb-1ea2f8ab277e"
MAYAEL_NAME = "Mayael the Anima"
MAYAEL_CAPABILITY = "activated.mayael_top_five_creature_power5"
MAYAEL_TEMPLATE_ID = "p2-b4-52-mayael-activated-v1"
MAYAEL_OP = "p2_b4_52_mayael_activated"
MAYAEL_HANDLER_ID = "choice.p2_b4_52.mayael_activated.v1"
MAYAEL_EVENT = "p2.b4_52.mayael.activated"
MAYAEL_STATS_KEY = "p2_b4_52_mayael_records"

P2_B4_52_ORACLE_IDS: dict[str, str] = {
    MARATH_NAME: MARATH_ORACLE_ID,
    MAYAEL_NAME: MAYAEL_ORACLE_ID,
}

P2_B4_52_OPS: frozenset[str] = frozenset(
    {
        MARATH_ETB_OP,
        MARATH_ACT_OP,
        MAYAEL_OP,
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


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    return bool(getattr(pstate, "in_game", True))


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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_planeswalker_or_battle(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if "planeswalker" in types or "battle" in types:
            return True
    return False


def _card_power_value(host_or_query: Any, card: Any) -> int:
    """Return a card's printed power (or effective power if on battlefield)."""
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    created: dict[str, int] = {}
    setattr(card, "counters", created)
    return created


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
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _move_card_safe(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if controller is not None and destination == "battlefield":
            owner.move_card(object_id, destination, controller=controller)
        else:
            owner.move_card(object_id, destination)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
            dst_zone = zones.get(destination)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination
    if controller is not None and destination == "battlefield":
        card.controller = controller
    if destination != "battlefield":
        card.tapped = False
    return True


def _next_token_ids(state: Any) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while f"tok_marath_{idx}" in cards:
        idx += 1
    return f"tok_marath_{idx}", f"token_marath_elem_{idx}"


def _create_elemental_token(
    sink: Any,
    controller: str,
    power_toughness: int,
    source_ref: str,
) -> dict[str, Any]:
    """Create an X/X green Elemental creature token on the battlefield."""
    state = _resolve_state(sink)
    from ..model import CardInstance

    oid, ref = _next_token_ids(state)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=MARATH_ORACLE_ID,
        printed_name="Elemental",
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "type_line": "Token Creature — Elemental",
            "colors": ["G"],
            "subtypes": ["Elemental"],
            "power": power_toughness,
            "toughness": power_toughness,
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
    return {
        "object_id": oid,
        "ref": ref,
        "name": "Elemental",
        "power": power_toughness,
        "toughness": power_toughness,
        "colors": ["G"],
        "type_line": "Token Creature — Elemental",
        "controller": controller,
    }


def can_pay_generic(host_or_query: Any, seat: str, amount: int) -> bool:
    """Return True if ``seat``'s mana pool has at least ``amount`` total mana."""
    if amount <= 0:
        return True
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= amount


def _pay_generic(host_or_query: Any, seat: str, amount: int) -> bool:
    if amount <= 0:
        return True
    if not can_pay_generic(host_or_query, seat, amount):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    remaining = amount
    for color in ("C", "R", "G", "W", "U", "B"):
        avail = int(pool.get(color, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pool[color] = avail - take
        remaining -= take
        if remaining == 0:
            return True
    for color in list(pool.keys()):
        avail = int(pool.get(color, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pool[color] = avail - take
        remaining -= take
        if remaining == 0:
            return True
    return remaining == 0


def can_pay_3rgw(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay ``{3}{R}{G}{W}``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    if int(pool.get("R", 0) or 0) < 1:
        return False
    if int(pool.get("G", 0) or 0) < 1:
        return False
    if int(pool.get("W", 0) or 0) < 1:
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= 6


def _pay_3rgw(host_or_query: Any, seat: str) -> bool:
    if not can_pay_3rgw(host_or_query, seat):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    pool["R"] = int(pool.get("R", 0) or 0) - 1
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    pool["W"] = int(pool.get("W", 0) or 0) - 1
    return _pay_generic(host_or_query, seat, 3)


def _marath_plus_counters(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    return max(0, int(counters.get("+1/+1", 0) or 0))


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_for_marath(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_any_targets_for_marath(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures, planeswalkers, battles, and in-game player seats."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_creature_card(host_or_query, card) or _is_planeswalker_or_battle(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                targets.append(ref)
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            targets.append(str(seat))
    return tuple(targets)


def mayael_top_five_and_eligible(
    host_or_query: Any,
    actor: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(top_five_refs, eligible_creature_power5_refs)`` from top of
    ``actor``'s library (top card is ``library[-1]``, ordered top-to-bottom).
    """
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return ((), ())
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return ((), ())
    top_ids = list(reversed(library[-5:]))
    top_refs: list[str] = []
    eligible_refs: list[str] = []
    for oid in top_ids:
        card = _card_by_object_id_or_ref(state, str(oid))
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or oid)
        top_refs.append(ref)
        if _is_creature_card(host_or_query, card) and _card_power_value(host_or_query, card) >= 5:
            eligible_refs.append(ref)
    return (tuple(top_refs), tuple(eligible_refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathEtbCountersIntent:
    actor: str
    source_ref: str
    mana_spent: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MarathActivatedIntent:
    actor: str
    source_ref: str
    mode: str
    x_value: int
    target_ref: str | None
    cost_already_paid: bool
    pay_mana_from_pool: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MayaelActivatedIntent:
    actor: str
    source_ref: str
    chosen_ref: str | None
    bottom_order: tuple[str, ...]
    cost_already_paid: bool
    pay_mana_from_pool: bool
    turn_sequence: int


P2_B4_52_INTENT_TYPES = (
    MarathEtbCountersIntent,
    MarathActivatedIntent,
    MayaelActivatedIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_52_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_52_OPS:
        return None
    if raw_effect.get("p2_b4_52_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_52_version for {op}")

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
        if op == MARATH_ETB_OP:
            if "mana_spent" not in bound and "mana_spent" in item_ctx:
                bound["mana_spent"] = int(item_ctx["mana_spent"])
        elif op == MARATH_ACT_OP:
            for key in ("mode", "x_value", "target_ref", "cost_already_paid", "pay_mana_from_pool"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == MAYAEL_OP:
            for key in ("chosen_ref", "bottom_order", "cost_already_paid", "pay_mana_from_pool"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op == MARATH_ACT_OP and "target_ref" not in bound:
        first_target = targets[0]
        if isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_marath_etb_counters(
    sink: Any,
    intent: MarathEtbCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mana_spent = max(0, int(intent.mana_spent))
    card = _card_by_ref(state, intent.source_ref)
    if card is None:
        details = {
            "source_ref": intent.source_ref,
            "mana_spent": mana_spent,
            "counters_added": 0,
            "applied": False,
            "reason": "source_not_found",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    counters = _ensure_counters_dict(card)
    if mana_spent > 0:
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + mana_spent
    total_plus = int(counters.get("+1/+1", 0) or 0)

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": str(getattr(card, "object_id", "") or ""),
        "mana_spent": mana_spent,
        "counters_added": mana_spent,
        "total_plus_one_counters": total_plus,
        "applied": True,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, MARATH_ETB_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        MARATH_ETB_EVENT,
        f"{MARATH_NAME}: enters with {mana_spent} +1/+1 counter(s) (total {total_plus})",
        details,
    )
    return actor, details


def _execute_marath_activated(
    sink: Any,
    intent: MarathActivatedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mode = str(intent.mode or "").strip().lower()
    x_value = int(intent.x_value)

    if mode not in MARATH_MODES:
        raise SemanticNodeError(f"Unsupported {MARATH_NAME} mode: {mode!r}")
    if x_value < 1:
        raise SemanticNodeError(f"{MARATH_NAME}: X can't be 0 (got {x_value})")

    marath = _card_by_ref(state, intent.source_ref)
    if not intent.cost_already_paid:
        if marath is None or not _on_battlefield(marath):
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "source_not_on_battlefield",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        if _marath_plus_counters(marath) < x_value:
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "insufficient_counters",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        if intent.pay_mana_from_pool and not _pay_generic(state, actor, x_value):
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "insufficient_mana",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        counters = _ensure_counters_dict(marath)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) - x_value

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": mode,
        "x_value": x_value,
        "target_ref": intent.target_ref,
        "resolved": True,
        "turn_sequence": intent.turn_sequence,
    }

    if mode == "counters":
        target = _card_by_ref(state, str(intent.target_ref or ""))
        if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
            details["resolved"] = False
            details["reason"] = "illegal_or_missing_creature_target"
        else:
            tcounters = _ensure_counters_dict(target)
            tcounters["+1/+1"] = int(tcounters.get("+1/+1", 0) or 0) + x_value
            details["target_total_plus_one_counters"] = tcounters["+1/+1"]
            summary = f"{MARATH_NAME}: put {x_value} +1/+1 counter(s) on {target.ref}"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

    elif mode == "damage":
        tref = str(intent.target_ref or "")
        players = getattr(state, "players", None) or {}
        if tref in players and _player_in_game(state, tref):
            p_target = players[tref]
            p_target.life = int(getattr(p_target, "life", 0)) - x_value
            details["target_kind"] = "player"
            details["damage_dealt"] = x_value
            details["target_life_after"] = p_target.life
            summary = f"{MARATH_NAME}: dealt {x_value} damage to {tref} (life {p_target.life})"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = players.get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

        target = _card_by_ref(state, tref)
        if target is None or not _on_battlefield(target) or not (
            _is_creature_card(sink, target) or _is_planeswalker_or_battle(sink, target)
        ):
            details["resolved"] = False
            details["reason"] = "illegal_or_missing_damage_target"
        else:
            if _is_creature_card(sink, target):
                target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + x_value
                details["target_kind"] = "creature"
                details["target_marked_damage"] = target.marked_damage
            else:
                tcounters = _ensure_counters_dict(target)
                key = "loyalty" if "planeswalker" in type_parts(_card_type_line(sink, target))[0] else "defense"
                cur = int(tcounters.get(key, 0) or 0)
                tcounters[key] = max(0, cur - x_value)
                details["target_kind"] = "planeswalker_or_battle"
                details[f"target_{key}_after"] = tcounters[key]
            details["damage_dealt"] = x_value
            summary = f"{MARATH_NAME}: dealt {x_value} damage to {target.ref}"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = players.get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

    elif mode == "token":
        tok_info = _create_elemental_token(sink, actor, x_value, intent.source_ref)
        details["token"] = tok_info
        details["token_ref"] = tok_info["ref"]
        summary = f"{MARATH_NAME}: created {x_value}/{x_value} green Elemental token ({tok_info['ref']})"
        _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
        pstate = (getattr(state, "players", None) or {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
        return actor, details

    _log_event(sink, actor, MARATH_ACT_EVENT, f"{MARATH_NAME}: {details.get('reason')}", details)
    return actor, details


def _execute_mayael_activated(
    sink: Any,
    intent: MayaelActivatedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mayael = _card_by_ref(state, intent.source_ref)

    if not intent.cost_already_paid:
        if mayael is None or not _on_battlefield(mayael):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "source_not_on_battlefield",
                "turn_sequence": intent.turn_sequence,
            }
        if bool(getattr(mayael, "tapped", False)):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "source_already_tapped",
                "turn_sequence": intent.turn_sequence,
            }
        if intent.pay_mana_from_pool and not _pay_3rgw(state, actor):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "insufficient_mana",
                "turn_sequence": intent.turn_sequence,
            }
        mayael.tapped = True

    top_refs, eligible_refs = mayael_top_five_and_eligible(sink, actor)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return actor, {
            "source_ref": intent.source_ref,
            "resolved": False,
            "reason": "actor_not_found",
            "turn_sequence": intent.turn_sequence,
        }
    library = (getattr(pstate, "zones", None) or {}).get("library")
    if not isinstance(library, list) or not top_refs:
        details = {
            "source_ref": intent.source_ref,
            "looked_refs": [],
            "eligible_refs": [],
            "chosen_ref": None,
            "bottom_refs": [],
            "resolved": True,
            "turn_sequence": intent.turn_sequence,
        }
        _ensure_stats_list(pstate, MAYAEL_STATS_KEY).append(dict(details))
        _log_event(sink, actor, MAYAEL_EVENT, f"{MAYAEL_NAME}: library empty", details)
        return actor, details

    chosen_ref: str | None = intent.chosen_ref
    if chosen_ref is not None and chosen_ref not in eligible_refs:
        raise SemanticNodeError(
            f"Illegal card chosen for {MAYAEL_NAME}: {chosen_ref!r}"
        )

    # Remove the looked-at cards from the top of the library first so we can
    # cleanly place the chosen card on the battlefield and the rest on bottom.
    top_cards: dict[str, Any] = {}
    top_oids: set[str] = set()
    for ref in top_refs:
        card = _card_by_ref(state, ref)
        if card is not None:
            top_cards[ref] = card
            top_oids.add(str(getattr(card, "object_id", "")))

    remaining_refs = [ref for ref in top_refs if ref != chosen_ref]

    # Put chosen creature onto battlefield if selected.
    put_onto_battlefield: str | None = None
    if chosen_ref is not None and chosen_ref in top_cards:
        chosen_card = top_cards[chosen_ref]
        _move_card_safe(sink, chosen_card, "battlefield", controller=actor)
        put_onto_battlefield = chosen_ref

    # Reorder the remaining looked-at cards for the bottom of library.
    ordered_bottom: list[str] = []
    seen: set[str] = set()
    for ref in intent.bottom_order:
        if ref in remaining_refs and ref not in seen:
            ordered_bottom.append(ref)
            seen.add(ref)
    for ref in remaining_refs:
        if ref not in seen:
            ordered_bottom.append(ref)
            seen.add(ref)

    # Strip remaining looked-at card IDs from library and prepend at index 0
    # (so ordered_bottom[0] is on top of the bottom batch, ordered_bottom[-1]
    # is the very bottom card of the library).
    bottom_oids = [
        str(getattr(top_cards[r], "object_id", ""))
        for r in ordered_bottom
        if r in top_cards
    ]
    bottom_oid_set = set(bottom_oids)
    library[:] = [oid for oid in library if str(oid) not in bottom_oid_set and str(oid) not in top_oids]
    library[0:0] = list(reversed(bottom_oids))

    details = {
        "source_ref": intent.source_ref,
        "looked_refs": list(top_refs),
        "eligible_refs": list(eligible_refs),
        "chosen_ref": put_onto_battlefield,
        "bottom_refs": ordered_bottom,
        "resolved": True,
        "turn_sequence": intent.turn_sequence,
    }
    _ensure_stats_list(pstate, MAYAEL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        MAYAEL_EVENT,
        (
            f"{MAYAEL_NAME}: looked at {len(top_refs)} card(s), "
            f"put {put_onto_battlefield or 'none'} onto battlefield, "
            f"{len(ordered_bottom)} on bottom"
        ),
        details,
    )
    return actor, details


def execute_p2_b4_52_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MarathEtbCountersIntent):
        return _execute_marath_etb_counters(sink, intent)
    if isinstance(intent, MarathActivatedIntent):
        return _execute_marath_activated(sink, intent)
    if isinstance(intent, MayaelActivatedIntent):
        return _execute_mayael_activated(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_52 intent: {type(intent).__name__}")
