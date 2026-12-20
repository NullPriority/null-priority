"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-287`` (``p2-b6-47``).

Cards covered:
1. Sokenzan Smelter (Creature — Goblin Artificer)
   - ``At the beginning of combat on your turn, you may pay {1} and sacrifice
     an artifact. If you do, create a 3/1 red Construct artifact creature
     token with haste.``

2. Blessed Defiance (Instant)
   - ``Target creature you control gets +2/+0 and gains lifelink until end of
     turn. When that creature dies this turn, create a 1/1 white Spirit
     creature token with flying.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SOKENZAN_SMELTER_NAME = "Sokenzan Smelter"
SOKENZAN_SMELTER_TEMPLATE_ID = "p2-b6-47-sokenzan-smelter-v1"
SOKENZAN_SMELTER_OP = "p2_b6_47_sokenzan_smelter"
SOKENZAN_SMELTER_HANDLER_ID = "choice.p2_b6_47.sokenzan_smelter.v1"
SOKENZAN_SMELTER_CAPABILITY = "trigger.sokenzan_smelter.begin_combat_pay_sac_artifact_construct"
SOKENZAN_SMELTER_EVENT = "p2.b6_47.sokenzan_smelter.resolved"

BLESSED_DEFIANCE_NAME = "Blessed Defiance"
BLESSED_DEFIANCE_TEMPLATE_ID = "p2-b6-47-blessed-defiance-v1"
BLESSED_DEFIANCE_OP = "p2_b6_47_blessed_defiance"
BLESSED_DEFIANCE_HANDLER_ID = "choice.p2_b6_47.blessed_defiance.v1"
BLESSED_DEFIANCE_CAPABILITY = "spell.blessed_defiance.pump_lifelink_delayed_dies_spirit"
BLESSED_DEFIANCE_EVENT = "p2.b6_47.blessed_defiance.resolved"
BLESSED_DEFIANCE_DIES_EVENT = "p2.b6_47.blessed_defiance.spirit_created"
BLESSED_DEFIANCE_STATS_KEY = "p2_b6_47_blessed_defiance_riders"
BLESSED_DEFIANCE_RIDER_KIND = "p2_b6_47_blessed_defiance_rider"

MANA_PAYMENT_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")

P2_B6_47_OPS: frozenset[str] = frozenset(
    {
        SOKENZAN_SMELTER_OP,
        BLESSED_DEFIANCE_OP,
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


def _is_battlefield_artifact(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "artifact" in _card_types(host_or_query, card)
    )


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "creature" in _card_types(host_or_query, card)
    )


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


def _next_token_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while f"tok-{prefix}-{idx}" in cards:
        idx += 1
    return f"tok-{prefix}-{idx}"


def _create_token(
    sink: Any,
    *,
    controller: str,
    prefix: str,
    printed_name: str,
    type_line: str,
    colors: tuple[str, ...],
    power: str,
    toughness: str,
    keywords: tuple[str, ...],
) -> Any:
    from ..model import CardInstance

    state = _resolve_state(sink)
    oid = _next_token_object_id(state, prefix)
    turn_seq = _current_turn_sequence(state)
    token = CardInstance(
        object_id=oid,
        ref=f"obj:{oid}",
        oracle_id="",
        printed_name=printed_name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "colors": list(colors),
            "power": power,
            "toughness": toughness,
            "keywords": list(keywords),
            "is_token": True,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", None) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for pstate in players.values():
            src_zone = pstate.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False
    dest_player = players.get(owner)
    if dest_player is not None:
        gy = dest_player.zones.setdefault("graveyard", [])
        if oid not in gy:
            gy.append(oid)


def _mana_pool_total(pstate: Any) -> int:
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    total = 0
    for amount in pool.values():
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            total += amount
    return total


def _spend_generic_mana(pstate: Any, amount: int) -> str | None:
    """Spend ``amount`` generic mana from ``pstate.mana_pool``, preferring ``"C"``."""
    if amount <= 0:
        return ""
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return None
    if _mana_pool_total(pstate) < amount:
        return None
    remaining = amount
    spent_keys: list[str] = []
    ordered_keys = list(MANA_PAYMENT_ORDER) + [
        str(k) for k in sorted(pool.keys()) if k not in MANA_PAYMENT_ORDER
    ]
    for key in ordered_keys:
        if remaining <= 0:
            break
        avail = pool.get(key, 0)
        if not isinstance(avail, int) or isinstance(avail, bool) or avail <= 0:
            continue
        take = min(avail, remaining)
        pool[key] = avail - take
        remaining -= take
        spent_keys.append(key)
    return ",".join(spent_keys) if remaining == 0 else None


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def can_pay_generic_mana(host_or_query: Any, controller: str, amount: int = 1) -> bool:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    return _mana_pool_total(pstate) >= amount


def legal_controlled_artifacts(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_artifact(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def pending_blessed_defiance_riders(
    host_or_query: Any,
    *,
    object_id: str = "",
    card_ref: str = "",
    turn_sequence: int | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    matches: list[tuple[str, dict[str, Any]]] = []
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(BLESSED_DEFIANCE_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if rider.get("triggered"):
                continue
            if rider.get("turn_sequence") != cur_turn:
                continue
            oid_match = bool(object_id) and rider.get("target_object_id") == object_id
            ref_match = bool(card_ref) and rider.get("target_ref") == card_ref
            if oid_match or ref_match:
                matches.append((str(seat), rider))
    return matches


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SokenzanSmelterIntent:
    controller: str
    source_ref: str
    artifact_ref: str = ""  # empty = decline
    capability: str = SOKENZAN_SMELTER_CAPABILITY


@dataclass(frozen=True)
class BlessedDefianceIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = BLESSED_DEFIANCE_CAPABILITY


@dataclass(frozen=True)
class BlessedDefianceDiesTriggerIntent:
    controller: str
    source_ref: str
    died_object_id: str
    died_ref: str
    turn_sequence: int
    capability: str = BLESSED_DEFIANCE_CAPABILITY


P2_B6_47_INTENT_TYPES = (
    SokenzanSmelterIntent,
    BlessedDefianceIntent,
    BlessedDefianceDiesTriggerIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_sokenzan_smelter(
    sink: Any,
    intent: SokenzanSmelterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if not intent.artifact_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": "",
            "declined": True,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: declined to pay {{1}} and sacrifice an artifact",
            details,
        )
        return actor, details

    pstate = (getattr(state, "players", None) or {}).get(actor)
    target = _card_by_object_id_or_ref(sink, intent.artifact_ref)
    if (
        pstate is None
        or target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_artifact(sink, target)
        or _mana_pool_total(pstate) < 1
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": intent.artifact_ref,
            "declined": False,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: could not pay {{1}} and sacrifice {intent.artifact_ref}",
            details,
        )
        return actor, details

    paid_key = _spend_generic_mana(pstate, 1)
    if paid_key is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": intent.artifact_ref,
            "declined": False,
            "paid_mana": None,
            "sacrificed": False,
            "token_ref": None,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            SOKENZAN_SMELTER_EVENT,
            f"{SOKENZAN_SMELTER_NAME}: insufficient mana to pay {{1}}",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, target, actor)
    token = _create_token(
        sink,
        controller=actor,
        prefix="construct",
        printed_name="Construct",
        type_line="Token Artifact Creature — Construct",
        colors=("R",),
        power="3",
        toughness="1",
        keywords=("haste",),
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "artifact_ref": str(target.ref),
        "declined": False,
        "paid_mana": paid_key,
        "sacrificed": True,
        "token_ref": str(token.ref),
        "token_object_id": str(token.object_id),
    }
    _log_event(
        sink,
        actor,
        SOKENZAN_SMELTER_EVENT,
        f"{SOKENZAN_SMELTER_NAME}: paid {{1}} ({paid_key}), sacrificed {target.ref}, created 3/1 Construct token {token.ref}",
        details,
    )
    return actor, details


def _execute_blessed_defiance(
    sink: Any,
    intent: BlessedDefianceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if (
        target is None
        or getattr(target, "controller", None) != actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "applied": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BLESSED_DEFIANCE_EVENT,
            f"{BLESSED_DEFIANCE_NAME}: fizzled ({intent.target_ref} is not a legal creature you control)",
            details,
        )
        return actor, details

    ann = getattr(target, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(target, "annotations", ann)
    ann["power_delta"] = int(ann.get("power_delta", 0) or 0) + 2
    kws = ann.get("keywords")
    if isinstance(kws, list):
        if "lifelink" not in kws:
            kws.append("lifelink")
    else:
        ann["keywords"] = ["lifelink"]
    ann["blessed_defiance_turn"] = intent.turn_sequence

    rider = {
        "kind": BLESSED_DEFIANCE_RIDER_KIND,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 2,
        "toughness_delta": 0,
        "granted_keywords": ["lifelink"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "triggered": False,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BLESSED_DEFIANCE_STATS_KEY).append(rider)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "power_delta": 2,
        "granted_keyword": "lifelink",
        "turn_sequence": intent.turn_sequence,
        "applied": True,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BLESSED_DEFIANCE_EVENT,
        f"{BLESSED_DEFIANCE_NAME}: {target.ref} gets +2/+0 and lifelink until end of turn",
        details,
    )
    return actor, details


def _execute_blessed_defiance_dies_trigger(
    sink: Any,
    intent: BlessedDefianceDiesTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    matches = pending_blessed_defiance_riders(
        sink,
        object_id=intent.died_object_id,
        card_ref=intent.died_ref,
        turn_sequence=intent.turn_sequence,
    )
    created_refs: list[str] = []
    for owner_seat, rider in matches:
        rider["triggered"] = True
        token = _create_token(
            sink,
            controller=owner_seat,
            prefix="spirit",
            printed_name="Spirit",
            type_line="Token Creature — Spirit",
            colors=("W",),
            power="1",
            toughness="1",
            keywords=("flying",),
        )
        created_refs.append(str(token.ref))
        _log_event(
            sink,
            owner_seat,
            BLESSED_DEFIANCE_DIES_EVENT,
            f"{BLESSED_DEFIANCE_NAME}: created 1/1 white Spirit token with flying ({token.ref})",
            {
                "source_ref": intent.source_ref,
                "controller": owner_seat,
                "died_object_id": intent.died_object_id,
                "died_ref": intent.died_ref,
                "turn_sequence": intent.turn_sequence,
                "token_ref": str(token.ref),
                "token_object_id": str(token.object_id),
            },
        )
    return intent.controller, {
        "source_ref": intent.source_ref,
        "died_object_id": intent.died_object_id,
        "died_ref": intent.died_ref,
        "turn_sequence": intent.turn_sequence,
        "created_token_refs": created_refs,
    }


def execute_p2_b6_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SokenzanSmelterIntent):
        return _execute_sokenzan_smelter(sink, intent)
    if isinstance(intent, BlessedDefianceIntent):
        return _execute_blessed_defiance(sink, intent)
    if isinstance(intent, BlessedDefianceDiesTriggerIntent):
        return _execute_blessed_defiance_dies_trigger(sink, intent)
    raise TypeError(f"Unsupported p2_b6_47 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_47_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_47_OPS:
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
