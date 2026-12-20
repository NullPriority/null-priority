"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-262`` (``p2-b6-22``).

Cards covered:
1. Thunder Salvo (``d3ce7c83-986f-410a-ae00-6c1c1f918a2b``)
   - ``Thunder Salvo deals X damage to target creature, where X is 2 plus the
     number of other spells you've cast this turn.``

2. Auditore Ambush (``72075231-e3b3-46cc-b994-2d95b24cf904``)
   - ``Choose one or both —
     • Return target creature to its owner's hand.
     • Target player searches their library and/or graveyard for a card named
       Ezio, Blade of Vengeance, reveals it, and puts it into their hand. If
       they search their library this way, they shuffle.``
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THUNDER_SALVO_ORACLE_ID = "d3ce7c83-986f-410a-ae00-6c1c1f918a2b"
THUNDER_SALVO_NAME = "Thunder Salvo"
THUNDER_SALVO_TEMPLATE_ID = "p2-b6-22-thunder-salvo-v1"
THUNDER_SALVO_OP = "p2_b6_22_thunder_salvo"
THUNDER_SALVO_HANDLER_ID = "choice.p2_b6_22.thunder_salvo.v1"
THUNDER_SALVO_CAPABILITY = "spell.thunder_salvo.damage_creature_two_plus_other_spells"
THUNDER_SALVO_EVENT = "p2.b6_22.thunder_salvo.resolved"

AUDITORE_AMBUSH_ORACLE_ID = "72075231-e3b3-46cc-b994-2d95b24cf904"
AUDITORE_AMBUSH_NAME = "Auditore Ambush"
AUDITORE_AMBUSH_TEMPLATE_ID = "p2-b6-22-auditore-ambush-v1"
AUDITORE_AMBUSH_OP = "p2_b6_22_auditore_ambush"
AUDITORE_AMBUSH_BOUNCE_OP = "p2_b6_22_auditore_ambush_bounce"
AUDITORE_AMBUSH_PLAYER_OP = "p2_b6_22_auditore_ambush_player"
AUDITORE_AMBUSH_ZONES_OP = "p2_b6_22_auditore_ambush_zones"
AUDITORE_AMBUSH_SEARCH_OP = "p2_b6_22_auditore_ambush_search"
AUDITORE_AMBUSH_MODE_HANDLER_ID = "choice.p2_b6_22.auditore_ambush.mode.v1"
AUDITORE_AMBUSH_BOUNCE_HANDLER_ID = "choice.p2_b6_22.auditore_ambush.bounce.v1"
AUDITORE_AMBUSH_PLAYER_HANDLER_ID = "choice.p2_b6_22.auditore_ambush.player.v1"
AUDITORE_AMBUSH_ZONES_HANDLER_ID = "choice.p2_b6_22.auditore_ambush.zones.v1"
AUDITORE_AMBUSH_SEARCH_HANDLER_ID = "choice.p2_b6_22.auditore_ambush.search.v1"
AUDITORE_AMBUSH_CAPABILITY = "spell.auditore_ambush.modal_bounce_or_search_ezio"
AUDITORE_AMBUSH_BOUNCE_EVENT = "p2.b6_22.auditore_ambush.bounced"
AUDITORE_AMBUSH_SEARCH_EVENT = "p2.b6_22.auditore_ambush.searched"
AUDITORE_AMBUSH_STATS_KEY = "p2_b6_22_auditore_ambush_history"

EZIO_BLADE_OF_VENGEANCE_NAME = "Ezio, Blade of Vengeance"
AUDITORE_MODE_BOUNCE = "bounce"
AUDITORE_MODE_SEARCH = "search_ezio"
AUDITORE_MODE_BOTH = "both"
AUDITORE_ZONE_LIBRARY = "library"
AUDITORE_ZONE_GRAVEYARD = "graveyard"
AUDITORE_ZONE_BOTH = "both"
AUDITORE_OPTION_DECLINE = "decline"

P2_B6_22_ORACLE_IDS: dict[str, str] = {
    THUNDER_SALVO_NAME: THUNDER_SALVO_ORACLE_ID,
    AUDITORE_AMBUSH_NAME: AUDITORE_AMBUSH_ORACLE_ID,
}

P2_B6_22_OPS: frozenset[str] = frozenset(
    {
        THUNDER_SALVO_OP,
        AUDITORE_AMBUSH_OP,
        AUDITORE_AMBUSH_BOUNCE_OP,
        AUDITORE_AMBUSH_PLAYER_OP,
        AUDITORE_AMBUSH_ZONES_OP,
        AUDITORE_AMBUSH_SEARCH_OP,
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
    by_oid = getattr(card_db, "by_oracle_id", None)
    if oid and callable(by_oid):
        try:
            rec = by_oid(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name:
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


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_in_game_player(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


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


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination_zone: str,
    controller: str,
) -> None:
    """Move ``card`` to ``destination_zone`` using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or getattr(card, "owner", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, destination_zone, controller=controller)
        return

    players = getattr(state, "players", None) or {}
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
    dest_player = players.get(controller)
    if dest_player is not None:
        dest_list = dest_player.zones.setdefault(destination_zone, [])
        if oid not in dest_list:
            dest_list.append(oid)
    card.zone = destination_zone
    card.controller = controller
    if destination_zone == "hand":
        card.marked_damage = 0


def _shuffle_player_library(sink: Any, player_seat: str, source_ref: str) -> None:
    """Deterministically shuffle ``player_seat``'s library (CR 701.20)."""
    shuffle_fn = getattr(sink, "shuffle_library", None)
    if callable(shuffle_fn):
        try:
            shuffle_fn(player_seat)
            return
        except TypeError:
            pass
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_seat)
    if pstate is None:
        return
    library = pstate.zones.get("library")
    if not isinstance(library, list) or len(library) <= 1:
        return
    seed_base = getattr(getattr(state, "config", None), "seed", 0)
    rev = getattr(state, "revision", 0)
    digest = hashlib.sha256(
        f"{seed_base}:{rev}:{player_seat}:{source_ref}".encode("utf-8")
    ).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(library)


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_in_game_players(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    seats = [
        str(seat)
        for seat in turn_order
        if seat in players and bool(getattr(players[seat], "in_game", True))
    ]
    return tuple(seats)


def legal_auditore_modes(host_or_query: Any) -> tuple[str, ...]:
    has_creature = bool(legal_battlefield_creatures(host_or_query))
    has_player = bool(legal_in_game_players(host_or_query))
    modes: list[str] = []
    if has_creature:
        modes.append(AUDITORE_MODE_BOUNCE)
    if has_player:
        modes.append(AUDITORE_MODE_SEARCH)
    if has_creature and has_player:
        modes.append(AUDITORE_MODE_BOTH)
    return tuple(modes)


def count_other_spells_cast_this_turn(
    host_or_query: Any,
    controller: str,
    source_ref: str = "",
    source_object_id: str = "",
) -> int:
    """Count spells cast by ``controller`` this turn excluding the current spell."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(host_or_query)

    # 1. Canonical engine turn_history (mirrors quorune.entry_counters)
    turn_history = getattr(state, "turn_history", None)
    if turn_history is not None:
        try:
            from ..turn_history import current_turn_history_events

            spell_events = current_turn_history_events(
                turn_history,
                turn_sequence=turn_seq,
                kind="spell_cast",
            )
            if spell_events:
                source_card = _card_by_object_id_or_ref(host_or_query, source_object_id or source_ref)
                current_incarnation = (
                    getattr(source_card, "logical_object_id", None)
                    if source_card is not None
                    else None
                )
                return sum(
                    1
                    for ev in spell_events
                    if getattr(ev, "actor", None) == controller
                    and (
                        current_incarnation is None
                        or getattr(ev, "object_incarnation", None) != current_incarnation
                    )
                )
        except Exception:
            pass

    # 2. Fallback: state.events stack.cast events for the current turn
    events = getattr(state, "events", None) or ()
    cast_count = 0
    for ev in events:
        if getattr(ev, "turn_sequence", None) != turn_seq:
            continue
        if getattr(ev, "actor", None) != controller:
            continue
        if getattr(ev, "code", None) != "stack.cast":
            continue
        details = getattr(ev, "details", None) or {}
        ev_ref = str(details.get("ref") or details.get("source_ref") or details.get("card_ref") or "")
        ev_oid = str(details.get("object_id") or details.get("card_object_id") or "")
        if source_ref and ev_ref == source_ref:
            continue
        if source_object_id and ev_oid == source_object_id:
            continue
        cast_count += 1
    if cast_count > 0:
        return cast_count

    # 3. Fallback: explicit player.stats counter
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    stats = getattr(pstate, "stats", None) if pstate is not None else None
    if isinstance(stats, Mapping):
        raw = stats.get("spells_cast_this_turn")
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            return raw
    return 0


def compute_thunder_salvo_damage(
    host_or_query: Any,
    controller: str,
    source_ref: str = "",
    source_object_id: str = "",
) -> int:
    """X = 2 plus the number of other spells ``controller`` cast this turn."""
    return 2 + count_other_spells_cast_this_turn(
        host_or_query,
        controller,
        source_ref=source_ref,
        source_object_id=source_object_id,
    )


def legal_ezio_candidates(
    host_or_query: Any,
    player_seat: str,
    search_zones: str,
) -> tuple[str, ...]:
    """Return sorted refs of cards named Ezio, Blade of Vengeance in chosen zones."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_seat)
    if pstate is None:
        return ()
    zones_to_search: tuple[str, ...]
    if search_zones == AUDITORE_ZONE_LIBRARY:
        zones_to_search = ("library",)
    elif search_zones == AUDITORE_ZONE_GRAVEYARD:
        zones_to_search = ("graveyard",)
    else:
        zones_to_search = ("library", "graveyard")
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for zone_name in zones_to_search:
        for oid in pstate.zones.get(zone_name, ()) or ():
            card = cards.get(oid)
            if card is None:
                continue
            name = getattr(card, "printed_name", None) or getattr(card, "name", None) or ""
            if name == EZIO_BLADE_OF_VENGEANCE_NAME and getattr(card, "ref", None):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ThunderSalvoIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    damage: int
    capability: str = THUNDER_SALVO_CAPABILITY


@dataclass(frozen=True)
class AuditoreAmbushBounceIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    capability: str = AUDITORE_AMBUSH_CAPABILITY


@dataclass(frozen=True)
class AuditoreAmbushSearchIntent:
    controller: str
    source_ref: str
    target_player: str
    search_zones: str
    selected_card_ref: str
    capability: str = AUDITORE_AMBUSH_CAPABILITY


P2_B6_22_INTENT_TYPES = (
    ThunderSalvoIntent,
    AuditoreAmbushBounceIntent,
    AuditoreAmbushSearchIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_thunder_salvo(
    sink: Any,
    intent: ThunderSalvoIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "damage": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            THUNDER_SALVO_EVENT,
            f"{THUNDER_SALVO_NAME}: fizzled (target {intent.target_creature_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    amount = max(0, int(intent.damage))
    target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + amount
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "damage": amount,
        "marked_damage_after": target.marked_damage,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        THUNDER_SALVO_EVENT,
        f"{THUNDER_SALVO_NAME}: dealt {amount} damage to {target.ref}",
        details,
    )
    return actor, details


def _execute_auditore_ambush_bounce(
    sink: Any,
    intent: AuditoreAmbushBounceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "returned": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            AUDITORE_AMBUSH_BOUNCE_EVENT,
            f"{AUDITORE_AMBUSH_NAME}: bounce fizzled ({intent.target_creature_ref} not a creature on battlefield)",
            details,
        )
        return actor, details

    owner = str(getattr(target, "owner", None) or actor)
    _move_card_to_zone(sink, target, "hand", controller=owner)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "owner": owner,
        "returned": True,
        "fizzled": False,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, AUDITORE_AMBUSH_STATS_KEY).append(
            {"mode": AUDITORE_MODE_BOUNCE, **details}
        )
    _log_event(
        sink,
        actor,
        AUDITORE_AMBUSH_BOUNCE_EVENT,
        f"{AUDITORE_AMBUSH_NAME}: returned {target.ref} to {owner}'s hand",
        details,
    )
    return actor, details


def _execute_auditore_ambush_search(
    sink: Any,
    intent: AuditoreAmbushSearchIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target_player = intent.target_player
    searched_library = intent.search_zones in (AUDITORE_ZONE_LIBRARY, AUDITORE_ZONE_BOTH)
    searched_graveyard = intent.search_zones in (AUDITORE_ZONE_GRAVEYARD, AUDITORE_ZONE_BOTH)

    if not _is_in_game_player(state, target_player):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_player": target_player,
            "search_zones": intent.search_zones,
            "selected_card_ref": "",
            "found": False,
            "revealed": False,
            "shuffled": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            AUDITORE_AMBUSH_SEARCH_EVENT,
            f"{AUDITORE_AMBUSH_NAME}: search fizzled (player {target_player} not in game)",
            details,
        )
        return actor, details

    found = False
    revealed = False
    moved_ref = ""
    if intent.selected_card_ref:
        card = _card_by_object_id_or_ref(sink, intent.selected_card_ref)
        allowed_zones: set[str] = set()
        if searched_library:
            allowed_zones.add("library")
        if searched_graveyard:
            allowed_zones.add("graveyard")
        if (
            card is not None
            and getattr(card, "zone", None) in allowed_zones
            and getattr(card, "owner", None) == target_player
            and (getattr(card, "printed_name", None) or getattr(card, "name", None))
            == EZIO_BLADE_OF_VENGEANCE_NAME
        ):
            _move_card_to_zone(sink, card, "hand", controller=target_player)
            found = True
            revealed = True
            moved_ref = str(card.ref)

    shuffled = False
    if searched_library:
        _shuffle_player_library(sink, target_player, intent.source_ref)
        shuffled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_player": target_player,
        "search_zones": intent.search_zones,
        "selected_card_ref": moved_ref,
        "found": found,
        "revealed": revealed,
        "shuffled": shuffled,
        "fizzled": False,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, AUDITORE_AMBUSH_STATS_KEY).append(
            {"mode": AUDITORE_MODE_SEARCH, **details}
        )
    _log_event(
        sink,
        actor,
        AUDITORE_AMBUSH_SEARCH_EVENT,
        f"{AUDITORE_AMBUSH_NAME}: {target_player} searched {intent.search_zones} (found={found}, shuffled={shuffled})",
        details,
    )
    return actor, details


def execute_p2_b6_22_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ThunderSalvoIntent):
        return _execute_thunder_salvo(sink, intent)
    if isinstance(intent, AuditoreAmbushBounceIntent):
        return _execute_auditore_ambush_bounce(sink, intent)
    if isinstance(intent, AuditoreAmbushSearchIntent):
        return _execute_auditore_ambush_search(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_22_OPS:
        return None
    controller = str(getattr(item, "controller", None) or raw_effect.get("player") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_ref", None)
        or getattr(item, "ref", None)
        or ""
    )
    source_object_id = str(getattr(item, "source_object_id", None) or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound
