"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-276`` (``p2-b6-36``).

Cards covered:
1. Gandalf the Grey (Legendary Creature — Avatar Wizard)
   - ``Whenever you cast an instant or sorcery spell, choose one that hasn't
     been chosen —
     • You may tap or untap target permanent.
     • Gandalf deals 3 damage to each opponent.
     • Copy target instant or sorcery spell you control. You may choose new
       targets for the copy.
     • Put Gandalf on top of its owner's library.``

2. Gix's Command (Sorcery)
   - ``Choose two —
     • Put two +1/+1 counters on up to one creature. It gains lifelink until
       end of turn.
     • Destroy each creature with power 2 or less.
     • Return up to two creature cards from your graveyard to your hand.
     • Each opponent sacrifices a creature with the greatest power among
       creatures they control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GANDALF_NAME = "Gandalf the Grey"
GANDALF_TEMPLATE_ID = "p2-b6-36-gandalf-the-grey-v1"
GANDALF_OP = "p2_b6_36_gandalf_the_grey"
GANDALF_TAP_UNTAP_OP = "p2_b6_36_gandalf_tap_untap"
GANDALF_TAP_ACTION_OP = "p2_b6_36_gandalf_tap_action"
GANDALF_COPY_SPELL_OP = "p2_b6_36_gandalf_copy_spell"
GANDALF_HANDLER_ID = "choice.p2_b6_36.gandalf_the_grey.v1"
GANDALF_TAP_UNTAP_HANDLER_ID = "choice.p2_b6_36.gandalf_tap_untap.v1"
GANDALF_TAP_ACTION_HANDLER_ID = "choice.p2_b6_36.gandalf_tap_action.v1"
GANDALF_COPY_SPELL_HANDLER_ID = "choice.p2_b6_36.gandalf_copy_spell.v1"
GANDALF_CAPABILITY = "trigger.gandalf_the_grey.cast_instant_sorcery_unchosen_modal"
GANDALF_EVENT = "p2.b6_36.gandalf_the_grey.resolved"
GANDALF_MODES_STATS_KEY = "p2_b6_36_gandalf_chosen_modes"

GANDALF_MODE_TAP_UNTAP = "tap_or_untap"
GANDALF_MODE_DAMAGE_OPPONENTS = "damage_opponents"
GANDALF_MODE_COPY_SPELL = "copy_spell"
GANDALF_MODE_TOP_LIBRARY = "top_of_library"
GANDALF_ALL_MODES: tuple[str, ...] = (
    GANDALF_MODE_TAP_UNTAP,
    GANDALF_MODE_DAMAGE_OPPONENTS,
    GANDALF_MODE_COPY_SPELL,
    GANDALF_MODE_TOP_LIBRARY,
)

GIX_NAME = "Gix's Command"
GIX_TEMPLATE_ID = "p2-b6-36-gixs-command-v1"
GIX_OP = "p2_b6_36_gixs_command"
GIX_COUNTERS_LIFELINK_OP = "p2_b6_36_gix_counters_lifelink"
GIX_RETURN_CREATURES_OP = "p2_b6_36_gix_return_creatures"
GIX_SACRIFICE_GREATEST_OP = "p2_b6_36_gix_sacrifice_greatest"
GIX_HANDLER_ID = "choice.p2_b6_36.gixs_command.v1"
GIX_COUNTERS_LIFELINK_HANDLER_ID = "choice.p2_b6_36.gix_counters_lifelink.v1"
GIX_RETURN_CREATURES_HANDLER_ID = "choice.p2_b6_36.gix_return_creatures.v1"
GIX_SACRIFICE_GREATEST_HANDLER_ID = "choice.p2_b6_36.gix_sacrifice_greatest.v1"
GIX_CAPABILITY = "spell.gixs_command.modal_choose_two_counters_destroy_return_sacrifice"
GIX_EVENT = "p2.b6_36.gixs_command.resolved"
GIX_LIFELINK_ANNOTATION = "p2_b6_36_gix_lifelink_eot"
GIX_STATS_KEY = "p2_b6_36_gixs_command_records"

GIX_MODE_COUNTERS_LIFELINK = "counters_lifelink"
GIX_MODE_DESTROY_SMALL = "destroy_small"
GIX_MODE_RETURN_CREATURES = "return_creatures"
GIX_MODE_OPPONENTS_SACRIFICE = "opponents_sacrifice_greatest"
GIX_MODE_ORDER: tuple[str, ...] = (
    GIX_MODE_COUNTERS_LIFELINK,
    GIX_MODE_DESTROY_SMALL,
    GIX_MODE_RETURN_CREATURES,
    GIX_MODE_OPPONENTS_SACRIFICE,
)
GIX_LEGAL_MODE_PAIRS: tuple[str, ...] = tuple(
    f"{a},{b}" for a, b in combinations(GIX_MODE_ORDER, 2)
)

P2_B6_36_OPS: frozenset[str] = frozenset(
    {
        GANDALF_OP,
        GANDALF_TAP_UNTAP_OP,
        GANDALF_TAP_ACTION_OP,
        GANDALF_COPY_SPELL_OP,
        GIX_OP,
        GIX_COUNTERS_LIFELINK_OP,
        GIX_RETURN_CREATURES_OP,
        GIX_SACRIFICE_GREATEST_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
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


def _ordered_seats(state: Any, active_seat: str) -> tuple[str, ...]:
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if turn_order and active_seat in turn_order:
        return apnap_order(turn_order, active_seat)
    if turn_order:
        return turn_order
    return tuple(sorted((getattr(state, "players", None) or {}).keys()))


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
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_battlefield_permanent(host_or_query: Any, card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return card is not None and "creature" in _card_types(host_or_query, card)


def _card_power(host_or_query: Any, card: Any) -> int:
    base = 0
    raw_power = getattr(card, "power", None)
    if raw_power is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw_power = ann.get("power")
    if raw_power is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw_power = getattr(rec, "power", None)
    if isinstance(raw_power, (int, float)) and not isinstance(raw_power, bool):
        base = int(raw_power)
    elif isinstance(raw_power, str):
        try:
            base = int(raw_power.strip())
        except ValueError:
            base = 0

    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        base += int(counters.get("+1/+1", 0) or 0)
        base -= int(counters.get("-1/-1", 0) or 0)

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        bonus = ann.get("power_bonus", 0)
        if isinstance(bonus, int) and not isinstance(bonus, bool):
            base += bonus
    return base


def _has_indestructible(host_or_query: Any, card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    return False


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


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
    if not isinstance(events, list):
        return
    from ..model import Event

    next_id = len(events) + 1
    events.append(
        Event(
            event_id=next_id,
            revision=int(getattr(state, "revision", 0) or 0),
            turn_sequence=_current_turn_sequence(state),
            active_player=str(getattr(state, "active_player", actor) or actor),
            phase=str(getattr(state, "phase", "main1") or "main1"),
            step=str(getattr(state, "step", "main1") or "main1"),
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
    dest_player: str,
    *,
    to_top: bool = False,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", ""))
    old_controller = str(getattr(card, "controller", "") or dest_player)
    old_owner = str(getattr(card, "owner", "") or dest_player)
    players = getattr(state, "players", {}) or {}

    for pseat in (old_controller, old_owner, dest_player):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)

    card.zone = dest_zone
    card.controller = dest_player if dest_zone == "battlefield" else old_owner
    if dest_zone != "battlefield":
        card.tapped = False

    target_player = players.get(dest_player)
    if target_player is not None:
        zone_list = target_player.zones.setdefault(dest_zone, [])
        if oid in zone_list:
            zone_list.remove(oid)
        if to_top:
            zone_list.insert(0, oid)
        else:
            zone_list.append(oid)


def _move_card_via_engine_or_state(
    sink: Any,
    card: Any,
    dest_zone: str,
    dest_player: str,
    *,
    to_top: bool = False,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    if hasattr(sink, "move_card") and not to_top:
        try:
            sink.move_card(oid, dest_zone, controller=dest_player)
            return
        except TypeError:
            pass
    _move_card_to_zone(sink, card, dest_zone, dest_player, to_top=to_top)


# ---------------------------------------------------------------------------
# Gandalf mode tracking (CR 400.7 per-object instance)
# ---------------------------------------------------------------------------

def _gandalf_instance_key(source_object_id: str, source_ref: str) -> str:
    if source_object_id and source_ref:
        return f"{source_object_id}|{source_ref}"
    return source_object_id or source_ref or "gandalf"


def gandalf_chosen_modes(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    source_ref: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    bucket = stats.get(GANDALF_MODES_STATS_KEY)
    if not isinstance(bucket, Mapping):
        return ()
    key = _gandalf_instance_key(source_object_id, source_ref)
    chosen = bucket.get(key)
    if not isinstance(chosen, (list, tuple)):
        return ()
    return tuple(str(m) for m in chosen)


def _record_gandalf_mode(
    sink: Any,
    controller: str,
    source_object_id: str,
    source_ref: str,
    mode: str,
) -> None:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return
    bucket = _ensure_stats_dict(pstate, GANDALF_MODES_STATS_KEY)
    key = _gandalf_instance_key(source_object_id, source_ref)
    existing = bucket.get(key)
    if not isinstance(existing, list):
        existing = []
        bucket[key] = existing
    if mode not in existing:
        existing.append(mode)


def _clear_gandalf_modes(
    sink: Any,
    controller: str,
    source_object_id: str,
    source_ref: str,
) -> None:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return
    bucket = stats.get(GANDALF_MODES_STATS_KEY)
    if not isinstance(bucket, dict):
        return
    key = _gandalf_instance_key(source_object_id, source_ref)
    bucket.pop(key, None)


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_permanents(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_permanent(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_graveyard_creature_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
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
            and getattr(card, "zone", None) == "graveyard"
            and getattr(card, "ref", None)
            and _is_creature_card(host_or_query, card)
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _is_instant_or_sorcery_stack_item(host_or_query: Any, stack_item: Any) -> bool:
    if stack_item is None:
        return False
    kind = str(getattr(stack_item, "kind", "") or "").lower()
    if kind in ("instant", "sorcery"):
        return True
    src_oid = getattr(stack_item, "card_object_id", None) or getattr(
        stack_item, "source_object_id", None
    )
    if src_oid:
        card = _card_by_object_id_or_ref(host_or_query, str(src_oid))
        if card is not None:
            types = _card_types(host_or_query, card)
            if "instant" in types or "sorcery" in types:
                return True
    ctx = getattr(stack_item, "context", None)
    if isinstance(ctx, Mapping):
        tl = str(ctx.get("type_line") or "")
        if tl:
            types, _, _ = type_parts(tl)
            if "instant" in types or "sorcery" in types:
                return True
    return False


def legal_controlled_instant_sorcery_stack_refs(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    refs: list[str] = []
    for sitem in stack:
        sref = str(getattr(sitem, "ref", "") or "")
        if not sref or sref == exclude_ref:
            continue
        if str(getattr(sitem, "controller", "") or "") != controller:
            continue
        if _is_instant_or_sorcery_stack_item(host_or_query, sitem):
            refs.append(sref)
    return tuple(sorted(set(refs)))


def legal_gandalf_modes(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    source_ref: str,
) -> tuple[str, ...]:
    chosen = set(
        gandalf_chosen_modes(host_or_query, controller, source_object_id, source_ref)
    )
    available: list[str] = []
    for mode in GANDALF_ALL_MODES:
        if mode in chosen:
            continue
        if mode == GANDALF_MODE_TAP_UNTAP:
            if legal_battlefield_permanents(host_or_query):
                available.append(mode)
        elif mode == GANDALF_MODE_COPY_SPELL:
            if legal_controlled_instant_sorcery_stack_refs(
                host_or_query, controller, exclude_ref=source_ref
            ):
                available.append(mode)
        else:
            available.append(mode)
    return tuple(available)


def tied_greatest_power_creatures(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    controlled = [
        card
        for card in cards.values()
        if _is_battlefield_creature(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == seat
    ]
    if not controlled:
        return ()
    scored = [(card, _card_power(host_or_query, card)) for card in controlled]
    max_power = max(power for _, power in scored)
    refs = [str(card.ref) for card, power in scored if power == max_power and getattr(card, "ref", None)]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GandalfRecordModeIntent:
    controller: str
    source_object_id: str
    source_ref: str
    mode: str
    capability: str = GANDALF_CAPABILITY


@dataclass(frozen=True)
class GandalfTapUntapIntent:
    controller: str
    source_object_id: str
    source_ref: str
    target_ref: str
    action: str  # "tap" | "untap" | "decline"
    capability: str = GANDALF_CAPABILITY


@dataclass(frozen=True)
class GandalfDamageOpponentsIntent:
    controller: str
    source_object_id: str
    source_ref: str
    amount: int = 3
    capability: str = GANDALF_CAPABILITY


@dataclass(frozen=True)
class GandalfCopySpellIntent:
    controller: str
    source_object_id: str
    source_ref: str
    target_stack_ref: str
    new_targets: tuple[str, ...] = ()
    capability: str = GANDALF_CAPABILITY


@dataclass(frozen=True)
class GandalfTopLibraryIntent:
    controller: str
    source_object_id: str
    source_ref: str
    capability: str = GANDALF_CAPABILITY


@dataclass(frozen=True)
class GixCountersLifelinkIntent:
    controller: str
    source_ref: str
    target_ref: str
    counters: int = 2
    capability: str = GIX_CAPABILITY


@dataclass(frozen=True)
class GixDestroySmallIntent:
    controller: str
    source_ref: str
    max_power: int = 2
    capability: str = GIX_CAPABILITY


@dataclass(frozen=True)
class GixReturnCreaturesIntent:
    controller: str
    source_ref: str
    card_refs: tuple[str, ...]
    capability: str = GIX_CAPABILITY


@dataclass(frozen=True)
class GixSacrificeGreatestIntent:
    controller: str
    source_ref: str
    opponent: str
    chosen_ref: str = ""
    capability: str = GIX_CAPABILITY


P2_B6_36_INTENT_TYPES = (
    GandalfRecordModeIntent,
    GandalfTapUntapIntent,
    GandalfDamageOpponentsIntent,
    GandalfCopySpellIntent,
    GandalfTopLibraryIntent,
    GixCountersLifelinkIntent,
    GixDestroySmallIntent,
    GixReturnCreaturesIntent,
    GixSacrificeGreatestIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_gandalf_record_mode(
    sink: Any,
    intent: GandalfRecordModeIntent,
) -> tuple[str, dict[str, Any]]:
    _record_gandalf_mode(
        sink,
        intent.controller,
        intent.source_object_id,
        intent.source_ref,
        intent.mode,
    )
    return intent.controller, {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "chosen_modes": list(
            gandalf_chosen_modes(
                sink, intent.controller, intent.source_object_id, intent.source_ref
            )
        ),
    }


def _execute_gandalf_tap_untap(
    sink: Any,
    intent: GandalfTapUntapIntent,
) -> tuple[str, dict[str, Any]]:
    details: dict[str, Any] = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "mode": GANDALF_MODE_TAP_UNTAP,
        "target_ref": intent.target_ref,
        "action": intent.action,
        "changed": False,
    }
    if intent.action in ("tap", "untap") and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None and _is_battlefield_permanent(sink, card):
            card.tapped = intent.action == "tap"
            details["changed"] = True
            details["tapped"] = bool(card.tapped)
    _log_event(
        sink,
        intent.controller,
        GANDALF_EVENT,
        f"{GANDALF_NAME}: {intent.action} {intent.target_ref or 'none'}",
        details,
    )
    return intent.controller, details


def _execute_gandalf_damage_opponents(
    sink: Any,
    intent: GandalfDamageOpponentsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    damaged: dict[str, int] = {}
    for seat in _ordered_seats(state, intent.controller):
        if seat == intent.controller:
            continue
        pstate = players.get(seat)
        if pstate is None or not getattr(pstate, "in_game", True):
            continue
        pstate.life = int(getattr(pstate, "life", 40)) - int(intent.amount)
        damaged[seat] = int(intent.amount)
    details = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "mode": GANDALF_MODE_DAMAGE_OPPONENTS,
        "amount": int(intent.amount),
        "damaged_players": damaged,
    }
    _log_event(
        sink,
        intent.controller,
        GANDALF_EVENT,
        f"{GANDALF_NAME}: dealt {intent.amount} damage to {len(damaged)} opponent(s)",
        details,
    )
    return intent.controller, details


def _execute_gandalf_copy_spell(
    sink: Any,
    intent: GandalfCopySpellIntent,
) -> tuple[str, dict[str, Any]]:
    from ..model import StackItem

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    details: dict[str, Any] = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "mode": GANDALF_MODE_COPY_SPELL,
        "target_stack_ref": intent.target_stack_ref,
        "copied": False,
        "copy_ref": None,
    }
    if not isinstance(stack, list) or not intent.target_stack_ref:
        _log_event(
            sink,
            intent.controller,
            GANDALF_EVENT,
            f"{GANDALF_NAME}: copy spell skipped (no valid target)",
            details,
        )
        return intent.controller, details

    target_item = next(
        (s for s in stack if str(getattr(s, "ref", "")) == intent.target_stack_ref),
        None,
    )
    if (
        target_item is None
        or str(getattr(target_item, "controller", "")) != intent.controller
        or not _is_instant_or_sorcery_stack_item(sink, target_item)
    ):
        _log_event(
            sink,
            intent.controller,
            GANDALF_EVENT,
            f"{GANDALF_NAME}: copy spell skipped (target illegal)",
            details,
        )
        return intent.controller, details

    copy_index = len(stack) + 1
    base_id = str(getattr(target_item, "stack_id", copy_index))
    copy_stack_id = f"{base_id}-copy-{copy_index}"
    copy_ref = f"{target_item.ref}#copy-{copy_index}"
    orig_ctx = dict(getattr(target_item, "context", None) or {})
    orig_ctx["is_copy"] = True
    orig_ctx["copied_from"] = str(target_item.ref)
    if intent.new_targets:
        orig_ctx["targets"] = list(intent.new_targets)
    copy_item = StackItem(
        ref=copy_ref,
        stack_id=copy_stack_id,
        label=f"{target_item.label} (Copy)",
        kind=str(target_item.kind),
        controller=intent.controller,
        source_object_id=getattr(target_item, "source_object_id", None),
        context=orig_ctx,
    )
    stack.append(copy_item)
    details["copied"] = True
    details["copy_ref"] = copy_ref
    details["new_targets"] = list(intent.new_targets)
    _log_event(
        sink,
        intent.controller,
        GANDALF_EVENT,
        f"{GANDALF_NAME}: copied {target_item.ref} as {copy_ref}",
        details,
    )
    return intent.controller, details


def _execute_gandalf_top_library(
    sink: Any,
    intent: GandalfTopLibraryIntent,
) -> tuple[str, dict[str, Any]]:
    card = _card_by_object_id_or_ref(sink, intent.source_object_id) or _card_by_ref(
        sink, intent.source_ref
    )
    details: dict[str, Any] = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "mode": GANDALF_MODE_TOP_LIBRARY,
        "moved": False,
    }
    if card is not None and getattr(card, "zone", None) == "battlefield":
        owner = str(getattr(card, "owner", None) or intent.controller)
        _move_card_to_zone(sink, card, "library", owner, to_top=True)
        _clear_gandalf_modes(
            sink, intent.controller, intent.source_object_id, intent.source_ref
        )
        details["moved"] = True
        details["owner"] = owner
    _log_event(
        sink,
        intent.controller,
        GANDALF_EVENT,
        f"{GANDALF_NAME}: put on top of owner's library (moved={details['moved']})",
        details,
    )
    return intent.controller, details


def _execute_gix_counters_lifelink(
    sink: Any,
    intent: GixCountersLifelinkIntent,
) -> tuple[str, dict[str, Any]]:
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": GIX_MODE_COUNTERS_LIFELINK,
        "target_ref": intent.target_ref,
        "counters_added": 0,
        "granted_lifelink": False,
    }
    if intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None and _is_battlefield_creature(sink, card):
            counters = getattr(card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                setattr(card, "counters", counters)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + int(intent.counters)
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = {}
                setattr(card, "annotations", ann)
            ann[GIX_LIFELINK_ANNOTATION] = turn_seq
            kws = ann.get("keywords")
            if isinstance(kws, list):
                if "lifelink" not in kws:
                    kws.append("lifelink")
            else:
                ann["keywords"] = ["lifelink"]
            details["counters_added"] = int(intent.counters)
            details["granted_lifelink"] = True
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GIX_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GIX_EVENT,
        f"{GIX_NAME}: counters/lifelink on {intent.target_ref or 'none'}",
        details,
    )
    return intent.controller, details


def _execute_gix_destroy_small(
    sink: Any,
    intent: GixDestroySmallIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    targets = [
        card
        for card in cards.values()
        if _is_battlefield_creature(sink, card)
        and _card_power(sink, card) <= int(intent.max_power)
    ]
    targets.sort(key=lambda c: str(getattr(c, "ref", "")))
    destroyed_refs: list[str] = []
    prevented_refs: list[str] = []
    for creature in targets:
        if _has_indestructible(sink, creature):
            prevented_refs.append(str(creature.ref))
            continue
        owner = str(getattr(creature, "owner", None) or intent.controller)
        _move_card_via_engine_or_state(sink, creature, "graveyard", owner)
        destroyed_refs.append(str(creature.ref))
    details = {
        "source_ref": intent.source_ref,
        "mode": GIX_MODE_DESTROY_SMALL,
        "max_power": int(intent.max_power),
        "destroyed_refs": destroyed_refs,
        "prevented_refs": prevented_refs,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GIX_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GIX_EVENT,
        f"{GIX_NAME}: destroyed {len(destroyed_refs)} creature(s) with power <= {intent.max_power}",
        details,
    )
    return intent.controller, details


def _execute_gix_return_creatures(
    sink: Any,
    intent: GixReturnCreaturesIntent,
) -> tuple[str, dict[str, Any]]:
    returned_refs: list[str] = []
    for ref in intent.card_refs[:2]:
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "graveyard"
            and str(getattr(card, "owner", "") or "") == intent.controller
            and _is_creature_card(sink, card)
        ):
            _move_card_via_engine_or_state(sink, card, "hand", intent.controller)
            returned_refs.append(str(card.ref))
    details = {
        "source_ref": intent.source_ref,
        "mode": GIX_MODE_RETURN_CREATURES,
        "returned_refs": returned_refs,
    }
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GIX_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GIX_EVENT,
        f"{GIX_NAME}: returned {len(returned_refs)} creature card(s) to hand",
        details,
    )
    return intent.controller, details


def _execute_gix_sacrifice_greatest(
    sink: Any,
    intent: GixSacrificeGreatestIntent,
) -> tuple[str, dict[str, Any]]:
    tied = tied_greatest_power_creatures(sink, intent.opponent)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": GIX_MODE_OPPONENTS_SACRIFICE,
        "opponent": intent.opponent,
        "sacrificed_ref": None,
    }
    if tied:
        target_ref = intent.chosen_ref if intent.chosen_ref in tied else tied[0]
        card = _card_by_ref(sink, target_ref)
        if card is not None and _is_battlefield_creature(sink, card):
            owner = str(getattr(card, "owner", None) or intent.opponent)
            _move_card_via_engine_or_state(sink, card, "graveyard", owner)
            details["sacrificed_ref"] = str(card.ref)
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GIX_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GIX_EVENT,
        f"{GIX_NAME}: {intent.opponent} sacrificed {details['sacrificed_ref'] or 'none'}",
        details,
    )
    return intent.controller, details


def execute_p2_b6_36_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GandalfRecordModeIntent):
        return _execute_gandalf_record_mode(sink, intent)
    if isinstance(intent, GandalfTapUntapIntent):
        return _execute_gandalf_tap_untap(sink, intent)
    if isinstance(intent, GandalfDamageOpponentsIntent):
        return _execute_gandalf_damage_opponents(sink, intent)
    if isinstance(intent, GandalfCopySpellIntent):
        return _execute_gandalf_copy_spell(sink, intent)
    if isinstance(intent, GandalfTopLibraryIntent):
        return _execute_gandalf_top_library(sink, intent)
    if isinstance(intent, GixCountersLifelinkIntent):
        return _execute_gix_counters_lifelink(sink, intent)
    if isinstance(intent, GixDestroySmallIntent):
        return _execute_gix_destroy_small(sink, intent)
    if isinstance(intent, GixReturnCreaturesIntent):
        return _execute_gix_return_creatures(sink, intent)
    if isinstance(intent, GixSacrificeGreatestIntent):
        return _execute_gix_sacrifice_greatest(sink, intent)
    raise TypeError(f"Unsupported p2_b6_36 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_36_OPS:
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
