"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-286`` (``p2-b6-46``).

Cards covered:
1. Miraculous Recovery (``cea73a4b-e10a-4517-a92b-24a08321009f``)
   - ``Return target creature card from your graveyard to the battlefield.
     Put a +1/+1 counter on it.``

2. Ob Nixilis's Cruelty (``c638957f-88bf-40c2-834c-2be39d73bf41``)
   - ``Target creature gets -5/-5 until end of turn. If that creature would
     die this turn, exile it instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MIRACULOUS_RECOVERY_ORACLE_ID = "cea73a4b-e10a-4517-a92b-24a08321009f"
MIRACULOUS_RECOVERY_NAME = "Miraculous Recovery"
MIRACULOUS_RECOVERY_TEMPLATE_ID = "p2-b6-46-miraculous-recovery-v1"
MIRACULOUS_RECOVERY_OP = "p2_b6_46_miraculous_recovery"
MIRACULOUS_RECOVERY_HANDLER_ID = "choice.p2_b6_46.miraculous_recovery.v1"
MIRACULOUS_RECOVERY_CAPABILITY = "spell.miraculous_recovery.reanimate_own_creature_plus_counter"
MIRACULOUS_RECOVERY_EVENT = "p2.b6_46.miraculous_recovery.resolved"

OB_NIXILISS_CRUELTY_ORACLE_ID = "c638957f-88bf-40c2-834c-2be39d73bf41"
OB_NIXILISS_CRUELTY_NAME = "Ob Nixilis's Cruelty"
OB_NIXILISS_CRUELTY_TEMPLATE_ID = "p2-b6-46-ob-nixiliss-cruelty-v1"
OB_NIXILISS_CRUELTY_OP = "p2_b6_46_ob_nixiliss_cruelty"
OB_NIXILISS_CRUELTY_HANDLER_ID = "choice.p2_b6_46.ob_nixiliss_cruelty.v1"
OB_NIXILISS_CRUELTY_CAPABILITY = "spell.ob_nixiliss_cruelty.shrink_five_exile_on_death_eot"
OB_NIXILISS_CRUELTY_EVENT = "p2.b6_46.ob_nixiliss_cruelty.resolved"
OB_NIXILISS_CRUELTY_EXILED_EVENT = "p2.b6_46.ob_nixiliss_cruelty.exiled_instead"
OB_NIXILISS_CRUELTY_PUMP_ANNOTATION = "p2_b6_46_ob_nixiliss_cruelty_shrink"
OB_NIXILISS_CRUELTY_STATS_KEY = "p2_b6_46_ob_nixiliss_cruelty_riders"
OB_NIXILISS_CRUELTY_EXILE_STATS_KEY = "p2_b6_46_ob_nixiliss_cruelty_exile_replacements"

P2_B6_46_ORACLE_IDS: dict[str, str] = {
    MIRACULOUS_RECOVERY_NAME: MIRACULOUS_RECOVERY_ORACLE_ID,
    OB_NIXILISS_CRUELTY_NAME: OB_NIXILISS_CRUELTY_ORACLE_ID,
}

P2_B6_46_OPS: frozenset[str] = frozenset(
    {
        MIRACULOUS_RECOVERY_OP,
        OB_NIXILISS_CRUELTY_OP,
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
    oid = getattr(card, "oracle_id", None)
    if oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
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


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and _is_creature_card(host_or_query, card)
    )


def _is_own_graveyard_creature(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    if card is None or getattr(card, "zone", None) != "graveyard":
        return False
    if getattr(card, "owner", None) != controller:
        return False
    if getattr(card, "is_token", False):
        return False
    return _is_creature_card(host_or_query, card)


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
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


def _record_rider_on_state(
    state: Any,
    actor: str,
    stats_key: str,
    rider: dict[str, Any],
) -> None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, stats_key).append(dict(rider))
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        state_ann.append(dict(rider))
    elif isinstance(state_ann, dict):
        bucket = state_ann.setdefault(stats_key, [])
        if isinstance(bucket, list):
            bucket.append(dict(rider))


def _iter_riders(state: Any, stats_key: str) -> list[Mapping[str, Any]]:
    riders: list[Mapping[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        bucket = stats.get(stats_key)
        if isinstance(bucket, list):
            for entry in bucket:
                if isinstance(entry, Mapping):
                    riders.append(entry)
    return riders


def _base_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get(stat)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.lstrip("-").isdigit():
            return int(raw)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        raw = getattr(rec, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.lstrip("-").isdigit():
            return int(raw)
    return 0


def effective_creature_stats_with_b6_46(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Compute ``(power, toughness)`` including counters and active Ob Nixilis's
    Cruelty -5/-5 end-of-turn riders.
    """
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    power = _base_int_stat(host_or_query, card, "power")
    toughness = _base_int_stat(host_or_query, card, "toughness")
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    power += plus - minus
    toughness += plus - minus
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    for entry in _iter_riders(state, OB_NIXILISS_CRUELTY_STATS_KEY):
        if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
            continue
        if (
            (target_oid and entry.get("target_object_id") == target_oid)
            or (target_ref and entry.get("target_ref") == target_ref)
        ):
            pd = entry.get("power_delta", 0)
            td = entry.get("toughness_delta", 0)
            if isinstance(pd, int) and not isinstance(pd, bool):
                power += pd
            if isinstance(td, int) and not isinstance(td, bool):
                toughness += td
    return (power, toughness)


def has_ob_nixiliss_cruelty_exile_replacement(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> str | None:
    """Return the exiling controller seat if an Ob Nixilis's Cruelty death-to-exile
    replacement effect applies to ``card`` this turn, else ``None``.
    """
    if card is None:
        return None
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    for entry in _iter_riders(state, OB_NIXILISS_CRUELTY_EXILE_STATS_KEY):
        if entry.get("replacement") != "die_to_exile":
            continue
        if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
            continue
        if (
            (target_oid and entry.get("target_object_id") == target_oid)
            or (target_ref and entry.get("target_ref") == target_ref)
        ):
            return str(entry.get("exiling_controller") or entry.get("controller") or "")
    return None


def replace_death_with_exile_if_cruel(
    sink: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """If ``card`` would die this turn while under Ob Nixilis's Cruelty's
    replacement effect, exile it instead and return ``True``.
    """
    exiler = has_ob_nixiliss_cruelty_exile_replacement(
        sink, card, turn_sequence=turn_sequence
    )
    if exiler is None:
        return False
    _move_card_to_zone(
        sink,
        card,
        "exile",
        exiling_controller=exiler or str(getattr(card, "controller", "") or ""),
    )
    details = {
        "target_ref": str(getattr(card, "ref", "") or ""),
        "target_object_id": str(getattr(card, "object_id", "") or ""),
        "exiling_controller": exiler,
        "turn_sequence": _current_turn_sequence(sink) if turn_sequence is None else turn_sequence,
        "replaced_zone": "graveyard",
        "destination_zone": "exile",
    }
    _log_event(
        sink,
        exiler or str(getattr(card, "controller", "") or ""),
        OB_NIXILISS_CRUELTY_EXILED_EVENT,
        f"{OB_NIXILISS_CRUELTY_NAME}: exiled {details['target_ref']} instead of dying",
        details,
    )
    return True


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> None:
    """Move ``card`` using ``ZoneTransitionOwner`` when available, else mutate state."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or controller or "")
    dest_controller = str(controller or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        if dest_zone == "exile":
            ZoneTransitionOwner(sink).move_card(
                oid,
                "exile",
                exiling_controller=exiling_controller or dest_controller,
            )
        else:
            ZoneTransitionOwner(sink).move_card(
                oid,
                dest_zone,
                controller=dest_controller,
            )
        return

    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break

    card.zone = dest_zone
    if dest_zone == "battlefield":
        card.controller = dest_controller
        card.tapped = False
        card.marked_damage = 0
        if hasattr(card, "entered_battlefield_turn_sequence"):
            card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)
    else:
        card.controller = owner
        card.tapped = False

    dest_player = players.get(owner)
    if dest_player is not None:
        zone_list = dest_player.zones.setdefault(dest_zone, [])
        if oid not in zone_list:
            zone_list.append(oid)


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_own_graveyard_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in pstate.zones.get("graveyard", []):
        card = cards.get(oid)
        if (
            card is not None
            and getattr(card, "ref", None)
            and _is_own_graveyard_creature(host_or_query, card, controller)
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MiraculousRecoveryIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = MIRACULOUS_RECOVERY_CAPABILITY


@dataclass(frozen=True)
class ObNixilissCrueltyIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = OB_NIXILISS_CRUELTY_CAPABILITY


P2_B6_46_INTENT_TYPES = (
    MiraculousRecoveryIntent,
    ObNixilissCrueltyIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_miraculous_recovery(
    sink: Any,
    intent: MiraculousRecoveryIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_own_graveyard_creature(sink, target, actor):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_object_id": str(getattr(target, "object_id", "") or ""),
            "returned": False,
            "counters_added": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            MIRACULOUS_RECOVERY_EVENT,
            f"{MIRACULOUS_RECOVERY_NAME}: fizzled ({intent.target_ref} is not a creature card in {actor}'s graveyard)",
            details,
        )
        return actor, details

    # Ruling (2018-12-07): The creature returns to the battlefield without a
    # +1/+1 counter on it, then immediately receives a +1/+1 counter before
    # any player may take actions.
    _move_card_to_zone(sink, target, "battlefield", controller=actor)
    counters = getattr(target, "counters", None)
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "returned": True,
        "counters_added": 1,
        "plus_one_counters": int(counters["+1/+1"]),
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        MIRACULOUS_RECOVERY_EVENT,
        f"{MIRACULOUS_RECOVERY_NAME}: returned {target.ref} and put a +1/+1 counter on it",
        details,
    )
    return actor, details


def _execute_ob_nixiliss_cruelty(
    sink: Any,
    intent: ObNixilissCrueltyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_object_id": str(getattr(target, "object_id", "") or ""),
            "power_delta": 0,
            "toughness_delta": 0,
            "exile_replacement_active": False,
            "turn_sequence": intent.turn_sequence,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            OB_NIXILISS_CRUELTY_EVENT,
            f"{OB_NIXILISS_CRUELTY_NAME}: fizzled ({intent.target_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    turn_seq = intent.turn_sequence if intent.turn_sequence else _current_turn_sequence(sink)
    target_oid = str(getattr(target, "object_id", "") or "")
    target_ref = str(target.ref)

    shrink_rider = {
        "kind": OB_NIXILISS_CRUELTY_PUMP_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "power_delta": -5,
        "toughness_delta": -5,
        "expires": "end_of_turn",
        "turn_sequence": turn_seq,
    }
    _record_rider_on_state(state, actor, OB_NIXILISS_CRUELTY_STATS_KEY, shrink_rider)

    exile_rider = {
        "kind": OB_NIXILISS_CRUELTY_PUMP_ANNOTATION,
        "replacement": "die_to_exile",
        "source_ref": intent.source_ref,
        "controller": actor,
        "exiling_controller": actor,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "expires": "end_of_turn",
        "turn_sequence": turn_seq,
    }
    _record_rider_on_state(state, actor, OB_NIXILISS_CRUELTY_EXILE_STATS_KEY, exile_rider)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "power_delta": -5,
        "toughness_delta": -5,
        "exile_replacement_active": True,
        "turn_sequence": turn_seq,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        OB_NIXILISS_CRUELTY_EVENT,
        f"{OB_NIXILISS_CRUELTY_NAME}: gave {target_ref} -5/-5 until end of turn with die-to-exile replacement",
        details,
    )
    return actor, details


def execute_p2_b6_46_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MiraculousRecoveryIntent):
        return _execute_miraculous_recovery(sink, intent)
    if isinstance(intent, ObNixilissCrueltyIntent):
        return _execute_ob_nixiliss_cruelty(sink, intent)
    raise TypeError(f"Unsupported p2_b6_46 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_46_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_46_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound
