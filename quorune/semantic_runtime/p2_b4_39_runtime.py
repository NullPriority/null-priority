"""Stage B semantic runtime for P2 Batch 4 ``p2-sb-159`` (``p2-b4-39``).

Cards:
1. ``Leonin Arbiter`` (``a33f6070-590c-4be8-9180-b1ac2608cbc4``)
   "Players can't search libraries. Any player may pay {2} for that player to
   ignore this effect until end of turn."
   - CR 701.19: Prevents all players from searching any library while on the
     battlefield unless that player has paid {2} for each active Leonin Arbiter
     instance this turn.
   - CR 116.2: Paying {2} is a special action (does not use the stack, cannot
     be responded to).
   - CR 400.7: Ignore riders are scoped to ``(arbiter_object_id, arbiter_ref,
     payer, turn_sequence)`` on ``PlayerState.stats``. If Leonin Arbiter leaves
     the battlefield and returns with a new ``object_id``, prior payments do
     not apply to the new instance.

2. ``Magus of the Abyss`` (``66958c48-3ac7-4f41-aa3e-adacaa24ea4f``)
   "At the beginning of each player's upkeep, destroy target nonartifact
   creature that player controls of their choice. It can't be regenerated."
   - Triggered ability controlled by Magus's controller, firing at the
     beginning of each player's upkeep.
   - The player whose upkeep it is chooses the target nonartifact creature
     they control ("of their choice").
   - Because Magus's controller controls the ability, hexproof protects an
     opponent's creature from being targeted even though that opponent chooses
     the target (2020-08-07 ruling). Shroud also prevents targeting.
   - Indestructible creatures are legal targets but are not destroyed.
   - Destruction cannot be regenerated (ignores regeneration shields).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError


def _type_parts(type_line: str) -> tuple[str, ...]:
    if not type_line:
        return ()
    return tuple(
        token.casefold()
        for token in re.split(r"[\s—–-]+", type_line.strip())
        if token
    )

LEONIN_ARBITER_NAME = "Leonin Arbiter"
LEONIN_ARBITER_HANDLER_ID = "p2-b4-39-leonin-arbiter"
LEONIN_ARBITER_OP = "p2_b4_39_leonin_arbiter_ignore"
LEONIN_ARBITER_CAPABILITY = "static.leonin_arbiter.search_prohibition_pay_ignore"
LEONIN_ARBITER_IGNORE_STATS_KEY = "p2_b4_39_leonin_arbiter_ignores"
LEONIN_ARBITER_EVENT = "p2_b4_39.leonin_arbiter.ignore_paid"
LEONIN_ARBITER_IGNORE_COST = 2

MAGUS_OF_THE_ABYSS_NAME = "Magus of the Abyss"
MAGUS_OF_THE_ABYSS_HANDLER_ID = "p2-b4-39-magus-of-the-abyss"
MAGUS_OF_THE_ABYSS_OP = "p2_b4_39_magus_of_the_abyss_upkeep"
MAGUS_OF_THE_ABYSS_CAPABILITY = "trigger.upkeep.magus_of_the_abyss_destroy_nonartifact"
MAGUS_OF_THE_ABYSS_EVENT = "p2_b4_39.magus_of_the_abyss.upkeep_destroy"

P2_B4_39_OPS: frozenset[str] = frozenset(
    {
        LEONIN_ARBITER_OP,
        MAGUS_OF_THE_ABYSS_OP,
    }
)

_MANA_PAYMENT_ORDER = ("C", "W", "U", "B", "R", "G", "colorless", "generic")


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LeoninArbiterIgnoreIntent:
    """Special action (CR 116.2): ``payer`` pays {2} to ignore one specific
    Leonin Arbiter instance until end of turn.
    """

    payer: str
    arbiter_ref: str
    arbiter_object_id: str = ""
    mana_cost: int = LEONIN_ARBITER_IGNORE_COST
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MagusOfTheAbyssUpkeepIntent:
    """Triggered ability resolution: destroy target nonartifact creature
    controlled by ``upkeep_player`` (chosen by ``upkeep_player``), controlled
    by ``controller``. It can't be regenerated.
    """

    controller: str
    upkeep_player: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int = 0


P2_B4_39_INTENT_TYPES: tuple[type, ...] = (
    LeoninArbiterIgnoreIntent,
    MagusOfTheAbyssUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_state: Any) -> Any:
    return getattr(host_or_state, "state", host_or_state)


def _current_turn_sequence(host_or_state: Any) -> int:
    state = _resolve_state(host_or_state)
    for attr in ("turn_number", "turn_sequence", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return 0


def _card_by_ref_or_id(state: Any, ref_or_id: str) -> Any | None:
    if not ref_or_id:
        return None
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    direct = cards.get(ref_or_id)
    if direct is not None:
        return direct
    for card in cards.values():
        if str(getattr(card, "ref", "") or "") == ref_or_id:
            return card
        if str(getattr(card, "object_id", "") or "") == ref_or_id:
            return card
    return None


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").casefold() == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_name(card: Any) -> str:
    return str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")


def _card_type_line(state: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("type_line"):
        return str(anns["type_line"])
    direct = getattr(card, "type_line", None)
    if direct:
        return str(direct)
    db = getattr(state, "db", None)
    oid = getattr(card, "oracle_id", None)
    if db is not None and oid:
        try:
            row = db.get_by_oracle_id(oid) if hasattr(db, "get_by_oracle_id") else None
            if row is not None and getattr(row, "type_line", None):
                return str(row.type_line)
        except Exception:
            pass
    return ""


def _card_keywords(card: Any) -> set[str]:
    result: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        for kw in raw:
            result.add(str(kw).strip().casefold())
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        ann_kw = anns.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            for kw in ann_kw:
                result.add(str(kw).strip().casefold())
        for flag in ("hexproof", "shroud", "indestructible"):
            if anns.get(flag) is True:
                result.add(flag)
    return result


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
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
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", "") or actor),
                phase=str(getattr(state, "phase", "") or "main1"),
                step=str(getattr(state, "step", "") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _get_mana_pool(pstate: Any) -> dict[str, int] | None:
    for attr in ("mana_pool", "mana"):
        pool = getattr(pstate, attr, None)
        if isinstance(pool, dict):
            return pool
    return None


def _total_available_mana(pool: Mapping[str, Any]) -> int:
    total = 0
    for val in pool.values():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def _deduct_generic_mana(pool: dict[str, Any], amount: int) -> dict[str, int]:
    """Spend ``amount`` generic mana from ``pool`` deterministically.

    Raises ``SemanticNodeError`` if the pool has insufficient mana.
    """
    if amount <= 0:
        return {}
    if _total_available_mana(pool) < amount:
        raise SemanticNodeError(
            f"Insufficient mana to pay {{{amount}}} for {LEONIN_ARBITER_NAME} "
            f"(available={_total_available_mana(pool)})"
        )
    remaining = amount
    spent: dict[str, int] = {}
    keys_ordered = list(_MANA_PAYMENT_ORDER) + [
        k for k in sorted(pool.keys()) if k not in _MANA_PAYMENT_ORDER
    ]
    for key in keys_ordered:
        if remaining <= 0:
            break
        cur = pool.get(key, 0)
        if not isinstance(cur, int) or isinstance(cur, bool) or cur <= 0:
            continue
        take = min(cur, remaining)
        pool[key] = cur - take
        spent[key] = take
        remaining -= take
    return spent


# ---------------------------------------------------------------------------
# 1. Leonin Arbiter helpers
# ---------------------------------------------------------------------------

def active_leonin_arbiters(host_or_state: Any) -> list[Any]:
    """Return all Leonin Arbiter permanents currently on the battlefield."""
    state = _resolve_state(host_or_state)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return []
    result: list[Any] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        anns = getattr(card, "annotations", None)
        is_arbiter = _card_name(card) == LEONIN_ARBITER_NAME
        if isinstance(anns, Mapping) and anns.get("leonin_arbiter_static") is True:
            is_arbiter = True
        if is_arbiter:
            result.append(card)
    result.sort(key=lambda c: (str(getattr(c, "object_id", "")), str(getattr(c, "ref", ""))))
    return result


def has_paid_to_ignore_arbiter(
    host_or_state: Any,
    player: str,
    arbiter: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``player`` has paid {2} to ignore ``arbiter`` (exact
    CR 400.7 ``object_id``) during the given turn.
    """
    state = _resolve_state(host_or_state)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    riders = stats.get(LEONIN_ARBITER_IGNORE_STATS_KEY)
    if not isinstance(riders, list):
        return False
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    arb_oid = str(getattr(arbiter, "object_id", "") or "")
    arb_ref = str(getattr(arbiter, "ref", "") or "")
    for entry in riders:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("payer") != player:
            continue
        if entry.get("turn_sequence") != cur_turn:
            continue
        if str(entry.get("arbiter_object_id") or "") != arb_oid:
            continue
        if arb_ref and entry.get("arbiter_ref") and str(entry["arbiter_ref"]) != arb_ref:
            continue
        return True
    return False


def unpaid_leonin_arbiters_for_player(
    host_or_state: Any,
    player: str,
    *,
    turn_sequence: int | None = None,
) -> list[Any]:
    """Return all active Leonin Arbiters that ``player`` has NOT yet paid {2}
    to ignore this turn.
    """
    return [
        arb
        for arb in active_leonin_arbiters(host_or_state)
        if not has_paid_to_ignore_arbiter(
            host_or_state, player, arb, turn_sequence=turn_sequence
        )
    ]


def leonin_arbiter_blocks_search(
    host_or_state: Any,
    player: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if at least one active Leonin Arbiter currently prevents
    ``player`` from searching libraries.
    """
    return bool(
        unpaid_leonin_arbiters_for_player(
            host_or_state, player, turn_sequence=turn_sequence
        )
    )


def clear_leonin_arbiter_ignores_for_turn(
    host_or_state: Any,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Leonin Arbiter ignore riders (cleanup step / end of turn)."""
    state = _resolve_state(host_or_state)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(LEONIN_ARBITER_IGNORE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        if turn_sequence is None:
            removed += len(riders)
            stats[LEONIN_ARBITER_IGNORE_STATS_KEY] = []
        else:
            kept = [
                r
                for r in riders
                if isinstance(r, Mapping) and r.get("turn_sequence") != turn_sequence
            ]
            removed += len(riders) - len(kept)
            stats[LEONIN_ARBITER_IGNORE_STATS_KEY] = kept
    return removed


def _execute_leonin_arbiter_ignore(
    sink: Any,
    intent: LeoninArbiterIgnoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.payer)
    if pstate is None:
        raise SemanticNodeError(f"Unknown payer for {LEONIN_ARBITER_NAME}: {intent.payer}")

    arbiter = _card_by_ref_or_id(state, intent.arbiter_object_id or intent.arbiter_ref)
    if arbiter is None or not _on_battlefield(arbiter):
        raise SemanticNodeError(
            f"{LEONIN_ARBITER_NAME} is not on the battlefield: "
            f"{intent.arbiter_object_id or intent.arbiter_ref}"
        )

    arb_oid = str(getattr(arbiter, "object_id", "") or "")
    arb_ref = str(getattr(arbiter, "ref", "") or "")
    if intent.arbiter_object_id and arb_oid != intent.arbiter_object_id:
        raise SemanticNodeError(
            f"{LEONIN_ARBITER_NAME} changed object_id (CR 400.7): "
            f"expected {intent.arbiter_object_id}, got {arb_oid}"
        )

    pool = _get_mana_pool(pstate)
    spent: dict[str, int] = {}
    if pool is None:
        raise SemanticNodeError(
            f"Player {intent.payer} has no mana pool to pay {{{intent.mana_cost}}} "
            f"for {LEONIN_ARBITER_NAME}"
        )
    spent = _deduct_generic_mana(pool, intent.mana_cost)

    rider = {
        "payer": intent.payer,
        "arbiter_object_id": arb_oid,
        "arbiter_ref": arb_ref,
        "turn_sequence": intent.turn_sequence,
        "mana_cost": intent.mana_cost,
        "mana_spent": spent,
    }
    _ensure_stats_list(pstate, LEONIN_ARBITER_IGNORE_STATS_KEY).append(rider)

    remaining_unpaid = len(
        unpaid_leonin_arbiters_for_player(
            state, intent.payer, turn_sequence=intent.turn_sequence
        )
    )
    details = {
        **rider,
        "special_action": True,
        "uses_stack": False,
        "remaining_unpaid_arbiters": remaining_unpaid,
        "can_search_now": remaining_unpaid == 0,
    }
    _log_event(
        sink,
        intent.payer,
        LEONIN_ARBITER_EVENT,
        f"{intent.payer} paid {{{intent.mana_cost}}} to ignore {LEONIN_ARBITER_NAME} ({arb_ref}) until end of turn",
        details,
    )
    return intent.payer, details


# ---------------------------------------------------------------------------
# 2. Magus of the Abyss helpers
# ---------------------------------------------------------------------------

def _is_nonartifact_creature(state: Any, card: Any) -> bool:
    tl = _card_type_line(state, card)
    parts = set(_type_parts(tl))
    return "creature" in parts and "artifact" not in parts


def legal_magus_upkeep_targets(
    host_or_state: Any,
    upkeep_player: str,
    ability_controller: str,
) -> tuple[str, ...]:
    """Return refs of all legal targets for Magus of the Abyss's upkeep
    trigger: nonartifact creatures controlled by ``upkeep_player`` that can be
    targeted by an ability controlled by ``ability_controller``.

    Per the 2020-08-07 ruling, ``ability_controller`` controls the ability
    even though ``upkeep_player`` chooses the target, so hexproof protects an
    opponent's creature when ``upkeep_player != ability_controller``. Shroud
    always protects. Indestructible creatures remain legal targets.
    """
    state = _resolve_state(host_or_state)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, Mapping):
        return ()
    is_opponent_target = upkeep_player != ability_controller
    legal: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != upkeep_player:
            continue
        if not _is_nonartifact_creature(state, card):
            continue
        kws = _card_keywords(card)
        if "shroud" in kws:
            continue
        if is_opponent_target and "hexproof" in kws:
            continue
        ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
        if ref:
            legal.append(ref)
    legal.sort()
    return tuple(legal)


def _move_to_graveyard(sink: Any, state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            move_fn(oid, "graveyard")
            return
        except TypeError:
            pass
    owner = str(getattr(card, "owner", "") or _card_controller(card))
    old_controller = _card_controller(card)
    old_zone = str(getattr(card, "zone", "") or "battlefield")
    players = getattr(state, "players", None) or {}
    old_p = players.get(old_controller)
    if old_p is not None:
        old_zones = getattr(old_p, "zones", None)
        if isinstance(old_zones, dict):
            zlist = old_zones.get(old_zone)
            if isinstance(zlist, list) and oid in zlist:
                zlist.remove(oid)
    new_p = players.get(owner)
    if new_p is not None:
        new_zones = getattr(new_p, "zones", None)
        if isinstance(new_zones, dict):
            gy = new_zones.setdefault("graveyard", [])
            if oid not in gy:
                gy.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _execute_magus_of_the_abyss_upkeep(
    sink: Any,
    intent: MagusOfTheAbyssUpkeepIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if intent.target_ref is None:
        details = {
            "controller": intent.controller,
            "upkeep_player": intent.upkeep_player,
            "source_ref": intent.source_ref,
            "target_ref": None,
            "destroyed": False,
            "cannot_regenerate": True,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.controller,
            MAGUS_OF_THE_ABYSS_EVENT,
            f"{MAGUS_OF_THE_ABYSS_NAME}: no legal nonartifact creature for {intent.upkeep_player}",
            details,
        )
        return intent.controller, details

    legal = legal_magus_upkeep_targets(state, intent.upkeep_player, intent.controller)
    if intent.target_ref not in legal:
        raise SemanticNodeError(
            f"Illegal target for {MAGUS_OF_THE_ABYSS_NAME}: {intent.target_ref}"
        )
    target = _card_by_ref_or_id(state, intent.target_ref)
    if target is None:
        raise SemanticNodeError(
            f"Target disappeared for {MAGUS_OF_THE_ABYSS_NAME}: {intent.target_ref}"
        )

    kws = _card_keywords(target)
    indestructible = "indestructible" in kws
    anns = getattr(target, "annotations", None)
    had_regen_shield = bool(
        (getattr(target, "regeneration_shields", 0) or 0) > 0
        or (isinstance(anns, Mapping) and anns.get("regeneration_shield"))
    )

    destroyed = False
    if not indestructible:
        _move_to_graveyard(sink, state, target)
        destroyed = True

    details = {
        "controller": intent.controller,
        "upkeep_player": intent.upkeep_player,
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or intent.target_ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_name": _card_name(target),
        "destroyed": destroyed,
        "indestructible": indestructible,
        "cannot_regenerate": True,
        "regeneration_shield_ignored": had_regen_shield and destroyed,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.controller,
        MAGUS_OF_THE_ABYSS_EVENT,
        (
            f"{MAGUS_OF_THE_ABYSS_NAME}: destroyed {details['target_ref']} (can't be regenerated)"
            if destroyed
            else f"{MAGUS_OF_THE_ABYSS_NAME}: targeted {details['target_ref']} (indestructible, not destroyed)"
        ),
        details,
    )
    return intent.controller, details


# ---------------------------------------------------------------------------
# Dispatcher & Stack-effect binding
# ---------------------------------------------------------------------------

def execute_p2_b4_39_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LeoninArbiterIgnoreIntent):
        return _execute_leonin_arbiter_ignore(sink, intent)
    if isinstance(intent, MagusOfTheAbyssUpkeepIntent):
        return _execute_magus_of_the_abyss_upkeep(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_39 intent: {type(intent).__name__}")


def bind_p2_b4_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_39_OPS:
        return None
    state = _resolve_state(host)
    source_id = getattr(item, "source_object_id", None) or getattr(
        item, "card_object_id", None
    )
    source_card = _card_by_ref_or_id(state, str(source_id or ""))
    source_ref = (
        str(getattr(source_card, "ref", "") or "")
        if source_card is not None
        else str(raw_effect.get("_source_ref") or "")
    )
    controller = (
        _card_controller(source_card)
        if source_card is not None
        else str(getattr(item, "controller", "") or raw_effect.get("_controller") or "")
    )
    bound = dict(raw_effect)
    if source_ref:
        bound.setdefault("_source_ref", source_ref)
    if controller:
        bound.setdefault("_controller", controller)
    if op == MAGUS_OF_THE_ABYSS_OP:
        active = str(
            bound.get("upkeep_player")
            or getattr(state, "active_player", "")
            or controller
        )
        bound["upkeep_player"] = active
    return bound
