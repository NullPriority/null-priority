"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-181`` (``p2-b5-01``).

Cards covered:
1. Scattering Stroke (``314a9604-34ec-4529-bd14-7b63be28669f``)
   - ``Counter target spell. Clash with an opponent. If you win, at the
     beginning of your next main phase, you may add an amount of {C} equal
     to that spell's mana value.``

2. Vengeful Rebirth (``522297b1-493a-4c62-a82a-3017c44183e8``)
   - ``Return target card from your graveyard to your hand. If you return a
     nonland card to your hand this way, Vengeful Rebirth deals damage equal
     to that card's mana value to any target.
     Exile Vengeful Rebirth.``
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

SCATTERING_STROKE_ORACLE_ID = "314a9604-34ec-4529-bd14-7b63be28669f"
SCATTERING_STROKE_NAME = "Scattering Stroke"
SCATTERING_STROKE_CAPABILITY = "spell.scattering_stroke.counter_clash_delayed_mana"
SCATTERING_STROKE_TEMPLATE_ID = "p2-b5-01-scattering-stroke-v1"
SCATTERING_STROKE_OP = "p2_b5_01_scattering_stroke"
SCATTERING_STROKE_HANDLER_ID = "choice.p2_b5_01.scattering_stroke.v1"
SCATTERING_STROKE_EVENT = "p2.b5_01.scattering_stroke.resolved"
SCATTERING_STROKE_ANNOTATION = "p2_b5_01_scattering_stroke_rider"
SCATTERING_STROKE_STATS_KEY = "p2_b5_01_scattering_stroke_riders"

SCATTERING_STROKE_MANA_OP = "p2_b5_01_scattering_stroke_mana"
SCATTERING_STROKE_MANA_HANDLER_ID = "choice.p2_b5_01.scattering_stroke_mana.v1"
SCATTERING_STROKE_MANA_EVENT = "p2.b5_01.scattering_stroke.mana_added"

VENGEFUL_REBIRTH_ORACLE_ID = "522297b1-493a-4c62-a82a-3017c44183e8"
VENGEFUL_REBIRTH_NAME = "Vengeful Rebirth"
VENGEFUL_REBIRTH_CAPABILITY = "spell.vengeful_rebirth.regrowth_damage_self_exile"
VENGEFUL_REBIRTH_TEMPLATE_ID = "p2-b5-01-vengeful-rebirth-v1"
VENGEFUL_REBIRTH_OP = "p2_b5_01_vengeful_rebirth"
VENGEFUL_REBIRTH_HANDLER_ID = "choice.p2_b5_01.vengeful_rebirth.v1"
VENGEFUL_REBIRTH_EVENT = "p2.b5_01.vengeful_rebirth.resolved"

P2_B5_01_ORACLE_IDS: dict[str, str] = {
    SCATTERING_STROKE_NAME: SCATTERING_STROKE_ORACLE_ID,
    VENGEFUL_REBIRTH_NAME: VENGEFUL_REBIRTH_ORACLE_ID,
}

P2_B5_01_OPS: frozenset[str] = frozenset(
    {
        SCATTERING_STROKE_OP,
        SCATTERING_STROKE_MANA_OP,
        VENGEFUL_REBIRTH_OP,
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


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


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


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in types for t in ("creature", "planeswalker", "battle")):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and (
        annotations.get("is_creature") is True
        or annotations.get("is_planeswalker") is True
        or annotations.get("is_battle") is True
    ):
        return True
    return False


def _card_mana_value(host_or_query: Any, card: Any | None) -> int:
    if card is None:
        return 0
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return max(0, int(mv))
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_mv = annotations.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return max(0, int(ann_mv))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return max(0, int(rec_mv))
    return 0


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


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


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest = destination.lower()
    owner_seat = _card_owner(card)
    target_ctrl = controller if controller is not None else owner_seat
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if dest == "battlefield":
            kwargs["controller"] = target_ctrl
        elif dest == "exile" and exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        owner.move_card(object_id, dest, **kwargs)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    players = getattr(state, "players", None) or {}
    pstate_owner = players.get(owner_seat)
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    dst_player = players.get(target_ctrl) if dest == "battlefield" else pstate_owner
    if dst_player is not None:
        zones = getattr(dst_player, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get(dest)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = dest
    if dest == "battlefield":
        card.controller = target_ctrl
        card.tapped = False
    return True


def _library_list(state: Any, seat: str) -> list[str]:
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return []


def _reveal_and_place_top_card(
    host_or_query: Any,
    seat: str,
    placement: str,
) -> tuple[str | None, int | None, str]:
    """Reveal the top card of ``seat``'s library and place it on top or bottom.

    Library convention: index ``0`` is the top of the library (consistent with
    ``pop(0)`` / ``insert(0, ...)`` / ``append(...)``).
    Returns ``(card_ref, mana_value, placement_taken)``.
    """
    state = _resolve_state(host_or_query)
    lib = _library_list(state, seat)
    if not lib:
        return None, None, "empty"
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    card_ref = str(getattr(card, "ref", "") or top_id) if card is not None else top_id
    mv = _card_mana_value(host_or_query, card)
    norm_place = "bottom" if str(placement).lower() == "bottom" else "top"
    if norm_place == "bottom" and len(lib) > 1:
        moved = lib.pop(0)
        lib.append(moved)
    return card_ref, mv, norm_place


def _find_stack_item(state: Any, identifier: str) -> tuple[int, Any] | tuple[None, None]:
    if not identifier:
        return None, None
    stack = getattr(state, "stack", None) or []
    for idx, item in enumerate(stack):
        if str(getattr(item, "stack_id", "") or "") == identifier:
            return idx, item
        if str(getattr(item, "ref", "") or "") == identifier:
            return idx, item
        if str(getattr(item, "card_object_id", "") or "") == identifier:
            return idx, item
    return None, None


def _is_spell_stack_item(item: Any) -> bool:
    kind = str(getattr(item, "kind", "") or "").lower()
    if kind in ("trigger", "triggered", "triggered_ability", "activated", "activated_ability", "ability"):
        return False
    return True


def _stack_item_mana_value(host_or_query: Any, item: Any) -> int:
    state = _resolve_state(host_or_query)
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        ctx_mv = item_ctx.get("mana_value")
        if isinstance(ctx_mv, (int, float)) and not isinstance(ctx_mv, bool):
            return max(0, int(ctx_mv))
    card_oid = str(
        getattr(item, "card_object_id", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    if card_oid:
        card = _card_by_object_id_or_ref(state, card_oid)
        if card is not None:
            return _card_mana_value(host_or_query, card)
    return 0


def _counter_spell_item(sink: Any, identifier: str) -> dict[str, Any]:
    """Counter a spell on the stack and move its card (if any) to owner's graveyard."""
    state = _resolve_state(sink)
    idx, item = _find_stack_item(state, identifier)
    if item is None or not _is_spell_stack_item(item):
        return {
            "countered": False,
            "target_stack_id": identifier or None,
            "mana_value": 0,
            "reason": "illegal_or_missing_spell",
        }
    mv = _stack_item_mana_value(sink, item)
    stack = getattr(state, "stack", None)
    if isinstance(stack, list) and idx is not None:
        stack.pop(idx)
    card_oid = str(getattr(item, "card_object_id", "") or "")
    moved_card_ref: str | None = None
    if card_oid:
        card = _card_by_object_id_or_ref(state, card_oid)
        if card is not None:
            moved_card_ref = str(getattr(card, "ref", "") or "")
            _move_card_to_zone(sink, card, "graveyard")
    return {
        "countered": True,
        "target_stack_id": str(getattr(item, "stack_id", "") or getattr(item, "ref", "") or identifier),
        "card_ref": moved_card_ref,
        "mana_value": mv,
    }


def _add_colorless_mana(state: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        pool = {}
        setattr(pstate, "mana_pool", pool)
    pool["C"] = int(pool.get("C", 0) or 0) + amount
    return amount


def _deal_damage_to_target(
    sink: Any,
    source_ref: str,
    target_ref: str,
    amount: int,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if amount <= 0:
        return {"dealt": False, "damage": 0, "target_ref": target_ref, "reason": "zero_damage"}
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        pstate = players[target_ref]
        current_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = current_life - amount
        return {
            "dealt": True,
            "target_kind": "player",
            "target_ref": target_ref,
            "damage": amount,
            "life_after": pstate.life,
            "source_ref": source_ref,
        }
    card = _card_by_object_id_or_ref(state, target_ref)
    if card is None or not _on_battlefield(card) or not _is_damageable_permanent(sink, card):
        return {
            "dealt": False,
            "damage": 0,
            "target_ref": target_ref,
            "reason": "illegal_or_missing_damage_target",
        }
    tl = _card_type_line(sink, card)
    types = type_parts(tl)[0] if tl else set()
    annotations = getattr(card, "annotations", None)
    is_pw = "planeswalker" in types or (
        isinstance(annotations, Mapping) and annotations.get("is_planeswalker") is True
    )
    if is_pw:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(card, "counters", counters)
        before = int(counters.get("loyalty", 0) or 0)
        counters["loyalty"] = max(0, before - amount)
        return {
            "dealt": True,
            "target_kind": "planeswalker",
            "target_ref": str(card.ref),
            "damage": amount,
            "loyalty_after": counters["loyalty"],
            "source_ref": source_ref,
        }
    marked = int(getattr(card, "marked_damage", 0) or 0)
    card.marked_damage = marked + amount
    return {
        "dealt": True,
        "target_kind": "permanent",
        "target_ref": str(card.ref),
        "damage": amount,
        "marked_damage_after": card.marked_damage,
        "source_ref": source_ref,
    }


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_spells_on_stack(host_or_query: Any, *, exclude_ref: str = "") -> tuple[str, ...]:
    """Return stack_ids (or refs) of legal spell targets currently on the stack."""
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    result: list[str] = []
    for item in stack:
        if not _is_spell_stack_item(item):
            continue
        sid = str(getattr(item, "stack_id", "") or getattr(item, "ref", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if exclude_ref and (sid == exclude_ref or ref == exclude_ref):
            continue
        if sid and sid not in result:
            result.append(sid)
    return tuple(result)


def legal_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return seats of active opponents of ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opponents: list[str] = []
    for seat, pstate in players.items():
        if seat == actor:
            continue
        if getattr(pstate, "in_game", True):
            opponents.append(str(seat))
    return tuple(opponents)


def legal_graveyard_cards_for_controller(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of all cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs/seats of all legal 'any target' recipients (players and damageable permanents)."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if getattr(pstate, "in_game", True):
            targets.append(str(seat))
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_damageable_permanent(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


def check_scattering_stroke_main_phase_triggers(
    host_or_query: Any,
    active_seat: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Find and mark unfired Scattering Stroke delayed mana triggers for
    ``active_seat`` at the beginning of their next main phase (CR 400.7, CR 603.7),
    ordered in APNAP order.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    seat_order = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())

    fired_effects: list[dict[str, Any]] = []
    for seat in seat_order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(SCATTERING_STROKE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if entry.get("triggered"):
                continue
            if str(entry.get("controller") or seat) != active_seat:
                continue
            entry["triggered"] = True
            fired_effects.append(
                {
                    "op": SCATTERING_STROKE_MANA_OP,
                    "p2_b5_01_version": 1,
                    "_actor": active_seat,
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "amount": int(entry.get("mana_amount", 0) or 0),
                    "turn_sequence": seq,
                }
            )
    return tuple(fired_effects)


def cleanup_scattering_stroke_riders(
    host_or_query: Any,
    *,
    seat: str | None = None,
) -> int:
    """Remove triggered Scattering Stroke delayed-trigger riders."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for p_seat, pstate in players.items():
        if seat is not None and p_seat != seat:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(SCATTERING_STROKE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping) or entry.get("triggered"):
                removed += 1
            else:
                kept.append(dict(entry))
        stats[SCATTERING_STROKE_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeIntent:
    actor: str
    source_ref: str
    target_stack_id: str | None
    opponent_seat: str | None
    actor_placement: str
    opponent_placement: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ScatteringStrokeManaIntent:
    actor: str
    source_ref: str
    amount: int
    add_mana: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class VengefulRebirthIntent:
    actor: str
    source_ref: str
    graveyard_card_ref: str | None
    damage_target_ref: str | None
    turn_sequence: int


P2_B5_01_INTENT_TYPES = (
    ScatteringStrokeIntent,
    ScatteringStrokeManaIntent,
    VengefulRebirthIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_01_OPS:
        return None
    if raw_effect.get("p2_b5_01_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_01_version for {op}")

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
        if op == SCATTERING_STROKE_OP:
            for key in ("target_stack_id", "opponent_seat", "actor_placement", "opponent_placement"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key])
        elif op == SCATTERING_STROKE_MANA_OP:
            if "amount" not in bound and item_ctx.get("amount") is not None:
                bound["amount"] = int(item_ctx["amount"])
            if "add_mana" not in bound and item_ctx.get("add_mana") is not None:
                bound["add_mana"] = bool(item_ctx["add_mana"])
        elif op == VENGEFUL_REBIRTH_OP:
            for key in ("graveyard_card_ref", "damage_target_ref"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key])

    targets = getattr(item, "targets", None)
    if targets:
        if op == SCATTERING_STROKE_OP and "target_stack_id" not in bound and isinstance(targets[0], str):
            bound["target_stack_id"] = targets[0]
        elif op == VENGEFUL_REBIRTH_OP:
            if "graveyard_card_ref" not in bound and len(targets) >= 1 and isinstance(targets[0], str):
                bound["graveyard_card_ref"] = targets[0]
            if "damage_target_ref" not in bound and len(targets) >= 2 and isinstance(targets[1], str):
                bound["damage_target_ref"] = targets[1]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_scattering_stroke(
    sink: Any,
    intent: ScatteringStrokeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    counter_info: dict[str, Any]
    if intent.target_stack_id:
        counter_info = _counter_spell_item(sink, intent.target_stack_id)
    else:
        counter_info = {
            "countered": False,
            "target_stack_id": None,
            "mana_value": 0,
            "reason": "no_legal_spell_target",
        }
    countered_mv = int(counter_info.get("mana_value", 0) or 0)

    opponent = intent.opponent_seat
    if not opponent:
        opps = legal_opponents(sink, actor)
        opponent = opps[0] if opps else None

    actor_card_ref: str | None = None
    actor_mv: int | None = None
    actor_place = "none"
    opp_card_ref: str | None = None
    opp_mv: int | None = None
    opp_place = "none"
    clash_won = False

    if opponent:
        actor_card_ref, actor_mv, actor_place = _reveal_and_place_top_card(
            sink, actor, intent.actor_placement
        )
        opp_card_ref, opp_mv, opp_place = _reveal_and_place_top_card(
            sink, opponent, intent.opponent_placement
        )
        if actor_mv is not None and opp_mv is not None:
            clash_won = actor_mv > opp_mv
        elif actor_mv is not None and opp_mv is None:
            # CR 701.23d: controller revealed a card while opponent could not.
            clash_won = True

    rider_armed = False
    if clash_won:
        rider = {
            "kind": SCATTERING_STROKE_ANNOTATION,
            "source_ref": intent.source_ref,
            "controller": actor,
            "mana_amount": countered_mv,
            "expires": "next_main_phase",
            "triggered": False,
            "turn_sequence": intent.turn_sequence,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, SCATTERING_STROKE_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(dict(rider))
        rider_armed = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "countered": bool(counter_info.get("countered")),
        "target_stack_id": counter_info.get("target_stack_id"),
        "countered_card_ref": counter_info.get("card_ref"),
        "countered_mana_value": countered_mv,
        "opponent_seat": opponent,
        "actor_revealed_ref": actor_card_ref,
        "actor_revealed_mv": actor_mv,
        "actor_placement": actor_place,
        "opponent_revealed_ref": opp_card_ref,
        "opponent_revealed_mv": opp_mv,
        "opponent_placement": opp_place,
        "clash_won": clash_won,
        "delayed_mana_armed": rider_armed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCATTERING_STROKE_EVENT,
        (
            f"{SCATTERING_STROKE_NAME}: countered={details['countered']} (mv={countered_mv}), "
            f"clash_won={clash_won}, armed={rider_armed}"
        ),
        details,
    )
    return actor, details


def _execute_scattering_stroke_mana(
    sink: Any,
    intent: ScatteringStrokeManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    added = 0
    if intent.add_mana and intent.amount > 0:
        added = _add_colorless_mana(state, actor, intent.amount)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "amount_offered": intent.amount,
        "add_mana": intent.add_mana,
        "mana_added": added,
        "mana_symbol": "C",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        SCATTERING_STROKE_MANA_EVENT,
        f"{SCATTERING_STROKE_NAME}: added {added} {{C}} (accepted={intent.add_mana})",
        details,
    )
    return actor, details


def _execute_vengeful_rebirth(
    sink: Any,
    intent: VengefulRebirthIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    returned = False
    is_nonland = False
    returned_mv = 0
    returned_ref: str | None = None
    damage_info: dict[str, Any] = {"dealt": False, "damage": 0}

    if intent.graveyard_card_ref:
        gy_card = _card_by_ref(sink, intent.graveyard_card_ref)
        if gy_card is not None and _in_graveyard(gy_card) and _card_owner(gy_card) == actor:
            returned_mv = _card_mana_value(sink, gy_card)
            is_nonland = not _is_land_card(sink, gy_card)
            returned_ref = str(getattr(gy_card, "ref", "") or "")
            returned = _move_card_to_zone(sink, gy_card, "hand")

    if returned and is_nonland and intent.damage_target_ref:
        damage_info = _deal_damage_to_target(
            sink,
            intent.source_ref,
            intent.damage_target_ref,
            returned_mv,
        )

    exiled_self = False
    if intent.source_ref:
        src_card = _card_by_ref(state, intent.source_ref)
        if src_card is not None:
            exiled_self = _move_card_to_zone(
                sink,
                src_card,
                "exile",
                exiling_controller=actor,
            )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "returned": returned,
        "returned_card_ref": returned_ref,
        "returned_is_nonland": is_nonland,
        "returned_mana_value": returned_mv,
        "damage_dealt": bool(damage_info.get("dealt")),
        "damage_amount": int(damage_info.get("damage", 0) or 0),
        "damage_target_ref": damage_info.get("target_ref", intent.damage_target_ref),
        "damage_target_kind": damage_info.get("target_kind"),
        "exiled_self": exiled_self,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VENGEFUL_REBIRTH_EVENT,
        (
            f"{VENGEFUL_REBIRTH_NAME}: returned={returned_ref} (nonland={is_nonland}, mv={returned_mv}), "
            f"damage={details['damage_amount']} to {details['damage_target_ref']}, exiled_self={exiled_self}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_01_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScatteringStrokeIntent):
        return _execute_scattering_stroke(sink, intent)
    if isinstance(intent, ScatteringStrokeManaIntent):
        return _execute_scattering_stroke_mana(sink, intent)
    if isinstance(intent, VengefulRebirthIntent):
        return _execute_vengeful_rebirth(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_01 intent: {type(intent).__name__}")
