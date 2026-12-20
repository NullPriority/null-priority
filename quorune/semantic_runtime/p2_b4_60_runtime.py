"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-180`` (``p2-b4-60``).

Cards covered:
1. Ray of Command (``adf41d29-403d-4936-9689-3148d103e700``)
   - ``Untap target creature an opponent controls and gain control of it until
     end of turn. That creature gains haste until end of turn. When you lose
     control of the creature, tap it.``

2. Ruhan of the Fomori (``82d109ea-3421-46eb-9bbf-f7f28b548ea6``)
   - ``At the beginning of combat on your turn, choose an opponent at random.
     Ruhan attacks that player this combat if able.``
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

RAY_OF_COMMAND_ORACLE_ID = "adf41d29-403d-4936-9689-3148d103e700"
RAY_OF_COMMAND_NAME = "Ray of Command"
RAY_OF_COMMAND_CAPABILITY = "spell.ray_of_command.untap_steal_haste_delayed_tap"
RAY_OF_COMMAND_TEMPLATE_ID = "p2-b4-60-ray-of-command-v1"
RAY_OF_COMMAND_OP = "p2_b4_60_ray_of_command"
RAY_OF_COMMAND_HANDLER_ID = "choice.p2_b4_60.ray_of_command.v1"
RAY_OF_COMMAND_EVENT = "p2.b4_60.ray_of_command.resolved"
RAY_OF_COMMAND_TAP_EVENT = "p2.b4_60.ray_of_command.lost_control_tap"
RAY_OF_COMMAND_STATS_KEY = "p2_b4_60_ray_of_command_riders"
RAY_OF_COMMAND_ANNOTATION = "p2_b4_60_ray_of_command"

RUHAN_ORACLE_ID = "82d109ea-3421-46eb-9bbf-f7f28b548ea6"
RUHAN_NAME = "Ruhan of the Fomori"
RUHAN_CAPABILITY = "trigger.begin_combat.ruhan_random_opponent_must_attack"
RUHAN_TEMPLATE_ID = "p2-b4-60-ruhan-begin-combat-v1"
RUHAN_OP = "p2_b4_60_ruhan_of_the_fomori"
RUHAN_HANDLER_ID = "choice.p2_b4_60.ruhan_of_the_fomori.v1"
RUHAN_EVENT = "p2.b4_60.ruhan_of_the_fomori.resolved"
RUHAN_STATS_KEY = "p2_b4_60_ruhan_attack_requirements"
RUHAN_ANNOTATION = "p2_b4_60_ruhan_of_the_fomori"

P2_B4_60_ORACLE_IDS: dict[str, str] = {
    RAY_OF_COMMAND_NAME: RAY_OF_COMMAND_ORACLE_ID,
    RUHAN_NAME: RUHAN_ORACLE_ID,
}

P2_B4_60_OPS: frozenset[str] = frozenset(
    {
        RAY_OF_COMMAND_OP,
        RUHAN_OP,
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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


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
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_ray_of_command(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from blue."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if "protection from blue" in kws or "protection from instants" in kws:
        return False
    if "protection from everything" in kws:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"blue", "u", "instant", "instants", "everything"}:
                return False
    return True


def _active_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(turn_order, actor if actor in turn_order else turn_order[0])
    result: list[str] = []
    for seat in ordered:
        if seat == actor:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if not bool(getattr(pstate, "in_game", True)):
            continue
        result.append(seat)
    return tuple(result)


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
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
                turn_sequence=_current_turn_sequence(sink),
            )
        )


def _grant_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    anns = _ensure_card_annotations_dict(card)
    temp_kws = anns.get("temporary_keywords")
    if not isinstance(temp_kws, list):
        temp_kws = list(temp_kws) if isinstance(temp_kws, (tuple, set, frozenset)) else []
    kw = keyword.strip().lower()
    if kw not in temp_kws:
        temp_kws.append(kw)
    anns["temporary_keywords"] = temp_kws

    granted = anns.get("granted_keyword_sources")
    if not isinstance(granted, list):
        granted = []
    entry = {"keyword": kw, "source_tag": tag, "duration": "until_end_of_turn"}
    if entry not in granted:
        granted.append(entry)
    anns["granted_keyword_sources"] = granted


def _revoke_temp_keyword(card: Any, keyword: str, tag: str) -> None:
    anns = _ensure_card_annotations_dict(card)
    kw = keyword.strip().lower()
    granted = anns.get("granted_keyword_sources")
    if isinstance(granted, list):
        remaining = [
            e
            for e in granted
            if not (
                isinstance(e, Mapping)
                and e.get("keyword") == kw
                and e.get("source_tag") == tag
            )
        ]
        anns["granted_keyword_sources"] = remaining
        still_granted = any(
            isinstance(e, Mapping) and e.get("keyword") == kw for e in remaining
        )
    else:
        still_granted = False
    if not still_granted:
        temp_kws = anns.get("temporary_keywords")
        if isinstance(temp_kws, list) and kw in temp_kws:
            anns["temporary_keywords"] = [k for k in temp_kws if k != kw]


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_ray_of_command_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by active opponents that are legal
    targets for Ray of Command (tapped or untapped)."""
    state = _resolve_state(host_or_query)
    opponents = set(_active_opponents(host_or_query, actor))
    if not opponents:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) not in opponents:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_ray_of_command(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_ruhan_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return active opponents of ``actor`` in APNAP order."""
    return _active_opponents(host_or_query, actor)


def choose_ruhan_opponent_at_random(
    host_or_query: Any,
    actor: str,
    *,
    source_object_id: str = "",
    turn_sequence: int = 0,
    combat_index: int = 0,
) -> str | None:
    """Deterministically pick an active opponent at random using game seed."""
    opponents = legal_ruhan_opponents(host_or_query, actor)
    if not opponents:
        return None
    if len(opponents) == 1:
        return opponents[0]
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", None)
    if base_seed is None:
        base_seed = getattr(host_or_query, "seed", 0)
    digest_input = f"ruhan:{base_seed}:{actor}:{source_object_id}:{turn_sequence}:{combat_index}"
    seed_int = int(hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed_int)
    return opponents[rng.randrange(len(opponents))]


def _next_ruhan_combat_index(
    host_or_query: Any,
    actor: str,
    source_object_id: str,
    turn_sequence: int,
) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return 1
    riders = getattr(pstate, "stats", None) or {}
    existing = riders.get(RUHAN_STATS_KEY) or []
    count = sum(
        1
        for r in existing
        if isinstance(r, Mapping)
        and r.get("source_object_id") == source_object_id
        and r.get("turn_sequence") == turn_sequence
    )
    return count + 1


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RayOfCommandIntent:
    actor: str
    source_ref: str = ""
    target_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class RuhanOfTheFomoriIntent:
    actor: str
    source_ref: str = ""
    chosen_opponent: str | None = None
    combat_index: int = 0
    turn_sequence: int = 0


P2_B4_60_INTENT_TYPES = (
    RayOfCommandIntent,
    RuhanOfTheFomoriIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_60_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_60_OPS:
        return None
    if raw_effect.get("p2_b4_60_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_60_version for {op}")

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
        if op == RAY_OF_COMMAND_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref") is not None:
                bound["target_ref"] = str(item_ctx["target_ref"] or "")
        if op == RUHAN_OP:
            if "chosen_opponent" not in bound and item_ctx.get("chosen_opponent") is not None:
                val = item_ctx.get("chosen_opponent")
                bound["chosen_opponent"] = str(val) if val else None
            if "combat_index" not in bound and item_ctx.get("combat_index") is not None:
                bound["combat_index"] = int(item_ctx["combat_index"])

    return bound


# ---------------------------------------------------------------------------
# Executors & lifecycle helpers
# ---------------------------------------------------------------------------

def _execute_ray_of_command(
    sink: Any,
    intent: RayOfCommandIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    target_ref = intent.target_ref
    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "resolved": False,
            "reason": "no_target",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} had no target", details)
        return RAY_OF_COMMAND_EVENT, details

    card = _card_by_ref(sink, target_ref)
    if card is None or not _on_battlefield(card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_on_battlefield",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not on battlefield)", details)
        return RAY_OF_COMMAND_EVENT, details

    opponents = set(_active_opponents(sink, actor))
    prev_controller = _card_controller(card)
    if prev_controller not in opponents:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "previous_controller": prev_controller,
            "resolved": False,
            "reason": "not_controlled_by_opponent",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (illegal controller)", details)
        return RAY_OF_COMMAND_EVENT, details

    if not _is_creature(sink, card):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "not_a_creature",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not a creature)", details)
        return RAY_OF_COMMAND_EVENT, details

    if not _is_targetable_by_ray_of_command(sink, card, actor):
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "target_ref": target_ref,
            "resolved": False,
            "reason": "no_longer_targetable",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RAY_OF_COMMAND_EVENT, f"{RAY_OF_COMMAND_NAME} fizzled (not targetable)", details)
        return RAY_OF_COMMAND_EVENT, details

    was_tapped = bool(getattr(card, "tapped", False))
    card.tapped = False
    card.controller = actor
    target_oid = str(getattr(card, "object_id", "") or "")
    source_tag = f"{RAY_OF_COMMAND_ANNOTATION}:{source_oid or intent.source_ref}:{target_oid}:{turn_seq}"
    _grant_temp_keyword(card, "haste", source_tag)

    rider = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": str(card.ref),
        "previous_controller": prev_controller,
        "gaining_controller": actor,
        "granted_keyword": "haste",
        "source_tag": source_tag,
        "layer": 2,
        "duration": "until_end_of_turn",
        "was_tapped": was_tapped,
        "turn_sequence": turn_seq,
        "active": True,
        "delayed_trigger_fired": False,
        "ended_reason": None,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, RAY_OF_COMMAND_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(
        {
            "kind": RAY_OF_COMMAND_ANNOTATION,
            **rider,
        }
    )
    card_anns = _ensure_card_annotations_dict(card)
    card_anns["control_changed_by"] = RAY_OF_COMMAND_ANNOTATION
    card_anns["previous_controller"] = prev_controller

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "target_ref": str(card.ref),
        "target_object_id": target_oid,
        "previous_controller": prev_controller,
        "was_tapped": was_tapped,
        "untapped": True,
        "granted_haste": True,
        "delayed_tap_installed": True,
        "resolved": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RAY_OF_COMMAND_EVENT,
        f"{RAY_OF_COMMAND_NAME} untapped and gained control of {card.ref} with haste until end of turn",
        details,
    )
    return RAY_OF_COMMAND_EVENT, details


def expire_ray_of_command_at_cleanup(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Expire active Ray of Command control-change / haste effects during cleanup
    (CR 514.2) and fire the delayed trigger to tap the creature on control loss."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RAY_OF_COMMAND_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue

            target_oid = str(rider.get("target_object_id") or "")
            target_ref = str(rider.get("target_ref") or "")
            card = _card_by_object_id_or_ref(sink, target_oid) or _card_by_ref(sink, target_ref)
            source_tag = str(rider.get("source_tag") or "")
            gaining_ctrl = str(rider.get("gaining_controller") or seat)
            prev_ctrl = str(rider.get("previous_controller") or "")

            if card is None or not _on_battlefield(card) or str(getattr(card, "object_id", "") or "") != target_oid:
                rider["active"] = False
                rider["ended_reason"] = "left_battlefield"
                results.append({"target_ref": target_ref, "ended_reason": "left_battlefield", "tapped": False})
                continue

            _revoke_temp_keyword(card, "haste", source_tag)

            current_ctrl = _card_controller(card)
            if current_ctrl == gaining_ctrl and prev_ctrl:
                card.controller = prev_ctrl
                was_tapped = bool(getattr(card, "tapped", False))
                card.tapped = True
                rider["active"] = False
                rider["delayed_trigger_fired"] = True
                rider["ended_reason"] = "cleanup"
                tap_details = {
                    "target_ref": str(card.ref),
                    "target_object_id": target_oid,
                    "losing_controller": gaining_ctrl,
                    "returned_to": prev_ctrl,
                    "was_already_tapped": was_tapped,
                    "tapped": True,
                    "ended_reason": "cleanup",
                    "turn_sequence": rider.get("turn_sequence", 0),
                }
                _log_event(
                    sink,
                    gaining_ctrl,
                    RAY_OF_COMMAND_TAP_EVENT,
                    f"{RAY_OF_COMMAND_NAME} ended at cleanup; returned {card.ref} to {prev_ctrl} and tapped it",
                    tap_details,
                )
                results.append(tap_details)
            else:
                rider["active"] = False
                rider["ended_reason"] = "control_already_changed"
                results.append(
                    {
                        "target_ref": str(card.ref),
                        "ended_reason": "control_already_changed",
                        "tapped": False,
                    }
                )

    return results


def handle_ray_of_command_control_loss(
    sink: Any,
    target_ref_or_oid: str,
    new_controller: str,
) -> list[dict[str, Any]]:
    """Fire the delayed trigger when the Ray of Command controller loses control
    of the creature for any reason prior to cleanup."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    card = _card_by_object_id_or_ref(sink, target_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return []
    target_oid = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    results: list[dict[str, Any]] = []

    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RAY_OF_COMMAND_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict):
                continue
            if not rider.get("active", False):
                continue
            if str(rider.get("target_object_id") or "") != target_oid:
                continue
            gaining_ctrl = str(rider.get("gaining_controller") or seat)
            if new_controller == gaining_ctrl:
                continue

            card.controller = new_controller
            was_tapped = bool(getattr(card, "tapped", False))
            card.tapped = True
            rider["active"] = False
            rider["delayed_trigger_fired"] = True
            rider["ended_reason"] = "control_changed"
            rider["lost_to"] = new_controller
            tap_details = {
                "target_ref": target_ref,
                "target_object_id": target_oid,
                "losing_controller": gaining_ctrl,
                "lost_to": new_controller,
                "was_already_tapped": was_tapped,
                "tapped": True,
                "ended_reason": "control_changed",
                "turn_sequence": rider.get("turn_sequence", 0),
            }
            _log_event(
                sink,
                gaining_ctrl,
                RAY_OF_COMMAND_TAP_EVENT,
                f"{RAY_OF_COMMAND_NAME} controller lost control of {target_ref} to {new_controller}; tapped it",
                tap_details,
            )
            results.append(tap_details)

    return results


def _execute_ruhan_of_the_fomori(
    sink: Any,
    intent: RuhanOfTheFomoriIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    opponents = legal_ruhan_opponents(sink, actor)
    combat_index = intent.combat_index or _next_ruhan_combat_index(
        sink, actor, source_oid, turn_seq
    )

    if not opponents:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": actor,
            "chosen_opponent": None,
            "combat_index": combat_index,
            "must_attack_player_only": False,
            "reason": "no_opponents",
            "turn_sequence": turn_seq,
        }
        _log_event(sink, actor, RUHAN_EVENT, f"{RUHAN_NAME} had no opponent to choose", details)
        return RUHAN_EVENT, details

    chosen = intent.chosen_opponent
    if chosen is not None and chosen not in opponents:
        raise SemanticNodeError(
            f"Illegal opponent {chosen!r} for {RUHAN_NAME}; active opponents: {opponents}"
        )
    if chosen is None:
        chosen = choose_ruhan_opponent_at_random(
            sink,
            actor,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
            combat_index=combat_index,
        )

    # Multiple combat phases: supersede any prior combat's active requirement.
    if actor_pstate is not None:
        riders = _ensure_stats_list(actor_pstate, RUHAN_STATS_KEY)
        for existing in riders:
            if (
                isinstance(existing, dict)
                and existing.get("active", False)
                and existing.get("source_object_id") == source_oid
            ):
                existing["active"] = False
                existing["ended_reason"] = "superseded_by_new_combat"

        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "controller": actor,
            "chosen_opponent": chosen,
            "must_attack_player_only": True,
            "turn_sequence": turn_seq,
            "combat_index": combat_index,
            "active": True,
            "ended_reason": None,
        }
        riders.append(rider)
    else:
        rider = {
            "source_object_id": source_oid,
            "source_ref": intent.source_ref,
            "controller": actor,
            "chosen_opponent": chosen,
            "must_attack_player_only": True,
            "turn_sequence": turn_seq,
            "combat_index": combat_index,
            "active": True,
            "ended_reason": None,
        }

    _ensure_annotations_list(state).append(
        {
            "kind": RUHAN_ANNOTATION,
            **rider,
        }
    )
    if source is not None:
        src_anns = _ensure_card_annotations_dict(source)
        src_anns["ruhan_forced_opponent"] = chosen
        src_anns["ruhan_combat_index"] = combat_index

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "chosen_opponent": chosen,
        "combat_index": combat_index,
        "must_attack_player_only": True,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        RUHAN_EVENT,
        f"{RUHAN_NAME} chose {chosen} at random (combat #{combat_index}); must attack that player if able",
        details,
    )
    return RUHAN_EVENT, details


def evaluate_ruhan_attack_requirement(
    host_or_query: Any,
    ruhan_ref_or_oid: str,
    *,
    has_attack_cost: bool = False,
    cant_attack: bool = False,
) -> dict[str, Any]:
    """Evaluate Ruhan's attack requirement at declare attackers step (per rulings)."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(host_or_query, ruhan_ref_or_oid)
    if card is None or not _on_battlefield(card):
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "not_on_battlefield",
        }
    controller = _card_controller(card)
    target_oid = str(getattr(card, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    active_rider: dict[str, Any] | None = None
    if pstate is not None:
        stats = getattr(pstate, "stats", None) or {}
        for r in reversed(stats.get(RUHAN_STATS_KEY) or []):
            if (
                isinstance(r, dict)
                and r.get("active", False)
                and r.get("source_object_id") == target_oid
            ):
                active_rider = r
                break
    if active_rider is None:
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "no_active_requirement",
        }

    chosen = str(active_rider.get("chosen_opponent") or "")
    if not chosen or chosen not in _active_opponents(host_or_query, controller):
        return {
            "forced_opponent": None,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "chosen_opponent_left_game",
        }
    if bool(getattr(card, "tapped", False)):
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "tapped",
        }
    if cant_attack:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "cant_attack",
        }
    kws = _card_keywords(host_or_query, card)
    summoning_sick = bool(getattr(card, "summoning_sick", False)) or bool(
        (getattr(card, "annotations", None) or {}).get("summoning_sick", False)
    )
    if summoning_sick and "haste" not in kws:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "summoning_sick",
        }
    if has_attack_cost:
        return {
            "forced_opponent": chosen,
            "must_attack_chosen_player": False,
            "can_choose_other_or_skip": True,
            "reason": "attack_cost_not_forced",
        }

    return {
        "forced_opponent": chosen,
        "must_attack_chosen_player": True,
        "must_attack_player_only": True,
        "can_choose_other_or_skip": False,
        "reason": "forced_to_attack_player",
    }


def clear_ruhan_attack_requirement(
    sink: Any,
    ruhan_ref_or_oid: str | None = None,
) -> int:
    """Clear active Ruhan attack requirements at end of combat."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    target_oid = ""
    if ruhan_ref_or_oid:
        card = _card_by_object_id_or_ref(sink, ruhan_ref_or_oid)
        target_oid = str(getattr(card, "object_id", "") or "") if card is not None else ruhan_ref_or_oid
    cleared = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(RUHAN_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if target_oid and rider.get("source_object_id") != target_oid:
                continue
            rider["active"] = False
            rider["ended_reason"] = "end_of_combat"
            cleared += 1
    return cleared


def execute_p2_b4_60_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RayOfCommandIntent):
        return _execute_ray_of_command(sink, intent)
    if isinstance(intent, RuhanOfTheFomoriIntent):
        return _execute_ruhan_of_the_fomori(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_60 intent: {type(intent).__name__}")
