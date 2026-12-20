"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-269`` (``p2-b6-29``).

Cards covered:
1. Bill Ferny, Bree Swindler (``ebbe5d82-a7a4-4f4b-b038-095021d9a6a8``)
   - ``Whenever Bill Ferny becomes blocked, choose one —
     • Create a Treasure token.
     • Target opponent gains control of target Horse you control. If they do,
       remove Bill Ferny from combat and create three Treasure tokens.``

2. Fairgrounds Trumpeter (``3dfc6a52-d58c-4455-96fe-ec193743d67a``)
   - ``At the beginning of each end step, if a +1/+1 counter was put on a
     permanent under your control this turn, put a +1/+1 counter on this
     creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BILL_FERNY_ORACLE_ID = "ebbe5d82-a7a4-4f4b-b038-095021d9a6a8"
BILL_FERNY_NAME = "Bill Ferny, Bree Swindler"
BILL_FERNY_TEMPLATE_ID = "p2-b6-29-bill-ferny-bree-swindler-v1"
BILL_FERNY_OP = "p2_b6_29_bill_ferny"
BILL_FERNY_OPPONENT_OP = "p2_b6_29_bill_ferny_opponent"
BILL_FERNY_HORSE_OP = "p2_b6_29_bill_ferny_horse"
BILL_FERNY_HANDLER_ID = "choice.p2_b6_29.bill_ferny.v1"
BILL_FERNY_OPPONENT_HANDLER_ID = "choice.p2_b6_29.bill_ferny_opponent.v1"
BILL_FERNY_HORSE_HANDLER_ID = "choice.p2_b6_29.bill_ferny_horse.v1"
BILL_FERNY_CAPABILITY = "triggered.bill_ferny.becomes_blocked_treasure_or_donate_horse"
BILL_FERNY_EVENT = "p2.b6_29.bill_ferny.resolved"
BILL_FERNY_MODE_TREASURE = "treasure_1"
BILL_FERNY_MODE_DONATE_HORSE = "donate_horse"
BILL_FERNY_STATS_KEY = "p2_b6_29_bill_ferny_riders"
BILL_FERNY_TREASURE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Treasure",
    "type_line": "Token Artifact — Treasure",
    "subtypes": ("Treasure",),
    "oracle_text": '{T}, Sacrifice this token: Add one mana of any color.',
    "is_token": True,
}

FAIRGROUNDS_TRUMPETER_ORACLE_ID = "3dfc6a52-d58c-4455-96fe-ec193743d67a"
FAIRGROUNDS_TRUMPETER_NAME = "Fairgrounds Trumpeter"
FAIRGROUNDS_TRUMPETER_TEMPLATE_ID = "p2-b6-29-fairgrounds-trumpeter-v1"
FAIRGROUNDS_TRUMPETER_OP = "p2_b6_29_fairgrounds_trumpeter"
FAIRGROUNDS_TRUMPETER_HANDLER_ID = "choice.p2_b6_29.fairgrounds_trumpeter.v1"
FAIRGROUNDS_TRUMPETER_CAPABILITY = "triggered.fairgrounds_trumpeter.end_step_plus_one_counter"
FAIRGROUNDS_TRUMPETER_EVENT = "p2.b6_29.fairgrounds_trumpeter.resolved"
FAIRGROUNDS_TRUMPETER_STATS_KEY = "p2_b6_29_plus_one_counters_placed"

P2_B6_29_ORACLE_IDS: dict[str, str] = {
    BILL_FERNY_NAME: BILL_FERNY_ORACLE_ID,
    FAIRGROUNDS_TRUMPETER_NAME: FAIRGROUNDS_TRUMPETER_ORACLE_ID,
}

P2_B6_29_OPS: frozenset[str] = frozenset(
    {
        BILL_FERNY_OP,
        BILL_FERNY_OPPONENT_OP,
        BILL_FERNY_HORSE_OP,
        FAIRGROUNDS_TRUMPETER_OP,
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


def _card_subtypes_lower(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    subtypes: set[str] = set()
    if tl:
        _, parsed_subtypes, _ = type_parts(tl)
        subtypes.update(s.lower() for s in parsed_subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("subtypes")
        if isinstance(extra, (list, tuple, set, frozenset)):
            subtypes.update(str(s).lower() for s in extra)
    return frozenset(subtypes)


def _has_changeling(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kws = ann.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "changeling" for k in kws):
                return True
        if ann.get("changeling"):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "changeling" in ot or "is every creature type" in ot:
            return True
        kws = getattr(rec, "keywords", None)
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "changeling" for k in kws):
                return True
    return False


def _is_horse(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    subtypes = _card_subtypes_lower(host_or_query, card)
    if "horse" in subtypes:
        return True
    return _has_changeling(host_or_query, card)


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


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_in_game_player(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


# ---------------------------------------------------------------------------
# Public legality & history helpers
# ---------------------------------------------------------------------------

def legal_bill_ferny_opponents(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted in-game opponent seats."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != controller and bool(getattr(pstate, "in_game", True))
    ]
    return tuple(sorted(set(seats)))


def legal_bill_ferny_horses(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Horses controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_horse(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_bill_ferny_modes(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return legal modal options for Bill Ferny's becomes-blocked trigger."""
    modes = [BILL_FERNY_MODE_TREASURE]
    if legal_bill_ferny_opponents(host_or_query, controller) and legal_bill_ferny_horses(
        host_or_query, controller
    ):
        modes.append(BILL_FERNY_MODE_DONATE_HORSE)
    return tuple(modes)


def should_trigger_bill_ferny(
    already_triggered_this_declare: bool,
    blocker_count: int,
) -> bool:
    """CR 509.1h: Bill Ferny triggers once when it becomes blocked, regardless of blocker count."""
    if blocker_count <= 0:
        return False
    return not already_triggered_this_declare


def _next_token_id_and_ref(state: Any, prefix: str = "tok_treasure") -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    oid = f"{prefix}_{idx}"
    return oid, f"ref:{oid}"


def _create_treasure_tokens(sink: Any, controller: str, count: int) -> list[str]:
    """Create ``count`` Treasure tokens under ``controller`` and return their refs."""
    if count <= 0:
        return []
    state = _resolve_state(sink)
    created_refs: list[str] = []

    create_fn = getattr(sink, "create_token", None)
    if callable(create_fn):
        for _ in range(count):
            try:
                tok = create_fn(
                    controller=controller,
                    name="Treasure",
                    type_line="Token Artifact — Treasure",
                    oracle_text='{T}, Sacrifice this token: Add one mana of any color.',
                    subtypes=("Treasure",),
                )
                ref = getattr(tok, "ref", None) or str(tok)
                created_refs.append(str(ref))
            except TypeError:
                create_fn = None
                break

    if created_refs:
        return created_refs

    from ..model import CardInstance

    cards = getattr(state, "cards", None)
    if cards is None:
        cards = {}
        setattr(state, "cards", cards)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    turn_seq = _current_turn_sequence(sink)
    for _ in range(count):
        oid, ref = _next_token_id_and_ref(state, "tok_treasure")
        token = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=None,
            printed_name="Treasure",
            marked_damage=0,
            annotations={
                "type_line": "Token Artifact — Treasure",
                "subtypes": ["Treasure"],
                "oracle_text": '{T}, Sacrifice this token: Add one mana of any color.',
                "mana_value": 0,
                "is_token": True,
                "token_kind": "Treasure",
            },
            zone="battlefield",
            owner=controller,
            controller=controller,
            is_token=True,
            entered_battlefield_turn_sequence=turn_seq,
        )
        cards[oid] = token
        if pstate is not None:
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                bf = zones.setdefault("battlefield", [])
                if oid not in bf:
                    bf.append(oid)
        created_refs.append(ref)
    return created_refs


def _remove_from_combat(state: Any, card: Any) -> bool:
    """CR 506.4: Remove ``card`` from combat while preserving its tapped state."""
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    removed = False

    combat = getattr(state, "combat", None)
    if combat is not None:
        for attr in ("attackers", "blockers"):
            container = getattr(combat, attr, None)
            if isinstance(container, dict):
                for key in (oid, ref):
                    if key and key in container:
                        container.pop(key, None)
                        removed = True
            elif isinstance(container, list):
                for key in (oid, ref):
                    if key and key in container:
                        container.remove(key)
                        removed = True
            elif isinstance(container, set):
                for key in (oid, ref):
                    if key and key in container:
                        container.discard(key)
                        removed = True

        for attr in ("blocked_by", "blocker_assignments", "blocking"):
            mapping = getattr(combat, attr, None)
            if isinstance(mapping, dict):
                for key in (oid, ref):
                    if key and key in mapping:
                        mapping.pop(key, None)
                        removed = True
                for k, v in list(mapping.items()):
                    if isinstance(v, list):
                        for key in (oid, ref):
                            if key and key in v:
                                v.remove(key)
                                removed = True
                    elif isinstance(v, set):
                        for key in (oid, ref):
                            if key and key in v:
                                v.discard(key)
                                removed = True

        removed_set = getattr(combat, "removed_from_combat", None)
        if isinstance(removed_set, set) and ref:
            removed_set.add(ref)
        elif isinstance(removed_set, list) and ref and ref not in removed_set:
            removed_set.append(ref)

    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        if ann.get("attacking") or ann.get("blocking") or ann.get("in_combat"):
            removed = True
        ann["attacking"] = False
        ann["blocking"] = False
        ann["in_combat"] = False
        ann["removed_from_combat"] = True

    return removed


def _transfer_control(sink: Any, card: Any, new_controller: str) -> None:
    """Transfer control of battlefield permanent ``card`` to ``new_controller``."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    old_controller = str(getattr(card, "controller", "") or "")
    if old_controller == new_controller:
        return

    card.controller = new_controller
    turn_count = getattr(state, "turn_sequence", None)
    if isinstance(turn_count, int) and not isinstance(turn_count, bool):
        if hasattr(card, "acquired_control_turn_count"):
            card.acquired_control_turn_count = turn_count

    players = getattr(state, "players", None) or {}
    old_p = players.get(old_controller)
    if old_p is not None and isinstance(getattr(old_p, "zones", None), dict):
        old_bf = old_p.zones.get("battlefield")
        if isinstance(old_bf, list) and oid in old_bf:
            old_bf.remove(oid)
    new_p = players.get(new_controller)
    if new_p is not None and isinstance(getattr(new_p, "zones", None), dict):
        new_bf = new_p.zones.setdefault("battlefield", [])
        if oid and oid not in new_bf:
            new_bf.append(oid)


def record_plus_one_counter_placed(
    host_or_query: Any,
    controller: str,
    permanent_ref: str = "",
    turn_sequence: int | None = None,
    count: int = 1,
) -> dict[str, Any]:
    """Record a CR 400.7 history entry that a +1/+1 counter was placed on a
    permanent under ``controller``'s control on ``turn_sequence``.
    """
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    entry = {
        "turn_sequence": tseq,
        "controller": controller,
        "permanent_ref": permanent_ref,
        "counter_kind": "+1/+1",
        "count": int(count),
    }
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        _ensure_stats_list(pstate, FAIRGROUNDS_TRUMPETER_STATS_KEY).append(entry)
    return entry


def plus_one_counter_placed_this_turn(
    host_or_query: Any,
    controller: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a +1/+1 counter was placed on any permanent under
    ``controller``'s control during ``turn_sequence`` (even if that permanent
    later left the battlefield, changed controllers, or lost the counter).
    """
    state = _resolve_state(host_or_query)
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence

    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        stats = getattr(pstate, "stats", None) or {}
        entries = stats.get(FAIRGROUNDS_TRUMPETER_STATS_KEY, ())
        for entry in entries:
            if (
                isinstance(entry, Mapping)
                and entry.get("turn_sequence") == tseq
                and entry.get("counter_kind") == "+1/+1"
                and int(entry.get("count", 1) or 0) > 0
            ):
                return True

    events = getattr(state, "events", None) or ()
    for ev in events:
        if getattr(ev, "turn_sequence", None) != tseq:
            continue
        code = str(getattr(ev, "code", "") or "").lower()
        if "counter" not in code:
            continue
        details = getattr(ev, "details", None)
        if not isinstance(details, Mapping):
            continue
        if details.get("counter_kind") != "+1/+1" and details.get("kind") != "+1/+1":
            continue
        ev_ctrl = details.get("controller") or getattr(ev, "actor", None)
        if ev_ctrl != controller:
            continue
        amount = details.get("count", details.get("amount", 1))
        if isinstance(amount, int) and amount > 0:
            return True
    return False


def should_trigger_fairgrounds_trumpeter(
    host_or_query: Any,
    source_card: Any,
    controller: str,
    turn_sequence: int | None = None,
) -> bool:
    """CR 603.4 intervening-if check for Fairgrounds Trumpeter at the beginning
    of an end step.
    """
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    return plus_one_counter_placed_this_turn(host_or_query, controller, turn_sequence=turn_sequence)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BillFernyIntent:
    controller: str
    source_ref: str
    mode: str
    opponent_seat: str = ""
    horse_ref: str = ""
    capability: str = BILL_FERNY_CAPABILITY


@dataclass(frozen=True)
class FairgroundsTrumpeterIntent:
    controller: str
    source_ref: str
    turn_sequence: int
    capability: str = FAIRGROUNDS_TRUMPETER_CAPABILITY


P2_B6_29_INTENT_TYPES = (
    BillFernyIntent,
    FairgroundsTrumpeterIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_bill_ferny(
    sink: Any,
    intent: BillFernyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if intent.mode == BILL_FERNY_MODE_TREASURE:
        created = _create_treasure_tokens(sink, actor, 1)
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": BILL_FERNY_MODE_TREASURE,
            "treasures_created": len(created),
            "created_refs": created,
            "horse_donated": False,
            "removed_from_combat": False,
            "fizzled": False,
        }
        _log_event(
            sink,
            actor,
            BILL_FERNY_EVENT,
            f"{BILL_FERNY_NAME}: created {len(created)} Treasure token",
            details,
        )
        return actor, details

    # Mode 2: Target opponent gains control of target Horse you control.
    # If they do, remove Bill Ferny from combat and create three Treasure tokens.
    opp_valid = (
        bool(intent.opponent_seat)
        and intent.opponent_seat != actor
        and _is_in_game_player(state, intent.opponent_seat)
    )
    horse = _card_by_object_id_or_ref(sink, intent.horse_ref)
    horse_valid = (
        horse is not None
        and getattr(horse, "controller", None) == actor
        and _is_horse(sink, horse)
    )

    if not opp_valid or not horse_valid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": BILL_FERNY_MODE_DONATE_HORSE,
            "opponent_seat": intent.opponent_seat,
            "horse_ref": intent.horse_ref,
            "treasures_created": 0,
            "created_refs": [],
            "horse_donated": False,
            "removed_from_combat": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BILL_FERNY_EVENT,
            f"{BILL_FERNY_NAME}: donate Horse mode fizzled (illegal target)",
            details,
        )
        return actor, details

    _transfer_control(sink, horse, intent.opponent_seat)
    bill_ferny = _card_by_object_id_or_ref(sink, intent.source_ref)
    was_tapped = bool(getattr(bill_ferny, "tapped", False)) if bill_ferny is not None else False
    removed = _remove_from_combat(state, bill_ferny)
    created = _create_treasure_tokens(sink, actor, 3)

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BILL_FERNY_STATS_KEY).append(
            {
                "turn_sequence": _current_turn_sequence(sink),
                "source_ref": intent.source_ref,
                "opponent_seat": intent.opponent_seat,
                "horse_ref": str(getattr(horse, "ref", intent.horse_ref)),
                "removed_from_combat": removed,
                "remained_tapped": was_tapped,
                "treasures_created": len(created),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": BILL_FERNY_MODE_DONATE_HORSE,
        "opponent_seat": intent.opponent_seat,
        "horse_ref": str(getattr(horse, "ref", intent.horse_ref)),
        "horse_donated": True,
        "removed_from_combat": removed,
        "remained_tapped": was_tapped,
        "treasures_created": len(created),
        "created_refs": created,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BILL_FERNY_EVENT,
        f"{BILL_FERNY_NAME}: gave Horse to {intent.opponent_seat}, removed from combat, created {len(created)} Treasure tokens",
        details,
    )
    return actor, details


def _execute_fairgrounds_trumpeter(
    sink: Any,
    intent: FairgroundsTrumpeterIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source = _card_by_object_id_or_ref(sink, intent.source_ref)

    if not _is_battlefield_permanent(source):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "counters_added": 0,
            "fizzled": True,
            "reason": "source_not_on_battlefield",
        }
        _log_event(
            sink,
            actor,
            FAIRGROUNDS_TRUMPETER_EVENT,
            f"{FAIRGROUNDS_TRUMPETER_NAME}: fizzled (no longer on battlefield)",
            details,
        )
        return actor, details

    if not plus_one_counter_placed_this_turn(sink, actor, turn_sequence=intent.turn_sequence):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "counters_added": 0,
            "fizzled": True,
            "reason": "intervening_if_false",
        }
        _log_event(
            sink,
            actor,
            FAIRGROUNDS_TRUMPETER_EVENT,
            f"{FAIRGROUNDS_TRUMPETER_NAME}: intervening-if false; no counter added",
            details,
        )
        return actor, details

    counters = getattr(source, "counters", None)
    if counters is None:
        counters = {}
        setattr(source, "counters", counters)
    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "counters_added": 1,
        "total_plus_one_counters": counters["+1/+1"],
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FAIRGROUNDS_TRUMPETER_EVENT,
        f"{FAIRGROUNDS_TRUMPETER_NAME}: put a +1/+1 counter on {source.ref}",
        details,
    )
    return actor, details


def execute_p2_b6_29_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BillFernyIntent):
        return _execute_bill_ferny(sink, intent)
    if isinstance(intent, FairgroundsTrumpeterIntent):
        return _execute_fairgrounds_trumpeter(sink, intent)
    raise TypeError(f"Unsupported p2_b6_29 intent: {type(intent).__name__}")


def bind_p2_b6_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> FrozenMap | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B6_29_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["op"] = op
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == FAIRGROUNDS_TRUMPETER_OP and "turn_sequence" not in bound:
        bound["turn_sequence"] = _current_turn_sequence(host)
    return FrozenMap(bound)
