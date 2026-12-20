"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-223`` (``p2-b5-43``).

Cards covered:
1. Waterbending Lesson (``3d28886c-46bf-4d2e-a257-cb9016cc3573``)
   - ``Draw three cards. Then discard a card unless you waterbend {2}.``

2. Sold Out (``6a69d4b1-72dd-4599-a16d-32299de5b0b9``)
   - ``Exile target creature. If it was dealt damage this turn, create a Clue token.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WATERBENDING_LESSON_ORACLE_ID = "3d28886c-46bf-4d2e-a257-cb9016cc3573"
WATERBENDING_LESSON_NAME = "Waterbending Lesson"
WATERBENDING_LESSON_TEMPLATE_ID = "p2-b5-43-waterbending-lesson-v1"
WATERBENDING_LESSON_OP = "p2_b5_43_waterbending_lesson"
WATERBENDING_LESSON_HANDLER_ID = "choice.p2_b5_43.waterbending_lesson.v1"
WATERBENDING_LESSON_CAPABILITY = "spell.waterbending_lesson.draw_three_discard_unless_waterbend"
WATERBENDING_LESSON_EVENT = "p2.b5_43.waterbending_lesson.resolved"
WATERBENDING_LESSON_DRAW_COUNT = 3
WATERBENDING_LESSON_WATERBEND_COST = 2

SOLD_OUT_ORACLE_ID = "6a69d4b1-72dd-4599-a16d-32299de5b0b9"
SOLD_OUT_NAME = "Sold Out"
SOLD_OUT_TEMPLATE_ID = "p2-b5-43-sold-out-v1"
SOLD_OUT_OP = "p2_b5_43_sold_out"
SOLD_OUT_HANDLER_ID = "choice.p2_b5_43.sold_out.v1"
SOLD_OUT_CAPABILITY = "spell.sold_out.exile_creature_conditional_clue"
SOLD_OUT_EVENT = "p2.b5_43.sold_out.resolved"

P2_B5_43_ORACLE_IDS: dict[str, str] = {
    WATERBENDING_LESSON_NAME: WATERBENDING_LESSON_ORACLE_ID,
    SOLD_OUT_NAME: SOLD_OUT_ORACLE_ID,
}

P2_B5_43_OPS: frozenset[str] = frozenset(
    {
        WATERBENDING_LESSON_OP,
        SOLD_OUT_OP,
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


def _resolve_card_db(host_or_query: Any) -> Any | None:
    db = getattr(host_or_query, "card_db", None)
    if db is not None:
        return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        db = getattr(host, "card_db", None)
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


def _card_types(host_or_query: Any, card: Any) -> set[str]:
    tl = _card_type_line(host_or_query, card)
    if tl:
        return set(type_parts(tl)[0])
    return set()


def _is_creature(host_or_query: Any, card: Any) -> bool:
    if "creature" in _card_types(host_or_query, card):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    types = _card_types(host_or_query, card)
    if "artifact" in types or "creature" in types:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_artifact") is True or annotations.get("is_creature") is True:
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


def _spend_generic_mana_from_pool(player: Any, amount: int) -> bool:
    """Deduct ``amount`` generic mana from ``player.mana_pool`` if available.

    Returns True if paid (or ``amount <= 0``), False if ``mana_pool`` lacks
    enough mana.
    """
    if amount <= 0:
        return True
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    total = sum(int(v) for v in pool.values() if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0)
    if total < amount:
        return False
    remaining = amount
    # Spend colorless first, then other colors in sorted order for determinism.
    keys = sorted(pool.keys(), key=lambda k: (0 if str(k).upper() in ("C", "COLORLESS", "GENERIC") else 1, str(k)))
    for key in keys:
        if remaining <= 0:
            break
        val = pool.get(key, 0)
        if not isinstance(val, (int, float)) or isinstance(val, bool) or val <= 0:
            continue
        take = min(int(val), remaining)
        pool[key] = int(val) - take
        remaining -= take
    return remaining == 0


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> bool:
    """Move ``card`` to its owner's exile zone using ``ZoneTransitionOwner``."""
    object_id = str(getattr(card, "object_id", "") or "")
    card_owner = _card_owner(card)
    if not object_id or not card_owner:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "exile",
            controller=card_owner,
            exiling_controller=exiling_controller,
        )
        return True
    except Exception:
        pass

    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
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
    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            exile_list = zones.setdefault("exile", [])
            if isinstance(exile_list, list) and object_id not in exile_list:
                exile_list.append(object_id)
    card.zone = "exile"
    card.controller = card_owner
    card.tapped = False
    card.marked_damage = 0
    return True


def _create_clue_token(sink: Any, controller: str) -> str:
    """Create a Clue artifact token under ``controller`` (CR 111.10f)."""
    from ..model import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return ""
    seq = len(cards) + 1
    while f"tok_clue_{seq}" in cards:
        seq += 1
    oid = f"tok_clue_{seq}"
    ref = f"clue_token_{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name="Clue",
        marked_damage=0,
        annotations={
            "is_token": True,
            "type_line": "Token Artifact — Clue",
            "colors": [],
            "subtype": "Clue",
            "activated_abilities": ['{2}, Sacrifice this token: Draw a card.'],
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if hasattr(token, "is_token"):
        try:
            token.is_token = True
        except Exception:
            pass
    cards[oid] = token
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is not None:
        player.zones.setdefault("battlefield", []).append(oid)
    return ref


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_waterbend_candidates(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of untapped, non-phased-out artifacts/creatures controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if bool(getattr(card, "phased_out", False)):
            continue
        if _is_artifact_or_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_sold_out_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def creature_was_dealt_damage_this_turn(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``card`` was dealt damage this turn."""
    if card is None:
        return False
    marked = getattr(card, "marked_damage", 0)
    if isinstance(marked, (int, float)) and not isinstance(marked, bool) and marked > 0:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        for key in ("dealt_damage_this_turn", "damage_dealt_this_turn"):
            val = annotations.get(key)
            if val is True:
                return True
            if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
                return True
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    identifiers = {x for x in (target_oid, target_ref) if x}
    if not identifiers:
        return False
    for event in getattr(state, "events", None) or ():
        ev_turn = getattr(event, "turn_sequence", None)
        if cur_turn and ev_turn is not None and ev_turn != cur_turn:
            continue
        code = str(getattr(event, "code", "") or "").lower()
        if "damage" not in code:
            continue
        details = getattr(event, "details", None)
        if not isinstance(details, Mapping):
            continue
        amount = details.get("amount", details.get("damage", 0))
        if not (isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount > 0):
            continue
        for key in ("target", "target_ref", "target_object_id", "recipient", "damaged_ref"):
            val = details.get(key)
            if isinstance(val, str) and val in identifiers:
                return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WaterbendingLessonIntent:
    actor: str
    source_ref: str
    draw_count: int = WATERBENDING_LESSON_DRAW_COUNT
    waterbend_cost: int = WATERBENDING_LESSON_WATERBEND_COST
    waterbend: bool = False
    waterbend_refs: tuple[str, ...] = ()
    mana_paid: int = 0
    discard_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class SoldOutIntent:
    actor: str
    source_ref: str
    target_ref: str = ""
    turn_sequence: int = 0


P2_B5_43_INTENT_TYPES = (
    WaterbendingLessonIntent,
    SoldOutIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_43_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_43_OPS:
        return None
    if raw_effect.get("p2_b5_43_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_43_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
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
    bound["turn_sequence"] = _current_turn_sequence(host)

    item_ctx = getattr(item, "context", None)
    if op == WATERBENDING_LESSON_OP:
        bound.setdefault("draw_count", WATERBENDING_LESSON_DRAW_COUNT)
        bound.setdefault("waterbend_cost", WATERBENDING_LESSON_WATERBEND_COST)
        bound["legal_waterbend_refs"] = list(legal_waterbend_candidates(host, controller))
        bound["legal_discard_refs"] = list(legal_hand_card_refs(host, controller))
        if isinstance(item_ctx, Mapping):
            for key in ("waterbend", "waterbend_refs", "mana_paid", "discard_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == SOLD_OUT_OP:
        bound["legal_target_refs"] = list(legal_sold_out_targets(host))
        if isinstance(item_ctx, Mapping) and "target_ref" not in bound and "target_ref" in item_ctx:
            bound["target_ref"] = str(item_ctx.get("target_ref") or "")

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_waterbending_lesson(
    sink: Any,
    intent: WaterbendingLessonIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    player = players.get(actor)

    drawn_refs: list[str] = []
    if player is not None:
        library = player.zones.setdefault("library", [])
        hand = player.zones.setdefault("hand", [])
        for _ in range(max(0, int(intent.draw_count))):
            if not library:
                break
            top_oid = library.pop(0)
            top_card = cards.get(top_oid)
            if top_card is not None:
                top_card.zone = "hand"
                top_card.controller = actor
                hand.append(top_oid)
                drawn_refs.append(str(getattr(top_card, "ref", top_oid)))

    waterbent = False
    tapped_refs: list[str] = []
    mana_actually_paid = 0

    if intent.waterbend and player is not None:
        seen_oids: set[str] = set()
        valid_cards: list[Any] = []
        for ref in intent.waterbend_refs:
            card = _card_by_object_id_or_ref(state, ref)
            if card is None:
                continue
            oid = str(getattr(card, "object_id", "") or "")
            if not oid or oid in seen_oids:
                continue
            if (
                _on_battlefield(card)
                and _card_controller(card) == actor
                and not bool(getattr(card, "tapped", False))
                and not bool(getattr(card, "phased_out", False))
                and _is_artifact_or_creature(sink, card)
            ):
                seen_oids.add(oid)
                valid_cards.append(card)
                if len(valid_cards) >= intent.waterbend_cost:
                    break

        remaining = max(0, int(intent.waterbend_cost) - len(valid_cards))
        can_pay_mana = remaining == 0 or _spend_generic_mana_from_pool(player, remaining)
        if can_pay_mana:
            for card in valid_cards:
                card.tapped = True
                tapped_refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
            mana_actually_paid = remaining
            waterbent = True

    discarded_ref = ""
    if not waterbent and player is not None:
        hand = player.zones.setdefault("hand", [])
        graveyard = player.zones.setdefault("graveyard", [])
        chosen_oid = ""
        if intent.discard_ref:
            candidate = _card_by_object_id_or_ref(state, intent.discard_ref)
            if candidate is not None and str(getattr(candidate, "object_id", "")) in hand:
                chosen_oid = str(candidate.object_id)
        if not chosen_oid and hand:
            chosen_oid = str(hand[-1])
        if chosen_oid and chosen_oid in hand:
            hand.remove(chosen_oid)
            graveyard.append(chosen_oid)
            dcard = cards.get(chosen_oid)
            if dcard is not None:
                dcard.zone = "graveyard"
                dcard.controller = _card_owner(dcard) or actor
                discarded_ref = str(getattr(dcard, "ref", chosen_oid))
            else:
                discarded_ref = chosen_oid

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "drawn_refs": drawn_refs,
        "draw_count": len(drawn_refs),
        "waterbend_cost": intent.waterbend_cost,
        "waterbent": waterbent,
        "tapped_refs": tapped_refs,
        "mana_paid": mana_actually_paid,
        "discarded_ref": discarded_ref,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{WATERBENDING_LESSON_NAME}: drew {len(drawn_refs)}, "
        + (
            f"waterbent {{{intent.waterbend_cost}}} (tapped={len(tapped_refs)}, mana={mana_actually_paid})"
            if waterbent
            else f"discarded {discarded_ref or 'none'}"
        )
    )
    _log_event(sink, actor, WATERBENDING_LESSON_EVENT, summary, details)
    return actor, details


def _execute_sold_out(
    sink: Any,
    intent: SoldOutIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    exiled = False
    was_dealt_damage = False
    clue_token_ref = ""
    target_ref = intent.target_ref

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card) and _is_creature(sink, card):
            # Snapshot damage history before zone transition resets marked_damage (CR 400.7).
            was_dealt_damage = creature_was_dealt_damage_this_turn(
                sink, card, turn_sequence=intent.turn_sequence
            )
            target_ref = str(getattr(card, "ref", target_ref))
            exiled = _move_card_to_exile(sink, card, exiling_controller=actor)
            if exiled and was_dealt_damage:
                clue_token_ref = _create_clue_token(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": target_ref,
        "exiled": exiled,
        "was_dealt_damage": was_dealt_damage,
        "clue_token_ref": clue_token_ref,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{SOLD_OUT_NAME}: exiled {target_ref}, dealt_damage={was_dealt_damage}, "
        f"clue={clue_token_ref or 'none'}"
        if exiled
        else f"{SOLD_OUT_NAME}: target {target_ref or 'none'} no longer legal"
    )
    _log_event(sink, actor, SOLD_OUT_EVENT, summary, details)
    return actor, details


def execute_p2_b5_43_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WaterbendingLessonIntent):
        return _execute_waterbending_lesson(sink, intent)
    if isinstance(intent, SoldOutIntent):
        return _execute_sold_out(sink, intent)
    raise TypeError(f"Unsupported p2_b5_43 intent type: {type(intent).__name__}")
