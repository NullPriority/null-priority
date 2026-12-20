"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-169`` (``p2-b4-49``).

Cards covered:
1. Capricious Efreet (``9abd2286-23e9-49cd-be53-39423890f35c``)
   - ``At the beginning of your upkeep, choose target nonland permanent you
     control and up to two target nonland permanents you don't control.
     Destroy one of them at random.``

2. Cruel Ultimatum (``01294ac9-1a06-4ee8-b3b1-db1f07c9d94e``)
   - ``Target opponent sacrifices a creature of their choice, discards three
     cards, then loses 5 life. You return a creature card from your graveyard
     to your hand, draw three cards, then gain 5 life.``
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CAPRICIOUS_EFREET_ORACLE_ID = "9abd2286-23e9-49cd-be53-39423890f35c"
CAPRICIOUS_EFREET_NAME = "Capricious Efreet"
CAPRICIOUS_EFREET_CAPABILITY = "trigger.upkeep.capricious_efreet_random_destroy"
CAPRICIOUS_EFREET_TEMPLATE_ID = "p2-b4-49-capricious-efreet-upkeep-v1"
CAPRICIOUS_EFREET_OP = "p2_b4_49_capricious_efreet_upkeep"
CAPRICIOUS_EFREET_HANDLER_ID = "choice.p2_b4_49.capricious_efreet_upkeep.v1"
CAPRICIOUS_EFREET_EVENT = "p2.b4_49.capricious_efreet.destroyed"
CAPRICIOUS_EFREET_NOOP_EVENT = "p2.b4_49.capricious_efreet.no_op"
CAPRICIOUS_EFREET_STATS_KEY = "p2_b4_49_capricious_efreet_records"

CRUEL_ULTIMATUM_ORACLE_ID = "01294ac9-1a06-4ee8-b3b1-db1f07c9d94e"
CRUEL_ULTIMATUM_NAME = "Cruel Ultimatum"
CRUEL_ULTIMATUM_CAPABILITY = "spell.cruel_ultimatum_sequence"
CRUEL_ULTIMATUM_TEMPLATE_ID = "p2-b4-49-cruel-ultimatum-v1"
CRUEL_ULTIMATUM_OP = "p2_b4_49_cruel_ultimatum"
CRUEL_ULTIMATUM_HANDLER_ID = "choice.p2_b4_49.cruel_ultimatum.v1"
CRUEL_ULTIMATUM_EVENT = "p2.b4_49.cruel_ultimatum.resolved"
CRUEL_ULTIMATUM_NOOP_EVENT = "p2.b4_49.cruel_ultimatum.fizzled"
CRUEL_ULTIMATUM_STATS_KEY = "p2_b4_49_cruel_ultimatum_records"

P2_B4_49_ORACLE_IDS: dict[str, str] = {
    CAPRICIOUS_EFREET_NAME: CAPRICIOUS_EFREET_ORACLE_ID,
    CRUEL_ULTIMATUM_NAME: CRUEL_ULTIMATUM_ORACLE_ID,
}

P2_B4_49_OPS: frozenset[str] = frozenset(
    {
        CAPRICIOUS_EFREET_OP,
        CRUEL_ULTIMATUM_OP,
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


def _zone_lower(card: Any) -> str:
    return str(getattr(card, "zone", "") or "").lower()


def _on_battlefield(card: Any) -> bool:
    return _zone_lower(card) == "battlefield"


def _in_graveyard(card: Any) -> bool:
    return _zone_lower(card) == "graveyard"


def _in_hand(card: Any) -> bool:
    return _zone_lower(card) == "hand"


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


def _is_land_permanent(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "land" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    kws: set[str] = set()
    raw = getattr(card, "keywords", None)
    if raw is not None:
        for k in raw:
            if k:
                kws.add(str(k).strip().lower())
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_kws = annotations.get("keywords")
        if isinstance(ann_kws, Iterable) and not isinstance(ann_kws, (str, bytes)):
            for k in ann_kws:
                if k:
                    kws.add(str(k).strip().lower())
        for flag in ("shroud", "hexproof", "indestructible"):
            if annotations.get(flag) is True:
                kws.add(flag)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws is not None:
            for k in rec_kws:
                if k:
                    kws.add(str(k).strip().lower())
    return frozenset(kws)


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    return keyword.lower() in _card_keywords(host_or_query, card)


def _is_targetable_by(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and _card_controller(card) != actor:
        return False
    return True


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


def _move_card_safe(sink: Any, card: Any, destination_zone: str) -> bool:
    """Move ``card`` to ``destination_zone`` via ZoneTransitionOwner.move_card."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, destination_zone)
        return True
    except Exception:
        pass
    # Fallback for minimal mock/test hosts without full ZoneTransitionOwner wiring.
    old_zone = _zone_lower(card)
    card_owner = _card_owner(card)
    card_ref = getattr(card, "ref", None)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != card_ref
                ]
            dst_zone = zones.get(destination_zone)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination_zone
    if destination_zone != "battlefield":
        card.tapped = False
    return True


def _deterministic_pick_index(
    state: Any,
    *,
    source_ref: str,
    turn_sequence: int,
    candidates: tuple[str, ...],
) -> int:
    if len(candidates) <= 1:
        return 0
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", None)
    if seed is None:
        seed = getattr(state, "seed", 0)
    events = getattr(state, "events", None) or ()
    payload = "|".join(
        (
            str(seed),
            str(turn_sequence),
            source_ref,
            str(len(events)),
            ",".join(candidates),
        )
    )
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % len(candidates)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_own_nonland_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of nonland permanents controlled by ``controller``
    that can be targeted by ``controller`` (respects shroud)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if _is_land_permanent(host_or_query, card):
            continue
        if not _is_targetable_by(host_or_query, card, controller):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_opponent_nonland_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of nonland permanents not controlled by ``controller``
    that can be targeted by ``controller`` (respects hexproof and shroud)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == controller:
            continue
        if _is_land_permanent(host_or_query, card):
            continue
        if not _is_targetable_by(host_or_query, card, controller):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_opponents(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return in-game opponent player IDs targetable by ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    result: list[str] = []
    seen: set[str] = set()
    for pid in (*turn_order, *players.keys()):
        if pid in seen or pid == controller:
            continue
        seen.add(pid)
        pstate = players.get(pid)
        if pstate is None:
            continue
        if not getattr(pstate, "in_game", True):
            continue
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            if stats.get("hexproof") is True or stats.get("shroud") is True:
                continue
        result.append(pid)
    return tuple(result)


def _player_creatures_on_battlefield(
    host_or_query: Any,
    player_id: str,
) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != player_id:
            continue
        if _is_creature_card(host_or_query, card):
            result.append(card)
    result.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(result)


def _player_hand_cards(host_or_query: Any, player_id: str) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    pstate = players.get(player_id)
    ordered: list[Any] = []
    seen: set[str] = set()
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            hand = zones.get("hand")
            if isinstance(hand, list):
                for entry in hand:
                    card = _card_by_object_id_or_ref(state, str(entry))
                    if card is not None and _in_hand(card):
                        oid = str(getattr(card, "object_id", "") or "")
                        if oid not in seen:
                            seen.add(oid)
                            ordered.append(card)
    for card in cards.values():
        if _in_hand(card) and _card_owner(card) == player_id:
            oid = str(getattr(card, "object_id", "") or "")
            if oid not in seen:
                seen.add(oid)
                ordered.append(card)
    return tuple(ordered)


def _player_graveyard_creatures(host_or_query: Any, player_id: str) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != player_id:
            continue
        if _is_creature_card(host_or_query, card):
            result.append(card)
    result.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(result)


def _player_library_cards(host_or_query: Any, player_id: str) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    ordered: list[Any] = []
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            lib = zones.get("library")
            if isinstance(lib, list):
                for entry in lib:
                    card = _card_by_object_id_or_ref(state, str(entry))
                    if card is not None and _zone_lower(card) == "library":
                        ordered.append(card)
    return tuple(ordered)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CapriciousEfreetUpkeepIntent:
    actor: str
    source_ref: str
    own_target_ref: str | None
    opponent_target_refs: tuple[str, ...]
    turn_sequence: int
    random_index: int | None = None


@dataclass(frozen=True, slots=True)
class CruelUltimatumIntent:
    actor: str
    source_ref: str
    target_opponent: str | None
    turn_sequence: int
    sacrifice_ref: str | None = None
    discard_refs: tuple[str, ...] = ()
    return_ref: str | None = None


P2_B4_49_INTENT_TYPES = (
    CapriciousEfreetUpkeepIntent,
    CruelUltimatumIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_49_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_49_OPS:
        return None
    if raw_effect.get("p2_b4_49_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_49_version for {op}")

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
        if op == CAPRICIOUS_EFREET_OP:
            for key in ("own_target_ref", "opponent_target_refs", "random_index"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op == CRUEL_ULTIMATUM_OP:
            for key in ("target_opponent", "sacrifice_ref", "discard_refs", "return_ref"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_capricious_efreet(
    sink: Any,
    intent: CapriciousEfreetUpkeepIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    if not intent.own_target_ref:
        details = {
            "source_ref": intent.source_ref,
            "own_target_ref": None,
            "opponent_target_refs": list(intent.opponent_target_refs),
            "destroyed": False,
            "reason": "no_legal_own_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CAPRICIOUS_EFREET_NOOP_EVENT,
            f"{CAPRICIOUS_EFREET_NAME}: no legal nonland permanent controlled by {actor}",
            details,
        )
        return actor, details

    # CR 608.2b: revalidate each chosen target on resolution.
    candidates: list[Any] = []
    seen_refs: set[str] = set()

    own_card = _card_by_ref(sink, intent.own_target_ref)
    if (
        own_card is not None
        and _on_battlefield(own_card)
        and _card_controller(own_card) == actor
        and not _is_land_permanent(sink, own_card)
        and _is_targetable_by(sink, own_card, actor)
    ):
        ref = str(getattr(own_card, "ref", "") or "")
        if ref and ref not in seen_refs:
            seen_refs.add(ref)
            candidates.append(own_card)

    for opp_ref in intent.opponent_target_refs[:2]:
        opp_card = _card_by_ref(sink, opp_ref)
        if (
            opp_card is not None
            and _on_battlefield(opp_card)
            and _card_controller(opp_card) != actor
            and not _is_land_permanent(sink, opp_card)
            and _is_targetable_by(sink, opp_card, actor)
        ):
            ref = str(getattr(opp_card, "ref", "") or "")
            if ref and ref not in seen_refs:
                seen_refs.add(ref)
                candidates.append(opp_card)

    if not candidates:
        details = {
            "source_ref": intent.source_ref,
            "own_target_ref": intent.own_target_ref,
            "opponent_target_refs": list(intent.opponent_target_refs),
            "legal_on_resolution": [],
            "destroyed": False,
            "reason": "all_targets_illegal_on_resolution",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CAPRICIOUS_EFREET_NOOP_EVENT,
            f"{CAPRICIOUS_EFREET_NAME}: all targets illegal on resolution (CR 608.2b)",
            details,
        )
        return actor, details

    candidates.sort(key=lambda c: str(getattr(c, "ref", "") or ""))
    candidate_refs = tuple(str(c.ref) for c in candidates)
    if intent.random_index is not None:
        pick_idx = int(intent.random_index) % len(candidates)
    else:
        pick_idx = _deterministic_pick_index(
            state,
            source_ref=intent.source_ref,
            turn_sequence=intent.turn_sequence,
            candidates=candidate_refs,
        )
    chosen = candidates[pick_idx]
    chosen_ref = str(chosen.ref)
    chosen_oid = str(getattr(chosen, "object_id", "") or "")

    indestructible = _has_keyword(sink, chosen, "indestructible")
    destroyed = False
    reason = "indestructible" if indestructible else "destroyed"
    if not indestructible:
        destroyed = _move_card_safe(sink, chosen, "graveyard")
        if not destroyed:
            reason = "move_failed"

    details = {
        "source_ref": intent.source_ref,
        "own_target_ref": intent.own_target_ref,
        "opponent_target_refs": list(intent.opponent_target_refs),
        "legal_on_resolution": list(candidate_refs),
        "chosen_index": pick_idx,
        "chosen_ref": chosen_ref,
        "chosen_object_id": chosen_oid,
        "indestructible": indestructible,
        "destroyed": destroyed,
        "reason": reason,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, CAPRICIOUS_EFREET_STATS_KEY).append(dict(details))

    event_code = CAPRICIOUS_EFREET_EVENT if destroyed else CAPRICIOUS_EFREET_NOOP_EVENT
    _log_event(
        sink,
        actor,
        event_code,
        f"{CAPRICIOUS_EFREET_NAME}: randomly chose {chosen_ref} ({reason})",
        details,
    )
    return actor, details


def _execute_cruel_ultimatum(
    sink: Any,
    intent: CruelUltimatumIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(actor)
    opp_id = intent.target_opponent
    opp_state = players.get(opp_id) if opp_id else None

    if (
        not opp_id
        or opp_id == actor
        or opp_state is None
        or not getattr(opp_state, "in_game", True)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_opponent": opp_id,
            "resolved": False,
            "reason": "illegal_or_no_target_opponent",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CRUEL_ULTIMATUM_NOOP_EVENT,
            f"{CRUEL_ULTIMATUM_NAME}: fizzled (no legal target opponent)",
            details,
        )
        return actor, details

    # Step 1: Target opponent sacrifices a creature of their choice (ignores indestructible).
    opp_creatures = _player_creatures_on_battlefield(sink, opp_id)
    sacrificed_ref: str | None = None
    if opp_creatures:
        sac_card = None
        if intent.sacrifice_ref:
            sac_card = next(
                (c for c in opp_creatures if str(getattr(c, "ref", "")) == intent.sacrifice_ref),
                None,
            )
        if sac_card is None:
            sac_card = opp_creatures[0]
        if _move_card_safe(sink, sac_card, "graveyard"):
            sacrificed_ref = str(getattr(sac_card, "ref", "") or "")

    # Step 2: Target opponent discards three cards.
    hand_cards = list(_player_hand_cards(sink, opp_id))
    discarded_refs: list[str] = []
    if hand_cards:
        to_discard: list[Any] = []
        used_oids: set[str] = set()
        for dref in intent.discard_refs:
            if len(to_discard) >= 3:
                break
            match = next(
                (
                    c
                    for c in hand_cards
                    if str(getattr(c, "ref", "")) == dref
                    and str(getattr(c, "object_id", "")) not in used_oids
                ),
                None,
            )
            if match is not None:
                to_discard.append(match)
                used_oids.add(str(getattr(match, "object_id", "")))
        for card in hand_cards:
            if len(to_discard) >= 3:
                break
            oid = str(getattr(card, "object_id", ""))
            if oid not in used_oids:
                to_discard.append(card)
                used_oids.add(oid)
        for card in to_discard:
            if _move_card_safe(sink, card, "graveyard"):
                discarded_refs.append(str(getattr(card, "ref", "") or ""))

    # Step 3: Target opponent loses 5 life.
    opp_life_before = int(getattr(opp_state, "life", 0))
    opp_state.life = opp_life_before - 5
    opp_life_after = int(opp_state.life)

    # Step 4: You return a creature card from your graveyard to your hand.
    gy_creatures = _player_graveyard_creatures(sink, actor)
    returned_ref: str | None = None
    if gy_creatures:
        ret_card = None
        if intent.return_ref:
            ret_card = next(
                (c for c in gy_creatures if str(getattr(c, "ref", "")) == intent.return_ref),
                None,
            )
        if ret_card is None:
            ret_card = gy_creatures[0]
        if _move_card_safe(sink, ret_card, "hand"):
            returned_ref = str(getattr(ret_card, "ref", "") or "")

    # Step 5: You draw three cards.
    lib_cards = _player_library_cards(sink, actor)
    drawn_refs: list[str] = []
    attempted_draw_empty = len(lib_cards) < 3
    for card in lib_cards[:3]:
        if _move_card_safe(sink, card, "hand"):
            drawn_refs.append(str(getattr(card, "ref", "") or ""))

    # Step 6: You gain 5 life.
    ctrl_life_before = int(getattr(ctrl_state, "life", 0)) if ctrl_state is not None else 0
    ctrl_life_after = ctrl_life_before
    if ctrl_state is not None:
        ctrl_state.life = ctrl_life_before + 5
        ctrl_life_after = int(ctrl_state.life)

    details = {
        "source_ref": intent.source_ref,
        "target_opponent": opp_id,
        "sacrificed_ref": sacrificed_ref,
        "discarded_refs": discarded_refs,
        "opponent_life_before": opp_life_before,
        "opponent_life_after": opp_life_after,
        "returned_creature_ref": returned_ref,
        "drawn_refs": drawn_refs,
        "drawn_count": len(drawn_refs),
        "attempted_draw_empty": attempted_draw_empty,
        "controller_life_before": ctrl_life_before,
        "controller_life_after": ctrl_life_after,
        "resolved": True,
        "turn_sequence": intent.turn_sequence,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, CRUEL_ULTIMATUM_STATS_KEY).append(dict(details))

    _log_event(
        sink,
        actor,
        CRUEL_ULTIMATUM_EVENT,
        f"{CRUEL_ULTIMATUM_NAME}: resolved against {opp_id}",
        details,
    )
    return actor, details


def execute_p2_b4_49_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CapriciousEfreetUpkeepIntent):
        return _execute_capricious_efreet(sink, intent)
    if isinstance(intent, CruelUltimatumIntent):
        return _execute_cruel_ultimatum(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_49 intent: {type(intent).__name__}")
