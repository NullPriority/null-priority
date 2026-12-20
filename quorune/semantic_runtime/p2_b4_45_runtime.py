"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-165`` (``p2-b4-45``).

Cards covered:
1. Blatant Thievery (``8bb51dd2-cc62-48ea-ae8e-52351073a8c9``)
   - ``For each opponent, gain control of target permanent that player
     controls.``

2. Firemind's Foresight (``bf5765e0-def0-4ddf-9cd7-083feae71660``)
   - ``Search your library for an instant card with mana value 3, reveal it, and
     put it into your hand. Then repeat this process for instant cards with mana
     values 2 and 1. Then shuffle.``
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BLATANT_THIEVERY_ORACLE_ID = "8bb51dd2-cc62-48ea-ae8e-52351073a8c9"
BLATANT_THIEVERY_NAME = "Blatant Thievery"
BLATANT_THIEVERY_CAPABILITY = (
    "spell.blatant_thievery.gain_control_per_opponent"
)
BLATANT_THIEVERY_TEMPLATE_ID = "p2-b4-45-blatant-thievery-steal-v1"
BLATANT_THIEVERY_OP = "p2_b4_45_blatant_thievery"
BLATANT_THIEVERY_HANDLER_ID = "choice.p2_b4_45.blatant_thievery.v1"
BLATANT_THIEVERY_EVENT = "p2.b4_45.blatant_thievery.resolved"
BLATANT_THIEVERY_STATS_KEY = "p2_b4_45_blatant_thievery_control_changes"
BLATANT_THIEVERY_ANNOTATION = "p2_b4_45_blatant_thievery"

FIREMIND_ORACLE_ID = "bf5765e0-def0-4ddf-9cd7-083feae71660"
FIREMIND_NAME = "Firemind's Foresight"
FIREMIND_CAPABILITY = (
    "spell.fireminds_foresight.tutor_instants_3_2_1_shuffle"
)
FIREMIND_TEMPLATE_ID = "p2-b4-45-fireminds-foresight-tutor-v1"
FIREMIND_OP = "p2_b4_45_fireminds_foresight"
FIREMIND_HANDLER_ID = "choice.p2_b4_45.fireminds_foresight.v1"
FIREMIND_EVENT = "p2.b4_45.fireminds_foresight.resolved"
FIREMIND_STATS_KEY = "p2_b4_45_fireminds_foresight_tutors"
FIREMIND_ANNOTATION = "p2_b4_45_fireminds_foresight"
FIREMIND_MANA_VALUES: tuple[int, ...] = (3, 2, 1)

P2_B4_45_ORACLE_IDS: dict[str, str] = {
    BLATANT_THIEVERY_NAME: BLATANT_THIEVERY_ORACLE_ID,
    FIREMIND_NAME: FIREMIND_ORACLE_ID,
}

P2_B4_45_OPS: frozenset[str] = frozenset(
    {
        BLATANT_THIEVERY_OP,
        FIREMIND_OP,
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
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_instant_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "instant" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_instant") is True:
        return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> int | None:
    raw = getattr(card, "mana_value", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("mana_value")
            if raw is None:
                raw = annotations.get("cmc")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw) if raw.is_integer() else None
    s = str(raw).strip()
    if s.isdigit():
        return int(s)
    try:
        f = float(s)
        return int(f) if f.is_integer() else None
    except ValueError:
        return None


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    kws: set[str] = set()
    raw = getattr(card, "keywords", None)
    if raw is not None:
        for k in raw:
            kws.add(str(k).strip().lower())
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_kws = annotations.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            for k in ann_kws:
                kws.add(str(k).strip().lower())
        for flag in ("shroud", "hexproof", "protection_from_blue", "protection_from_sorceries"):
            if annotations.get(flag) is True:
                kws.add(flag.replace("_", " "))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws is not None:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return frozenset(kws)


def _is_targetable_by_blatant_thievery(
    host_or_query: Any,
    card: Any,
    caster: str,
) -> bool:
    if not _on_battlefield(card):
        return False
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and _card_controller(card) != caster:
        return False
    if "protection from blue" in kws or "protection from sorceries" in kws:
        return False
    return True


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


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


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    if anns is None:
        created: dict[str, Any] = {}
        setattr(card, "annotations", created)
        return created
    if isinstance(anns, Mapping):
        created = dict(anns)
        setattr(card, "annotations", created)
        return created
    return {}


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


def _move_card_to_hand(sink: Any, card: Any, owner: str) -> bool:
    """Move ``card`` from library to ``owner``'s hand using ZoneTransitionOwner."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        mover = ZoneTransitionOwner(sink)
        mover.move_card(object_id, "hand")
        return True
    except Exception:
        pass
    # Fallback for minimal mock/test hosts without full ZoneTransitionOwner wiring.
    old_zone = str(getattr(card, "zone", "") or "").lower()
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
            hand = zones.get("hand")
            if isinstance(hand, list) and object_id not in hand:
                hand.append(object_id)
    card.zone = "hand"
    card.controller = owner
    return True


def _shuffle_library(sink: Any, player_id: str, turn_sequence: int) -> int:
    """Deterministically shuffle ``player_id``'s library (CR 701.20)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return 0
    library = zones.get("library")
    if not isinstance(library, list):
        return 0
    if len(library) <= 1:
        return len(library)
    state_rng = getattr(state, "rng", None)
    if state_rng is not None and hasattr(state_rng, "shuffle"):
        state_rng.shuffle(library)
        return len(library)
    seed_material = f"{player_id}:{turn_sequence}:{','.join(str(x) for x in library)}"
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(library)
    return len(library)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_blatant_thievery_opponents(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in APNAP order."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(getattr(state, "active_player", "") or controller)
    if turn_order and active_seat in turn_order:
        ordered = apnap_order(turn_order, active_seat)
    else:
        ordered = tuple(players.keys())
    opponents: list[str] = []
    for pid in ordered:
        if pid == controller:
            continue
        pstate = players.get(pid)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True) is False:
            continue
        opponents.append(str(pid))
    return tuple(opponents)


def legal_blatant_thievery_targets_by_opponent(
    host_or_query: Any,
    controller: str,
) -> dict[str, tuple[str, ...]]:
    """Map each active opponent to the refs of legal targetable permanents they control."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: dict[str, tuple[str, ...]] = {}
    for opp in legal_blatant_thievery_opponents(state, controller):
        refs: list[str] = []
        for card in cards.values():
            if not _on_battlefield(card):
                continue
            if _card_controller(card) != opp:
                continue
            if not _is_targetable_by_blatant_thievery(host_or_query, card, controller):
                continue
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
        result[opp] = tuple(refs)
    return result


def cleanup_blatant_thievery_control_changes(host_or_query: Any) -> int:
    """Prune CR 400.7-stale Blatant Thievery control-change riders whose
    permanent left the battlefield or changed object_id.
    """
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(BLATANT_THIEVERY_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            oid = str(entry.get("target_object_id") or "")
            card = _card_by_object_id_or_ref(state, oid)
            if (
                card is not None
                and _on_battlefield(card)
                and str(getattr(card, "object_id", "") or "") == oid
            ):
                kept.append(dict(entry))
            else:
                removed += 1
        stats[BLATANT_THIEVERY_STATS_KEY] = kept
    return removed


def legal_fireminds_foresight_targets_by_mv(
    host_or_query: Any,
    controller: str,
) -> dict[int, tuple[str, ...]]:
    """Map mana values (3, 2, 1) to refs of matching instant cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    grouped: dict[int, list[str]] = {3: [], 2: [], 1: []}
    for card in cards.values():
        if not _in_library(card):
            continue
        if _card_owner(card) != controller:
            continue
        if not _is_instant_card(host_or_query, card):
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv not in grouped:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            grouped[mv].append(ref)
    return {mv: tuple(grouped[mv]) for mv in FIREMIND_MANA_VALUES}


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BlatantThieveryIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class FiremindsForesightIntent:
    actor: str
    source_ref: str
    chosen_mv3: str | None
    chosen_mv2: str | None
    chosen_mv1: str | None
    turn_sequence: int


P2_B4_45_INTENT_TYPES = (
    BlatantThieveryIntent,
    FiremindsForesightIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_45_OPS:
        return None
    if raw_effect.get("p2_b4_45_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_45_version for {op}")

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
        if op == BLATANT_THIEVERY_OP:
            if "target_refs" not in bound and item_ctx.get("target_refs") is not None:
                bound["target_refs"] = tuple(
                    str(r) for r in item_ctx["target_refs"] if r
                )
            if (
                "targets_by_opponent" not in bound
                and isinstance(item_ctx.get("targets_by_opponent"), Mapping)
            ):
                bound["targets_by_opponent"] = dict(item_ctx["targets_by_opponent"])
        if op == FIREMIND_OP:
            for key in ("chosen_mv3", "chosen_mv2", "chosen_mv1"):
                if key not in bound and key in item_ctx:
                    val = item_ctx.get(key)
                    bound[key] = str(val) if val else None
            if "chosen_refs" not in bound and item_ctx.get("chosen_refs") is not None:
                bound["chosen_refs"] = tuple(
                    str(r) for r in item_ctx["chosen_refs"] if r
                )

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_blatant_thievery(
    sink: Any,
    intent: BlatantThieveryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)

    opponents = set(legal_blatant_thievery_opponents(sink, actor))
    stolen: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    seen_opponents: set[str] = set()

    for target_ref in intent.target_refs:
        card = _card_by_ref(sink, target_ref)
        if card is None or not _on_battlefield(card):
            skipped.append({"ref": target_ref, "reason": "not_on_battlefield"})
            continue
        prev_controller = _card_controller(card)
        if prev_controller not in opponents:
            skipped.append(
                {
                    "ref": target_ref,
                    "previous_controller": prev_controller,
                    "reason": "not_controlled_by_active_opponent",
                }
            )
            continue
        if prev_controller in seen_opponents:
            skipped.append(
                {
                    "ref": target_ref,
                    "previous_controller": prev_controller,
                    "reason": "duplicate_opponent",
                }
            )
            continue
        if not _is_targetable_by_blatant_thievery(sink, card, actor):
            skipped.append(
                {
                    "ref": target_ref,
                    "previous_controller": prev_controller,
                    "reason": "no_longer_targetable",
                }
            )
            continue

        seen_opponents.add(prev_controller)
        target_oid = str(getattr(card, "object_id", "") or "")
        card.controller = actor

        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "target_object_id": target_oid,
            "target_ref": str(card.ref),
            "previous_controller": prev_controller,
            "new_controller": actor,
            "layer": 2,
            "duration": "indefinite",
            "turn_sequence": intent.turn_sequence,
        }
        if actor_pstate is not None:
            _ensure_stats_list(actor_pstate, BLATANT_THIEVERY_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(
            {
                "kind": BLATANT_THIEVERY_ANNOTATION,
                **rider,
            }
        )
        card_anns = _ensure_card_annotations_dict(card)
        card_anns["control_changed_by"] = BLATANT_THIEVERY_ANNOTATION
        card_anns["previous_controller"] = prev_controller

        stolen.append(
            {
                "ref": str(card.ref),
                "object_id": target_oid,
                "previous_controller": prev_controller,
                "new_controller": actor,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "stolen_permanents": stolen,
        "stolen_count": len(stolen),
        "skipped_targets": skipped,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        BLATANT_THIEVERY_EVENT,
        f"{BLATANT_THIEVERY_NAME}: gained control of {len(stolen)} permanent(s)",
        details,
    )
    return actor, details


def _execute_fireminds_foresight(
    sink: Any,
    intent: FiremindsForesightIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)

    selections: tuple[tuple[int, str | None], ...] = (
        (3, intent.chosen_mv3),
        (2, intent.chosen_mv2),
        (1, intent.chosen_mv1),
    )

    found: list[dict[str, Any]] = []
    missed_mvs: list[int] = []

    for mv, chosen_ref in selections:
        if not chosen_ref:
            missed_mvs.append(mv)
            continue
        card = _card_by_ref(sink, chosen_ref)
        if (
            card is None
            or not _in_library(card)
            or _card_owner(card) != actor
            or not _is_instant_card(sink, card)
            or _card_mana_value(sink, card) != mv
        ):
            missed_mvs.append(mv)
            continue
        card_oid = str(getattr(card, "object_id", "") or "")
        card_name = str(getattr(card, "printed_name", "") or "")
        if not _move_card_to_hand(sink, card, actor):
            missed_mvs.append(mv)
            continue
        entry = {
            "mana_value": mv,
            "ref": str(card.ref),
            "object_id": card_oid,
            "name": card_name,
            "revealed": True,
        }
        found.append(entry)

    library_size_after = _shuffle_library(sink, actor, intent.turn_sequence)

    record = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "controller": actor,
        "found_cards": found,
        "found_count": len(found),
        "missed_mana_values": missed_mvs,
        "shuffled": True,
        "library_size_after": library_size_after,
        "turn_sequence": intent.turn_sequence,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, FIREMIND_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(
        {
            "kind": FIREMIND_ANNOTATION,
            **record,
        }
    )

    _log_event(
        sink,
        actor,
        FIREMIND_EVENT,
        f"{FIREMIND_NAME}: found {len(found)} instant card(s) and shuffled library",
        record,
    )
    return actor, record


def execute_p2_b4_45_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BlatantThieveryIntent):
        return _execute_blatant_thievery(sink, intent)
    if isinstance(intent, FiremindsForesightIntent):
        return _execute_fireminds_foresight(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_45 intent: {type(intent).__name__}")
