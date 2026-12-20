"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-183`` (``p2-b5-03``).

Cards covered:
1. Chain Lightning (``8785f42f-87b9-4a0a-89ce-ea423649ba9c``)
   - ``Chain Lightning deals 3 damage to any target. Then that player or that
     permanent's controller may pay {R}{R}. If the player does, they may copy
     this spell and may choose a new target for that copy.``

2. Edge of Autumn (``42d86827-6459-42fc-86b6-6eb055604c36``)
   - ``If you control four or fewer lands, search your library for a basic land
     card, put it onto the battlefield tapped, then shuffle.``
   - ``Cycling—Sacrifice a land.``
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CHAIN_LIGHTNING_ORACLE_ID = "8785f42f-87b9-4a0a-89ce-ea423649ba9c"
CHAIN_LIGHTNING_NAME = "Chain Lightning"
CHAIN_LIGHTNING_CAPABILITY = "spell.chain_lightning.damage_and_pay_rr_copy"
CHAIN_LIGHTNING_TEMPLATE_ID = "p2-b5-03-chain-lightning-v1"
CHAIN_LIGHTNING_OP = "p2_b5_03_chain_lightning"
CHAIN_LIGHTNING_HANDLER_ID = "choice.p2_b5_03.chain_lightning.v1"
CHAIN_LIGHTNING_DAMAGE_EVENT = "p2.b5_03.chain_lightning.damaged"

CHAIN_LIGHTNING_COPY_OP = "p2_b5_03_chain_lightning_copy"
CHAIN_LIGHTNING_COPY_HANDLER_ID = "choice.p2_b5_03.chain_lightning_copy.v1"
CHAIN_LIGHTNING_COPY_EVENT = "p2.b5_03.chain_lightning.copied"
CHAIN_LIGHTNING_DECLINE_EVENT = "p2.b5_03.chain_lightning.copy_declined"
CHAIN_LIGHTNING_DAMAGE_AMOUNT = 3
CHAIN_LIGHTNING_COPY_RED_COST = 2

EDGE_OF_AUTUMN_ORACLE_ID = "42d86827-6459-42fc-86b6-6eb055604c36"
EDGE_OF_AUTUMN_NAME = "Edge of Autumn"
EDGE_OF_AUTUMN_CAPABILITY = "spell.edge_of_autumn.conditional_ramp_basic_land"
EDGE_OF_AUTUMN_TEMPLATE_ID = "p2-b5-03-edge-of-autumn-v1"
EDGE_OF_AUTUMN_OP = "p2_b5_03_edge_of_autumn"
EDGE_OF_AUTUMN_HANDLER_ID = "choice.p2_b5_03.edge_of_autumn.v1"
EDGE_OF_AUTUMN_EVENT = "p2.b5_03.edge_of_autumn.resolved"

EDGE_OF_AUTUMN_CYCLING_CAPABILITY = "activated.cycling.sacrifice_land_draw"
EDGE_OF_AUTUMN_CYCLING_TEMPLATE_ID = "p2-b5-03-edge-of-autumn-cycling-v1"
EDGE_OF_AUTUMN_CYCLING_OP = "p2_b5_03_edge_of_autumn_cycling"
EDGE_OF_AUTUMN_CYCLING_HANDLER_ID = "choice.p2_b5_03.edge_of_autumn_cycling.v1"
EDGE_OF_AUTUMN_CYCLING_EVENT = "p2.b5_03.edge_of_autumn.cycled"
EDGE_OF_AUTUMN_MAX_LANDS = 4

P2_B5_03_ORACLE_IDS: dict[str, str] = {
    CHAIN_LIGHTNING_NAME: CHAIN_LIGHTNING_ORACLE_ID,
    EDGE_OF_AUTUMN_NAME: EDGE_OF_AUTUMN_ORACLE_ID,
}

P2_B5_03_OPS: frozenset[str] = frozenset(
    {
        CHAIN_LIGHTNING_OP,
        CHAIN_LIGHTNING_COPY_OP,
        EDGE_OF_AUTUMN_OP,
        EDGE_OF_AUTUMN_CYCLING_OP,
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


def _in_hand(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


def _in_library(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "library"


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


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if any(t in types for t in ("creature", "planeswalker", "battle")):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if any(
            annotations.get(flag) is True
            for flag in ("is_creature", "is_planeswalker", "is_battle")
        ):
            return True
    return False


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if (
        isinstance(annotations, Mapping)
        and annotations.get("is_basic") is True
        and annotations.get("is_land") is True
    ):
        return True
    return False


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
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
) -> bool:
    """Move ``card`` to ``destination`` (using ``ZoneTransitionOwner`` when available)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    dest_controller = controller if controller is not None else _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination, controller=dest_controller, tapped=tapped)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}

    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    target_seat = dest_controller if destination == "battlefield" else card_owner
    dst_pstate = players.get(target_seat) or players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list) and object_id not in dst_list:
                dst_list.append(object_id)

    card.zone = destination
    if destination == "battlefield":
        card.controller = dest_controller
        card.tapped = tapped
    else:
        card.controller = card_owner
        card.tapped = False
    return True


def _shuffle_library(sink: Any, seat: str) -> None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    lib = zones.get("library")
    if not isinstance(lib, list) or len(lib) <= 1:
        return
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        random.Random(0).shuffle(lib)


def _draw_one_card(sink: Any, seat: str) -> str | None:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_oid = str(lib[-1])
    card = _card_by_object_id_or_ref(state, top_oid)
    if card is None:
        lib.pop()
        return None
    _move_card(sink, card, "hand", controller=seat, tapped=False)
    return str(getattr(card, "ref", "") or top_oid)


def _player_red_mana(state: Any, seat: str) -> int:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    return int(pool.get("R", 0) or 0)


def _spend_red_mana(state: Any, seat: str, amount: int) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    available = int(pool.get("R", 0) or 0)
    if available < amount:
        return False
    pool["R"] = available - amount
    return True


def _next_stack_id(state: Any) -> str:
    stack = getattr(state, "stack", None)
    existing = len(stack) if isinstance(stack, list) else 0
    return f"chain_lightning_copy_{existing + 1}"


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_any_targets_for_chain_lightning(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal targets for Chain Lightning: in-game players (seats)
    and creatures/planeswalkers/battles on the battlefield (refs).
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if getattr(pstate, "in_game", True):
            seat_str = str(seat)
            if seat_str and seat_str not in targets:
                targets.append(seat_str)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_damageable_permanent(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in targets:
                targets.append(ref)
    return tuple(targets)


def controlled_land_count(host_or_query: Any, seat: str) -> int:
    """Count lands currently on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land_card(host_or_query, card):
            count += 1
    return count


def legal_lands_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_land_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def legal_basic_lands_in_library(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of basic land cards in ``seat``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _is_basic_land_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def deciding_player_for_target(host_or_query: Any, target_ref: str) -> str:
    """Return the seat that may pay {R}{R} to copy Chain Lightning."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        return target_ref
    card = _card_by_object_id_or_ref(state, target_ref)
    if card is not None:
        return _card_controller(card)
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChainLightningIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ChainLightningCopyIntent:
    actor: str
    source_ref: str
    original_target_ref: str
    pay_rr: bool
    copy_spell: bool
    new_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class EdgeOfAutumnIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    should_search: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class EdgeOfAutumnCyclingIntent:
    actor: str
    source_ref: str
    sacrifice_land_ref: str | None
    turn_sequence: int


P2_B5_03_INTENT_TYPES = (
    ChainLightningIntent,
    ChainLightningCopyIntent,
    EdgeOfAutumnIntent,
    EdgeOfAutumnCyclingIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_03_OPS:
        return None
    if raw_effect.get("p2_b5_03_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_03_version for {op}")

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
        if op == CHAIN_LIGHTNING_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == CHAIN_LIGHTNING_COPY_OP:
            for key in ("original_target_ref", "new_target_ref"):
                if key not in bound and item_ctx.get(key) is not None:
                    bound[key] = str(item_ctx[key]) if item_ctx[key] else None
            for flag in ("pay_rr", "copy_spell"):
                if flag not in bound and flag in item_ctx:
                    bound[flag] = bool(item_ctx[flag])
        elif op == EDGE_OF_AUTUMN_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                raw_card = item_ctx.get("card_ref")
                bound["card_ref"] = str(raw_card) if raw_card else None
        elif op == EDGE_OF_AUTUMN_CYCLING_OP:
            if "sacrifice_land_ref" not in bound and item_ctx.get("sacrifice_land_ref"):
                bound["sacrifice_land_ref"] = str(item_ctx["sacrifice_land_ref"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == CHAIN_LIGHTNING_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_chain_lightning(
    sink: Any,
    intent: ChainLightningIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "damage_dealt": 0,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    players = getattr(state, "players", None) or {}
    if target_ref in players:
        pstate = players[target_ref]
        if not getattr(pstate, "in_game", True):
            details = {
                "source_ref": intent.source_ref,
                "target_ref": target_ref,
                "damage_dealt": 0,
                "reason": "target_player_not_in_game",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        old_life = int(getattr(pstate, "life", 0) or 0)
        pstate.life = old_life - CHAIN_LIGHTNING_DAMAGE_AMOUNT
        details = {
            "source_ref": intent.source_ref,
            "target_kind": "player",
            "target_ref": target_ref,
            "deciding_player": target_ref,
            "damage_dealt": CHAIN_LIGHTNING_DAMAGE_AMOUNT,
            "old_life": old_life,
            "new_life": pstate.life,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DAMAGE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: dealt {CHAIN_LIGHTNING_DAMAGE_AMOUNT} damage to player {target_ref} ({old_life} -> {pstate.life})",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(state, target_ref)
    if target is None or not _on_battlefield(target) or not _is_damageable_permanent(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "damage_dealt": 0,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target_controller = _card_controller(target)
    tl = _card_type_line(sink, target)
    types = type_parts(tl)[0] if tl else ()
    if "creature" in types or (
        isinstance(getattr(target, "annotations", None), Mapping)
        and target.annotations.get("is_creature") is True
    ):
        old_dmg = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = old_dmg + CHAIN_LIGHTNING_DAMAGE_AMOUNT
        target_kind = "creature"
        extra = {"old_marked_damage": old_dmg, "new_marked_damage": target.marked_damage}
    elif "planeswalker" in types:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(target, "counters", counters)
        old_loy = int(counters.get("loyalty", 0) or 0)
        new_loy = max(0, old_loy - CHAIN_LIGHTNING_DAMAGE_AMOUNT)
        counters["loyalty"] = new_loy
        target_kind = "planeswalker"
        extra = {"old_loyalty": old_loy, "new_loyalty": new_loy}
    else:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            setattr(target, "counters", counters)
        old_def = int(counters.get("defense", 0) or 0)
        new_def = max(0, old_def - CHAIN_LIGHTNING_DAMAGE_AMOUNT)
        counters["defense"] = new_def
        target_kind = "battle"
        extra = {"old_defense": old_def, "new_defense": new_def}

    details = {
        "source_ref": intent.source_ref,
        "target_kind": target_kind,
        "target_ref": str(target.ref),
        "deciding_player": target_controller,
        "damage_dealt": CHAIN_LIGHTNING_DAMAGE_AMOUNT,
        "turn_sequence": intent.turn_sequence,
        **extra,
    }
    _log_event(
        sink,
        actor,
        CHAIN_LIGHTNING_DAMAGE_EVENT,
        f"{CHAIN_LIGHTNING_NAME}: dealt {CHAIN_LIGHTNING_DAMAGE_AMOUNT} damage to {target_kind} {target.ref} (controller {target_controller})",
        details,
    )
    return actor, details


def _execute_chain_lightning_copy(
    sink: Any,
    intent: ChainLightningCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.pay_rr:
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": False,
            "copied": False,
            "reason": "declined_payment",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} declined to pay {{R}}{{R}}",
            details,
        )
        return actor, details

    if not _spend_red_mana(state, actor, CHAIN_LIGHTNING_COPY_RED_COST):
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": False,
            "copied": False,
            "reason": "insufficient_red_mana",
            "available_red": _player_red_mana(state, actor),
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} lacked {{R}}{{R}} to copy",
            details,
        )
        return actor, details

    if not intent.copy_spell:
        details = {
            "source_ref": intent.source_ref,
            "original_target_ref": intent.original_target_ref,
            "paid_rr": True,
            "copied": False,
            "reason": "declined_copy",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CHAIN_LIGHTNING_DECLINE_EVENT,
            f"{CHAIN_LIGHTNING_NAME}: {actor} paid {{R}}{{R}} but declined to copy",
            details,
        )
        return actor, details

    chosen_target = intent.new_target_ref or intent.original_target_ref
    from ..model import StackItem

    stack_id = _next_stack_id(state)
    copy_item = StackItem(
        stack_id=stack_id,
        ref=stack_id,
        kind="spell_copy",
        controller=actor,
        label=f"{CHAIN_LIGHTNING_NAME} (Copy)",
        card_object_id=None,
        source_object_id=None,
        targets=[chosen_target] if chosen_target else [],
        context={
            "is_copy": True,
            "copied_from_ref": intent.source_ref,
            "target_ref": chosen_target,
            "effects": [
                {
                    "op": CHAIN_LIGHTNING_OP,
                    "p2_b5_03_version": 1,
                    "_actor": actor,
                    "_source_ref": intent.source_ref,
                    "target_ref": chosen_target,
                }
            ],
        },
    )
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        stack.append(copy_item)
    else:
        state.stack = [copy_item]

    details = {
        "source_ref": intent.source_ref,
        "original_target_ref": intent.original_target_ref,
        "new_target_ref": chosen_target,
        "copy_stack_id": stack_id,
        "paid_rr": True,
        "copied": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CHAIN_LIGHTNING_COPY_EVENT,
        f"{CHAIN_LIGHTNING_NAME}: {actor} paid {{R}}{{R}} and copied spell targeting {chosen_target}",
        details,
    )
    return actor, details


def _execute_edge_of_autumn(
    sink: Any,
    intent: EdgeOfAutumnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.should_search:
        details = {
            "source_ref": intent.source_ref,
            "searched": False,
            "shuffled": False,
            "card_ref": None,
            "reason": "controls_more_than_four_lands",
            "land_count": controlled_land_count(sink, actor),
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            EDGE_OF_AUTUMN_EVENT,
            f"{EDGE_OF_AUTUMN_NAME}: skipped search (more than {EDGE_OF_AUTUMN_MAX_LANDS} lands)",
            details,
        )
        return actor, details

    moved = False
    chosen_ref = intent.card_ref
    if chosen_ref:
        card = _card_by_object_id_or_ref(state, chosen_ref)
        if (
            card is not None
            and _in_library(card)
            and _card_owner(card) == actor
            and _is_basic_land_card(sink, card)
        ):
            moved = _move_card(sink, card, "battlefield", controller=actor, tapped=True)
            chosen_ref = str(getattr(card, "ref", "") or chosen_ref)
        else:
            chosen_ref = None

    _shuffle_library(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "searched": True,
        "shuffled": True,
        "card_ref": chosen_ref,
        "put_onto_battlefield_tapped": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        EDGE_OF_AUTUMN_EVENT,
        (
            f"{EDGE_OF_AUTUMN_NAME}: searched library, put {chosen_ref} onto battlefield tapped, shuffled"
            if moved
            else f"{EDGE_OF_AUTUMN_NAME}: searched library, found no basic land (or failed to find), shuffled"
        ),
        details,
    )
    return actor, details


def _execute_edge_of_autumn_cycling(
    sink: Any,
    intent: EdgeOfAutumnCyclingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.sacrifice_land_ref:
        details = {
            "source_ref": intent.source_ref,
            "cycled": False,
            "reason": "no_land_to_sacrifice",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    source_card = _card_by_object_id_or_ref(state, intent.source_ref)
    if source_card is None or not _in_hand(source_card) or _card_owner(source_card) != actor:
        details = {
            "source_ref": intent.source_ref,
            "cycled": False,
            "reason": "source_not_in_hand",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    land_card = _card_by_object_id_or_ref(state, intent.sacrifice_land_ref)
    if (
        land_card is None
        or not _on_battlefield(land_card)
        or _card_controller(land_card) != actor
        or not _is_land_card(sink, land_card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "sacrifice_land_ref": intent.sacrifice_land_ref,
            "cycled": False,
            "reason": "illegal_land_to_sacrifice",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    sacrificed_ref = str(getattr(land_card, "ref", "") or intent.sacrifice_land_ref)
    _move_card(sink, land_card, "graveyard", controller=_card_owner(land_card), tapped=False)
    _move_card(sink, source_card, "graveyard", controller=_card_owner(source_card), tapped=False)
    drawn_ref = _draw_one_card(sink, actor)

    details = {
        "source_ref": str(getattr(source_card, "ref", "") or intent.source_ref),
        "sacrificed_land_ref": sacrificed_ref,
        "discarded": True,
        "drawn_card_ref": drawn_ref,
        "empty_library": drawn_ref is None,
        "cycled": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        EDGE_OF_AUTUMN_CYCLING_EVENT,
        f"{EDGE_OF_AUTUMN_NAME}: cycled by sacrificing {sacrificed_ref}, drew {drawn_ref or 'none'}",
        details,
    )
    return actor, details


def execute_p2_b5_03_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ChainLightningIntent):
        return _execute_chain_lightning(sink, intent)
    if isinstance(intent, ChainLightningCopyIntent):
        return _execute_chain_lightning_copy(sink, intent)
    if isinstance(intent, EdgeOfAutumnIntent):
        return _execute_edge_of_autumn(sink, intent)
    if isinstance(intent, EdgeOfAutumnCyclingIntent):
        return _execute_edge_of_autumn_cycling(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_03 intent: {type(intent).__name__}")
