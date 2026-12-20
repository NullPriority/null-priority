"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-230`` (``p2-b5-50``).

Cards covered:
1. Moku, Meandering Drummer (``d6e1b1ff-e4e5-4814-9a20-2d527014463f``)
   - ``Whenever you cast a noncreature spell, you may pay {1}. If you do, Moku
     gets +2/+1 and creatures you control gain haste until end of turn.``

2. Reckless Blaze (``75137acb-dc8e-439b-8d84-c5cf682ff6bc``)
   - ``Reckless Blaze deals 5 damage to each creature. Whenever a creature you
     control dealt damage this way dies this turn, add {R}.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOKU_ORACLE_ID = "d6e1b1ff-e4e5-4814-9a20-2d527014463f"
MOKU_NAME = "Moku, Meandering Drummer"
MOKU_TEMPLATE_ID = "p2-b5-50-moku-meandering-drummer-v1"
MOKU_OP = "p2_b5_50_moku_meandering_drummer"
MOKU_HANDLER_ID = "choice.p2_b5_50.moku_meandering_drummer.v1"
MOKU_CAPABILITY = "trigger.moku_meandering_drummer.cast_noncreature_pay_pump_haste"
MOKU_EVENT = "p2.b5_50.moku_meandering_drummer.resolved"
MOKU_PUMP_ANNOTATION = "p2_b5_50_moku_pump"
MOKU_HASTE_ANNOTATION = "p2_b5_50_moku_haste"
MOKU_OPTION_PAY = "pay_1"
MOKU_OPTION_DECLINE = "decline"

RECKLESS_BLAZE_ORACLE_ID = "75137acb-dc8e-439b-8d84-c5cf682ff6bc"
RECKLESS_BLAZE_NAME = "Reckless Blaze"
RECKLESS_BLAZE_TEMPLATE_ID = "p2-b5-50-reckless-blaze-v1"
RECKLESS_BLAZE_OP = "p2_b5_50_reckless_blaze"
RECKLESS_BLAZE_HANDLER_ID = "choice.p2_b5_50.reckless_blaze.v1"
RECKLESS_BLAZE_CAPABILITY = "spell.reckless_blaze.damage_each_creature_delayed_dies_add_red"
RECKLESS_BLAZE_EVENT = "p2.b5_50.reckless_blaze.resolved"
RECKLESS_BLAZE_DEATH_MANA_EVENT = "p2.b5_50.reckless_blaze.death_mana_added"
RECKLESS_BLAZE_STATS_KEY = "p2_b5_50_reckless_blaze_riders"
RECKLESS_BLAZE_DAMAGE = 5

P2_B5_50_ORACLE_IDS: dict[str, str] = {
    MOKU_NAME: MOKU_ORACLE_ID,
    RECKLESS_BLAZE_NAME: RECKLESS_BLAZE_ORACLE_ID,
}

P2_B5_50_OPS: frozenset[str] = frozenset(
    {
        MOKU_OP,
        RECKLESS_BLAZE_OP,
    }
)

_MANA_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")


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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return card is not None and "creature" in _card_types(host_or_query, card)


def _battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    seen: set[str] = set()
    result: list[Any] = []
    for seat in getattr(state, "turn_order", None) or tuple(players.keys()):
        player = players.get(seat)
        if player is None:
            continue
        bf = (getattr(player, "zones", None) or {}).get("battlefield", ())
        for oid in bf:
            if oid in seen:
                continue
            card = cards.get(oid)
            if card is not None and getattr(card, "zone", None) == "battlefield":
                seen.add(oid)
                result.append(card)
    for oid, card in cards.items():
        if oid not in seen and getattr(card, "zone", None) == "battlefield":
            seen.add(oid)
            result.append(card)
    return result


def _battlefield_creatures(host_or_query: Any, *, controller: str | None = None) -> list[Any]:
    creatures = [
        card
        for card in _battlefield_cards(host_or_query)
        if _is_creature(host_or_query, card)
    ]
    if controller is not None:
        creatures = [
            card
            for card in creatures
            if str(getattr(card, "controller", "") or "") == controller
        ]
    return creatures


def _available_generic_mana(host_or_query: Any, controller: str) -> int:
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return 0
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    total = 0
    for val in pool.values():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def can_pay_moku_generic_1(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` has at least 1 mana in pool to pay ``{1}``."""
    return _available_generic_mana(host_or_query, controller) >= 1


def _spend_generic_1(host_or_query: Any, controller: str) -> str | None:
    """Spend 1 mana from ``controller``'s mana pool, preferring colorless."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    for sym in _MANA_SPEND_ORDER:
        val = pool.get(sym, 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            pool[sym] = val - 1
            return sym
    for sym, val in pool.items():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            pool[sym] = val - 1
            return str(sym)
    return None


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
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
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main1") or "main1"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


# ---------------------------------------------------------------------------
# Trigger & stat query helpers
# ---------------------------------------------------------------------------

def is_moku_noncreature_cast_trigger(
    host_or_query: Any,
    controller: str,
    caster: str,
    spell_card_or_ref: Any,
) -> bool:
    """Return True when ``caster`` is ``controller`` and the cast spell is noncreature."""
    if not controller or caster != controller:
        return False
    card = (
        _card_by_object_id_or_ref(host_or_query, spell_card_or_ref)
        if isinstance(spell_card_or_ref, str)
        else spell_card_or_ref
    )
    if card is None:
        return False
    types = _card_types(host_or_query, card)
    if not types:
        return False
    return "creature" not in types


def moku_eot_power_toughness_delta(
    host_or_query: Any,
    card_or_ref: Any,
) -> tuple[int, int]:
    """Return cumulative end-of-turn ``(power_delta, toughness_delta)`` from Moku."""
    card = (
        _card_by_object_id_or_ref(host_or_query, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return 0, 0
    ref = str(getattr(card, "ref", "") or "")
    cur_turn = _current_turn_sequence(host_or_query)
    state = _resolve_state(host_or_query)
    dp = 0
    dt = 0
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("tag") != MOKU_PUMP_ANNOTATION:
                continue
            if entry.get("target_ref") != ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            dp += int(entry.get("power_delta", 0) or 0)
            dt += int(entry.get("toughness_delta", 0) or 0)
    return dp, dt


def has_moku_granted_haste(
    host_or_query: Any,
    card_or_ref: Any,
) -> bool:
    """Return True if ``card_or_ref`` currently has haste granted by Moku this turn."""
    card = (
        _card_by_object_id_or_ref(host_or_query, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    cur_turn = _current_turn_sequence(host_or_query)
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("tag") != MOKU_HASTE_ANNOTATION:
                continue
            if entry.get("target_ref") != ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)) and "haste" in {
                str(k).lower() for k in granted
            }:
                return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MokuMeanderingDrummerIntent:
    controller: str
    source_ref: str
    paid: bool


@dataclass(frozen=True)
class RecklessBlazeIntent:
    controller: str
    source_ref: str


P2_B5_50_INTENT_TYPES: tuple[type, ...] = (
    MokuMeanderingDrummerIntent,
    RecklessBlazeIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_moku_meandering_drummer(
    sink: Any,
    intent: MokuMeanderingDrummerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    if not intent.paid:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "paid": False,
            "mana_spent": None,
            "pumped_moku": False,
            "haste_creature_refs": [],
        }
        _log_event(
            sink,
            actor,
            MOKU_EVENT,
            f"{MOKU_NAME}: declined optional {{1}} payment",
            details,
        )
        return actor, details

    spent = _spend_generic_1(sink, actor)
    if spent is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "paid": False,
            "mana_spent": None,
            "reason": "insufficient_mana",
            "pumped_moku": False,
            "haste_creature_refs": [],
        }
        _log_event(
            sink,
            actor,
            MOKU_EVENT,
            f"{MOKU_NAME}: could not pay {{1}} (insufficient mana)",
            details,
        )
        return actor, details

    cur_turn = _current_turn_sequence(sink)
    if not isinstance(getattr(state, "annotations", None), list):
        state.annotations = []

    pumped_moku = False
    moku_ref = ""
    moku = _card_by_object_id_or_ref(sink, intent.source_ref)
    if moku is not None and getattr(moku, "zone", None) == "battlefield":
        moku_ref = str(getattr(moku, "ref", "") or "")
        state.annotations.append(
            {
                "tag": MOKU_PUMP_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": moku_ref,
                "power_delta": 2,
                "toughness_delta": 1,
                "expires": "end_of_turn",
                "turn_sequence": cur_turn,
            }
        )
        if isinstance(getattr(moku, "annotations", None), dict):
            prev = moku.annotations.get(MOKU_PUMP_ANNOTATION)
            if isinstance(prev, Mapping):
                moku.annotations[MOKU_PUMP_ANNOTATION] = {
                    "power_delta": int(prev.get("power_delta", 0) or 0) + 2,
                    "toughness_delta": int(prev.get("toughness_delta", 0) or 0) + 1,
                    "turn_sequence": cur_turn,
                    "expires": "end_of_turn",
                }
            else:
                moku.annotations[MOKU_PUMP_ANNOTATION] = {
                    "power_delta": 2,
                    "toughness_delta": 1,
                    "turn_sequence": cur_turn,
                    "expires": "end_of_turn",
                }
        pumped_moku = True

    haste_refs: list[str] = []
    for creature in _battlefield_creatures(sink, controller=actor):
        cref = str(getattr(creature, "ref", "") or "")
        state.annotations.append(
            {
                "tag": MOKU_HASTE_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": cref,
                "granted_keywords": ["haste"],
                "expires": "end_of_turn",
                "turn_sequence": cur_turn,
            }
        )
        if isinstance(getattr(creature, "annotations", None), dict):
            creature.annotations[MOKU_HASTE_ANNOTATION] = {
                "granted_keywords": ["haste"],
                "turn_sequence": cur_turn,
                "expires": "end_of_turn",
            }
        haste_refs.append(cref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "paid": True,
        "mana_spent": spent,
        "pumped_moku": pumped_moku,
        "moku_ref": moku_ref,
        "haste_creature_refs": haste_refs,
    }
    _log_event(
        sink,
        actor,
        MOKU_EVENT,
        f"{MOKU_NAME}: paid {spent}; pumped={pumped_moku}, granted haste to {len(haste_refs)} creature(s)",
        details,
    )
    return actor, details


def _execute_reckless_blaze(
    sink: Any,
    intent: RecklessBlazeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink)

    damaged_refs: list[str] = []
    own_damaged_refs: list[str] = []
    own_damaged_object_ids: list[str] = []

    for creature in _battlefield_creatures(sink):
        prev_damage = int(getattr(creature, "marked_damage", 0) or 0)
        creature.marked_damage = prev_damage + RECKLESS_BLAZE_DAMAGE
        cref = str(getattr(creature, "ref", "") or "")
        oid = str(getattr(creature, "object_id", "") or "")
        damaged_refs.append(cref)
        if str(getattr(creature, "controller", "") or "") == actor:
            own_damaged_refs.append(cref)
            if oid:
                own_damaged_object_ids.append(oid)

    players = getattr(state, "players", None) or {}
    ctrl_player = players.get(actor)
    if ctrl_player is not None and own_damaged_object_ids:
        stats = getattr(ctrl_player, "stats", None)
        if isinstance(stats, dict):
            riders = stats.setdefault(RECKLESS_BLAZE_STATS_KEY, [])
            if isinstance(riders, list):
                riders.append(
                    {
                        "source_ref": intent.source_ref,
                        "controller": actor,
                        "turn_sequence": cur_turn,
                        "tracked_object_ids": list(own_damaged_object_ids),
                        "tracked_creature_refs": list(own_damaged_refs),
                        "mana_per_death": {"R": 1},
                        "triggered_object_ids": [],
                        "expires": "end_of_turn",
                    }
                )

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "damage": RECKLESS_BLAZE_DAMAGE,
        "damaged_refs": damaged_refs,
        "own_damaged_refs": own_damaged_refs,
        "own_damaged_object_ids": own_damaged_object_ids,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        RECKLESS_BLAZE_EVENT,
        f"{RECKLESS_BLAZE_NAME}: dealt {RECKLESS_BLAZE_DAMAGE} damage to {len(damaged_refs)} creature(s); tracking {len(own_damaged_object_ids)} own creature(s)",
        details,
    )
    return actor, details


def trigger_reckless_blaze_death_mana(
    sink: Any,
    dead_card_or_ref: Any,
    *,
    controller: str | None = None,
) -> int:
    """Resolve Reckless Blaze's delayed trigger when a tracked creature dies this turn.

    Returns the total number of ``{R}`` added across active matching riders.
    """
    state = _resolve_state(sink)
    cur_turn = _current_turn_sequence(sink)
    card = (
        _card_by_object_id_or_ref(sink, dead_card_or_ref)
        if isinstance(dead_card_or_ref, str)
        else dead_card_or_ref
    )
    dead_oid = (
        str(getattr(card, "object_id", "") or "")
        if card is not None
        else (dead_card_or_ref if isinstance(dead_card_or_ref, str) else "")
    )
    dead_ref = (
        str(getattr(card, "ref", "") or "")
        if card is not None
        else ""
    )

    players = getattr(state, "players", None) or {}
    seats = (controller,) if controller is not None else tuple(players.keys())
    added_total = 0

    for seat in seats:
        player = players.get(seat)
        if player is None:
            continue
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RECKLESS_BLAZE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
                continue
            tracked_oids = rider.get("tracked_object_ids") or []
            tracked_refs = rider.get("tracked_creature_refs") or []
            triggered = rider.setdefault("triggered_object_ids", [])

            matched_key = ""
            if dead_oid and dead_oid in tracked_oids:
                matched_key = dead_oid
            elif dead_ref and dead_ref in tracked_refs:
                matched_key = dead_ref
            if not matched_key or matched_key in triggered:
                continue

            triggered.append(matched_key)
            mana_gain = int((rider.get("mana_per_death") or {}).get("R", 1) or 0)
            if mana_gain > 0:
                pool = getattr(player, "mana_pool", None)
                if isinstance(pool, dict):
                    pool["R"] = int(pool.get("R", 0) or 0) + mana_gain
                added_total += mana_gain
                _log_event(
                    sink,
                    seat,
                    RECKLESS_BLAZE_DEATH_MANA_EVENT,
                    f"{RECKLESS_BLAZE_NAME}: tracked creature {dead_ref or dead_oid} died; added {{{mana_gain}R}}",
                    {
                        "source_ref": str(rider.get("source_ref", "")),
                        "controller": seat,
                        "dead_object_id": dead_oid,
                        "dead_ref": dead_ref,
                        "mana_added": {"R": mana_gain},
                        "turn_sequence": cur_turn,
                    },
                )
    return added_total


def execute_p2_b5_50_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MokuMeanderingDrummerIntent):
        return _execute_moku_meandering_drummer(sink, intent)
    if isinstance(intent, RecklessBlazeIntent):
        return _execute_reckless_blaze(sink, intent)
    raise TypeError(f"Unsupported p2_b5_50 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_50_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_50_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
