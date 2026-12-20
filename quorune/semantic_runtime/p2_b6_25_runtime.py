"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-265`` (``p2-b6-25``).

Cards covered:
1. Tribune of Rot (``cd1b3ef3-73ac-4f06-8cfb-5f2388481379``)
   - ``Whenever this creature attacks, mill two cards. For each creature card
     milled this way, create a 1/1 green Saproling creature token.``

2. Boros Strike-Captain (``30b20932-0d9a-447f-b934-1daa8c44a678``)
   - ``Battalion — Whenever this creature and at least two other creatures
     attack, exile the top card of your library. During any turn you attacked
     with three or more creatures, you may play that card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRIBUNE_OF_ROT_ORACLE_ID = "cd1b3ef3-73ac-4f06-8cfb-5f2388481379"
TRIBUNE_OF_ROT_NAME = "Tribune of Rot"
TRIBUNE_OF_ROT_TEMPLATE_ID = "p2-b6-25-tribune-of-rot-v1"
TRIBUNE_OF_ROT_OP = "p2_b6_25_tribune_of_rot"
TRIBUNE_OF_ROT_HANDLER_ID = "choice.p2_b6_25.tribune_of_rot.v1"
TRIBUNE_OF_ROT_CAPABILITY = "trigger.tribune_of_rot.attack_mill_two_saproling_tokens"
TRIBUNE_OF_ROT_EVENT = "p2.b6_25.tribune_of_rot.resolved"
TRIBUNE_OF_ROT_MILL_COUNT = 2
SAPROLING_TOKEN_NAME = "Saproling"
SAPROLING_TOKEN_TYPE_LINE = "Token Creature — Saproling"

BOROS_STRIKE_CAPTAIN_ORACLE_ID = "30b20932-0d9a-447f-b934-1daa8c44a678"
BOROS_STRIKE_CAPTAIN_NAME = "Boros Strike-Captain"
BOROS_STRIKE_CAPTAIN_TEMPLATE_ID = "p2-b6-25-boros-strike-captain-v1"
BOROS_STRIKE_CAPTAIN_OP = "p2_b6_25_boros_strike_captain"
BOROS_STRIKE_CAPTAIN_HANDLER_ID = "choice.p2_b6_25.boros_strike_captain.v1"
BOROS_STRIKE_CAPTAIN_CAPABILITY = "trigger.boros_strike_captain.battalion_exile_play_on_three_attackers"
BOROS_STRIKE_CAPTAIN_EVENT = "p2.b6_25.boros_strike_captain.resolved"
BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY = "p2_b6_25_boros_strike_captain_riders"
BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY = "p2_b6_25_attack_counts_by_turn"
BOROS_BATTALION_THRESHOLD = 3

P2_B6_25_ORACLE_IDS: dict[str, str] = {
    TRIBUNE_OF_ROT_NAME: TRIBUNE_OF_ROT_ORACLE_ID,
    BOROS_STRIKE_CAPTAIN_NAME: BOROS_STRIKE_CAPTAIN_ORACLE_ID,
}

P2_B6_25_OPS: frozenset[str] = frozenset(
    {
        TRIBUNE_OF_ROT_OP,
        BOROS_STRIKE_CAPTAIN_OP,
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
    oracle_id = getattr(card, "oracle_id", None)
    if isinstance(oracle_id, str) and oracle_id:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                rec = by_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    lookup = getattr(card_db, "lookup", None)
    if callable(lookup):
        try:
            return lookup(name)
        except Exception:
            return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw_types = ann.get("types")
        if isinstance(raw_types, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in raw_types):
                return True
    return False


def _next_object_id(state: Any, prefix: str = "tok") -> str:
    cards = getattr(state, "cards", None) or {}
    existing = set(cards.keys())
    idx = len(existing) + 1
    while True:
        cand = f"{prefix}-{idx}"
        if cand not in existing:
            return cand
        idx += 1


def _next_card_ref(state: Any, prefix: str = "saproling") -> str:
    cards = getattr(state, "cards", None) or {}
    existing = {str(getattr(c, "ref", "") or "") for c in cards.values()}
    idx = 1
    while True:
        cand = f"{prefix}-{idx}"
        if cand not in existing:
            return cand
        idx += 1


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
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
                revision=getattr(state, "revision", 0) or 0,
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "combat") or "combat"),
                step=str(getattr(state, "step", "declare_attackers") or "declare_attackers"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    owner_seat: str | None = None,
    exiling_controller: str | None = None,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    target_seat = owner_seat or str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    move_fn = getattr(sink, "move_card", None)

    if dest_zone == "exile" and exiling_controller:
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zt_owner = ZoneTransitionOwner(sink)
            zt_owner.move_card(oid, "exile", exiling_controller=exiling_controller)
            return
        except Exception:
            pass

    if callable(move_fn):
        try:
            move_fn(oid, dest_zone)
            return
        except Exception:
            pass

    old_zone = str(getattr(card, "zone", "") or "")
    players = getattr(state, "players", None) or {}
    if old_zone and target_seat in players:
        old_list = players[target_seat].zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    if target_seat in players:
        dest_list = players[target_seat].zones.setdefault(dest_zone, [])
        if isinstance(dest_list, list) and oid not in dest_list:
            dest_list.append(oid)
    card.zone = dest_zone


def _create_saproling_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create a 1/1 green Saproling creature token under ``controller``'s control."""
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    create_fn = getattr(sink, "create_token", None)
    if callable(create_fn):
        try:
            tok = create_fn(
                controller=controller,
                name=SAPROLING_TOKEN_NAME,
                type_line=SAPROLING_TOKEN_TYPE_LINE,
                power=1,
                toughness=1,
                colors=("G",),
                subtypes=("Saproling",),
                types=("Creature",),
            )
            if tok is not None:
                return tok
        except Exception:
            pass

    from ..model import CardInstance

    oid = _next_object_id(state, prefix="sap-tok")
    ref = _next_card_ref(state, prefix="saproling")
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name=SAPROLING_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "type_line": SAPROLING_TOKEN_TYPE_LINE,
            "types": ["Creature"],
            "subtypes": ["Saproling"],
            "colors": ["G"],
            "power": 1,
            "toughness": 1,
            "is_token": True,
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        entered_battlefield_turn_sequence=turn_seq,
        is_token=True,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Boros Strike-Captain battalion & CR 400.7 rider helpers
# ---------------------------------------------------------------------------

def _player_stats(host_or_query: Any, seat: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player, "stats", stats)
    return stats


def record_attack_declaration(
    host_or_query: Any,
    controller: str,
    attacker_refs: list[str] | tuple[str, ...],
    *,
    turn_sequence: int | None = None,
) -> int:
    """Record how many creatures ``controller`` attacked with on the given turn."""
    stats = _player_stats(host_or_query, controller)
    if stats is None:
        return len(attacker_refs)
    turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    by_turn = stats.setdefault(BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY, {})
    key = str(turn_seq)
    count = len(tuple(attacker_refs))
    previous = by_turn.get(key, 0)
    if isinstance(previous, int) and not isinstance(previous, bool):
        count = max(previous, count)
    by_turn[key] = count
    return count


def current_turn_attacker_count(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
    effect: Mapping[str, Any] | None = None,
) -> int:
    """Return the highest known count of creatures ``controller`` attacked with this turn."""
    best = 0
    if isinstance(effect, Mapping):
        for key in ("attacker_count", "attacking_creature_count"):
            raw = effect.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                best = max(best, raw)
        refs = effect.get("attacker_refs")
        if isinstance(refs, (list, tuple, set, frozenset)):
            best = max(best, len(refs))

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            ctrl_attackers = 0
            for aid in attackers.keys():
                card = _card_by_object_id_or_ref(state, str(aid))
                if card is None or str(getattr(card, "controller", "") or "") == controller:
                    ctrl_attackers += 1
            best = max(best, ctrl_attackers)
        elif isinstance(attackers, (list, tuple, set, frozenset)):
            best = max(best, len(attackers))

    stats = _player_stats(host_or_query, controller)
    if stats is not None:
        turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
        by_turn = stats.get(BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY)
        if isinstance(by_turn, Mapping):
            recorded = by_turn.get(str(turn_seq))
            if isinstance(recorded, int) and not isinstance(recorded, bool):
                best = max(best, recorded)
    return best


def is_battalion_met(
    host_or_query: Any,
    controller: str,
    *,
    source_ref: str = "",
    effect: Mapping[str, Any] | None = None,
    attacker_count: int | None = None,
) -> bool:
    """Return True if battalion (this creature + at least 2 other creatures) is met."""
    if attacker_count is not None:
        count = int(attacker_count)
    else:
        count = current_turn_attacker_count(host_or_query, controller, effect=effect)
    if count < BOROS_BATTALION_THRESHOLD:
        return False
    if isinstance(effect, Mapping):
        refs = effect.get("attacker_refs")
        if isinstance(refs, (list, tuple, set, frozenset)) and source_ref:
            if source_ref not in refs:
                return False
    return True


def _append_strike_captain_rider(
    sink: Any,
    controller: str,
    rider: dict[str, Any],
) -> None:
    stats = _player_stats(sink, controller)
    if stats is None:
        return
    riders = stats.setdefault(BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY, [])
    if isinstance(riders, list):
        riders.append(rider)


def get_strike_captain_riders(host_or_query: Any, controller: str) -> list[dict[str, Any]]:
    stats = _player_stats(host_or_query, controller)
    if stats is None:
        return []
    riders = stats.get(BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY)
    if not isinstance(riders, list):
        return []
    return [r for r in riders if isinstance(r, dict)]


def can_play_boros_strike_captain_exiled_card(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
    attacker_count: int | None = None,
) -> bool:
    """Return True iff ``controller`` may currently play ``card_ref`` via a
    Boros Strike-Captain CR 400.7 linked-exile permission.
    """
    if not controller or not card_ref:
        return False
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or str(getattr(card, "zone", "") or "") != "exile":
        return False
    riders = get_strike_captain_riders(host_or_query, controller)
    matching = [
        r
        for r in riders
        if r.get("card_ref") == card_ref
        and r.get("controller") == controller
        and r.get("active", True) is True
        and r.get("played", False) is False
    ]
    if not matching:
        return False
    if attacker_count is not None:
        count = int(attacker_count)
    else:
        count = current_turn_attacker_count(
            host_or_query,
            controller,
            turn_sequence=turn_sequence,
        )
    return count >= BOROS_BATTALION_THRESHOLD


def mark_boros_strike_captain_card_played(
    host_or_query: Any,
    controller: str,
    card_ref: str,
) -> bool:
    """Consume the CR 400.7 play permission rider once the exiled card is played."""
    riders = get_strike_captain_riders(host_or_query, controller)
    updated = False
    for r in riders:
        if r.get("card_ref") == card_ref and r.get("active", True) is True:
            r["played"] = True
            r["active"] = False
            updated = True
    return updated


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TribuneOfRotIntent:
    controller: str
    source_ref: str
    mill_count: int = TRIBUNE_OF_ROT_MILL_COUNT


@dataclass(frozen=True)
class BorosStrikeCaptainIntent:
    controller: str
    source_ref: str
    attacker_count: int | None = None
    attacker_refs: tuple[str, ...] = ()


P2_B6_25_INTENT_TYPES: tuple[type[Any], ...] = (
    TribuneOfRotIntent,
    BorosStrikeCaptainIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_tribune_of_rot_intent(sink: Any, intent: TribuneOfRotIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    controller = intent.controller
    players = getattr(state, "players", None) or {}
    player = players.get(controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller}")

    library = list(player.zones.get("library", ()))
    to_mill = max(0, min(int(intent.mill_count), len(library)))
    milled_cards: list[Any] = []
    milled_creature_refs: list[str] = []

    for _ in range(to_mill):
        current_lib = player.zones.get("library", [])
        if not current_lib:
            break
        top_oid = current_lib[-1]
        card = state.cards.get(top_oid)
        if card is None:
            current_lib.pop()
            continue
        _move_card_to_zone(sink, card, "graveyard", owner_seat=str(getattr(card, "owner", controller) or controller))
        milled_cards.append(card)
        if _is_creature_card(sink, card):
            milled_creature_refs.append(str(getattr(card, "ref", top_oid) or top_oid))

    token_refs: list[str] = []
    for _ in milled_creature_refs:
        tok = _create_saproling_token(sink, controller, intent.source_ref)
        token_refs.append(str(getattr(tok, "ref", "") or getattr(tok, "object_id", "")))

    result = {
        "milled_refs": [str(getattr(c, "ref", "") or getattr(c, "object_id", "")) for c in milled_cards],
        "milled_creature_refs": milled_creature_refs,
        "saproling_token_refs": token_refs,
        "tokens_created": len(token_refs),
    }
    _log_event(
        sink,
        controller,
        TRIBUNE_OF_ROT_EVENT,
        f"{TRIBUNE_OF_ROT_NAME}: milled {len(milled_cards)} card(s), created {len(token_refs)} Saproling token(s).",
        result,
    )
    return result


def execute_boros_strike_captain_intent(sink: Any, intent: BorosStrikeCaptainIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    controller = intent.controller
    players = getattr(state, "players", None) or {}
    player = players.get(controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller}")

    effect_hint: dict[str, Any] = {}
    if intent.attacker_count is not None:
        effect_hint["attacker_count"] = intent.attacker_count
    if intent.attacker_refs:
        effect_hint["attacker_refs"] = list(intent.attacker_refs)

    count = current_turn_attacker_count(sink, controller, effect=effect_hint)
    if not is_battalion_met(
        sink,
        controller,
        source_ref=intent.source_ref,
        effect=effect_hint,
        attacker_count=count,
    ):
        result = {
            "battalion_met": False,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        _log_event(
            sink,
            controller,
            BOROS_STRIKE_CAPTAIN_EVENT,
            f"{BOROS_STRIKE_CAPTAIN_NAME}: battalion condition not met ({count} attacker(s)).",
            result,
        )
        return result

    library = player.zones.get("library", [])
    if not library:
        result = {
            "battalion_met": True,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        _log_event(
            sink,
            controller,
            BOROS_STRIKE_CAPTAIN_EVENT,
            f"{BOROS_STRIKE_CAPTAIN_NAME}: library empty, nothing exiled.",
            result,
        )
        return result

    top_oid = library[-1]
    card = state.cards.get(top_oid)
    if card is None:
        result = {
            "battalion_met": True,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        return result

    _move_card_to_zone(
        sink,
        card,
        "exile",
        owner_seat=str(getattr(card, "owner", controller) or controller),
        exiling_controller=controller,
    )
    card_ref = str(getattr(card, "ref", top_oid) or top_oid)
    turn_seq = _current_turn_sequence(sink)
    rider = {
        "card_object_id": str(getattr(card, "object_id", top_oid) or top_oid),
        "card_ref": card_ref,
        "printed_name": str(getattr(card, "printed_name", "") or ""),
        "owner": str(getattr(card, "owner", controller) or controller),
        "controller": controller,
        "exiled_by": controller,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "condition": "attacked_with_three_or_more_creatures",
        "played": False,
        "active": True,
    }
    _append_strike_captain_rider(sink, controller, rider)
    result = {
        "battalion_met": True,
        "attacker_count": count,
        "exiled_ref": card_ref,
        "exiled_object_id": str(getattr(card, "object_id", top_oid) or top_oid),
        "rider_created": True,
        "permission_rider": rider,
    }
    _log_event(
        sink,
        controller,
        BOROS_STRIKE_CAPTAIN_EVENT,
        f"{BOROS_STRIKE_CAPTAIN_NAME}: exiled {card_ref}; playable on turns with 3+ attackers.",
        result,
    )
    return result


def execute_p2_b6_25_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, TribuneOfRotIntent):
        return execute_tribune_of_rot_intent(sink, intent)
    if isinstance(intent, BorosStrikeCaptainIntent):
        return execute_boros_strike_captain_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_25 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_25_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_25_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")

    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
    }
    if op == TRIBUNE_OF_ROT_OP:
        bound.setdefault("mill_count", TRIBUNE_OF_ROT_MILL_COUNT)
        return bound
    if op == BOROS_STRIKE_CAPTAIN_OP:
        count = current_turn_attacker_count(host, controller, effect=raw_effect)
        if count:
            bound.setdefault("attacker_count", count)
        return bound
    return None
