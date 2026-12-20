"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-303`` (``p2-b7-03``).

Cards covered:
1. Consuming Tide (Sorcery, {2}{U}{U})
   - ``Each player chooses a nonland permanent they control. Return all nonland
     permanents not chosen this way to their owners' hands. Then you draw a card
     for each opponent who has more cards in their hand than you.``

2. Burning Hands (Instant, {1}{R})
   - ``Burning Hands deals 2 damage to target creature or planeswalker. If that
     permanent is green, Burning Hands deals 6 damage instead.``
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CONSUMING_TIDE_NAME = "Consuming Tide"
CONSUMING_TIDE_TEMPLATE_ID = "p2-b7-03-consuming-tide-v1"
CONSUMING_TIDE_OP = "p2_b7_03_consuming_tide"
CONSUMING_TIDE_HANDLER_ID = "choice.p2-b7-03.consuming-tide.v1"
CONSUMING_TIDE_CAPABILITY = "spell.consuming-tide.choose-keep-bounce-draw"
CONSUMING_TIDE_EVENT = "p2.b7_03.consuming_tide.resolved"
CONSUMING_TIDE_STATS_KEY = "p2_b7_03_consuming_tide_records"

BURNING_HANDS_NAME = "Burning Hands"
BURNING_HANDS_TEMPLATE_ID = "p2-b7-03-burning-hands-v1"
BURNING_HANDS_OP = "p2_b7_03_burning_hands"
BURNING_HANDS_HANDLER_ID = "choice.p2-b7-03.burning-hands.v1"
BURNING_HANDS_CAPABILITY = "spell.burning-hands.damage-creature-or-planeswalker-green-six"
BURNING_HANDS_EVENT = "p2.b7_03.burning_hands.resolved"
BURNING_HANDS_STATS_KEY = "p2_b7_03_burning_hands_records"
_BURNING_HANDS_TARGET_TYPES: frozenset[str] = frozenset({"creature", "planeswalker"})

P2_B7_03_OPS: frozenset[str] = frozenset(
    {
        CONSUMING_TIDE_OP,
        BURNING_HANDS_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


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
    found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(found)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return uppercase color symbols (e.g. 'G', 'R', 'U') for ``card``."""
    colors: set[str] = set()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("colors", "added_colors"):
            val = ann.get(key)
            if isinstance(val, (list, tuple, set, frozenset)):
                colors.update(str(c).strip().upper() for c in val if str(c).strip())
        if isinstance(ann.get("colors"), (list, tuple, set, frozenset)):
            # Explicit colors annotation overrides printed colors (CR 105.3).
            if isinstance(ann.get("added_colors"), (list, tuple, set, frozenset)):
                colors.update(
                    str(c).strip().upper() for c in ann["added_colors"] if str(c).strip()
                )
            return frozenset(colors)
    raw_colors = getattr(card, "colors", None)
    if isinstance(raw_colors, (list, tuple, set, frozenset)):
        colors.update(str(c).strip().upper() for c in raw_colors if str(c).strip())
        return frozenset(colors)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if isinstance(rec_colors, (list, tuple, set, frozenset)):
            colors.update(str(c).strip().upper() for c in rec_colors if str(c).strip())
        else:
            rec_json = getattr(rec, "colors_json", None)
            if isinstance(rec_json, str) and rec_json:
                try:
                    parsed = json.loads(rec_json)
                    if isinstance(parsed, list):
                        colors.update(str(c).strip().upper() for c in parsed if str(c).strip())
                except Exception:
                    pass
    return frozenset(colors)


def _is_green(host_or_query: Any, card: Any) -> bool:
    return "G" in _card_colors(host_or_query, card)


def _ordered_active_seats(state: Any, active_seat: str) -> tuple[str, ...]:
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()))
    players = getattr(state, "players", None) or {}
    if not turn_order:
        turn_order = tuple(str(s) for s in players.keys())
    if active_seat and active_seat in turn_order:
        ordered = apnap_order(turn_order, active_seat)
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if (p := players.get(seat)) is not None and bool(getattr(p, "in_game", False))
    )


def _ensure_stats_list(pstate: Any, key: str) -> list[Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats) if isinstance(stats, Mapping) else {}
        pstate.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = list(bucket) if isinstance(bucket, (tuple, list)) else []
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


def _bounce_permanents_to_owners_hands(
    sink: Any,
    object_ids: tuple[str, ...],
) -> list[str]:
    """Simultaneously return nonland permanents to their owners' hands."""
    if not object_ids:
        return []
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}

    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        changes = tuple((oid, "hand") for oid in object_ids)
        dest_controllers = {
            oid: str(getattr(cards[oid], "owner", "") or getattr(cards[oid], "controller", "") or "")
            for oid in object_ids
            if oid in cards
        }
        owner.move_cards_simultaneously(
            changes,
            reason=CONSUMING_TIDE_EVENT,
            destination_controllers=dest_controllers,
            log=False,
        )
        return list(object_ids)

    moved: list[str] = []
    move_fn = getattr(sink, "move_card", None)
    for oid in object_ids:
        card = cards.get(oid)
        if card is None:
            continue
        card_owner = str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
        if callable(move_fn):
            move_fn(oid, "hand", controller=card_owner)
            moved.append(oid)
            continue
        old_zone = str(getattr(card, "zone", "") or "")
        old_ctrl = str(getattr(card, "controller", "") or "")
        old_player = players.get(old_ctrl)
        if old_player is not None and isinstance(getattr(old_player, "zones", None), Mapping):
            zlist = old_player.zones.get(old_zone)
            if isinstance(zlist, list) and oid in zlist:
                zlist.remove(oid)
        if not bool(getattr(card, "is_token", False)):
            card.zone = "hand"
            card.controller = card_owner
            owner_player = players.get(card_owner)
            if owner_player is not None and isinstance(getattr(owner_player, "zones", None), dict):
                hand = owner_player.zones.setdefault("hand", [])
                if isinstance(hand, list) and oid not in hand:
                    hand.append(oid)
        else:
            card.zone = "exile"
        moved.append(oid)
    return moved


def _draw_cards(sink: Any, seat: str, count: int) -> list[str]:
    if count <= 0:
        return []
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        res = draw_fn(seat, count)
        if isinstance(res, (list, tuple)):
            return [str(x) for x in res]
        return []
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    library = zones.get("library")
    hand = zones.setdefault("hand", [])
    drawn: list[str] = []
    if not isinstance(library, list) or not isinstance(hand, list):
        return drawn
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
        hand.append(oid)
        drawn.append(str(oid))
    return drawn


# ---------------------------------------------------------------------------
# Legal target / selection queries
# ---------------------------------------------------------------------------

def legal_consuming_tide_choices(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of nonland permanents controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != seat:
            continue
        if "land" in _card_types(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(refs)


def _is_burning_hands_target(
    host_or_query: Any,
    card: Any,
) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and bool(_card_types(host_or_query, card) & _BURNING_HANDS_TARGET_TYPES)
    )


def legal_burning_hands_targets(
    host_or_query: Any,
) -> tuple[str, ...]:
    """Return sorted refs of creatures and planeswalkers on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _is_burning_hands_target(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ConsumingTideIntent:
    controller: str
    source_ref: str
    chosen_refs: tuple[str, ...] = ()
    chosen_by_seat: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class BurningHandsIntent:
    controller: str
    source_ref: str
    target_ref: str


P2_B7_03_INTENT_TYPES: tuple[type, ...] = (
    ConsumingTideIntent,
    BurningHandsIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_consuming_tide(
    sink: Any,
    intent: ConsumingTideIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    players = getattr(state, "players", None) or {}
    chosen_set = set(intent.chosen_refs)

    to_bounce: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if "land" in _card_types(sink, card):
            continue
        if getattr(card, "ref", None) in chosen_set:
            continue
        to_bounce.append(oid)

    bounced_oids = _bounce_permanents_to_owners_hands(sink, tuple(to_bounce))

    # Compare hand sizes AFTER returning all unchosen nonland permanents.
    ctrl_pstate = players.get(intent.controller)
    ctrl_hand_size = (
        len((getattr(ctrl_pstate, "zones", None) or {}).get("hand", ()))
        if ctrl_pstate is not None
        else 0
    )
    opponents_with_more: list[str] = []
    for seat, pstate in players.items():
        if seat == intent.controller or not bool(getattr(pstate, "in_game", False)):
            continue
        opp_hand_size = len((getattr(pstate, "zones", None) or {}).get("hand", ()))
        if opp_hand_size > ctrl_hand_size:
            opponents_with_more.append(str(seat))

    cards_to_draw = len(opponents_with_more)
    drawn_oids = _draw_cards(sink, intent.controller, cards_to_draw)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "chosen_refs": list(intent.chosen_refs),
        "chosen_by_seat": dict(intent.chosen_by_seat),
        "bounced_object_ids": bounced_oids,
        "controller_hand_size_after_bounce": ctrl_hand_size,
        "opponents_with_more_cards": sorted(opponents_with_more),
        "cards_to_draw": cards_to_draw,
        "cards_drawn": len(drawn_oids),
    }
    if ctrl_pstate is not None:
        _ensure_stats_list(ctrl_pstate, CONSUMING_TIDE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CONSUMING_TIDE_EVENT,
        f"{CONSUMING_TIDE_NAME}: bounced {len(bounced_oids)}, drew {len(drawn_oids)}",
        details,
    )
    return intent.controller, details


def _execute_burning_hands(
    sink: Any,
    intent: BurningHandsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "resolved": False,
        "is_green": False,
        "damage_dealt": 0,
        "reason": "",
    }
    if not _is_burning_hands_target(sink, card):
        details["reason"] = "target_no_longer_legal"
    else:
        types = _card_types(sink, card)
        is_green = _is_green(sink, card)
        damage = 6 if is_green else 2
        details["is_green"] = is_green
        details["damage_dealt"] = damage
        if "creature" in types:
            before = int(getattr(card, "marked_damage", 0) or 0)
            card.marked_damage = before + damage
            details["marked_damage_before"] = before
            details["marked_damage_after"] = card.marked_damage
        if "planeswalker" in types:
            counters = getattr(card, "counters", None)
            if not isinstance(counters, dict):
                counters = dict(counters) if isinstance(counters, Mapping) else {}
                card.counters = counters
            before_loyalty = int(counters.get("loyalty", 0) or 0)
            counters["loyalty"] = max(0, before_loyalty - damage)
            details["loyalty_before"] = before_loyalty
            details["loyalty_after"] = counters["loyalty"]
        details["resolved"] = True
        details["reason"] = "dealt_green_damage" if is_green else "dealt_damage"

    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BURNING_HANDS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURNING_HANDS_EVENT,
        f"{BURNING_HANDS_NAME}: {details['reason']} ({details['damage_dealt']} to {intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b7_03_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ConsumingTideIntent):
        return _execute_consuming_tide(sink, intent)
    if isinstance(intent, BurningHandsIntent):
        return _execute_burning_hands(sink, intent)
    raise TypeError(f"Unsupported p2_b7_03 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_03_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
