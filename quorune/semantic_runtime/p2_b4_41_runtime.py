"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-161`` (``p2-b4-41``).

Cards covered:
1. Gwafa Hazid, Profiteer (``7ba31f45-c178-4bac-ab7b-5ba4d050133c``)
   - ``{W}{U}, {T}: Put a bribery counter on target creature you don't control.
     Its controller draws a card.`` (CR 115.1a, 121.1, 122.1, 602.2, 608.2b)
   - ``Creatures with bribery counters on them can't attack or block.``
     (CR 508.1c, 509.1b, 604.1, 611.3b)
     Note: adding a bribery counter to an already-declared attacker or blocker
     does not remove it from combat; removing all Gwafa Hazid permanents from
     the battlefield leaves existing bribery counters in place while lifting
     the attack/block restriction (official rulings 39123, 39124).

2. Oath of Druids (``cf0dcb27-f02e-4065-81dc-75fbbb09ea3f``)
   - ``At the beginning of each player's upkeep, that player chooses target
     player who controls more creatures than they do and is their opponent.
     The first player may reveal cards from the top of their library until
     they reveal a creature card. If the first player does, that player puts
     that card onto the battlefield and all other cards revealed this way into
     their graveyard.`` (CR 115.1d, 400.7, 503.1a, 603.2, 608.2b, 701.16)
     Official rulings 65552, 65553: the targeted player must be an opponent
     who strictly controls more creatures than the active player both when
     chosen and on resolution.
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

GWAFA_HAZID_ORACLE_ID = "7ba31f45-c178-4bac-ab7b-5ba4d050133c"
GWAFA_HAZID_NAME = "Gwafa Hazid, Profiteer"
GWAFA_BRIBE_OP = "p2_b4_41_gwafa_hazid_bribe"
GWAFA_BRIBE_HANDLER_ID = "choice.p2_b4_41.gwafa_hazid_bribe.v1"
GWAFA_BRIBE_CAPABILITY = "activated.gwafa_hazid.bribery_counter_draw"
GWAFA_BRIBE_EVENT = "p2.b4_41.gwafa_hazid.bribe_resolved"
GWAFA_BRIBE_FIZZLE_EVENT = "p2.b4_41.gwafa_hazid.bribe_fizzled"
BRIBERY_COUNTER_KIND = "bribery"

GWAFA_RESTRICTION_OP = "p2_b4_41_gwafa_hazid_restriction"
GWAFA_RESTRICTION_HANDLER_ID = "choice.p2_b4_41.gwafa_hazid_restriction.v1"
GWAFA_RESTRICTION_CAPABILITY = "static.gwafa_hazid.bribery_counter_cant_attack_or_block"
GWAFA_RESTRICTION_EVENT = "p2.b4_41.gwafa_hazid.restriction_recorded"
GWAFA_RESTRICTION_STATS_KEY = "p2_b4_41_gwafa_hazid_static_states"

OATH_OF_DRUIDS_ORACLE_ID = "cf0dcb27-f02e-4065-81dc-75fbbb09ea3f"
OATH_OF_DRUIDS_NAME = "Oath of Druids"
OATH_OF_DRUIDS_OP = "p2_b4_41_oath_of_druids"
OATH_OF_DRUIDS_HANDLER_ID = "choice.p2_b4_41.oath_of_druids.v1"
OATH_OF_DRUIDS_CAPABILITY = "trigger.oath_of_druids.upkeep_reveal_creature_to_battlefield"
OATH_OF_DRUIDS_EVENT = "p2.b4_41.oath_of_druids.resolved"
OATH_OF_DRUIDS_DECLINE_EVENT = "p2.b4_41.oath_of_druids.declined"
OATH_OF_DRUIDS_FIZZLE_EVENT = "p2.b4_41.oath_of_druids.fizzled"
OATH_OF_DRUIDS_REVEAL_CHOICES: tuple[str, ...] = ("reveal", "decline")

P2_B4_41_ORACLE_IDS: dict[str, str] = {
    GWAFA_HAZID_NAME: GWAFA_HAZID_ORACLE_ID,
    OATH_OF_DRUIDS_NAME: OATH_OF_DRUIDS_ORACLE_ID,
}

P2_B4_41_OPS: frozenset[str] = frozenset(
    {
        GWAFA_BRIBE_OP,
        GWAFA_RESTRICTION_OP,
        OATH_OF_DRUIDS_OP,
    }
)


# ---------------------------------------------------------------------------
# State / card query helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    if hasattr(host_or_query, "state"):
        return host_or_query.state
    return host_or_query


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not isinstance(ref, str) or not ref:
        return None
    state = _resolve_state(host_or_query)
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    if not isinstance(object_id, str) or not object_id:
        return None
    state = _resolve_state(host_or_query)
    return state.cards.get(object_id)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    supertypes, types, _subtypes = type_parts(tl)
    _ = supertypes
    return "creature" in types


def _card_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    return {}


def _bribery_counter_count(card: Any) -> int:
    if card is None:
        return 0
    raw = _card_counters(card).get(BRIBERY_COUNTER_KIND, 0)
    return int(raw) if isinstance(raw, int) and raw > 0 else 0


def _add_counter(sink: Any, card: Any, kind: str, amount: int = 1) -> int:
    if amount <= 0:
        return _bribery_counter_count(card)
    add_fn = getattr(sink, "add_counter", None)
    if callable(add_fn):
        try:
            add_fn(card.object_id, kind, amount)
            return int(_card_counters(card).get(kind, amount))
        except Exception:
            pass
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        setattr(card, "counters", counters)
    new_count = int(counters.get(kind, 0)) + amount
    counters[kind] = new_count
    return new_count


def _log_event(sink: Any, actor: str, kind: str, message: str, details: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, kind, message, details)
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            {
                "kind": kind,
                "actor": actor,
                "message": message,
                "details": dict(details),
            }
        )


def _move_card(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    reason: str = "",
) -> Any:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        if destination == "battlefield" and controller is not None:
            return move_fn(card.object_id, destination, controller=controller)
        return move_fn(card.object_id, destination)
    # Fallback direct state mutation for lightweight mocks
    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    old_owner = getattr(card, "owner", None)
    old_ctrl = getattr(card, "controller", old_owner)
    for seat in (old_ctrl, old_owner):
        if seat and seat in state.players:
            zmap = getattr(state.players[seat], "zones", {})
            if isinstance(zmap, dict) and old_zone in zmap:
                lst = zmap[old_zone]
                if card.object_id in lst:
                    lst.remove(card.object_id)
    target_seat = controller if destination == "battlefield" and controller else old_owner
    card.zone = destination
    if destination == "battlefield" and controller is not None:
        card.controller = controller
    elif destination in ("graveyard", "hand", "library", "exile"):
        card.controller = old_owner
    if target_seat and target_seat in state.players:
        zmap = getattr(state.players[target_seat], "zones", {})
        if isinstance(zmap, dict):
            zmap.setdefault(destination, []).append(card.object_id)
    _ = reason
    return card


def _draw_one_card(sink: Any, player: str, *, reason: str = "") -> str | None:
    """Draw a single card for ``player`` using ``sink`` helpers or ``library[-1]``."""
    draw_cards_fn = getattr(sink, "draw_cards", None)
    if callable(draw_cards_fn):
        try:
            draw_cards_fn(player, 1)
            return player
        except Exception:
            pass
    draw_fn = getattr(sink, "draw", None)
    if callable(draw_fn):
        try:
            draw_fn(player)
            return player
        except Exception:
            pass
    state = _resolve_state(sink)
    player_state = state.players.get(player)
    if player_state is None:
        return None
    zones = getattr(player_state, "zones", {})
    library = zones.get("library", []) if isinstance(zones, dict) else []
    if not library:
        return None
    top_oid = library[-1]
    card = state.cards.get(top_oid)
    if card is None:
        return None
    _move_card(sink, card, "hand", reason=reason)
    return card.ref


def _is_gwafa_hazid(card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "oracle_id", None) == GWAFA_HAZID_ORACLE_ID:
        return True
    return getattr(card, "printed_name", None) == GWAFA_HAZID_NAME


def _in_game_players_apnap(host_or_query: Any, active_player: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    order = tuple(getattr(state, "turn_order", ()))
    if not order:
        order = tuple(state.players.keys())
    if active_player in order:
        ordered = apnap_order(order, active_player)
    else:
        ordered = order
    return tuple(
        seat
        for seat in ordered
        if seat in state.players and bool(getattr(state.players[seat], "in_game", True))
    )


# ---------------------------------------------------------------------------
# Public rule queries: Gwafa Hazid, Profiteer
# ---------------------------------------------------------------------------

def gwafa_hazid_active_on_battlefield(host_or_query: Any) -> bool:
    """Return True iff at least one Gwafa Hazid, Profiteer is on the battlefield."""
    state = _resolve_state(host_or_query)
    for card in state.cards.values():
        if getattr(card, "zone", None) == "battlefield" and _is_gwafa_hazid(card):
            return True
    return False


def creature_has_bribery_counter(card: Any) -> bool:
    """Return True iff ``card`` has at least one bribery counter."""
    return _bribery_counter_count(card) > 0


def gwafa_hazid_legal_target_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of battlefield creatures not controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) == controller:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(refs))


def gwafa_hazid_restriction_reason(
    host_or_query: Any,
    creature: Any,
    action: str,
) -> str | None:
    """Return restriction reason if Gwafa Hazid prevents ``creature`` from
    performing ``action`` (``'attack'`` or ``'block'``), else ``None``."""
    if action not in ("attack", "block"):
        return None
    if creature is None or getattr(creature, "zone", None) != "battlefield":
        return None
    if not _is_creature_card(host_or_query, creature):
        return None
    if not creature_has_bribery_counter(creature):
        return None
    if not gwafa_hazid_active_on_battlefield(host_or_query):
        return None
    return f"Creatures with {BRIBERY_COUNTER_KIND} counters on them can't {action} ({GWAFA_HAZID_NAME})."


def can_declare_as_attacker(host_or_query: Any, creature: Any) -> bool:
    """Return False if Gwafa Hazid prevents ``creature`` from attacking."""
    return gwafa_hazid_restriction_reason(host_or_query, creature, "attack") is None


def can_declare_as_blocker(host_or_query: Any, creature: Any) -> bool:
    """Return False if Gwafa Hazid prevents ``creature`` from blocking."""
    return gwafa_hazid_restriction_reason(host_or_query, creature, "block") is None


def bribery_counter_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of battlefield creatures that currently have bribery counters."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if not creature_has_bribery_counter(card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Public rule queries: Oath of Druids
# ---------------------------------------------------------------------------

def player_creature_count(host_or_query: Any, player: str) -> int:
    """Count battlefield creatures currently controlled by ``player``."""
    state = _resolve_state(host_or_query)
    count = 0
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != player:
            continue
        if _is_creature_card(host_or_query, card):
            count += 1
    return count


def oath_of_druids_legal_targets(host_or_query: Any, first_player: str) -> tuple[str, ...]:
    """Return in-game opponents of ``first_player`` (in APNAP order) who strictly
    control more creatures than ``first_player`` (rulings 65552, 65553)."""
    first_count = player_creature_count(host_or_query, first_player)
    seats = _in_game_players_apnap(host_or_query, first_player)
    return tuple(
        seat
        for seat in seats
        if seat != first_player and player_creature_count(host_or_query, seat) > first_count
    )


def oath_of_druids_target_is_legal(
    host_or_query: Any,
    first_player: str,
    target_player: str,
) -> bool:
    """Check whether ``target_player`` is a legal Oath of Druids target for ``first_player``."""
    if not target_player or target_player == first_player:
        return False
    state = _resolve_state(host_or_query)
    player_state = state.players.get(target_player)
    if player_state is None or not bool(getattr(player_state, "in_game", True)):
        return False
    return player_creature_count(host_or_query, target_player) > player_creature_count(
        host_or_query, first_player
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GwafaHazidBribeIntent:
    controller: str
    source_ref: str
    source_object_id: str | None
    target_ref: str | None
    no_target: bool = False


@dataclass(frozen=True, slots=True)
class GwafaHazidRestrictionIntent:
    controller: str
    source_ref: str
    source_object_id: str | None
    affected_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OathOfDruidsIntent:
    actor: str
    controller: str
    first_player: str
    target_player: str | None
    source_ref: str
    source_object_id: str | None
    do_reveal: bool = False
    no_target: bool = False


P2_B4_41_INTENT_TYPES: tuple[type, ...] = (
    GwafaHazidBribeIntent,
    GwafaHazidRestrictionIntent,
    OathOfDruidsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_41_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_41_OPS:
        return None
    bound = dict(raw_effect)
    controller = getattr(item, "controller", None) or bound.get("player")
    if controller in ("$controller", None, ""):
        controller = getattr(item, "controller", None)
    if isinstance(controller, str) and controller:
        bound.setdefault("_actor", controller)
        bound.setdefault("player", controller)
    source_oid = getattr(item, "source_object_id", None)
    if isinstance(source_oid, str) and source_oid:
        bound.setdefault("_source_object_id", source_oid)
        card = host.state.cards.get(source_oid)
        if card is not None and getattr(card, "ref", None):
            bound.setdefault("_source_ref", card.ref)
    if not bound.get("_source_ref") and getattr(item, "source_ref", None):
        bound["_source_ref"] = item.source_ref
    if op == OATH_OF_DRUIDS_OP:
        active = getattr(host.state, "active_player", None) or controller
        if isinstance(active, str) and active:
            bound.setdefault("upkeep_player", active)
    return bound


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_gwafa_hazid_bribe(
    sink: Any,
    intent: GwafaHazidBribeIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.no_target or not intent.target_ref:
        details = {
            "source": intent.source_ref,
            "target_ref": None,
            "reason": "no_legal_target",
        }
        _log_event(
            sink,
            intent.controller,
            GWAFA_BRIBE_FIZZLE_EVENT,
            f"{GWAFA_HAZID_NAME}: no legal target creature.",
            details,
        )
        return intent.controller, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or getattr(target, "controller", None) == intent.controller
        or not _is_creature_card(sink, target)
    ):
        details = {
            "source": intent.source_ref,
            "target_ref": intent.target_ref,
            "reason": "target_illegal_on_resolution",
        }
        _log_event(
            sink,
            intent.controller,
            GWAFA_BRIBE_FIZZLE_EVENT,
            f"{GWAFA_HAZID_NAME}: ability fizzled because target is no longer legal.",
            details,
        )
        return intent.controller, details

    target_controller = getattr(target, "controller", None)
    new_count = _add_counter(sink, target, BRIBERY_COUNTER_KIND, 1)
    drawn_ref = (
        _draw_one_card(sink, target_controller, reason=GWAFA_BRIBE_OP)
        if isinstance(target_controller, str) and target_controller
        else None
    )
    details = {
        "source": intent.source_ref,
        "target_ref": target.ref,
        "target_controller": target_controller,
        "counter_kind": BRIBERY_COUNTER_KIND,
        "bribery_counter_count": new_count,
        "drawn_card_ref": drawn_ref,
    }
    _log_event(
        sink,
        intent.controller,
        GWAFA_BRIBE_EVENT,
        (
            f"{GWAFA_HAZID_NAME}: put a {BRIBERY_COUNTER_KIND} counter on {target.printed_name}; "
            f"{target_controller} draws a card."
        ),
        details,
    )
    return intent.controller, details


def _execute_gwafa_hazid_restriction(
    sink: Any,
    intent: GwafaHazidRestrictionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    affected = list(bribery_counter_creature_refs(sink))
    record: dict[str, Any] = {
        "kind": GWAFA_RESTRICTION_STATS_KEY,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "active": gwafa_hazid_active_on_battlefield(sink),
        "affected_refs": affected,
    }
    ctrl_state = state.players.get(intent.controller)
    if ctrl_state is not None:
        stats = getattr(ctrl_state, "stats", None)
        if isinstance(stats, dict):
            existing = list(stats.get(GWAFA_RESTRICTION_STATS_KEY, ()))
            existing.append(record)
            stats[GWAFA_RESTRICTION_STATS_KEY] = existing
    _log_event(
        sink,
        intent.controller,
        GWAFA_RESTRICTION_EVENT,
        (
            f"{GWAFA_HAZID_NAME}: static restriction active={record['active']} "
            f"affecting {len(affected)} creature(s) with bribery counters."
        ),
        record,
    )
    return intent.controller, record


def _execute_oath_of_druids(
    sink: Any,
    intent: OathOfDruidsIntent,
) -> tuple[str, dict[str, Any]]:
    if intent.no_target or not intent.target_player:
        details = {
            "source": intent.source_ref,
            "first_player": intent.first_player,
            "target_player": None,
            "reason": "no_legal_target",
        }
        _log_event(
            sink,
            intent.first_player,
            OATH_OF_DRUIDS_FIZZLE_EVENT,
            f"{OATH_OF_DRUIDS_NAME}: no legal opponent controls more creatures.",
            details,
        )
        return intent.first_player, details

    if not oath_of_druids_target_is_legal(sink, intent.first_player, intent.target_player):
        details = {
            "source": intent.source_ref,
            "first_player": intent.first_player,
            "target_player": intent.target_player,
            "reason": "target_illegal_on_resolution",
        }
        _log_event(
            sink,
            intent.first_player,
            OATH_OF_DRUIDS_FIZZLE_EVENT,
            f"{OATH_OF_DRUIDS_NAME}: trigger fizzled because {intent.target_player} no longer qualifies.",
            details,
        )
        return intent.first_player, details

    if not intent.do_reveal:
        details = {
            "source": intent.source_ref,
            "first_player": intent.first_player,
            "target_player": intent.target_player,
            "declined": True,
        }
        _log_event(
            sink,
            intent.first_player,
            OATH_OF_DRUIDS_DECLINE_EVENT,
            f"{OATH_OF_DRUIDS_NAME}: {intent.first_player} declined to reveal.",
            details,
        )
        return intent.first_player, details

    state = _resolve_state(sink)
    player_state = state.players.get(intent.first_player)
    if player_state is None:
        raise SemanticNodeError(f"Unknown first_player: {intent.first_player!r}")

    zones = getattr(player_state, "zones", {})
    library = list(zones.get("library", [])) if isinstance(zones, dict) else []

    revealed_cards: list[Any] = []
    found_creature: Any | None = None
    # Top of library is library[-1].
    for oid in reversed(library):
        card = state.cards.get(oid)
        if card is None:
            continue
        revealed_cards.append(card)
        if _is_creature_card(sink, card):
            found_creature = card
            break

    graveyard_refs: list[str] = []
    creature_ref: str | None = None

    if found_creature is not None:
        _move_card(
            sink,
            found_creature,
            "battlefield",
            controller=intent.first_player,
            reason=OATH_OF_DRUIDS_OP,
        )
        creature_ref = found_creature.ref

    for card in revealed_cards:
        if found_creature is not None and card.object_id == found_creature.object_id:
            continue
        _move_card(sink, card, "graveyard", reason=OATH_OF_DRUIDS_OP)
        graveyard_refs.append(card.ref)

    details = {
        "source": intent.source_ref,
        "first_player": intent.first_player,
        "target_player": intent.target_player,
        "revealed_refs": [c.ref for c in revealed_cards],
        "creature_ref": creature_ref,
        "graveyard_refs": graveyard_refs,
    }
    _log_event(
        sink,
        intent.first_player,
        OATH_OF_DRUIDS_EVENT,
        (
            f"{OATH_OF_DRUIDS_NAME}: {intent.first_player} revealed {len(revealed_cards)} card(s); "
            f"creature={creature_ref}, graveyard={len(graveyard_refs)}."
        ),
        details,
    )
    return intent.first_player, details


def execute_p2_b4_41_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GwafaHazidBribeIntent):
        return _execute_gwafa_hazid_bribe(sink, intent)
    if isinstance(intent, GwafaHazidRestrictionIntent):
        return _execute_gwafa_hazid_restriction(sink, intent)
    if isinstance(intent, OathOfDruidsIntent):
        return _execute_oath_of_druids(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_41 intent: {type(intent).__name__}")
