"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-179`` (``p2-b4-59``).

Cards covered:
1. Nemesis Trap (``1c6f95fd-f8d0-4d22-aa21-29e5c70b2f85``)
   - ``If a white creature is attacking, you may pay {B}{B} rather than pay
     this spell's mana cost.``
   - ``Exile target attacking creature. Create a token that's a copy of that
     creature. Exile it at the beginning of the next end step.``

2. Pollen Lullaby (``1f64d70d-ea38-4419-be91-8b68aab3401e``)
   - ``Prevent all combat damage that would be dealt this turn. Clash with an
     opponent. If you win, creatures that player controls don't untap during
     the player's next untap step.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

NEMESIS_TRAP_ORACLE_ID = "1c6f95fd-f8d0-4d22-aa21-29e5c70b2f85"
NEMESIS_TRAP_NAME = "Nemesis Trap"
NEMESIS_TRAP_ALT_COST = "{B}{B}"
NEMESIS_TRAP_ALT_COST_CAPABILITY = "cost.alternative.nemesis_trap_white_attacking"
NEMESIS_TRAP_RESOLVE_CAPABILITY = "spell.nemesis_trap.exile_attacker_copy_delayed_exile"
NEMESIS_TRAP_ALT_COST_TEMPLATE_ID = "p2-b4-59-nemesis-trap-alt-cost-v1"
NEMESIS_TRAP_RESOLVE_TEMPLATE_ID = "p2-b4-59-nemesis-trap-resolve-v1"
NEMESIS_TRAP_ALT_COST_OP = "p2_b4_59_nemesis_trap_alt_cost"
NEMESIS_TRAP_RESOLVE_OP = "p2_b4_59_nemesis_trap_resolve"
NEMESIS_TRAP_DELAYED_EXILE_OP = "p2_b4_59_nemesis_trap_delayed_exile"
NEMESIS_TRAP_ALT_COST_HANDLER_ID = "choice.p2_b4_59.nemesis_trap_alt_cost.v1"
NEMESIS_TRAP_RESOLVE_HANDLER_ID = "choice.p2_b4_59.nemesis_trap_resolve.v1"
NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID = "choice.p2_b4_59.nemesis_trap_delayed_exile.v1"
NEMESIS_TRAP_ALT_COST_EVENT = "p2.b4_59.nemesis_trap.alt_cost_checked"
NEMESIS_TRAP_RESOLVED_EVENT = "p2.b4_59.nemesis_trap.resolved"
NEMESIS_TRAP_FIZZLED_EVENT = "p2.b4_59.nemesis_trap.fizzled"
NEMESIS_TRAP_TOKEN_EXILED_EVENT = "p2.b4_59.nemesis_trap.token_exiled"
NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT = "p2.b4_59.nemesis_trap.token_exile_skipped"
NEMESIS_TRAP_DELAYED_STATS_KEY = "p2_b4_59_nemesis_trap_delayed_exiles"
NEMESIS_TRAP_ANNOTATION = "p2_b4_59_nemesis_trap_token"

POLLEN_LULLABY_ORACLE_ID = "1f64d70d-ea38-4419-be91-8b68aab3401e"
POLLEN_LULLABY_NAME = "Pollen Lullaby"
POLLEN_LULLABY_CAPABILITY = "spell.pollen_lullaby.fog_clash_untap_lock"
POLLEN_LULLABY_TEMPLATE_ID = "p2-b4-59-pollen-lullaby-resolve-v1"
POLLEN_LULLABY_OP = "p2_b4_59_pollen_lullaby"
POLLEN_LULLABY_HANDLER_ID = "choice.p2_b4_59.pollen_lullaby.v1"
POLLEN_LULLABY_RESOLVED_EVENT = "p2.b4_59.pollen_lullaby.resolved"
POLLEN_LULLABY_SHIELD_STATS_KEY = "p2_b4_59_pollen_lullaby_shields"
POLLEN_LULLABY_UNTAP_STATS_KEY = "p2_b4_59_pollen_lullaby_untap_locks"
POLLEN_LULLABY_SHIELD_ANNOTATION = "p2_b4_59_combat_damage_prevention"

P2_B4_59_ORACLE_IDS: dict[str, str] = {
    NEMESIS_TRAP_NAME: NEMESIS_TRAP_ORACLE_ID,
    POLLEN_LULLABY_NAME: POLLEN_LULLABY_ORACLE_ID,
}

P2_B4_59_OPS: frozenset[str] = frozenset(
    {
        NEMESIS_TRAP_ALT_COST_OP,
        NEMESIS_TRAP_RESOLVE_OP,
        NEMESIS_TRAP_DELAYED_EXILE_OP,
        POLLEN_LULLABY_OP,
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


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    if anns is None:
        new_anns: dict[str, Any] = {}
        setattr(card, "annotations", new_anns)
        return new_anns
    new_anns = dict(anns)
    setattr(card, "annotations", new_anns)
    return new_anns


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
        try:
            actor = str(payload.get("controller") or getattr(sink, "actor", "") or "")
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
                    turn_sequence=int(payload.get("turn_sequence") or _current_turn_sequence(sink)),
                )
            )
            return
        except Exception:
            pass
        events.append({"kind": event_type, "type": event_type, "payload": payload})


def _move_card(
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
    setattr(card, "zone", dest.lower())
    if controller is not None:
        setattr(card, "controller", controller)
    return True


def _next_token_id(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_59_token_seq", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_59_token_seq", seq)
    except Exception:
        pass
    return seq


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
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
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


def _is_white_card(host_or_query: Any, card: Any) -> bool:
    return "W" in _card_colors(host_or_query, card)


def _is_attacking_card(host_or_query: Any, card: Any, attacker_refs: Iterable[str] | None = None) -> bool:
    if not _on_battlefield(card):
        return False
    ref = str(getattr(card, "ref", "") or "")
    oid = str(getattr(card, "object_id", "") or "")
    if attacker_refs is not None:
        ref_set = {str(r) for r in attacker_refs}
        if ref in ref_set or oid in ref_set:
            return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("attacking") is True:
        return True
    if getattr(card, "attacking", False) is True:
        return True
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None) or ()
        if oid in attackers or ref in attackers:
            return True
        if isinstance(attackers, Mapping) and (oid in attackers or ref in attackers):
            return True
    return False


def _has_keyword(card: Any, keyword: str) -> bool:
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
    return False


def _is_legal_spell_target(card: Any, caster: str) -> bool:
    if _has_keyword(card, "shroud"):
        return False
    if _has_keyword(card, "hexproof") and _card_controller(card) != caster:
        return False
    return True


def _build_copiable_profile(host_or_query: Any, target: Any) -> dict[str, Any]:
    """Snapshot copiable values of ``target`` (CR 707.2) for a token copy."""
    anns = getattr(target, "annotations", None)
    existing_copy = anns.get("copied_characteristics") if isinstance(anns, Mapping) else None
    if isinstance(existing_copy, Mapping):
        profile = dict(existing_copy)
        profile["is_token"] = True
        return profile

    rec = _lookup_card_record(host_or_query, target)
    name = str(
        getattr(target, "printed_name", None)
        or getattr(target, "name", None)
        or (getattr(rec, "name", None) if rec is not None else "")
        or ""
    )
    mana_cost = str(
        getattr(target, "mana_cost", None)
        or (anns.get("mana_cost") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "mana_cost", None) if rec is not None else "")
        or ""
    )
    type_line = _card_type_line(host_or_query, target)
    power = (
        getattr(target, "power", None)
        if getattr(target, "power", None) is not None
        else (
            anns.get("power")
            if isinstance(anns, Mapping) and anns.get("power") is not None
            else (getattr(rec, "power", None) if rec is not None else None)
        )
    )
    toughness = (
        getattr(target, "toughness", None)
        if getattr(target, "toughness", None) is not None
        else (
            anns.get("toughness")
            if isinstance(anns, Mapping) and anns.get("toughness") is not None
            else (getattr(rec, "toughness", None) if rec is not None else None)
        )
    )
    oracle_text = str(
        getattr(target, "oracle_text", None)
        or (anns.get("oracle_text") if isinstance(anns, Mapping) else None)
        or (getattr(rec, "oracle_text", None) if rec is not None else "")
        or ""
    )
    colors = _card_colors(host_or_query, target)
    raw_kws = (
        (anns.get("keywords") if isinstance(anns, Mapping) else None)
        or getattr(target, "keywords", None)
        or (getattr(rec, "keywords", None) if rec is not None else None)
        or ()
    )
    keywords = tuple(str(k) for k in raw_kws if str(k).strip())
    return {
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "power": str(power) if power is not None else None,
        "toughness": str(toughness) if toughness is not None else None,
        "oracle_text": oracle_text,
        "colors": colors,
        "keywords": keywords,
        "is_token": True,
    }


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        mv = anns.get("mana_value")
        if mv is not None:
            try:
                return int(mv)
            except (TypeError, ValueError):
                pass
    mv_attr = getattr(card, "mana_value", None)
    if mv_attr is not None:
        try:
            return int(mv_attr)
        except (TypeError, ValueError):
            pass
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if rec_mv is not None:
            try:
                return int(rec_mv)
            except (TypeError, ValueError):
                pass
    return 0


def _library_cards_for_seat(state: Any, seat: str) -> list[Any]:
    """Return the player's library cards in top-to-bottom order."""
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping) and "library" in zones:
            lib = zones["library"]
            cards_map = getattr(state, "cards", None) or {}
            if isinstance(lib, (list, tuple)) and lib:
                resolved: list[Any] = []
                for entry in lib:
                    if isinstance(entry, str):
                        c = cards_map.get(entry) or _card_by_ref(state, entry)
                        if c is not None:
                            resolved.append(c)
                    else:
                        resolved.append(entry)
                if resolved:
                    return resolved
    cards_map = getattr(state, "cards", None) or {}
    return [
        c
        for c in cards_map.values()
        if str(getattr(c, "zone", "") or "").lower() == "library"
        and _card_owner(c) == seat
    ]


def _set_library_placement(state: Any, seat: str, card: Any, placement: str) -> None:
    """Place ``card`` on either ``"top"`` or ``"bottom"`` of ``seat``'s library."""
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list):
        return
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    if oid in lib:
        lib.remove(oid)
    elif card in lib:
        lib.remove(card)
    item: Any = oid if (not lib or isinstance(lib[0], str)) else card
    if str(placement).lower() == "bottom":
        lib.append(item)
    else:
        lib.insert(0, item)


def _in_game_opponents(state: Any, actor: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    order = tuple(getattr(state, "turn_order", None) or players.keys())
    opps: list[str] = []
    for seat in order:
        if seat == actor:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True) is False:
            continue
        opps.append(seat)
    return tuple(opps)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def nemesis_trap_can_use_alt_cost(
    host_or_query: Any,
    attacker_refs: Iterable[str] | None = None,
) -> bool:
    """Return True iff at least one white creature is currently attacking
    (allowing Nemesis Trap to be cast for ``{B}{B}``).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _is_creature_card(host_or_query, card):
            continue
        if not _is_attacking_card(host_or_query, card, attacker_refs=attacker_refs):
            continue
        if _is_white_card(host_or_query, card):
            return True
    return False


def legal_targets_for_nemesis_trap(
    host_or_query: Any,
    caster: str,
    attacker_refs: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Return refs of all legal attacking creature targets for Nemesis Trap."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_creature_card(host_or_query, card):
            continue
        if not _is_attacking_card(host_or_query, card, attacker_refs=attacker_refs):
            continue
        if not _is_legal_spell_target(card, caster):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def pollen_lullaby_prevents_combat_damage(
    host_or_query: Any,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff a Pollen Lullaby combat-damage prevention shield is
    active for ``turn_sequence`` (defaults to current turn sequence).
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        shields = stats.get(POLLEN_LULLABY_SHIELD_STATS_KEY)
        if isinstance(shields, list):
            for entry in shields:
                if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == seq:
                    if entry.get("active", True):
                        return True
    return False


def pollen_lullaby_prevents_untap(
    host_or_query: Any,
    player_seat: str,
    card_ref_or_id: str,
) -> bool:
    """Return True iff an unconsumed Pollen Lullaby untap lock prevents
    ``card_ref_or_id`` from untapping during ``player_seat``'s next untap step.
    """
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, card_ref_or_id)
    if card is None or not _on_battlefield(card):
        return False
    if _card_controller(card) != player_seat:
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    card_oid = str(getattr(card, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        locks = stats.get(POLLEN_LULLABY_UNTAP_STATS_KEY)
        if not isinstance(locks, list):
            continue
        for entry in locks:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("consumed"):
                continue
            if str(entry.get("target_player") or "") != player_seat:
                continue
            locked_oids = entry.get("creature_object_ids") or ()
            if card_oid in locked_oids:
                return True
    return False


def consume_pollen_lullaby_untap_lock(host_or_query: Any, player_seat: str) -> int:
    """Mark all pending Pollen Lullaby untap locks for ``player_seat`` as
    consumed (called after ``player_seat``'s untap step finishes).
    Returns the number of locks consumed.
    """
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    consumed_count = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        locks = stats.get(POLLEN_LULLABY_UNTAP_STATS_KEY)
        if not isinstance(locks, list):
            continue
        for entry in locks:
            if (
                isinstance(entry, dict)
                and not entry.get("consumed")
                and str(entry.get("target_player") or "") == player_seat
            ):
                entry["consumed"] = True
                consumed_count += 1
    return consumed_count


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapAltCostIntent:
    controller: str
    source_ref: str
    source_object_id: str
    attacker_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class NemesisTrapResolveIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str | None = None
    target_object_id: str | None = None
    attacker_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class NemesisTrapDelayedExileIntent:
    controller: str
    token_object_id: str
    token_ref: str
    source_object_id: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class PollenLullabyIntent:
    controller: str
    source_ref: str
    source_object_id: str
    opponent_seat: str = ""
    controller_placement: str = "top"
    opponent_placement: str = "top"
    turn_sequence: int = 0


P2_B4_59_INTENT_TYPES = (
    NemesisTrapAltCostIntent,
    NemesisTrapResolveIntent,
    NemesisTrapDelayedExileIntent,
    PollenLullabyIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_nemesis_trap_alt_cost(sink: Any, intent: NemesisTrapAltCostIntent) -> dict[str, Any]:
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    eligible = nemesis_trap_can_use_alt_cost(sink, attacker_refs=intent.attacker_refs or None)
    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "eligible": eligible,
        "alternative_cost": NEMESIS_TRAP_ALT_COST if eligible else None,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, NEMESIS_TRAP_ALT_COST_EVENT, payload)
    return {"status": "eligible" if eligible else "ineligible", **payload}


def _execute_nemesis_trap_resolve(sink: Any, intent: NemesisTrapResolveIntent) -> dict[str, Any]:
    from ..model import CardInstance

    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    target = _card_by_object_id_or_ref(state, intent.target_object_id or intent.target_ref or "")
    attacker_refs = intent.attacker_refs or None

    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or not _is_attacking_card(sink, target, attacker_refs=attacker_refs)
        or not _is_legal_spell_target(target, intent.controller)
    ):
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "target_object_id": intent.target_object_id,
            "reason": "illegal_target",
            "exiled": False,
            "token_created": False,
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, NEMESIS_TRAP_FIZZLED_EVENT, payload)
        return {"status": "fizzled", **payload}

    target_oid = str(getattr(target, "object_id", ""))
    target_ref = str(getattr(target, "ref", ""))
    # Snapshot copiable values as the creature last existed on the battlefield.
    profile = _build_copiable_profile(sink, target)

    exiled = _move_card(
        sink,
        target_oid,
        "exile",
        controller=_card_owner(target),
        exiling_controller=intent.controller,
        reason="nemesis_trap_exile",
    )

    token_seq = _next_token_id(state)
    token_oid = f"nemesis_trap_token_{token_seq}"
    token_ref = f"nemesis_trap_token_ref_{token_seq}"
    token_annotations = {
        "is_token": True,
        "copied_characteristics": dict(profile),
        "type_line": profile["type_line"],
        "colors": profile["colors"],
        "power": profile["power"],
        "toughness": profile["toughness"],
        "mana_cost": profile["mana_cost"],
        "oracle_text": profile["oracle_text"],
        "keywords": profile["keywords"],
        "attacking": False,
        NEMESIS_TRAP_ANNOTATION: {
            "source_object_id": intent.source_object_id,
            "copied_object_id": target_oid,
            "copied_ref": target_ref,
            "exile_at_next_end_step": True,
        },
    }
    token_card = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=str(getattr(target, "oracle_id", "") or ""),
        printed_name=str(profile["name"] or "Token Copy"),
        marked_damage=0,
        annotations=token_annotations,
        zone="battlefield",
        owner=intent.controller,
        controller=intent.controller,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[token_oid] = token_card

    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is not None:
        delayed = _ensure_stats_list(pstate, NEMESIS_TRAP_DELAYED_STATS_KEY)
        delayed.append(
            {
                "controller": intent.controller,
                "source_object_id": intent.source_object_id,
                "token_object_id": token_oid,
                "token_ref": token_ref,
                "created_turn_sequence": turn_seq,
                "trigger_phase": "end_step",
                "resolved": False,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "exiled": exiled,
        "token_created": True,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "copied_name": profile["name"],
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, NEMESIS_TRAP_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def _execute_nemesis_trap_delayed_exile(
    sink: Any,
    intent: NemesisTrapDelayedExileIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    # Mark matching delayed trigger record as resolved so it fires only once (CR 603.7b).
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    already_resolved = False
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            delayed = stats.get(NEMESIS_TRAP_DELAYED_STATS_KEY)
            if isinstance(delayed, list):
                for entry in delayed:
                    if isinstance(entry, dict) and entry.get("token_object_id") == intent.token_object_id:
                        if entry.get("resolved"):
                            already_resolved = True
                        else:
                            entry["resolved"] = True
                        break

    if already_resolved:
        payload = {
            "controller": intent.controller,
            "token_object_id": intent.token_object_id,
            "token_ref": intent.token_ref,
            "exiled": False,
            "reason": "already_resolved",
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT, payload)
        return {"status": "skipped", **payload}

    token = _card_by_object_id_or_ref(state, intent.token_object_id or intent.token_ref)
    if (
        token is None
        or not _on_battlefield(token)
        or (intent.token_object_id and str(getattr(token, "object_id", "")) != intent.token_object_id)
    ):
        payload = {
            "controller": intent.controller,
            "token_object_id": intent.token_object_id,
            "token_ref": intent.token_ref,
            "exiled": False,
            "reason": "token_left_battlefield",
            "turn_sequence": turn_seq,
        }
        _emit_event(sink, NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT, payload)
        return {"status": "skipped", **payload}

    exiled = _move_card(
        sink,
        str(getattr(token, "object_id", "")),
        "exile",
        controller=_card_owner(token),
        exiling_controller=intent.controller,
        reason="nemesis_trap_delayed_exile",
    )
    payload = {
        "controller": intent.controller,
        "token_object_id": str(getattr(token, "object_id", "")),
        "token_ref": str(getattr(token, "ref", "")),
        "exiled": exiled,
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, NEMESIS_TRAP_TOKEN_EXILED_EVENT, payload)
    return {"status": "exiled" if exiled else "skipped", **payload}


def _execute_pollen_lullaby(sink: Any, intent: PollenLullabyIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)

    # 1. Install combat damage prevention shield for the current turn (CR 615.1/615.7).
    if controller_state is not None:
        shields = _ensure_stats_list(controller_state, POLLEN_LULLABY_SHIELD_STATS_KEY)
        shields.append(
            {
                "controller": intent.controller,
                "source_object_id": intent.source_object_id,
                "turn_sequence": turn_seq,
                "active": True,
                "scope": "all_combat_damage",
            }
        )
    state_anns = getattr(state, "annotations", None)
    if isinstance(state_anns, list):
        state_anns.append(
            {
                "kind": POLLEN_LULLABY_SHIELD_ANNOTATION,
                "controller": intent.controller,
                "source_object_id": intent.source_object_id,
                "turn_sequence": turn_seq,
                "scope": "all_combat_damage",
            }
        )

    # 2. Choose opponent and clash (CR 701.23).
    opps = _in_game_opponents(state, intent.controller)
    opponent_seat = intent.opponent_seat
    if not opponent_seat or opponent_seat not in opps:
        opponent_seat = opps[0] if opps else ""

    ctrl_lib = _library_cards_for_seat(state, intent.controller)
    ctrl_card = ctrl_lib[0] if ctrl_lib else None
    ctrl_mv = _card_mana_value(sink, ctrl_card) if ctrl_card is not None else None
    ctrl_ref = str(getattr(ctrl_card, "ref", "")) if ctrl_card is not None else None

    opp_lib = _library_cards_for_seat(state, opponent_seat) if opponent_seat else []
    opp_card = opp_lib[0] if opp_lib else None
    opp_mv = _card_mana_value(sink, opp_card) if opp_card is not None else None
    opp_ref = str(getattr(opp_card, "ref", "")) if opp_card is not None else None

    ctrl_placement = "bottom" if str(intent.controller_placement).lower() == "bottom" else "top"
    opp_placement = "bottom" if str(intent.opponent_placement).lower() == "bottom" else "top"

    if ctrl_card is not None:
        _set_library_placement(state, intent.controller, ctrl_card, ctrl_placement)
    if opp_card is not None and opponent_seat:
        _set_library_placement(state, opponent_seat, opp_card, opp_placement)

    winner: str | None = None
    if ctrl_mv is not None and opp_mv is None and opponent_seat:
        winner = intent.controller
    elif opp_mv is not None and ctrl_mv is None and opponent_seat:
        winner = opponent_seat
    elif ctrl_mv is not None and opp_mv is not None:
        if ctrl_mv > opp_mv:
            winner = intent.controller
        elif opp_mv > ctrl_mv:
            winner = opponent_seat

    controller_won = winner == intent.controller and bool(opponent_seat)
    locked_oids: list[str] = []
    locked_refs: list[str] = []

    # 3. If controller won, lock creatures that opponent currently controls (CR 502.3/611.2b).
    if controller_won and controller_state is not None:
        cards = getattr(state, "cards", None) or {}
        for card in cards.values():
            if not _on_battlefield(card):
                continue
            if _card_controller(card) != opponent_seat:
                continue
            if not _is_creature_card(sink, card):
                continue
            locked_oids.append(str(getattr(card, "object_id", "")))
            locked_refs.append(str(getattr(card, "ref", "")))
        locks = _ensure_stats_list(controller_state, POLLEN_LULLABY_UNTAP_STATS_KEY)
        locks.append(
            {
                "controller": intent.controller,
                "target_player": opponent_seat,
                "source_object_id": intent.source_object_id,
                "creature_object_ids": tuple(locked_oids),
                "creature_refs": tuple(locked_refs),
                "turn_sequence": turn_seq,
                "consumed": False,
            }
        )

    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "combat_damage_prevented": True,
        "opponent_seat": opponent_seat,
        "controller_card_ref": ctrl_ref,
        "controller_mv": ctrl_mv,
        "controller_placement": ctrl_placement,
        "opponent_card_ref": opp_ref,
        "opponent_mv": opp_mv,
        "opponent_placement": opp_placement,
        "winner": winner,
        "controller_won": controller_won,
        "locked_creature_object_ids": tuple(locked_oids),
        "locked_creature_refs": tuple(locked_refs),
        "turn_sequence": turn_seq,
    }
    _emit_event(sink, POLLEN_LULLABY_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_59_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, NemesisTrapAltCostIntent):
        return _execute_nemesis_trap_alt_cost(sink, intent)
    if isinstance(intent, NemesisTrapResolveIntent):
        return _execute_nemesis_trap_resolve(sink, intent)
    if isinstance(intent, NemesisTrapDelayedExileIntent):
        return _execute_nemesis_trap_delayed_exile(sink, intent)
    if isinstance(intent, PollenLullabyIntent):
        return _execute_pollen_lullaby(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_59 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_59_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_59_OPS:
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
            "target_ref",
            "target_object_id",
            "attacker_refs",
            "token_object_id",
            "token_ref",
            "opponent_seat",
            "controller_placement",
            "opponent_placement",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "NEMESIS_TRAP_ALT_COST",
    "NEMESIS_TRAP_ALT_COST_CAPABILITY",
    "NEMESIS_TRAP_ALT_COST_EVENT",
    "NEMESIS_TRAP_ALT_COST_HANDLER_ID",
    "NEMESIS_TRAP_ALT_COST_OP",
    "NEMESIS_TRAP_ALT_COST_TEMPLATE_ID",
    "NEMESIS_TRAP_ANNOTATION",
    "NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID",
    "NEMESIS_TRAP_DELAYED_EXILE_OP",
    "NEMESIS_TRAP_DELAYED_STATS_KEY",
    "NEMESIS_TRAP_FIZZLED_EVENT",
    "NEMESIS_TRAP_NAME",
    "NEMESIS_TRAP_ORACLE_ID",
    "NEMESIS_TRAP_RESOLVE_CAPABILITY",
    "NEMESIS_TRAP_RESOLVE_HANDLER_ID",
    "NEMESIS_TRAP_RESOLVE_OP",
    "NEMESIS_TRAP_RESOLVE_TEMPLATE_ID",
    "NEMESIS_TRAP_RESOLVED_EVENT",
    "NEMESIS_TRAP_TOKEN_EXILED_EVENT",
    "NEMESIS_TRAP_TOKEN_EXILE_SKIPPED_EVENT",
    "POLLEN_LULLABY_CAPABILITY",
    "POLLEN_LULLABY_HANDLER_ID",
    "POLLEN_LULLABY_NAME",
    "POLLEN_LULLABY_OP",
    "POLLEN_LULLABY_ORACLE_ID",
    "POLLEN_LULLABY_RESOLVED_EVENT",
    "POLLEN_LULLABY_SHIELD_ANNOTATION",
    "POLLEN_LULLABY_SHIELD_STATS_KEY",
    "POLLEN_LULLABY_TEMPLATE_ID",
    "POLLEN_LULLABY_UNTAP_STATS_KEY",
    "P2_B4_59_INTENT_TYPES",
    "P2_B4_59_OPS",
    "P2_B4_59_ORACLE_IDS",
    "NemesisTrapAltCostIntent",
    "NemesisTrapDelayedExileIntent",
    "NemesisTrapResolveIntent",
    "PollenLullabyIntent",
    "bind_p2_b4_59_effect",
    "consume_pollen_lullaby_untap_lock",
    "execute_p2_b4_59_intent",
    "legal_targets_for_nemesis_trap",
    "nemesis_trap_can_use_alt_cost",
    "pollen_lullaby_prevents_combat_damage",
    "pollen_lullaby_prevents_untap",
]
