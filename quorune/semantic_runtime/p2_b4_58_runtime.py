"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-178`` (``p2-b4-58``).

Cards covered:
1. Lash Out (``398d57bb-4653-4652-aa42-7cea4317be0a``)
   - ``Lash Out deals 3 damage to target creature. Clash with an opponent. If
     you win, Lash Out deals 3 damage to that creature's controller.``

2. Martyr's Bond (``7de8ffa5-f6e5-4987-b3f8-6d6fc83f8fa8``)
   - ``Whenever this enchantment or another nonland permanent you control is
     put into a graveyard from the battlefield, each opponent sacrifices a
     permanent of their choice that shares a card type with it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LASH_OUT_ORACLE_ID = "398d57bb-4653-4652-aa42-7cea4317be0a"
LASH_OUT_NAME = "Lash Out"
LASH_OUT_CAPABILITY = "spell.lash_out.damage_clash_controller_damage"
LASH_OUT_TEMPLATE_ID = "p2-b4-58-lash-out-v1"
LASH_OUT_OP = "p2_b4_58_lash_out"
LASH_OUT_HANDLER_ID = "choice.p2_b4_58.lash_out.v1"
LASH_OUT_RESOLVED_EVENT = "p2.b4_58.lash_out.resolved"
LASH_OUT_FIZZLED_EVENT = "p2.b4_58.lash_out.fizzled"
LASH_OUT_STATS_KEY = "p2_b4_58_lash_out_resolutions"
LASH_OUT_DAMAGE = 3

MARTYRS_BOND_ORACLE_ID = "7de8ffa5-f6e5-4987-b3f8-6d6fc83f8fa8"
MARTYRS_BOND_NAME = "Martyr's Bond"
MARTYRS_BOND_CAPABILITY = "trigger.ltb.martyrs_bond_each_opponent_sacrifice_shared_type"
MARTYRS_BOND_TEMPLATE_ID = "p2-b4-58-martyrs-bond-ltb-v1"
MARTYRS_BOND_OP = "p2_b4_58_martyrs_bond"
MARTYRS_BOND_HANDLER_ID = "choice.p2_b4_58.martyrs_bond.v1"
MARTYRS_BOND_RESOLVED_EVENT = "p2.b4_58.martyrs_bond.resolved"
MARTYRS_BOND_STATS_KEY = "p2_b4_58_martyrs_bond_resolutions"

P2_B4_58_ORACLE_IDS: dict[str, str] = {
    LASH_OUT_NAME: LASH_OUT_ORACLE_ID,
    MARTYRS_BOND_NAME: MARTYRS_BOND_ORACLE_ID,
}

P2_B4_58_OPS: frozenset[str] = frozenset(
    {
        LASH_OUT_OP,
        MARTYRS_BOND_OP,
    }
)

_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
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


def _active_seat(state: Any) -> str:
    for attr in ("active_player", "active_seat", "current_player"):
        val = getattr(state, attr, None)
        if val:
            return str(val)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if turn_order:
        return str(turn_order[0])
    players = getattr(state, "players", None) or {}
    if players:
        return str(next(iter(players.keys())))
    return ""


def _opponents_in_apnap_order(state: Any, controller: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    raw_order = tuple(getattr(state, "turn_order", ()) or tuple(players.keys()))
    if not raw_order:
        return ()
    active = _active_seat(state)
    ordered = apnap_order(raw_order, active) if active in raw_order else raw_order
    result: list[str] = []
    for seat in ordered:
        seat_str = str(seat)
        if seat_str == controller:
            continue
        pstate = players.get(seat_str)
        if pstate is not None and getattr(pstate, "in_game", True) is False:
            continue
        result.append(seat_str)
    return tuple(result)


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


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None) or getattr(host_or_query, "db", None)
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
                rec = fn(arg)
                if rec is not None:
                    return rec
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


def _emit_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            log_fn(actor, code, summary, dict(details))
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
                    code=code,
                    summary=summary,
                    details=dict(details),
                    turn_sequence=_current_turn_sequence(sink),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": code, "summary": summary, "details": dict(details)})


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
    if prev_zone == dest.lower():
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        if hasattr(sink, "state") and hasattr(sink, "card_db"):
            zto = ZoneTransitionOwner(sink)
            zto.move_card(object_id, dest, controller=controller)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
    except Exception:
        pass

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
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
                if controller is not None:
                    eng_move(object_id, dest, controller=controller)
                else:
                    eng_move(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass

    setattr(card, "zone", dest.lower())
    if controller is not None:
        setattr(card, "controller", controller)
    return True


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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        filtered = {str(t).lower() for t in types if str(t).lower() in _CARD_TYPES}
        if filtered:
            return frozenset(filtered)
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        raw = anns.get("card_types")
        if isinstance(raw, (list, tuple, set, frozenset)):
            filtered = {str(t).lower() for t in raw if str(t).lower() in _CARD_TYPES}
            if filtered:
                return frozenset(filtered)
    return frozenset()


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if "creature" in _card_types(host_or_query, card):
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    return "land" in _card_types(host_or_query, card)


def _mana_value_of_card(host_or_query: Any, card: Any) -> int:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        for key in ("mana_value", "cmc"):
            val = anns.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
    return 0


def _library_zone_list(state: Any, seat: str) -> list[str] | None:
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return None


def _top_library_card(state: Any, seat: str) -> Any | None:
    """Return the top card of ``seat``'s library without moving it.

    Convention in Quorune: index 0 of ``player.zones['library']`` is the top
    card (if library stores object_ids); fallback to scanning ``state.cards``.
    """
    lib = _library_zone_list(state, seat)
    cards = getattr(state, "cards", None) or {}
    if lib is not None:
        if not lib:
            return None
        top_id = str(lib[0])
        return _card_by_object_id_or_ref(state, top_id)
    lib_cards = [
        card
        for card in cards.values()
        if str(getattr(card, "zone", "") or "").lower() == "library"
        and _card_owner(card) == seat
    ]
    return lib_cards[0] if lib_cards else None


def _place_revealed_card(state: Any, seat: str, card: Any, placement: str) -> str:
    """Move a revealed top card of ``seat``'s library to 'top' or 'bottom'."""
    norm = "bottom" if str(placement or "top").lower() == "bottom" else "top"
    lib = _library_zone_list(state, seat)
    if lib is None or card is None:
        return norm
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    target_key = oid if oid in lib else (ref if ref in lib else None)
    if target_key is None:
        return norm
    lib.remove(target_key)
    if norm == "bottom":
        lib.append(target_key)
    else:
        lib.insert(0, target_key)
    return norm


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_clash_opponents_for_lash_out(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return legal opponent seats in APNAP order to clash with."""
    state = _resolve_state(host_or_query)
    return _opponents_in_apnap_order(state, controller)


def martyrs_bond_should_trigger(
    host_or_query: Any,
    source_ref_or_id: str,
    dying_card_ref_or_id: str,
    *,
    dying_controller: str | None = None,
    dying_types: frozenset[str] | tuple[str, ...] | None = None,
) -> bool:
    """Return True iff Martyr's Bond should trigger for ``dying_card`` leaving
    the battlefield for a graveyard (CR 603.10a).
    """
    state = _resolve_state(host_or_query)
    source = _card_by_object_id_or_ref(state, source_ref_or_id)
    dying = _card_by_object_id_or_ref(state, dying_card_ref_or_id)
    if source is None or dying is None:
        return False
    src_controller = _card_controller(source)
    eff_controller = dying_controller if dying_controller is not None else _card_controller(dying)
    if eff_controller != src_controller:
        return False
    # Martyr's Bond itself always triggers (it is an enchantment, nonland).
    src_oid = str(getattr(source, "object_id", "") or "")
    dying_oid = str(getattr(dying, "object_id", "") or "")
    src_ref = str(getattr(source, "ref", "") or "")
    dying_ref = str(getattr(dying, "ref", "") or "")
    if (src_oid and src_oid == dying_oid) or (src_ref and src_ref == dying_ref):
        return True
    # Otherwise, must be a nonland permanent controlled by the same player.
    if dying_types is not None:
        types = frozenset(str(t).lower() for t in dying_types if str(t).lower() in _CARD_TYPES)
    else:
        types = _card_types(host_or_query, dying)
    return "land" not in types


def legal_martyrs_bond_sacrifices(
    host_or_query: Any,
    opponent: str,
    shared_types: frozenset[str] | tuple[str, ...] | list[str],
) -> tuple[str, ...]:
    """Return refs of permanents ``opponent`` controls that share at least one
    card type with ``shared_types``.
    """
    state = _resolve_state(host_or_query)
    wanted = frozenset(str(t).lower() for t in shared_types if str(t).lower() in _CARD_TYPES)
    if not wanted:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != opponent:
            continue
        if _card_types(host_or_query, card) & wanted:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LashOutIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    opponent_seat: str = ""
    controller_put_on: str = "top"
    opponent_put_on: str = "top"
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MartyrsBondIntent:
    controller: str
    source_ref: str
    source_object_id: str
    dying_ref: str = ""
    dying_object_id: str = ""
    shared_types: tuple[str, ...] = ()
    opponent_sacrifices: tuple[tuple[str, str], ...] = ()
    turn_sequence: int = 0


P2_B4_58_INTENT_TYPES = (
    LashOutIntent,
    MartyrsBondIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_lash_out(sink: Any, intent: LashOutIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target = _card_by_object_id_or_ref(state, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "reason": "illegal_target",
            "creature_damage": 0,
            "clash_won": False,
            "controller_damage": 0,
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, intent.controller, LASH_OUT_FIZZLED_EVENT, f"{LASH_OUT_NAME} fizzled.", payload)
        return {"status": "fizzled", **payload}

    # Snapshot target creature's controller at resolution (CR 608.2h).
    target_controller = _card_controller(target)

    # Deal 3 damage to target creature.
    prev_damage = int(getattr(target, "marked_damage", 0) or 0)
    setattr(target, "marked_damage", prev_damage + LASH_OUT_DAMAGE)

    # Determine opponent to clash with.
    opponents = _opponents_in_apnap_order(state, intent.controller)
    opponent_seat = intent.opponent_seat if intent.opponent_seat in opponents else (opponents[0] if opponents else "")

    ctrl_card = _top_library_card(state, intent.controller)
    opp_card = _top_library_card(state, opponent_seat) if opponent_seat else None

    ctrl_mv = _mana_value_of_card(sink, ctrl_card) if ctrl_card is not None else None
    opp_mv = _mana_value_of_card(sink, opp_card) if opp_card is not None else None

    # CR 701.29b/d: player wins if their revealed card has strictly greater MV
    # (or if they revealed a card and the opponent could not reveal one).
    if ctrl_mv is not None and opp_mv is None:
        clash_won = True
    elif ctrl_mv is not None and opp_mv is not None:
        clash_won = ctrl_mv > opp_mv
    else:
        clash_won = False

    ctrl_placed = _place_revealed_card(state, intent.controller, ctrl_card, intent.controller_put_on) if ctrl_card is not None else "none"
    opp_placed = _place_revealed_card(state, opponent_seat, opp_card, intent.opponent_put_on) if opp_card is not None else "none"

    controller_damage = 0
    if clash_won and target_controller:
        opp_pstate = (getattr(state, "players", None) or {}).get(target_controller)
        if opp_pstate is not None:
            opp_pstate.life = int(getattr(opp_pstate, "life", 40)) - LASH_OUT_DAMAGE
            controller_damage = LASH_OUT_DAMAGE

    record = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", intent.target_ref)),
        "target_object_id": str(getattr(target, "object_id", "")),
        "target_controller": target_controller,
        "creature_damage": LASH_OUT_DAMAGE,
        "opponent_seat": opponent_seat,
        "controller_revealed_ref": str(getattr(ctrl_card, "ref", "")) if ctrl_card is not None else None,
        "controller_revealed_mv": ctrl_mv,
        "controller_placed": ctrl_placed,
        "opponent_revealed_ref": str(getattr(opp_card, "ref", "")) if opp_card is not None else None,
        "opponent_revealed_mv": opp_mv,
        "opponent_placed": opp_placed,
        "clash_won": clash_won,
        "controller_damage": controller_damage,
        "turn_sequence": turn_seq,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, LASH_OUT_STATS_KEY).append(dict(record))

    summary = (
        f"{LASH_OUT_NAME} dealt {LASH_OUT_DAMAGE} to {getattr(target, 'printed_name', target_controller)}"
        + (f" and {controller_damage} to {target_controller}." if controller_damage else ".")
    )
    _emit_event(sink, intent.controller, LASH_OUT_RESOLVED_EVENT, summary, record)
    return {"status": "resolved", **record}


def _execute_martyrs_bond(sink: Any, intent: MartyrsBondIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    shared_types = tuple(
        sorted({str(t).lower() for t in intent.shared_types if str(t).lower() in _CARD_TYPES})
    )
    if not shared_types and (intent.dying_object_id or intent.dying_ref):
        dying_card = _card_by_object_id_or_ref(state, intent.dying_object_id or intent.dying_ref)
        if dying_card is not None:
            shared_types = tuple(sorted(_card_types(sink, dying_card)))

    choices_map: dict[str, str] = {}
    for seat, ref in intent.opponent_sacrifices:
        if seat and ref:
            choices_map[str(seat)] = str(ref)

    opponents = _opponents_in_apnap_order(state, intent.controller)
    sacrificed_records: list[dict[str, Any]] = []

    for opp in opponents:
        legal = legal_martyrs_bond_sacrifices(sink, opp, shared_types)
        if not legal:
            sacrificed_records.append(
                {
                    "opponent": opp,
                    "sacrificed": False,
                    "ref": None,
                    "reason": "no_matching_permanent",
                }
            )
            continue

        chosen_ref = choices_map.get(opp, "")
        if chosen_ref not in legal:
            chosen_ref = legal[0]
        target = _card_by_ref(state, chosen_ref)
        if target is None:
            sacrificed_records.append(
                {
                    "opponent": opp,
                    "sacrificed": False,
                    "ref": None,
                    "reason": "missing_permanent",
                }
            )
            continue

        oid = str(getattr(target, "object_id", "") or "")
        moved = _move_card(
            sink,
            oid,
            "graveyard",
            controller=_card_owner(target),
            reason="sacrifice",
        )
        sacrificed_records.append(
            {
                "opponent": opp,
                "sacrificed": moved,
                "ref": str(getattr(target, "ref", chosen_ref)),
                "object_id": oid,
                "reason": "sacrificed" if moved else "sacrifice_failed",
            }
        )

    record = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "dying_object_id": intent.dying_object_id,
        "dying_ref": intent.dying_ref,
        "shared_types": list(shared_types),
        "sacrifices": sacrificed_records,
        "turn_sequence": turn_seq,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MARTYRS_BOND_STATS_KEY).append(dict(record))

    summary = f"{MARTYRS_BOND_NAME} forced sacrifices for types: {', '.join(shared_types)}."
    _emit_event(sink, intent.controller, MARTYRS_BOND_RESOLVED_EVENT, summary, record)
    return {"status": "resolved", **record}


def execute_p2_b4_58_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, LashOutIntent):
        return _execute_lash_out(sink, intent)
    if isinstance(intent, MartyrsBondIntent):
        return _execute_martyrs_bond(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_58 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_58_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_58_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or "")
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
            "target_ref",
            "opponent_seat",
            "controller_put_on",
            "opponent_put_on",
            "dying_ref",
            "dying_object_id",
            "shared_types",
            "opponent_sacrifices",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "LASH_OUT_CAPABILITY",
    "LASH_OUT_DAMAGE",
    "LASH_OUT_FIZZLED_EVENT",
    "LASH_OUT_HANDLER_ID",
    "LASH_OUT_NAME",
    "LASH_OUT_OP",
    "LASH_OUT_ORACLE_ID",
    "LASH_OUT_RESOLVED_EVENT",
    "LASH_OUT_STATS_KEY",
    "LASH_OUT_TEMPLATE_ID",
    "LashOutIntent",
    "MARTYRS_BOND_CAPABILITY",
    "MARTYRS_BOND_HANDLER_ID",
    "MARTYRS_BOND_NAME",
    "MARTYRS_BOND_OP",
    "MARTYRS_BOND_ORACLE_ID",
    "MARTYRS_BOND_RESOLVED_EVENT",
    "MARTYRS_BOND_STATS_KEY",
    "MARTYRS_BOND_TEMPLATE_ID",
    "MartyrsBondIntent",
    "P2_B4_58_INTENT_TYPES",
    "P2_B4_58_OPS",
    "P2_B4_58_ORACLE_IDS",
    "bind_p2_b4_58_effect",
    "execute_p2_b4_58_intent",
    "legal_clash_opponents_for_lash_out",
    "legal_martyrs_bond_sacrifices",
    "martyrs_bond_should_trigger",
]
