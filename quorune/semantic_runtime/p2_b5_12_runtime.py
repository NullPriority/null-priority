"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-192`` (``p2-b5-12``).

Cards covered:
1. Gnashing of Teeth (``188a3f61-3f7c-450d-8ee7-e12ad13b86c6``)
   - ``Choose one —``
     ``• Target creature gets -5/-5 until end of turn. If that creature would die this turn, exile it instead.``
     ``• Creatures target player controls get -1/-1 until end of turn.``

2. Thranduil's Decree (``d7cba934-02ad-4677-bb4d-50808b01b4f9``)
   - ``Counter target spell. If a permanent spell is countered this way, exile it
     instead of putting it into its owner's graveyard. You may cast that card
     without paying its mana cost for as long as it remains exiled.``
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

GNASHING_ORACLE_ID = "188a3f61-3f7c-450d-8ee7-e12ad13b86c6"
GNASHING_NAME = "Gnashing of Teeth"
GNASHING_CAPABILITY = "spell.gnashing_of_teeth.modal_minus_five_exile_or_wipe_one"
GNASHING_TEMPLATE_ID = "p2-b5-12-gnashing-of-teeth-v1"
GNASHING_OP = "p2_b5_12_gnashing_of_teeth"
GNASHING_HANDLER_ID = "choice.p2_b5_12.gnashing_of_teeth.v1"
GNASHING_EVENT = "p2.b5_12.gnashing_of_teeth.resolved"
GNASHING_REPLACE_EVENT = "p2.b5_12.gnashing_of_teeth.die_exiled"
GNASHING_DIE_EXILE_STATS_KEY = "p2_b5_12_gnashing_die_exile_riders"
GNASHING_PT_STATS_KEY = "p2_b5_12_gnashing_pt_modifiers"
GNASHING_ANNOTATION = "p2_b5_12_gnashing_of_teeth"

GNASHING_MODE_MINUS_FIVE = "minus_five_exile"
GNASHING_MODE_MINUS_ONE_PLAYER = "minus_one_player"
GNASHING_MODES: tuple[str, ...] = (
    GNASHING_MODE_MINUS_FIVE,
    GNASHING_MODE_MINUS_ONE_PLAYER,
)

THRANDUIL_ORACLE_ID = "d7cba934-02ad-4677-bb4d-50808b01b4f9"
THRANDUIL_NAME = "Thranduil's Decree"
THRANDUIL_CAPABILITY = "spell.thranduils_decree.counter_permanent_exile_cast_free"
THRANDUIL_TEMPLATE_ID = "p2-b5-12-thranduils-decree-v1"
THRANDUIL_OP = "p2_b5_12_thranduils_decree"
THRANDUIL_HANDLER_ID = "choice.p2_b5_12.thranduils_decree.v1"
THRANDUIL_EVENT = "p2.b5_12.thranduils_decree.resolved"
THRANDUIL_CONSUME_EVENT = "p2.b5_12.thranduils_decree.permission_consumed"
THRANDUIL_STATS_KEY = "p2_b5_12_thranduils_decree_permissions"
THRANDUIL_ANNOTATION = "p2_b5_12_thranduils_decree"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"creature", "artifact", "enchantment", "planeswalker", "battle", "land"}
)

P2_B5_12_ORACLE_IDS: dict[str, str] = {
    GNASHING_NAME: GNASHING_ORACLE_ID,
    THRANDUIL_NAME: THRANDUIL_ORACLE_ID,
}

P2_B5_12_OPS: frozenset[str] = frozenset(
    {
        GNASHING_OP,
        THRANDUIL_OP,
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


def _in_exile(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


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
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_gnashing(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from black/sorceries."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if (
        "protection from black" in kws
        or "protection from sorceries" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"black", "b", "sorcery", "sorceries", "everything"}:
                return False
    return True


def _is_player_targetable_by_gnashing(
    host_or_query: Any,
    seat: str,
    actor: str,
) -> bool:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return False
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"black", "b", "sorcery", "sorceries", "everything"}:
                return False
    return True


def _active_players(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(turn_order, actor if actor in turn_order else turn_order[0])
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is None or not bool(getattr(pstate, "in_game", True)):
            continue
        result.append(seat)
    return tuple(result)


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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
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
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", len(events) + 1) or (len(events) + 1)),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_safely(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    if dest.lower() == "exile" and exiling_controller is not None:
        owner = getattr(sink, "zone_transition_owner", None)
        if owner is None:
            try:
                from ..zone_transitions import ZoneTransitionOwner

                engine = getattr(sink, "engine", None)
                if engine is not None and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(engine)
                    except Exception:
                        owner = None
                elif hasattr(sink, "state") and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(sink)
                    except Exception:
                        owner = None
            except Exception:
                owner = None
        if owner is not None and callable(getattr(owner, "move_card", None)):
            try:
                owner.move_card(
                    object_id,
                    dest,
                    exiling_controller=exiling_controller,
                )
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
    if engine is not None and callable(getattr(engine, "move_card", None)):
        try:
            if controller is not None:
                engine.move_card(object_id, dest, controller=controller)
            else:
                engine.move_card(object_id, dest)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    # Fallback zone list manipulation for lightweight state tests
    players = getattr(state, "players", None) or {}
    card_owner = _card_owner(card)
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            old_list = zones.get(prev_zone)
            if isinstance(old_list, list) and object_id in old_list:
                old_list.remove(object_id)
            dest_list = zones.get(dest.lower())
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    card.zone = dest.lower()
    if controller is not None:
        card.controller = controller
    return True


def _apply_temp_pt_mod(
    card: Any,
    power_delta: int,
    toughness_delta: int,
    source_tag: str,
    turn_seq: int,
) -> dict[str, Any]:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": source_tag,
        "turn_sequence": turn_seq,
    }
    mods.append(entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + int(power_delta)
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + int(toughness_delta)
    return entry


def _remove_temp_pt_mods_by_tag(card: Any, source_tag: str) -> int:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        return 0
    removed = [
        m for m in mods if isinstance(m, Mapping) and m.get("source_tag") == source_tag
    ]
    if not removed:
        return 0
    remaining = [
        m for m in mods if not (isinstance(m, Mapping) and m.get("source_tag") == source_tag)
    ]
    anns["pt_modifiers"] = remaining
    for m in removed:
        anns["power_mod"] = int(anns.get("power_mod", 0) or 0) - int(m.get("power_delta", 0) or 0)
        anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) - int(m.get("toughness_delta", 0) or 0)
    return len(removed)


def _normalize_gnashing_mode(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, int) and not isinstance(raw, bool):
        if raw == 0:
            return GNASHING_MODE_MINUS_FIVE
        if raw == 1:
            return GNASHING_MODE_MINUS_ONE_PLAYER
        return ""
    text = str(raw).strip().lower()
    if text in ("0", GNASHING_MODE_MINUS_FIVE, "minus_five", "-5/-5", "mode_0"):
        return GNASHING_MODE_MINUS_FIVE
    if text in ("1", GNASHING_MODE_MINUS_ONE_PLAYER, "minus_one", "-1/-1", "mode_1"):
        return GNASHING_MODE_MINUS_ONE_PLAYER
    return ""


def _stack_item_is_spell(item: Any) -> bool:
    kind = str(getattr(item, "kind", "") or "").strip().lower()
    if not kind:
        return True
    if "trigger" in kind or "activated" in kind or "ability" in kind:
        return False
    return True


def _stack_item_card(host_or_query: Any, item: Any) -> Any | None:
    card_oid = str(
        getattr(item, "card_object_id", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    if card_oid:
        card = _card_by_object_id_or_ref(host_or_query, card_oid)
        if card is not None:
            return card
    item_ref = str(getattr(item, "ref", "") or "")
    if item_ref:
        return _card_by_ref(host_or_query, item_ref)
    return None


def _stack_item_is_permanent_spell(host_or_query: Any, item: Any) -> bool:
    card = _stack_item_card(host_or_query, item)
    tl = ""
    if card is not None:
        tl = _card_type_line(host_or_query, card)
    if not tl:
        tl = str(getattr(item, "type_line", "") or "")
    if not tl:
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            tl = str(ctx.get("type_line") or "")
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if types & {"instant", "sorcery"} and not (types & PERMANENT_TYPES):
            return False
        if types & PERMANENT_TYPES:
            return True
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            if ann.get("is_permanent") is True:
                return True
            if ann.get("is_permanent") is False:
                return False
    return False


def _stack_item_cant_be_countered(host_or_query: Any, item: Any) -> bool:
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered") is True:
        return True
    if getattr(item, "cant_be_countered", False) is True:
        return True
    card = _stack_item_card(host_or_query, item)
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and ann.get("cant_be_countered") is True:
            return True
        kws = _card_keywords(host_or_query, card)
        if "can't be countered" in kws or "cant_be_countered" in kws:
            return True
    return False


def _find_stack_item(
    host_or_query: Any,
    identifier: str,
) -> tuple[int, Any] | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    for idx, item in enumerate(stack):
        stack_id = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if identifier == stack_id or identifier == ref:
            return idx, item
    return None


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_gnashing_creature_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield targetable by Gnashing of Teeth."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_gnashing(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_gnashing_player_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return active player seats targetable by Gnashing of Teeth mode 1."""
    return tuple(
        seat
        for seat in _active_players(host_or_query, actor)
        if _is_player_targetable_by_gnashing(host_or_query, seat, actor)
    )


def legal_thranduils_decree_targets(
    host_or_query: Any,
    actor: str,
    *,
    exclude_stack_id: str | None = None,
    exclude_ref: str | None = None,
) -> tuple[str, ...]:
    """Return identifiers (preferring ``ref``, falling back to ``stack_id``) of
    spells currently on the stack that Thranduil's Decree can target."""
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    targets: list[str] = []
    for item in stack:
        if not _stack_item_is_spell(item):
            continue
        sid = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if exclude_stack_id and sid and sid == exclude_stack_id:
            continue
        if exclude_ref and ref and ref == exclude_ref:
            continue
        ident = ref or sid
        if ident:
            targets.append(ident)
    return tuple(targets)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GnashingOfTheTeethIntent:
    actor: str
    source_ref: str = ""
    mode: str = ""
    target_ref: str = ""
    target_player: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class ThranduilsDecreeIntent:
    actor: str
    source_ref: str = ""
    source_stack_id: str = ""
    target_stack_ref: str = ""
    turn_sequence: int = 0


P2_B5_12_INTENT_TYPES = (
    GnashingOfTheTeethIntent,
    ThranduilsDecreeIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_12_OPS:
        return None
    if raw_effect.get("p2_b5_12_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_12_version for {op}")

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
    if op == GNASHING_OP:
        if isinstance(item_ctx, Mapping):
            if "mode" not in bound and item_ctx.get("mode") is not None:
                bound["mode"] = _normalize_gnashing_mode(item_ctx["mode"])
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = str(item_ctx["target_ref"] or "")
            if "target_player" not in bound and item_ctx.get("target_player") is not None:
                bound["target_player"] = str(item_ctx["target_player"] or "")
    elif op == THRANDUIL_OP:
        bound["_source_stack_id"] = str(
            bound.get("_source_stack_id")
            or getattr(item, "stack_id", "")
            or ""
        )
        if isinstance(item_ctx, Mapping):
            if "target_stack_ref" not in bound and item_ctx.get("target_stack_ref") is not None:
                bound["target_stack_ref"] = str(item_ctx["target_stack_ref"] or "")
            elif "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_stack_ref"] = str(item_ctx["target_ref"] or "")
            elif "target_stack_id" not in bound and item_ctx.get("target_stack_id") is not None:
                bound["target_stack_ref"] = str(item_ctx["target_stack_id"] or "")

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers — Gnashing of Teeth
# ---------------------------------------------------------------------------

def _execute_gnashing_of_teeth(
    sink: Any,
    intent: GnashingOfTheTeethIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    mode = _normalize_gnashing_mode(intent.mode)

    if mode == GNASHING_MODE_MINUS_FIVE:
        target_ref = intent.target_ref
        if not target_ref:
            details = {
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "controller": actor,
                "mode": mode,
                "resolved": False,
                "reason": "no_target",
                "turn_sequence": turn_seq,
            }
            _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} mode 0 had no target", details)
            return GNASHING_EVENT, details

        card = _card_by_ref(sink, target_ref)
        if card is None or not _on_battlefield(card):
            details = {
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "controller": actor,
                "mode": mode,
                "target_ref": target_ref,
                "resolved": False,
                "reason": "not_on_battlefield",
                "turn_sequence": turn_seq,
            }
            _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} fizzled (not on battlefield)", details)
            return GNASHING_EVENT, details

        if not _is_creature(sink, card):
            details = {
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "controller": actor,
                "mode": mode,
                "target_ref": target_ref,
                "resolved": False,
                "reason": "not_a_creature",
                "turn_sequence": turn_seq,
            }
            _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} fizzled (not a creature)", details)
            return GNASHING_EVENT, details

        if not _is_targetable_by_gnashing(sink, card, actor):
            details = {
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "controller": actor,
                "mode": mode,
                "target_ref": target_ref,
                "resolved": False,
                "reason": "no_longer_targetable",
                "turn_sequence": turn_seq,
            }
            _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} fizzled (not targetable)", details)
            return GNASHING_EVENT, details

        target_oid = str(getattr(card, "object_id", "") or "")
        source_tag = f"{GNASHING_ANNOTATION}:m0:{source_oid or intent.source_ref}:{target_oid}:{turn_seq}"
        _apply_temp_pt_mod(card, -5, -5, source_tag, turn_seq)

        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "target_object_id": target_oid,
            "target_ref": str(card.ref),
            "controller": actor,
            "source_tag": source_tag,
            "turn_sequence": turn_seq,
            "replacement": "die_exile_instead",
            "active": True,
            "replaced": False,
            "ended_reason": None,
        }
        pt_record = {
            "source_object_id": source_oid,
            "target_object_id": target_oid,
            "target_ref": str(card.ref),
            "power_delta": -5,
            "toughness_delta": -5,
            "source_tag": source_tag,
            "turn_sequence": turn_seq,
            "active": True,
        }
        if actor_pstate is not None:
            _ensure_stats_list(actor_pstate, GNASHING_DIE_EXILE_STATS_KEY).append(rider)
            _ensure_stats_list(actor_pstate, GNASHING_PT_STATS_KEY).append(pt_record)
        card_anns = _ensure_card_annotations_dict(card)
        card_anns["die_exile_instead"] = True
        card_anns["die_exile_turn_sequence"] = turn_seq
        _ensure_annotations_list(state).append(
            {"kind": GNASHING_ANNOTATION, "mode": mode, **rider}
        )

        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "mode": mode,
            "target_ref": str(card.ref),
            "target_object_id": target_oid,
            "power_delta": -5,
            "toughness_delta": -5,
            "die_exile_installed": True,
            "resolved": True,
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            GNASHING_EVENT,
            f"{GNASHING_NAME} gave {card.ref} -5/-5 and exile-if-dies until end of turn",
            details,
        )
        return GNASHING_EVENT, details

    if mode == GNASHING_MODE_MINUS_ONE_PLAYER:
        target_player = intent.target_player
        if not target_player or not _is_player_targetable_by_gnashing(sink, target_player, actor):
            details = {
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "controller": actor,
                "mode": mode,
                "target_player": target_player,
                "resolved": False,
                "reason": "illegal_target_player",
                "turn_sequence": turn_seq,
            }
            _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} mode 1 fizzled (illegal player)", details)
            return GNASHING_EVENT, details

        cards = getattr(state, "cards", None) or {}
        affected_refs: list[str] = []
        affected_oids: list[str] = []
        for oid in sorted(cards.keys()):
            card = cards[oid]
            if not _on_battlefield(card):
                continue
            if _card_controller(card) != target_player:
                continue
            if not _is_creature(sink, card):
                continue
            source_tag = f"{GNASHING_ANNOTATION}:m1:{source_oid or intent.source_ref}:{oid}:{turn_seq}"
            _apply_temp_pt_mod(card, -1, -1, source_tag, turn_seq)
            if actor_pstate is not None:
                _ensure_stats_list(actor_pstate, GNASHING_PT_STATS_KEY).append(
                    {
                        "source_object_id": source_oid,
                        "target_object_id": str(oid),
                        "target_ref": str(card.ref),
                        "power_delta": -1,
                        "toughness_delta": -1,
                        "source_tag": source_tag,
                        "turn_sequence": turn_seq,
                        "active": True,
                    }
                )
            affected_refs.append(str(card.ref))
            affected_oids.append(str(oid))

        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "mode": mode,
            "target_player": target_player,
            "affected_refs": tuple(affected_refs),
            "affected_object_ids": tuple(affected_oids),
            "power_delta": -1,
            "toughness_delta": -1,
            "die_exile_installed": False,
            "resolved": True,
            "turn_sequence": turn_seq,
        }
        _ensure_annotations_list(state).append(
            {
                "kind": GNASHING_ANNOTATION,
                "mode": mode,
                "target_player": target_player,
                "affected_object_ids": list(affected_oids),
                "turn_sequence": turn_seq,
            }
        )
        _log_event(
            sink,
            actor,
            GNASHING_EVENT,
            f"{GNASHING_NAME} gave {len(affected_refs)} creature(s) controlled by {target_player} -1/-1 until end of turn",
            details,
        )
        return GNASHING_EVENT, details

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "mode": intent.mode,
        "resolved": False,
        "reason": "invalid_mode",
        "turn_sequence": turn_seq,
    }
    _log_event(sink, actor, GNASHING_EVENT, f"{GNASHING_NAME} had invalid mode", details)
    return GNASHING_EVENT, details


def apply_gnashing_die_replacement(
    sink: Any,
    target_ref_or_oid: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """If ``target_ref_or_oid`` has an active Gnashing of Teeth die-to-exile
    replacement rider for the current turn, exile it instead of letting it go
    to the graveyard (CR 614.1a / 400.7)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_object_id_or_ref(sink, target_ref_or_oid)
    if card is None:
        return None
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    eff_turn = turn_sequence if turn_sequence is not None else _current_turn_sequence(sink)

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(GNASHING_DIE_EXILE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if str(rider.get("target_object_id") or "") != target_oid:
                continue
            if rider.get("turn_sequence") != eff_turn:
                continue
            exiling_ctrl = str(rider.get("controller") or seat)
            _move_card_safely(
                sink,
                target_oid,
                "exile",
                exiling_controller=exiling_ctrl,
                reason="gnashing_of_teeth_die_replacement",
            )
            rider["active"] = False
            rider["replaced"] = True
            rider["ended_reason"] = "exiled_instead_of_dying"
            details = {
                "target_object_id": target_oid,
                "target_ref": target_ref,
                "exiling_controller": exiling_ctrl,
                "replaced": True,
                "destination": "exile",
                "turn_sequence": eff_turn,
            }
            _log_event(
                sink,
                exiling_ctrl,
                GNASHING_REPLACE_EVENT,
                f"{GNASHING_NAME} exiled {target_ref} instead of dying",
                details,
            )
            return details
    return None


def expire_gnashing_of_teeth_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> dict[str, int]:
    """Expire Gnashing of Teeth Layer 7c P/T modifiers and die-to-exile riders
    at cleanup (CR 514.2)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pt_expired = 0
    riders_expired = 0

    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        pt_list = stats.get(GNASHING_PT_STATS_KEY)
        if isinstance(pt_list, list):
            for rec in pt_list:
                if not isinstance(rec, dict) or not rec.get("active", False):
                    continue
                if turn_sequence is not None and rec.get("turn_sequence") != turn_sequence:
                    continue
                card = _card_by_object_id_or_ref(sink, str(rec.get("target_object_id") or ""))
                if card is not None:
                    _remove_temp_pt_mods_by_tag(card, str(rec.get("source_tag") or ""))
                rec["active"] = False
                pt_expired += 1
        riders = stats.get(GNASHING_DIE_EXILE_STATS_KEY)
        if isinstance(riders, list):
            for rider in riders:
                if not isinstance(rider, dict) or not rider.get("active", False):
                    continue
                if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                    continue
                card = _card_by_object_id_or_ref(sink, str(rider.get("target_object_id") or ""))
                if card is not None:
                    anns = _ensure_card_annotations_dict(card)
                    if anns.get("die_exile_turn_sequence") == rider.get("turn_sequence"):
                        anns.pop("die_exile_instead", None)
                        anns.pop("die_exile_turn_sequence", None)
                rider["active"] = False
                rider["ended_reason"] = "cleanup"
                riders_expired += 1

    return {"pt_expired": pt_expired, "riders_expired": riders_expired}


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers — Thranduil's Decree
# ---------------------------------------------------------------------------

def _execute_thranduils_decree(
    sink: Any,
    intent: ThranduilsDecreeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ident = intent.target_stack_ref
    if not target_ident:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "countered": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, THRANDUIL_EVENT, f"{THRANDUIL_NAME} had no target", details)
        return THRANDUIL_EVENT, details

    found = _find_stack_item(sink, target_ident)
    if found is None:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_stack_ref": target_ident,
            "resolved": False,
            "countered": False,
            "reason": "target_not_on_stack",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, THRANDUIL_EVENT, f"{THRANDUIL_NAME} fizzled (target not on stack)", details)
        return THRANDUIL_EVENT, details

    idx, target_item = found
    if not _stack_item_is_spell(target_item):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_stack_ref": target_ident,
            "resolved": False,
            "countered": False,
            "reason": "target_not_a_spell",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, THRANDUIL_EVENT, f"{THRANDUIL_NAME} fizzled (target is not a spell)", details)
        return THRANDUIL_EVENT, details

    target_card = _stack_item_card(sink, target_item)
    target_oid = str(getattr(target_card, "object_id", "") or "") if target_card is not None else ""
    target_card_ref = str(getattr(target_card, "ref", "") or "") if target_card is not None else ""

    if _stack_item_cant_be_countered(sink, target_item):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_stack_ref": target_ident,
            "target_object_id": target_oid,
            "target_card_ref": target_card_ref,
            "resolved": True,
            "countered": False,
            "exiled": False,
            "permission_granted": False,
            "reason": "cant_be_countered",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, THRANDUIL_EVENT, f"{THRANDUIL_NAME} could not counter {target_ident}", details)
        return THRANDUIL_EVENT, details

    # Remove countered spell from stack
    stack = getattr(state, "stack", None)
    if isinstance(stack, list) and 0 <= idx < len(stack):
        stack.pop(idx)

    is_permanent = _stack_item_is_permanent_spell(sink, target_item)
    if is_permanent:
        if target_card is not None and target_oid:
            _move_card_safely(
                sink,
                target_oid,
                "exile",
                exiling_controller=actor,
                reason="thranduils_decree_counter_exile",
            )
        permission = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "card_object_id": target_oid,
            "card_ref": target_card_ref,
            "card_owner": _card_owner(target_card) if target_card is not None else "",
            "granted_to": actor,
            "without_paying_mana_cost": True,
            "duration": "as_long_as_exiled",
            "timing": "normal",
            "turn_sequence": turn_seq,
            "active": True,
            "consumed": False,
            "ended_reason": None,
        }
        if actor_pstate is not None:
            _ensure_stats_list(actor_pstate, THRANDUIL_STATS_KEY).append(permission)
        if target_card is not None:
            anns = _ensure_card_annotations_dict(target_card)
            anns["thranduils_decree_cast_free_by"] = actor
            anns["thranduils_decree_exiled_object_id"] = target_oid
        _ensure_annotations_list(state).append(
            {"kind": THRANDUIL_ANNOTATION, **permission}
        )
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_stack_ref": target_ident,
            "target_object_id": target_oid,
            "target_card_ref": target_card_ref,
            "is_permanent_spell": True,
            "resolved": True,
            "countered": True,
            "exiled": True,
            "destination": "exile",
            "permission_granted": True,
            "without_paying_mana_cost": True,
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            actor,
            THRANDUIL_EVENT,
            f"{THRANDUIL_NAME} countered and exiled permanent spell {target_ident}; {actor} may cast it without paying its mana cost",
            details,
        )
        return THRANDUIL_EVENT, details

    # Non-permanent spell -> owner's graveyard, no free-cast permission
    if target_card is not None and target_oid:
        _move_card_safely(
            sink,
            target_oid,
            "graveyard",
            reason="thranduils_decree_counter_graveyard",
        )
    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_stack_ref": target_ident,
        "target_object_id": target_oid,
        "target_card_ref": target_card_ref,
        "is_permanent_spell": False,
        "resolved": True,
        "countered": True,
        "exiled": False,
        "destination": "graveyard",
        "permission_granted": False,
        "without_paying_mana_cost": False,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        THRANDUIL_EVENT,
        f"{THRANDUIL_NAME} countered non-permanent spell {target_ident} into owner's graveyard",
        details,
    )
    return THRANDUIL_EVENT, details


def can_cast_via_thranduils_decree(
    host_or_query: Any,
    actor: str,
    card_ref_or_oid: str,
) -> bool:
    """Return True iff ``actor`` holds an active Thranduil's Decree free-cast
    permission for the exact card object and it remains in exile (CR 400.7)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return False
    perms = stats.get(THRANDUIL_STATS_KEY)
    if not isinstance(perms, list):
        return False
    card = _card_by_object_id_or_ref(host_or_query, card_ref_or_oid)
    if card is None:
        return False
    card_oid = str(getattr(card, "object_id", "") or "")
    for perm in perms:
        if not isinstance(perm, dict) or not perm.get("active", False):
            continue
        if perm.get("granted_to") != actor:
            continue
        if str(perm.get("card_object_id") or "") != card_oid:
            continue
        if not _in_exile(card):
            perm["active"] = False
            perm["ended_reason"] = "left_exile"
            return False
        return True
    return False


def consume_thranduils_decree_permission(
    sink: Any,
    actor: str,
    card_ref_or_oid: str,
) -> bool:
    """Consume an active Thranduil's Decree free-cast permission when cast."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return False
    perms = stats.get(THRANDUIL_STATS_KEY)
    if not isinstance(perms, list):
        return False
    card = _card_by_object_id_or_ref(sink, card_ref_or_oid)
    if card is None:
        return False
    card_oid = str(getattr(card, "object_id", "") or "")
    for perm in perms:
        if not isinstance(perm, dict) or not perm.get("active", False):
            continue
        if perm.get("granted_to") != actor:
            continue
        if str(perm.get("card_object_id") or "") != card_oid:
            continue
        if not _in_exile(card):
            perm["active"] = False
            perm["ended_reason"] = "left_exile"
            return False
        perm["active"] = False
        perm["consumed"] = True
        perm["ended_reason"] = "cast"
        anns = _ensure_card_annotations_dict(card)
        anns.pop("thranduils_decree_cast_free_by", None)
        _log_event(
            sink,
            actor,
            THRANDUIL_CONSUME_EVENT,
            f"{actor} consumed {THRANDUIL_NAME} free-cast permission for {card.ref}",
            {
                "controller": actor,
                "card_object_id": card_oid,
                "card_ref": str(card.ref),
                "without_paying_mana_cost": True,
            },
        )
        return True
    return False


def invalidate_thranduils_decree_permissions_if_left_exile(sink: Any) -> int:
    """Deactivate any Thranduil's Decree permission whose card is no longer in
    exile with the matching ``object_id`` (CR 400.7)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    invalidated = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        perms = stats.get(THRANDUIL_STATS_KEY)
        if not isinstance(perms, list):
            continue
        for perm in perms:
            if not isinstance(perm, dict) or not perm.get("active", False):
                continue
            card_oid = str(perm.get("card_object_id") or "")
            card = _card_by_object_id_or_ref(sink, card_oid)
            if card is None or not _in_exile(card) or str(getattr(card, "object_id", "") or "") != card_oid:
                perm["active"] = False
                perm["ended_reason"] = "left_exile"
                invalidated += 1
    return invalidated


def execute_p2_b5_12_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GnashingOfTheTeethIntent):
        return _execute_gnashing_of_teeth(sink, intent)
    if isinstance(intent, ThranduilsDecreeIntent):
        return _execute_thranduils_decree(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_12 intent: {type(intent).__name__}")
