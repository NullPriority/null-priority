"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-177`` (``p2-b4-57``).

Cards covered:
1. Alliance of Arms (``be2a4595-4378-4af8-8368-e3b2bb3cb5bb``)
   - ``Join forces — Starting with you, each player may pay any amount of mana.
     Each player creates X 1/1 white Soldier creature tokens, where X is the
     total amount of mana paid this way.``

2. Death Mutation (``6f705338-b00b-4a6d-924f-443e7c5670b7``)
   - ``Destroy target nonblack creature. It can't be regenerated. Create X 1/1
     green Saproling creature tokens, where X is that creature's mana value.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ALLIANCE_OF_ARMS_ORACLE_ID = "be2a4595-4378-4af8-8368-e3b2bb3cb5bb"
ALLIANCE_OF_ARMS_NAME = "Alliance of Arms"
ALLIANCE_OF_ARMS_CAPABILITY = "spell.alliance_of_arms.join_forces_soldier_tokens"
ALLIANCE_OF_ARMS_TEMPLATE_ID = "p2-b4-57-alliance-of-arms-resolve-v1"
ALLIANCE_OF_ARMS_OP = "p2_b4_57_alliance_of_arms"
ALLIANCE_OF_ARMS_HANDLER_ID = "choice.p2_b4_57.alliance_of_arms.v1"
ALLIANCE_OF_ARMS_RESOLVED_EVENT = "p2.b4_57.alliance_of_arms.resolved"
ALLIANCE_OF_ARMS_STATS_KEY = "p2_b4_57_alliance_of_arms_resolutions"

DEATH_MUTATION_ORACLE_ID = "6f705338-b00b-4a6d-924f-443e7c5670b7"
DEATH_MUTATION_NAME = "Death Mutation"
DEATH_MUTATION_CAPABILITY = (
    "spell.death_mutation.destroy_nonblack_no_regen_saproling_tokens"
)
DEATH_MUTATION_TEMPLATE_ID = "p2-b4-57-death-mutation-resolve-v1"
DEATH_MUTATION_OP = "p2_b4_57_death_mutation"
DEATH_MUTATION_HANDLER_ID = "choice.p2_b4_57.death_mutation.v1"
DEATH_MUTATION_RESOLVED_EVENT = "p2.b4_57.death_mutation.resolved"
DEATH_MUTATION_FIZZLED_EVENT = "p2.b4_57.death_mutation.fizzled"
DEATH_MUTATION_STATS_KEY = "p2_b4_57_death_mutation_resolutions"

P2_B4_57_ORACLE_IDS: dict[str, str] = {
    ALLIANCE_OF_ARMS_NAME: ALLIANCE_OF_ARMS_ORACLE_ID,
    DEATH_MUTATION_NAME: DEATH_MUTATION_ORACLE_ID,
}

P2_B4_57_OPS: frozenset[str] = frozenset(
    {
        ALLIANCE_OF_ARMS_OP,
        DEATH_MUTATION_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")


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
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("by_oracle_id", oracle_id),
        ("get_by_oracle_id", oracle_id),
        ("lookup", name),
        ("by_name", name),
        ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                found = fn(arg)
                if found is not None:
                    return found
            except Exception:
                continue
    return None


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


def _next_token_seq(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_57_tok_seq", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_57_tok_seq", seq)
    except Exception:
        pass
    return seq


def _emit_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(payload.get("controller") or "")
        try:
            log_fn(actor, event_type, event_type, dict(payload))
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..model import Event

            events.append(
                Event(
                    code=event_type,
                    summary=event_type,
                    details=dict(payload),
                    turn_sequence=int(payload.get("turn_sequence") or 0),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": event_type, "summary": event_type, "details": dict(payload)})


def _move_card(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    reason: str = "",
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller, reason=reason)
            else:
                move_fn(object_id, dest, reason=reason)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest, controller=controller)
                else:
                    move_fn(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    engine = getattr(sink, "engine", None)
    if engine is not None:
        eng_move = getattr(engine, "move_card", None)
        if callable(eng_move):
            try:
                eng_move(object_id, dest, controller=controller)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    if prev_zone == dest.lower():
        return False
    prev_owner = _card_owner(card)
    prev_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in {prev_ctrl, prev_owner}:
        pstate = players.get(seat)
        zones = getattr(pstate, "zones", None) if pstate is not None else None
        if isinstance(zones, dict) and prev_zone in zones:
            z = zones[prev_zone]
            if isinstance(z, list) and object_id in z:
                z.remove(object_id)
            elif isinstance(z, set):
                z.discard(object_id)
    setattr(card, "zone", dest.lower())
    new_ctrl = controller if controller is not None else prev_ctrl
    setattr(card, "controller", new_ctrl)
    target_seat = prev_owner if dest.lower() in {"graveyard", "hand", "library", "exile"} else new_ctrl
    t_pstate = players.get(target_seat)
    t_zones = getattr(t_pstate, "zones", None) if t_pstate is not None else None
    if isinstance(t_zones, dict) and dest.lower() in t_zones:
        tz = t_zones[dest.lower()]
        if isinstance(tz, list) and object_id not in tz:
            tz.append(object_id)
        elif isinstance(tz, set):
            tz.add(object_id)
    return True


def _create_creature_token(
    sink: Any,
    controller: str,
    *,
    name: str,
    subtype: str,
    color: str,
    power: int = 1,
    toughness: int = 1,
    tag: str = "tok",
) -> str:
    from ..model import CardInstance

    state = _resolve_state(sink)
    seq = _next_token_seq(state)
    oid = f"{tag}_{seq}"
    ref = f"ref_{tag}_{seq}"
    type_line = f"Token Creature — {subtype}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"token:{tag}",
        printed_name=name,
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "type_line": type_line,
            "colors": (color,),
            "power": power,
            "toughness": toughness,
            "mana_value": 0,
            "mana_cost": "",
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[oid] = token
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and oid not in bf:
                bf.append(oid)
            elif isinstance(bf, set):
                bf.add(oid)
    return oid


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def _is_black_card(host_or_query: Any, card: Any) -> bool:
    return "B" in _card_colors(host_or_query, card)


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    kw_lower = keyword.lower()
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get(kw_lower) is True:
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).lower() == kw_lower for k in kws_attr):
            return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in rec_kws):
                return True
    return False


def _mana_value_from_cost(mana_cost: str) -> int:
    """Compute mana value on the battlefield (CR 202.3; {X} = 0 per CR 202.3e)."""
    if not mana_cost:
        return 0
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost.upper()):
        if sym in {"X", "Y", "Z"}:
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def creature_mana_value(host_or_query: Any, card: Any) -> int:
    """Return the mana value of ``card`` on the battlefield (CR 202.3)."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            mv = copied.get("mana_value")
            if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                return max(0, int(mv))
            mc = copied.get("mana_cost")
            if mc:
                return _mana_value_from_cost(str(mc))
        mv = anns.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return max(0, int(mv))
        mc = anns.get("mana_cost")
        if mc:
            return _mana_value_from_cost(str(mc))
    mv_attr = getattr(card, "mana_value", None)
    if isinstance(mv_attr, (int, float)) and not isinstance(mv_attr, bool):
        return max(0, int(mv_attr))
    mc_attr = getattr(card, "mana_cost", None)
    if mc_attr:
        return _mana_value_from_cost(str(mc_attr))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return max(0, int(rec_mv))
        rec_mc = getattr(rec, "mana_cost", None)
        if rec_mc:
            return _mana_value_from_cost(str(rec_mc))
    return 0


def _available_mana_in_pool(pstate: Any) -> int | None:
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return None
    total = 0
    for val in pool.values():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def _deduct_generic_mana(pstate: Any, amount: int) -> int:
    """Deduct up to ``amount`` mana from ``pstate.mana_pool`` if present."""
    if amount <= 0:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return amount
    remaining = amount
    order = ["C"] + sorted(k for k in pool.keys() if k != "C")
    for key in order:
        if remaining <= 0:
            break
        have = pool.get(key, 0)
        if isinstance(have, int) and not isinstance(have, bool) and have > 0:
            take = min(have, remaining)
            pool[key] = have - take
            remaining -= take
    return amount - remaining


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def join_forces_turn_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game players in APNAP order starting with ``controller``."""
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    if not turn_order:
        turn_order = tuple(players.keys())
    if controller and controller in turn_order:
        ordered = apnap_order(turn_order, controller)
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if seat in players and getattr(players[seat], "in_game", True) is not False
    )


def legal_targets_for_death_mutation(
    host_or_query: Any,
    controller: str = "",
) -> tuple[str, ...]:
    """Return refs of legal target nonblack creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if _is_black_card(host_or_query, card):
            continue
        if _has_keyword(host_or_query, card, "shroud"):
            continue
        if controller and _card_controller(card) != controller:
            if _has_keyword(host_or_query, card, "hexproof"):
                continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def death_mutation_target_is_legal(
    host_or_query: Any,
    target_ref_or_id: str,
    controller: str = "",
) -> tuple[bool, str]:
    """Check whether ``target_ref_or_id`` is a legal target for Death Mutation."""
    state = _resolve_state(host_or_query)
    target = _card_by_object_id_or_ref(state, target_ref_or_id)
    if target is None:
        return False, "target_missing"
    if not _on_battlefield(target):
        return False, "target_left_battlefield"
    if not _is_creature_card(host_or_query, target):
        return False, "target_not_creature"
    if _is_black_card(host_or_query, target):
        return False, "target_is_black"
    if _has_keyword(host_or_query, target, "shroud"):
        return False, "target_has_shroud"
    if controller and _card_controller(target) != controller:
        if _has_keyword(host_or_query, target, "hexproof"):
            return False, "target_has_hexproof"
    return True, "legal"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllianceOfArmsIntent:
    controller: str
    source_ref: str
    source_object_id: str
    payments: tuple[tuple[str, int], ...] = ()
    enforce_mana_pool: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class DeathMutationIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    target_object_id: str = ""
    turn_sequence: int = 0


P2_B4_57_INTENT_TYPES = (
    AllianceOfArmsIntent,
    DeathMutationIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_alliance_of_arms(sink: Any, intent: AllianceOfArmsIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    order = join_forces_turn_order(sink, intent.controller)
    requested_map: dict[str, int] = {
        str(seat): max(0, int(amount)) for seat, amount in intent.payments
    }

    paid_by_player: dict[str, int] = {}
    for seat in order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        req = requested_map.get(seat, 0)
        avail = _available_mana_in_pool(pstate)
        if req <= 0:
            paid_by_player[seat] = 0
        elif avail is not None and (avail > 0 or intent.enforce_mana_pool):
            paid_by_player[seat] = _deduct_generic_mana(pstate, min(req, avail))
        else:
            paid_by_player[seat] = req

    total_paid = sum(paid_by_player.values())
    tokens_by_player: dict[str, list[str]] = {}
    if total_paid > 0:
        for seat in order:
            created: list[str] = []
            for _ in range(total_paid):
                oid = _create_creature_token(
                    sink,
                    seat,
                    name="Soldier",
                    subtype="Soldier",
                    color="W",
                    power=1,
                    toughness=1,
                    tag="tok_p2_b4_57_soldier",
                )
                created.append(oid)
            tokens_by_player[seat] = created
    else:
        for seat in order:
            tokens_by_player[seat] = []

    record = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "turn_order": list(order),
        "paid_by_player": dict(paid_by_player),
        "total_paid": total_paid,
        "tokens_per_player": total_paid,
        "tokens_by_player": {k: list(v) for k, v in tokens_by_player.items()},
        "turn_sequence": turn_seq,
    }
    ctrl_pstate = players.get(intent.controller)
    if ctrl_pstate is not None:
        records = _ensure_stats_list(ctrl_pstate, ALLIANCE_OF_ARMS_STATS_KEY)
        records.append(record)

    _emit_event(sink, ALLIANCE_OF_ARMS_RESOLVED_EVENT, record)
    return {"status": "resolved", **record}


def _execute_death_mutation(sink: Any, intent: DeathMutationIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    target_id = intent.target_object_id or intent.target_ref
    legal, reason = death_mutation_target_is_legal(sink, target_id, intent.controller)

    if not legal:
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "target_object_id": intent.target_object_id,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "destroy_reason": reason,
            "target_mana_value": 0,
            "tokens_created": 0,
            "token_object_ids": [],
            "turn_sequence": turn_seq,
        }
        ctrl_pstate = players.get(intent.controller)
        if ctrl_pstate is not None:
            _ensure_stats_list(ctrl_pstate, DEATH_MUTATION_STATS_KEY).append(payload)
        _emit_event(sink, DEATH_MUTATION_FIZZLED_EVENT, payload)
        return {"status": "fizzled", **payload}

    target = _card_by_object_id_or_ref(state, target_id)
    target_oid = str(getattr(target, "object_id", "") or "")
    target_ref = str(getattr(target, "ref", "") or "")

    # CR 608.2h: Capture last-known mana value before destroying.
    mv = max(0, creature_mana_value(sink, target))

    # CR 701.15: "It can't be regenerated" — ignore regeneration shields.
    # CR 702.12b: Indestructible still prevents destruction, but tokens are still created.
    if _has_keyword(sink, target, "indestructible"):
        destroyed = False
        destroy_reason = "indestructible"
    else:
        destroyed = _move_card(
            sink,
            target_oid,
            "graveyard",
            controller=_card_owner(target),
            reason="destroy_no_regen",
        )
        destroy_reason = "destroyed" if destroyed else "destroy_failed"

    token_ids: list[str] = []
    for _ in range(mv):
        oid = _create_creature_token(
            sink,
            intent.controller,
            name="Saproling",
            subtype="Saproling",
            color="G",
            power=1,
            toughness=1,
            tag="tok_p2_b4_57_saproling",
        )
        token_ids.append(oid)

    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "can_regenerate": False,
        "target_mana_value": mv,
        "tokens_created": len(token_ids),
        "token_object_ids": token_ids,
        "turn_sequence": turn_seq,
    }
    ctrl_pstate = players.get(intent.controller)
    if ctrl_pstate is not None:
        _ensure_stats_list(ctrl_pstate, DEATH_MUTATION_STATS_KEY).append(payload)

    _emit_event(sink, DEATH_MUTATION_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_57_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, AllianceOfArmsIntent):
        return _execute_alliance_of_arms(sink, intent)
    if isinstance(intent, DeathMutationIntent):
        return _execute_death_mutation(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_57_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(
        raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in (
            "payments",
            "enforce_mana_pool",
            "target_ref",
            "target_object_id",
            "chosen_ref",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "ALLIANCE_OF_ARMS_CAPABILITY",
    "ALLIANCE_OF_ARMS_HANDLER_ID",
    "ALLIANCE_OF_ARMS_NAME",
    "ALLIANCE_OF_ARMS_OP",
    "ALLIANCE_OF_ARMS_ORACLE_ID",
    "ALLIANCE_OF_ARMS_RESOLVED_EVENT",
    "ALLIANCE_OF_ARMS_STATS_KEY",
    "ALLIANCE_OF_ARMS_TEMPLATE_ID",
    "AllianceOfArmsIntent",
    "DEATH_MUTATION_CAPABILITY",
    "DEATH_MUTATION_FIZZLED_EVENT",
    "DEATH_MUTATION_HANDLER_ID",
    "DEATH_MUTATION_NAME",
    "DEATH_MUTATION_OP",
    "DEATH_MUTATION_ORACLE_ID",
    "DEATH_MUTATION_RESOLVED_EVENT",
    "DEATH_MUTATION_STATS_KEY",
    "DEATH_MUTATION_TEMPLATE_ID",
    "DeathMutationIntent",
    "P2_B4_57_INTENT_TYPES",
    "P2_B4_57_OPS",
    "P2_B4_57_ORACLE_IDS",
    "bind_p2_b4_57_effect",
    "creature_mana_value",
    "death_mutation_target_is_legal",
    "execute_p2_b4_57_intent",
    "join_forces_turn_order",
    "legal_targets_for_death_mutation",
]
