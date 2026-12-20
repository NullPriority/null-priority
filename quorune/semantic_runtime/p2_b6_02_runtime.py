"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-242`` (``p2-b6-02``).

Cards covered:
1. Recruitment Officer (``97dfc025-afc2-42d8-a20a-f29d60754a2e``)
   - ``{3}{W}: Look at the top four cards of your library. You may reveal a
     creature card with mana value 3 or less from among them and put it into
     your hand. Put the rest on the bottom of your library in a random order.``

2. Bleed Dry (``6c3faf4f-83c1-4098-98b8-bae15d59b0de``)
   - ``Target creature gets -13/-13 until end of turn. If that creature would
     die this turn, exile it instead.``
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

RECRUITMENT_OFFICER_ORACLE_ID = "97dfc025-afc2-42d8-a20a-f29d60754a2e"
RECRUITMENT_OFFICER_NAME = "Recruitment Officer"
RECRUITMENT_OFFICER_TEMPLATE_ID = "p2-b6-02-recruitment-officer-v1"
RECRUITMENT_OFFICER_OP = "p2_b6_02_recruitment_officer"
RECRUITMENT_OFFICER_HANDLER_ID = "choice.p2_b6_02.recruitment_officer.v1"
RECRUITMENT_OFFICER_CAPABILITY = (
    "activated.recruitment_officer.look_four_reveal_creature_mv_le_3_to_hand"
)
RECRUITMENT_OFFICER_EVENT = "p2.b6_02.recruitment_officer.resolved"
RECRUITMENT_OPTION_DECLINE = "decline"
RECRUITMENT_LOOK_COUNT = 4
RECRUITMENT_MAX_MV = 3.0

BLEED_DRY_ORACLE_ID = "6c3faf4f-83c1-4098-98b8-bae15d59b0de"
BLEED_DRY_NAME = "Bleed Dry"
BLEED_DRY_TEMPLATE_ID = "p2-b6-02-bleed-dry-v1"
BLEED_DRY_OP = "p2_b6_02_bleed_dry"
BLEED_DRY_HANDLER_ID = "choice.p2_b6_02.bleed_dry.v1"
BLEED_DRY_CAPABILITY = "spell.bleed_dry.minus_13_13_and_die_replacement_exile"
BLEED_DRY_EVENT = "p2.b6_02.bleed_dry.resolved"
BLEED_DRY_REPLACEMENT_EVENT = "p2.b6_02.bleed_dry.exiled_instead"
BLEED_DRY_PUMP_ANNOTATION = "p2_b6_02_bleed_dry_pump"
BLEED_DRY_STATS_KEY = "p2_b6_02_bleed_dry_riders"
BLEED_DRY_DELTA = -13

P2_B6_02_ORACLE_IDS: dict[str, str] = {
    RECRUITMENT_OFFICER_NAME: RECRUITMENT_OFFICER_ORACLE_ID,
    BLEED_DRY_NAME: BLEED_DRY_ORACLE_ID,
}

P2_B6_02_OPS: frozenset[str] = frozenset(
    {
        RECRUITMENT_OFFICER_OP,
        BLEED_DRY_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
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


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_eligible_recruitment_card(host_or_query: Any, card: Any) -> bool:
    if not _is_creature_card(host_or_query, card):
        return False
    mv = _card_mana_value(host_or_query, card)
    if mv is None:
        return False
    return mv <= RECRUITMENT_MAX_MV


def _library_list(host_or_query: Any, seat: str) -> list[str]:
    """Return mutable library object-id list (index 0 is top of library)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    lib = zones.get("library")
    if isinstance(lib, list):
        return lib
    return []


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
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=getattr(state, "revision", 0) if isinstance(getattr(state, "revision", 0), int) else 0,
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main") or "main"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _deterministic_rng(host_or_query: Any, salt: str) -> random.Random:
    state = _resolve_state(host_or_query)
    cfg = getattr(state, "config", None)
    seed = getattr(cfg, "seed", 0)
    if not isinstance(seed, int) or isinstance(seed, bool):
        seed = 0
    turn_seq = _current_turn_sequence(state)
    events = getattr(state, "events", None)
    ev_len = len(events) if isinstance(events, list) else 0
    return random.Random(f"{seed}:{turn_seq}:{ev_len}:{salt}")


# ---------------------------------------------------------------------------
# Recruitment Officer queries
# ---------------------------------------------------------------------------

def top_four_library_cards(
    host_or_query: Any,
    controller: str,
    *,
    count: int = RECRUITMENT_LOOK_COUNT,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``controller``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    lib = _library_list(state, controller)
    out: list[Any] = []
    for oid in lib[: max(0, count)]:
        card = cards.get(oid)
        if card is not None:
            out.append(card)
    return tuple(out)


def eligible_recruitment_refs(
    host_or_query: Any,
    controller: str,
    *,
    count: int = RECRUITMENT_LOOK_COUNT,
) -> tuple[str, ...]:
    """Return refs of creature cards with MV <= 3 among top ``count`` cards."""
    return tuple(
        str(card.ref)
        for card in top_four_library_cards(host_or_query, controller, count=count)
        if _is_eligible_recruitment_card(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Bleed Dry queries & CR 614.1a / CR 400.7 death replacement rider helpers
# ---------------------------------------------------------------------------

def legal_bleed_dry_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


def _rider_bucket(state: Any, seat: str) -> list[dict[str, Any]]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return []
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return []
    bucket = stats.get(BLEED_DRY_STATS_KEY)
    if not isinstance(bucket, list):
        bucket = []
        stats[BLEED_DRY_STATS_KEY] = bucket
    return bucket


def should_exile_instead_of_dying(host_or_query: Any, card: Any) -> dict[str, Any] | None:
    """Return the active Bleed Dry replacement rider for ``card`` this turn, if any."""
    if card is None:
        return None
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(state)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        bucket = stats.get(BLEED_DRY_STATS_KEY)
        if not isinstance(bucket, list):
            continue
        for rider in bucket:
            if not isinstance(rider, Mapping):
                continue
            if rider.get("turn_sequence") != cur_turn:
                continue
            if rider.get("object_id") == oid and (not ref or rider.get("ref") == ref):
                return dict(rider)
    return None


def _move_card_to_hand(sink: Any, card: Any, controller: str) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or controller)
    old_zone = str(getattr(card, "zone", "") or "")
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "hand", controller=owner)
        return
    players = getattr(state, "players", {}) or {}
    owner_player = players.get(owner)
    if old_zone and owner_player is not None:
        src_zone = owner_player.zones.get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    if owner_player is not None:
        hand = owner_player.zones.setdefault("hand", [])
        if oid not in hand:
            hand.append(oid)
    card.zone = "hand"
    card.controller = owner


def _move_card_to_exile(
    sink: Any,
    card: Any,
    exiling_controller: str,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or exiling_controller)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)
    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            controller=owner,
            exiling_controller=exiling_controller,
        )
        return
    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone)
            if isinstance(src_zone, list) and oid in src_zone:
                src_zone.remove(oid)
                break
    owner_player = players.get(owner)
    if owner_player is not None:
        exile = owner_player.zones.setdefault("exile", [])
        if oid not in exile:
            exile.append(oid)
    card.zone = "exile"
    card.controller = owner
    card.tapped = False


def apply_bleed_dry_death_replacement(
    sink: Any,
    card: Any,
    actor: str | None = None,
) -> bool:
    """Apply Bleed Dry's death replacement if active for ``card`` this turn.

    Returns ``True`` if the creature was exiled instead of dying.
    """
    rider = should_exile_instead_of_dying(sink, card)
    if rider is None:
        return False
    exiling_controller = str(rider.get("exiling_controller") or actor or getattr(card, "owner", ""))
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        bucket = stats.get(BLEED_DRY_STATS_KEY)
        if not isinstance(bucket, list):
            continue
        stats[BLEED_DRY_STATS_KEY] = [
            entry
            for entry in bucket
            if not (
                isinstance(entry, Mapping)
                and entry.get("object_id") == oid
                and entry.get("turn_sequence") == rider.get("turn_sequence")
            )
        ]
    _move_card_to_exile(sink, card, exiling_controller)
    _log_event(
        sink,
        exiling_controller,
        BLEED_DRY_REPLACEMENT_EVENT,
        f"{BLEED_DRY_NAME}: exiled {ref} instead of dying",
        {
            "source_ref": str(rider.get("source_ref") or ""),
            "target_ref": ref,
            "object_id": oid,
            "exiling_controller": exiling_controller,
            "replaced_death": True,
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RecruitmentOfficerIntent:
    controller: str
    source_ref: str
    selected_ref: str = ""
    looked_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class BleedDryIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int


P2_B6_02_INTENT_TYPES: tuple[type, ...] = (
    RecruitmentOfficerIntent,
    BleedDryIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_recruitment_officer(
    sink: Any,
    intent: RecruitmentOfficerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    lib = _library_list(state, actor)
    looked_cards = list(top_four_library_cards(sink, actor, count=RECRUITMENT_LOOK_COUNT))
    looked_oids = [str(card.object_id) for card in looked_cards]
    cards_by_ref = {str(card.ref): card for card in looked_cards}

    chosen_card: Any | None = None
    revealed_ref = ""
    if intent.selected_ref and intent.selected_ref != RECRUITMENT_OPTION_DECLINE:
        candidate = cards_by_ref.get(intent.selected_ref)
        if candidate is not None and _is_eligible_recruitment_card(sink, candidate):
            chosen_card = candidate
            revealed_ref = str(candidate.ref)

    remaining_oids = [oid for oid in looked_oids if chosen_card is None or oid != str(chosen_card.object_id)]

    # Remove looked-at cards from top of library before placing remainder on bottom.
    for oid in looked_oids:
        if oid in lib:
            lib.remove(oid)

    if chosen_card is not None:
        _move_card_to_hand(sink, chosen_card, actor)

    # Shuffle remaining looked-at cards deterministically and put on bottom of library.
    if remaining_oids:
        rng = _deterministic_rng(
            sink,
            f"{RECRUITMENT_OFFICER_OP}:{actor}:{intent.source_ref}:{revealed_ref}",
        )
        rng.shuffle(remaining_oids)
        for oid in remaining_oids:
            if oid not in lib:
                lib.append(oid)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "looked_count": len(looked_cards),
        "selected_ref": revealed_ref or RECRUITMENT_OPTION_DECLINE,
        "revealed_ref": revealed_ref,
        "put_into_hand": chosen_card is not None,
        "bottomed_count": len(remaining_oids),
    }
    _log_event(
        sink,
        actor,
        RECRUITMENT_OFFICER_EVENT,
        (
            f"{RECRUITMENT_OFFICER_NAME}: revealed {revealed_ref} to hand, bottomed {len(remaining_oids)}"
            if chosen_card is not None
            else f"{RECRUITMENT_OFFICER_NAME}: declined reveal, bottomed {len(remaining_oids)}"
        ),
        details,
    )
    return actor, details


def _execute_bleed_dry(
    sink: Any,
    intent: BleedDryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature_card(sink, target)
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
            BLEED_DRY_EVENT,
            f"{BLEED_DRY_NAME}: fizzled ({intent.target_ref} is not a legal creature on the battlefield)",
            details,
        )
        return actor, details

    turn_seq = intent.turn_sequence or _current_turn_sequence(state)
    ann = getattr(target, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        target.annotations = ann
    existing = ann.get(BLEED_DRY_PUMP_ANNOTATION)
    if not isinstance(existing, list):
        existing = []
    existing.append(
        {
            "power_delta": BLEED_DRY_DELTA,
            "toughness_delta": BLEED_DRY_DELTA,
            "expires": "end_of_turn",
            "turn_sequence": turn_seq,
            "source_ref": intent.source_ref,
        }
    )
    ann[BLEED_DRY_PUMP_ANNOTATION] = existing

    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        state_ann.append(
            {
                "kind": BLEED_DRY_PUMP_ANNOTATION,
                "target_ref": str(target.ref),
                "target_object_id": str(target.object_id),
                "power_delta": BLEED_DRY_DELTA,
                "toughness_delta": BLEED_DRY_DELTA,
                "expires": "end_of_turn",
                "turn_sequence": turn_seq,
                "source_ref": intent.source_ref,
            }
        )

    rider_entry = {
        "object_id": str(target.object_id),
        "ref": str(target.ref),
        "source_ref": intent.source_ref,
        "exiling_controller": actor,
        "turn_sequence": turn_seq,
        "expires": "end_of_turn",
    }
    bucket = _rider_bucket(state, actor)
    bucket.append(rider_entry)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "object_id": str(target.object_id),
        "power_delta": BLEED_DRY_DELTA,
        "toughness_delta": BLEED_DRY_DELTA,
        "death_replacement": "exile",
        "turn_sequence": turn_seq,
        "applied": True,
    }
    _log_event(
        sink,
        actor,
        BLEED_DRY_EVENT,
        f"{BLEED_DRY_NAME}: {target.ref} gets -13/-13 until end of turn and will be exiled if it would die this turn",
        details,
    )
    return actor, details


def execute_p2_b6_02_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RecruitmentOfficerIntent):
        return _execute_recruitment_officer(sink, intent)
    if isinstance(intent, BleedDryIntent):
        return _execute_bleed_dry(sink, intent)
    raise TypeError(f"Unsupported p2_b6_02 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_02_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_02_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
