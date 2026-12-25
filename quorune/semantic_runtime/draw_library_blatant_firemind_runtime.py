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
from typing import Any, Mapping

from ..characteristic_evaluation import effective_type_line, type_parts
from ..rules.p2_common import apnap_order
from .context import (
    SemanticNodeError,
    shared_bind_versioned_actor_source,
    shared_resolve_state_cards,
)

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

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller


from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_in_library_320add69 as _in_library




from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record


def _card_type_line(host_or_query: Any, card: Any) -> str:
    try:
        return effective_type_line(host_or_query, card)
    except KeyError:
        # Library tests can carry synthetic cards with annotations/type_line
        # and no backing catalog oracle_id.
        val = getattr(card, "type_line", None)
        if isinstance(val, str) and val:
            return val
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            for key in ("effective_type_line", "type_line"):
                ann_val = annotations.get(key)
                if isinstance(ann_val, str) and ann_val:
                    return ann_val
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
    if card is None:
        return None

    def _parse(raw: Any) -> int | None:
        if raw is None or isinstance(raw, bool):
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
            if f.is_integer():
                return int(f)
        except ValueError:
            pass
        return None

    val = _parse(getattr(card, "mana_value", None))
    if val is not None:
        return val
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = _parse(ann.get(key))
            if val is not None:
                return val
    try:
        rec = _lookup_card_record(host_or_query, card)
    except Exception:
        rec = None
    if rec is not None:
        return _parse(getattr(rec, "mana_value", None))
    return None


def _card_keywords(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    out: list[str] = []
    def _extend(raw: Any) -> None:
        if isinstance(raw, (list, tuple, set, frozenset)):
            for k in raw:
                if k is not None:
                    s = str(k).strip().casefold()
                    if s:
                        out.append(s)
    _extend(getattr(card, "keywords", None))
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        _extend(ann.get("keywords"))
        for f in ("shroud", "hexproof", "protection_from_blue", "protection_from_sorceries"):
            if ann.get(f) is True:
                out.append(f.replace("_", " "))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        _extend(getattr(rec, "keywords", None))
    return frozenset(out)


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


from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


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


from .semantic_runtime_helpers_03 import shared_log_event_70ad093b as _log_event
from .semantic_runtime_helpers_03 import shared_bind_actor_source_fields
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move
from .library_shuffle import shuffle_library_count


def _move_card_to_hand(sink: Any, card: Any, actor: str) -> bool:
    """Move ``card`` to its owner's hand using ``ZoneTransitionOwner``."""
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    owner_seat = _card_owner(card) or actor
    return dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(oid, "hand", controller=owner_seat or None),
    ).moved


def _shuffle_library(sink: Any, player_id: str, turn_sequence: int) -> int:
    """Deterministically shuffle ``player_id``'s library (CR 701.20)."""
    def _seed(_s: Any, _st: Any, lib: list[Any]) -> int:
        seed_material = f"{player_id}:{turn_sequence}:{','.join(str(x) for x in lib)}"
        digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big")

    return shuffle_library_count(
        sink,
        player_id,
        seed_fn=_seed,
        rng_source="state",
    )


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
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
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
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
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
    bound, controller, source_ref = shared_bind_versioned_actor_source(host, item, raw_effect, version_key="p2_b4_45_version", op=op, bind_fn=shared_bind_actor_source_fields)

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
