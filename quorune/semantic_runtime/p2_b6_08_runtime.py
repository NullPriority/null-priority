"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-248`` (``p2-b6-08``).

Cards covered:
1. Adventure Awaits (Sorcery, ``{1}{G}``)
   - ``Look at the top five cards of your library. You may reveal a creature
     card from among them and put it into your hand. Put the rest on the bottom
     of your library in a random order. If you didn't put a card into your hand
     this way, draw a card.``

2. Defend the Celestus (Instant, ``{2}{G}{G}``)
   - ``Distribute three +1/+1 counters among one, two, or three target
     creatures you control.``
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ADVENTURE_AWAITS_NAME = "Adventure Awaits"
ADVENTURE_AWAITS_TEMPLATE_ID = "p2-b6-08-adventure-awaits-v1"
ADVENTURE_AWAITS_OP = "p2_b6_08_adventure_awaits"
ADVENTURE_AWAITS_HANDLER_ID = "choice.p2_b6_08.adventure_awaits.v1"
ADVENTURE_AWAITS_CAPABILITY = "spell.adventure_awaits.look_five_reveal_creature_or_draw"
ADVENTURE_AWAITS_EVENT = "p2.b6_08.adventure_awaits.resolved"
ADVENTURE_AWAITS_LOOK_COUNT = 5

DEFEND_THE_CELESTUS_NAME = "Defend the Celestus"
DEFEND_THE_CELESTUS_TEMPLATE_ID = "p2-b6-08-defend-the-celestus-v1"
DEFEND_THE_CELESTUS_OP = "p2_b6_08_defend_the_celestus"
DEFEND_THE_CELESTUS_DISTRIBUTE_OP = "p2_b6_08_defend_the_celestus_distribute"
DEFEND_THE_CELESTUS_HANDLER_ID = "choice.p2_b6_08.defend_the_celestus.v1"
DEFEND_THE_CELESTUS_DISTRIBUTE_HANDLER_ID = "choice.p2_b6_08.defend_the_celestus_distribute.v1"
DEFEND_THE_CELESTUS_CAPABILITY = "spell.defend_the_celestus.distribute_three_plus_one_counters"
DEFEND_THE_CELESTUS_EVENT = "p2.b6_08.defend_the_celestus.resolved"
DEFEND_THE_CELESTUS_TOTAL_COUNTERS = 3
DEFEND_THE_CELESTUS_MAX_TARGETS = 3
COUNTER_PLUS_ONE = "+1/+1"

P2_B6_08_OPS: frozenset[str] = frozenset(
    {
        ADVENTURE_AWAITS_OP,
        DEFEND_THE_CELESTUS_OP,
        DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return card is not None and "creature" in _card_types(host_or_query, card)


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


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


def _player_library(state: Any, seat: str) -> list[str]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return []


def top_library_cards(
    host_or_query: Any,
    controller: str,
    count: int = ADVENTURE_AWAITS_LOOK_COUNT,
) -> tuple[str, ...]:
    """Return refs of up to the top ``count`` cards of ``controller``'s library.

    Follows the engine convention that ``library[-1]`` is the top card.
    """
    state = _resolve_state(host_or_query)
    lib = _player_library(state, controller)
    if not lib or count <= 0:
        return ()
    cards = getattr(state, "cards", None) or {}
    top_slice = list(reversed(lib[-count:]))
    refs: list[str] = []
    for oid in top_slice:
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(refs)


def legal_adventure_awaits_creatures(
    host_or_query: Any,
    controller: str,
    looked_refs: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    """Return creature card refs among the looked-at top cards."""
    refs = looked_refs if looked_refs is not None else top_library_cards(host_or_query, controller)
    state = _resolve_state(host_or_query)
    lib_oids = set(_player_library(state, controller))
    result: list[str] = []
    for ref in refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            continue
        if str(getattr(card, "object_id", "")) not in lib_oids:
            continue
        if _is_creature_card(host_or_query, card):
            result.append(str(card.ref))
    return tuple(result)


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def _deterministic_shuffle(
    state: Any,
    controller: str,
    source_ref: str,
    items: list[str],
) -> list[str]:
    if len(items) <= 1:
        return list(items)
    cfg = getattr(state, "config", None)
    base_seed = getattr(cfg, "seed", 0)
    turn_seq = getattr(state, "turn_sequence", 0)
    revision = getattr(state, "revision", 0)
    material = f"{base_seed}:{turn_seq}:{revision}:{controller}:{source_ref}:{','.join(items)}"
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    out = list(items)
    rng.shuffle(out)
    return out


def _move_card_to_hand(sink: Any, card: Any, actor: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "hand", controller=actor)
        return
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    players = getattr(state, "players", {}) or {}
    if old_zone and owner in players:
        src_zone = players[owner].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    dest_player = players.get(actor)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("hand", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "hand"
    card.controller = actor


def _draw_one_card(sink: Any, actor: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        state = _resolve_state(sink)
        lib_before = list(_player_library(state, actor))
        draw_fn(actor, 1)
        if lib_before:
            oid = lib_before[-1]
            card = (getattr(state, "cards", None) or {}).get(oid)
            return str(card.ref) if card is not None and getattr(card, "ref", None) else oid
        return None
    state = _resolve_state(sink)
    lib = _player_library(state, actor)
    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    if not lib:
        if pstate is not None and hasattr(pstate, "drew_from_empty_library"):
            pstate.drew_from_empty_library = True
        return None
    oid = lib.pop()
    card = (getattr(state, "cards", None) or {}).get(oid)
    if pstate is not None:
        hand = pstate.zones.setdefault("hand", [])
        if oid not in hand:
            hand.append(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
        return str(card.ref)
    return oid


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AdventureAwaitsIntent:
    controller: str
    source_ref: str
    selected_card_ref: str = ""
    looked_card_refs: tuple[str, ...] = ()
    capability: str = ADVENTURE_AWAITS_CAPABILITY


@dataclass(frozen=True)
class DefendTheCelestusIntent:
    controller: str
    source_ref: str
    allocations: tuple[tuple[str, int], ...] = ()
    capability: str = DEFEND_THE_CELESTUS_CAPABILITY


P2_B6_08_INTENT_TYPES = (
    AdventureAwaitsIntent,
    DefendTheCelestusIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_adventure_awaits(
    sink: Any,
    intent: AdventureAwaitsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    lib = _player_library(state, actor)
    cards = getattr(state, "cards", None) or {}

    if intent.looked_card_refs:
        looked_oids: list[str] = []
        for ref in intent.looked_card_refs:
            card = _card_by_object_id_or_ref(sink, ref)
            if card is not None:
                oid = str(getattr(card, "object_id", ""))
                if oid in lib and oid not in looked_oids:
                    looked_oids.append(oid)
    else:
        looked_oids = list(reversed(lib[-ADVENTURE_AWAITS_LOOK_COUNT:]))

    looked_refs = tuple(
        str(cards[oid].ref) for oid in looked_oids if oid in cards and getattr(cards[oid], "ref", None)
    )

    revealed_card_ref = ""
    revealed_card_name = ""
    put_into_hand = False
    chosen_oid: str | None = None

    if intent.selected_card_ref:
        chosen = _card_by_object_id_or_ref(sink, intent.selected_card_ref)
        if chosen is not None:
            oid = str(getattr(chosen, "object_id", ""))
            if oid in looked_oids and _is_creature_card(sink, chosen):
                chosen_oid = oid
                revealed_card_ref = str(chosen.ref)
                revealed_card_name = str(getattr(chosen, "printed_name", "") or "")
                _move_card_to_hand(sink, chosen, actor)
                put_into_hand = True

    remaining_oids = [oid for oid in looked_oids if oid != chosen_oid]
    # Remove remaining looked-at cards from their current positions in library
    # and place them on the bottom (index 0 side) in a deterministic random order.
    lib = _player_library(state, actor)
    remaining_present = [oid for oid in remaining_oids if oid in lib]
    for oid in remaining_present:
        lib.remove(oid)
    shuffled_remaining = _deterministic_shuffle(state, actor, intent.source_ref, remaining_present)
    for oid in shuffled_remaining:
        lib.insert(0, oid)
    bottom_order = tuple(
        str(cards[oid].ref)
        for oid in shuffled_remaining
        if oid in cards and getattr(cards[oid], "ref", None)
    )

    drew_card = False
    drawn_card_ref = ""
    if not put_into_hand:
        drawn = _draw_one_card(sink, actor)
        drew_card = True
        drawn_card_ref = drawn or ""

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "looked_refs": list(looked_refs),
        "revealed_card_ref": revealed_card_ref,
        "revealed_card_name": revealed_card_name,
        "put_into_hand": put_into_hand,
        "bottom_order": list(bottom_order),
        "drew_card": drew_card,
        "drawn_card_ref": drawn_card_ref,
    }
    _log_event(
        sink,
        actor,
        ADVENTURE_AWAITS_EVENT,
        f"{ADVENTURE_AWAITS_NAME}: put_into_hand={put_into_hand}, drew_card={drew_card}",
        details,
    )
    return actor, details


def _execute_defend_the_celestus(
    sink: Any,
    intent: DefendTheCelestusIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    applied: dict[str, int] = {}
    total_added = 0

    for target_ref, amount in intent.allocations:
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            continue
        card = _card_by_object_id_or_ref(sink, target_ref)
        if (
            card is None
            or getattr(card, "controller", None) != actor
            or not _is_legal_battlefield_creature(sink, card)
        ):
            continue
        counters = getattr(card, "counters", None)
        if counters is None:
            counters = {}
            setattr(card, "counters", counters)
        counters[COUNTER_PLUS_ONE] = int(counters.get(COUNTER_PLUS_ONE, 0) or 0) + amount
        applied[str(card.ref)] = applied.get(str(card.ref), 0) + amount
        total_added += amount

    fizzled = len(applied) == 0
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "allocations": [[ref, amt] for ref, amt in intent.allocations],
        "applied": applied,
        "total_counters_added": total_added,
        "fizzled": fizzled,
    }
    _log_event(
        sink,
        actor,
        DEFEND_THE_CELESTUS_EVENT,
        f"{DEFEND_THE_CELESTUS_NAME}: added {total_added} +1/+1 counter(s) across {len(applied)} creature(s)",
        details,
    )
    return actor, details


def execute_p2_b6_08_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AdventureAwaitsIntent):
        return _execute_adventure_awaits(sink, intent)
    if isinstance(intent, DefendTheCelestusIntent):
        return _execute_defend_the_celestus(sink, intent)
    raise TypeError(f"Unsupported p2_b6_08 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_08_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_08_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
