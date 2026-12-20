"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-184`` (``p2-b5-04``).

Cards covered:
1. Genesis (``15afdd88-05fc-4335-8a55-c6ee702f3bef``)
   - ``At the beginning of your upkeep, if this creature is in your graveyard,
     you may pay {2}{G}. If you do, return target creature card from your
     graveyard to your hand.``

2. 70,000 Light-Years from Home (``9356aee1-3d2b-4d17-8863-663e1ddf56f3``)
   - ``Exile target creature or Spacecraft. Its controller may search their
     library for a basic land card, reveal it, put it into their hand, then
     shuffle.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GENESIS_ORACLE_ID = "15afdd88-05fc-4335-8a55-c6ee702f3bef"
GENESIS_NAME = "Genesis"
GENESIS_CAPABILITY = "trigger.upkeep.genesis_graveyard_pay_return_creature"
GENESIS_TEMPLATE_ID = "p2-b5-04-genesis-v1"
GENESIS_OP = "p2_b5_04_genesis"
GENESIS_HANDLER_ID = "choice.p2_b5_04.genesis.v1"
GENESIS_PAY_EVENT = "p2.b5_04.genesis.paid"
GENESIS_DECLINE_EVENT = "p2.b5_04.genesis.declined"

GENESIS_RETURN_OP = "p2_b5_04_genesis_return"
GENESIS_RETURN_HANDLER_ID = "choice.p2_b5_04.genesis_return.v1"
GENESIS_RETURN_EVENT = "p2.b5_04.genesis.returned"

LIGHT_YEARS_ORACLE_ID = "9356aee1-3d2b-4d17-8863-663e1ddf56f3"
LIGHT_YEARS_NAME = "70,000 Light-Years from Home"
LIGHT_YEARS_CAPABILITY = (
    "spell.light_years.exile_creature_or_spacecraft_controller_search_basic_hand"
)
LIGHT_YEARS_TEMPLATE_ID = "p2-b5-04-light-years-v1"
LIGHT_YEARS_OP = "p2_b5_04_light_years"
LIGHT_YEARS_HANDLER_ID = "choice.p2_b5_04.light_years.v1"
LIGHT_YEARS_EXILE_EVENT = "p2.b5_04.light_years.exiled"

LIGHT_YEARS_SEARCH_OP = "p2_b5_04_light_years_search"
LIGHT_YEARS_SEARCH_HANDLER_ID = "choice.p2_b5_04.light_years_search.v1"
LIGHT_YEARS_REVEAL_EVENT = "p2.b5_04.light_years.basic_land_revealed"
LIGHT_YEARS_SEARCH_EVENT = "p2.b5_04.light_years.searched"

P2_B5_04_ORACLE_IDS: dict[str, str] = {
    GENESIS_NAME: GENESIS_ORACLE_ID,
    LIGHT_YEARS_NAME: LIGHT_YEARS_ORACLE_ID,
}

P2_B5_04_OPS: frozenset[str] = frozenset(
    {
        GENESIS_OP,
        GENESIS_RETURN_OP,
        LIGHT_YEARS_OP,
        LIGHT_YEARS_SEARCH_OP,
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


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_spacecraft(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _supertypes = type_parts(tl)
        if "spacecraft" in subtypes or "spacecraft" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_spacecraft") is True:
        return True
    return False


def _is_creature_or_spacecraft(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) or _is_spacecraft(host_or_query, card)


def _is_basic_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, supertypes = type_parts(tl)
        if "basic" in supertypes and "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_basic_land") is True:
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
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _mana_pool_dict(pstate: Any) -> dict[str, int] | None:
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        return pool
    return None


def can_pay_genesis_cost(host_or_query: Any, actor: str) -> bool:
    """Return True if ``actor`` can pay ``{2}{G}`` from their mana pool."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return False
    pool = _mana_pool_dict(pstate)
    if pool is None:
        return False
    green = int(pool.get("G", 0) or 0)
    if green < 1:
        return False
    total = sum(int(v or 0) for k, v in pool.items() if isinstance(v, int) and v > 0)
    return total >= 3


def _pay_genesis_cost(sink: Any, actor: str) -> bool:
    """Deduct ``{2}{G}`` from ``actor``'s mana pool. Returns False if unable."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return False
    pool = _mana_pool_dict(pstate)
    if pool is None:
        return False
    if int(pool.get("G", 0) or 0) < 1:
        return False
    total = sum(int(v or 0) for k, v in pool.items() if isinstance(v, int) and v > 0)
    if total < 3:
        return False

    # Pay 1 green first.
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    remaining_generic = 2
    # Prefer colorless, then W, U, B, R, G, then any remaining positive keys.
    spend_order = ["C", "W", "U", "B", "R", "G"]
    for key in list(pool.keys()):
        if key not in spend_order:
            spend_order.append(key)
    for key in spend_order:
        if remaining_generic <= 0:
            break
        avail = int(pool.get(key, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining_generic)
        pool[key] = avail - take
        remaining_generic -= take
    return remaining_generic == 0


def _move_card(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with safe fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        if exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        owner.move_card(object_id, destination, **kwargs)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    card_ctrl = controller if controller is not None else _card_controller(card)
    players = getattr(state, "players", None) or {}
    pstate_owner = players.get(card_owner)
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    dst_player = players.get(card_owner) if destination in ("hand", "library", "graveyard") else (players.get(card_ctrl) or pstate_owner)
    if destination == "exile":
        dst_player = players.get(card_owner) or pstate_owner
    if dst_player is not None:
        zones = getattr(dst_player, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get(destination)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination
    if controller is not None:
        card.controller = controller
    if destination == "battlefield":
        card.tapped = False
    return True


def _shuffle_library(sink: Any, seat: str) -> int:
    """Shuffle ``seat``'s library deterministically when RNG is available."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return 0
    lib = zones.get("library")
    if not isinstance(lib, list):
        return 0
    if len(lib) <= 1:
        return len(lib)
    rng = getattr(sink, "rng", None) or getattr(state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        seed = getattr(getattr(state, "config", None), "seed", 0) or 0
        seq = _current_turn_sequence(state)
        local_rng = random.Random(f"p2-b5-04:{seed}:{seq}:{seat}:{len(lib)}")
        local_rng.shuffle(lib)
    return len(lib)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def genesis_in_owner_graveyard(
    host_or_query: Any,
    source_ref: str,
    actor: str,
) -> bool:
    """CR 603.4 intervening-if check: Genesis is in ``actor``'s graveyard."""
    if not source_ref:
        return False
    card = _card_by_object_id_or_ref(host_or_query, source_ref)
    if card is None:
        return False
    return _in_graveyard(card) and _card_owner(card) == actor


def legal_graveyard_creatures_for_player(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return refs of all creature cards in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != owner_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_targets_for_light_years(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures and Spacecrafts currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_or_spacecraft(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_basic_lands_in_library(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return refs of all basic land cards in ``owner_seat``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != owner_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_basic_land_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisIntent:
    actor: str
    source_ref: str
    pay: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GenesisReturnIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LightYearsIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class LightYearsSearchIntent:
    actor: str
    source_ref: str
    card_ref: str | None
    decline: bool
    turn_sequence: int


P2_B5_04_INTENT_TYPES = (
    GenesisIntent,
    GenesisReturnIntent,
    LightYearsIntent,
    LightYearsSearchIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_04_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_04_OPS:
        return None
    if raw_effect.get("p2_b5_04_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_04_version for {op}")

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
        if op == GENESIS_OP:
            if "pay" not in bound and "pay" in item_ctx:
                bound["pay"] = bool(item_ctx["pay"])
            if "card_ref" not in bound and item_ctx.get("card_ref"):
                bound["card_ref"] = str(item_ctx["card_ref"])
        elif op == GENESIS_RETURN_OP:
            if "card_ref" not in bound and item_ctx.get("card_ref"):
                bound["card_ref"] = str(item_ctx["card_ref"])
        elif op == LIGHT_YEARS_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == LIGHT_YEARS_SEARCH_OP:
            if "card_ref" not in bound and "card_ref" in item_ctx:
                raw_cr = item_ctx["card_ref"]
                bound["card_ref"] = str(raw_cr) if raw_cr else None
            if "decline" not in bound and "decline" in item_ctx:
                bound["decline"] = bool(item_ctx["decline"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == LIGHT_YEARS_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target
        elif op == GENESIS_RETURN_OP and "card_ref" not in bound and isinstance(first_target, str):
            bound["card_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_genesis(
    sink: Any,
    intent: GenesisIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not genesis_in_owner_graveyard(sink, intent.source_ref, actor):
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "genesis_not_in_graveyard",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if not intent.pay:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "declined",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            GENESIS_DECLINE_EVENT,
            f"{GENESIS_NAME}: {actor} declined to pay {{2}}{{G}}",
            details,
        )
        return actor, details

    paid = _pay_genesis_cost(sink, actor)
    if not paid:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "reason": "insufficient_mana",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "mana_cost": "{2}{G}",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GENESIS_PAY_EVENT,
        f"{GENESIS_NAME}: {actor} paid {{2}}{{G}}",
        details,
    )
    return actor, details


def _execute_genesis_return(
    sink: Any,
    intent: GenesisReturnIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "card_ref": None,
            "returned": False,
            "reason": "no_creature_card_in_graveyard",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or not _in_graveyard(card)
        or _card_owner(card) != actor
        or not _is_creature_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "card_ref": intent.card_ref,
            "returned": False,
            "reason": "illegal_or_missing_graveyard_creature",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    moved = _move_card(sink, card, "hand")
    details = {
        "source_ref": intent.source_ref,
        "card_ref": str(card.ref),
        "new_object_id": str(getattr(card, "object_id", "") or ""),
        "returned": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GENESIS_RETURN_EVENT,
        f"{GENESIS_NAME}: returned {card.ref} from {actor}'s graveyard to hand",
        details,
    )
    return actor, details


def _execute_light_years(
    sink: Any,
    intent: LightYearsIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "exiled": False,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_or_spacecraft(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    # CR 608.2h: capture last-known controller before exiling.
    target_controller = _card_controller(target)
    old_oid = str(getattr(target, "object_id", "") or "")
    moved = _move_card(
        sink,
        target,
        "exile",
        exiling_controller=actor,
    )
    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(target.ref),
        "old_object_id": old_oid,
        "new_object_id": str(getattr(target, "object_id", "") or ""),
        "target_controller": target_controller,
        "exiling_controller": actor,
        "exiled": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        LIGHT_YEARS_EXILE_EVENT,
        f"{LIGHT_YEARS_NAME}: exiled {target.ref} (last-known controller {target_controller})",
        details,
    )
    return actor, details


def _execute_light_years_search(
    sink: Any,
    intent: LightYearsSearchIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if intent.decline:
        details = {
            "source_ref": intent.source_ref,
            "declined": True,
            "card_ref": None,
            "found": False,
            "shuffled": False,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            LIGHT_YEARS_SEARCH_EVENT,
            f"{LIGHT_YEARS_NAME}: {actor} declined to search library",
            details,
        )
        return actor, details

    found_ref: str | None = None
    found_name: str | None = None
    moved = False
    if intent.card_ref:
        card = _card_by_ref(sink, intent.card_ref)
        if (
            card is not None
            and _in_library(card)
            and _card_owner(card) == actor
            and _is_basic_land_card(sink, card)
        ):
            found_ref = str(card.ref)
            found_name = str(getattr(card, "printed_name", "") or "")
            _log_event(
                sink,
                actor,
                LIGHT_YEARS_REVEAL_EVENT,
                f"{LIGHT_YEARS_NAME}: {actor} revealed basic land {found_name or found_ref}",
                {
                    "source_ref": intent.source_ref,
                    "card_ref": found_ref,
                    "card_name": found_name,
                    "controller": actor,
                    "turn_sequence": intent.turn_sequence,
                },
            )
            moved = _move_card(sink, card, "hand")

    lib_size = _shuffle_library(sink, actor)
    details = {
        "source_ref": intent.source_ref,
        "declined": False,
        "card_ref": found_ref,
        "card_name": found_name,
        "found": moved,
        "shuffled": True,
        "library_size_after": lib_size,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        LIGHT_YEARS_SEARCH_EVENT,
        f"{LIGHT_YEARS_NAME}: {actor} searched library (found={moved}) and shuffled",
        details,
    )
    return actor, details


def execute_p2_b5_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GenesisIntent):
        return _execute_genesis(sink, intent)
    if isinstance(intent, GenesisReturnIntent):
        return _execute_genesis_return(sink, intent)
    if isinstance(intent, LightYearsIntent):
        return _execute_light_years(sink, intent)
    if isinstance(intent, LightYearsSearchIntent):
        return _execute_light_years_search(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_04 intent: {type(intent).__name__}")
