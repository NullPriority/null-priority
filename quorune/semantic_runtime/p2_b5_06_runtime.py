"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-186`` (``p2-b5-06``).

Cards covered:
1. Common Goal (``d4030d30-4c24-458c-87a9-c2f80bb68d27``)
   - ``One or two target creatures you control each deal damage equal to their
     power to target creature an opponent controls.``

2. Dathon and Picard at El-Adrel (``76b7e1ee-43f0-4b56-822a-71b064c9201b``)
   - ``Choose one —
     • Temba, His Arms Wide — Target creature gets +3/+3 and gains trample
       until end of turn.
     • Shaka, When the Walls Fell — Each opponent sacrifices a nontoken
       artifact or enchantment of their choice.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

COMMON_GOAL_ORACLE_ID = "d4030d30-4c24-458c-87a9-c2f80bb68d27"
COMMON_GOAL_NAME = "Common Goal"
COMMON_GOAL_CAPABILITY = "spell.common_goal.one_or_two_creatures_bite_opponent_creature"
COMMON_GOAL_TEMPLATE_ID = "p2-b5-06-common-goal-v1"
COMMON_GOAL_OP = "p2_b5_06_common_goal"
COMMON_GOAL_HANDLER_ID = "choice.p2_b5_06.common_goal.v1"
COMMON_GOAL_TARGET_OP = "p2_b5_06_common_goal_target"
COMMON_GOAL_TARGET_HANDLER_ID = "choice.p2_b5_06.common_goal_target.v1"
COMMON_GOAL_EVENT = "p2.b5_06.common_goal.resolved"
COMMON_GOAL_ANNOTATION = "p2_b5_06_common_goal_damage"
COMMON_GOAL_STATS_KEY = "p2_b5_06_common_goal_damage"

DATHON_ORACLE_ID = "76b7e1ee-43f0-4b56-822a-71b064c9201b"
DATHON_NAME = "Dathon and Picard at El-Adrel"
DATHON_CAPABILITY = "spell.dathon_and_picard.modal_pump_trample_or_each_opp_sac"
DATHON_TEMPLATE_ID = "p2-b5-06-dathon-and-picard-v1"
DATHON_OP = "p2_b5_06_dathon_and_picard"
DATHON_HANDLER_ID = "choice.p2_b5_06.dathon_and_picard.v1"

DATHON_MODE_TEMBA = "temba_his_arms_wide"
DATHON_MODE_SHAKA = "shaka_when_the_walls_fell"
DATHON_MODES: tuple[str, ...] = (DATHON_MODE_TEMBA, DATHON_MODE_SHAKA)

DATHON_TEMBA_OP = "p2_b5_06_dathon_temba"
DATHON_TEMBA_HANDLER_ID = "choice.p2_b5_06.dathon_temba.v1"
DATHON_TEMBA_EVENT = "p2.b5_06.dathon.temba_applied"
DATHON_TEMBA_ANNOTATION = "p2_b5_06_dathon_temba_rider"
DATHON_TEMBA_STATS_KEY = "p2_b5_06_dathon_temba_riders"

DATHON_SHAKA_OP = "p2_b5_06_dathon_shaka"
DATHON_SHAKA_HANDLER_ID = "choice.p2_b5_06.dathon_shaka.v1"
DATHON_SHAKA_EVENT = "p2.b5_06.dathon.shaka_sacrificed"

P2_B5_06_ORACLE_IDS: dict[str, str] = {
    COMMON_GOAL_NAME: COMMON_GOAL_ORACLE_ID,
    DATHON_NAME: DATHON_ORACLE_ID,
}

P2_B5_06_OPS: frozenset[str] = frozenset(
    {
        COMMON_GOAL_OP,
        COMMON_GOAL_TARGET_OP,
        DATHON_OP,
        DATHON_TEMBA_OP,
        DATHON_SHAKA_OP,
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


def _is_token_card(card: Any) -> bool:
    if getattr(card, "is_token", False) is True or getattr(card, "token", False) is True:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_token") is True or annotations.get("token") is True:
            return True
    return False


def _is_nontoken_artifact_or_enchantment(host_or_query: Any, card: Any) -> bool:
    if _is_token_card(card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if "artifact" in types or "enchantment" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_artifact") is True or annotations.get("is_enchantment") is True:
            return True
    return False


def _card_printed_power(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _effective_power(host_or_query: Any, card: Any) -> int:
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    counters = getattr(card, "counters", None)
    plus = 0
    minus = 0
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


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


def _opponents_in_apnap_order(host_or_query: Any, caster: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(
        getattr(state, "active_player", "")
        or getattr(state, "active_seat", "")
        or (turn_order[0] if turn_order else "")
    )
    ordered = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())
    result: list[str] = []
    for seat in ordered:
        if seat == caster:
            continue
        pstate = players.get(seat)
        if pstate is None:
            continue
        if not getattr(pstate, "in_game", True):
            continue
        result.append(seat)
    return tuple(result)


def _sacrifice_permanent(sink: Any, card: Any) -> bool:
    """Move ``card`` from the battlefield to its owner's graveyard."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    owner_seat = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=owner_seat)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    controller_seat = _card_controller(card)
    players = getattr(state, "players", None) or {}
    pstate_ctrl = players.get(controller_seat)
    if pstate_ctrl is not None:
        zones = getattr(pstate_ctrl, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    pstate_owner = players.get(owner_seat) or pstate_ctrl
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get("graveyard")
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = "graveyard"
    card.controller = owner_seat
    card.tapped = False
    return True


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures currently on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures currently on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_all_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_nontoken_artifacts_or_enchantments(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of nontoken artifacts or enchantments controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_nontoken_artifact_or_enchantment(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def dathon_temba_pt_bonus(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return total ``(power_delta, toughness_delta)`` from active Temba riders (CR 400.7)."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return (0, 0)
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    power_total = 0
    tough_total = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            if entry_oid:
                if entry_oid != card_oid:
                    continue
            elif entry.get("target_ref") != card_ref:
                continue
            power_total += int(entry.get("power_delta", 0) or 0)
            tough_total += int(entry.get("toughness_delta", 0) or 0)
    return (power_total, tough_total)


def dathon_temba_has_trample(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if an active Temba rider grants trample to ``card_or_ref`` (CR 400.7)."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return False
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            if entry_oid:
                if entry_oid != card_oid:
                    continue
            elif entry.get("target_ref") != card_ref:
                continue
            keywords = entry.get("granted_keywords") or ()
            if "trample" in keywords:
                return True
    return False


def cleanup_dathon_temba_eot_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Temba end-of-turn riders."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(DATHON_TEMBA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[DATHON_TEMBA_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == DATHON_TEMBA_ANNOTATION
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalIntent:
    actor: str
    source_ref: str
    source_refs: tuple[str, ...]
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DathonTembaIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DathonShakaIntent:
    actor: str
    controller: str
    source_ref: str
    card_ref: str | None
    turn_sequence: int


P2_B5_06_INTENT_TYPES = (
    CommonGoalIntent,
    DathonTembaIntent,
    DathonShakaIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_06_OPS:
        return None
    if raw_effect.get("p2_b5_06_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_06_version for {op}")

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
        if op in (COMMON_GOAL_OP, COMMON_GOAL_TARGET_OP):
            if "source_refs" not in bound and item_ctx.get("source_refs") is not None:
                bound["source_refs"] = tuple(str(x) for x in item_ctx["source_refs"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_OP:
            if "mode" not in bound and item_ctx.get("mode"):
                bound["mode"] = str(item_ctx["mode"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_TEMBA_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DATHON_SHAKA_OP:
            if "_controller" not in bound and item_ctx.get("_controller"):
                bound["_controller"] = str(item_ctx["_controller"])
            if "card_ref" not in bound and item_ctx.get("card_ref"):
                bound["card_ref"] = str(item_ctx["card_ref"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_common_goal(
    sink: Any,
    intent: CommonGoalIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref or not intent.source_refs:
        details = {
            "source_ref": intent.source_ref,
            "source_refs": list(intent.source_refs),
            "target_ref": intent.target_ref,
            "dealt": False,
            "total_damage": 0,
            "damage_dealt": [],
            "reason": "no_legal_targets",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "source_refs": list(intent.source_refs),
            "target_ref": intent.target_ref,
            "dealt": False,
            "total_damage": 0,
            "damage_dealt": [],
            "reason": "target_left_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    seen: set[str] = set()
    damage_entries: list[dict[str, Any]] = []
    total_damage = 0
    for src_ref in intent.source_refs:
        if src_ref in seen:
            continue
        seen.add(src_ref)
        src_card = _card_by_ref(sink, src_ref)
        if src_card is None or not _on_battlefield(src_card) or not _is_creature_card(sink, src_card):
            continue
        if _card_controller(src_card) != actor:
            continue
        power = _effective_power(sink, src_card)
        if power <= 0:
            damage_entries.append(
                {
                    "source_ref": src_ref,
                    "source_object_id": str(getattr(src_card, "object_id", "") or ""),
                    "amount": 0,
                }
            )
            continue
        current = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = current + power
        total_damage += power
        damage_entries.append(
            {
                "source_ref": src_ref,
                "source_object_id": str(getattr(src_card, "object_id", "") or ""),
                "amount": power,
            }
        )

    record = {
        "kind": COMMON_GOAL_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "source_refs": list(intent.source_refs),
        "damage_dealt": damage_entries,
        "total_damage": total_damage,
        "dealt": total_damage > 0,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, COMMON_GOAL_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(dict(record))

    _log_event(
        sink,
        actor,
        COMMON_GOAL_EVENT,
        f"{COMMON_GOAL_NAME}: dealt {total_damage} total damage to {target.ref}",
        record,
    )
    return actor, record


def _execute_dathon_temba(
    sink: Any,
    intent: DathonTembaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "mode": DATHON_MODE_TEMBA,
            "target_ref": None,
            "applied": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "mode": DATHON_MODE_TEMBA,
            "target_ref": intent.target_ref,
            "applied": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    rider = {
        "kind": DATHON_TEMBA_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 3,
        "toughness_delta": 3,
        "granted_keywords": ["trample"],
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, DATHON_TEMBA_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "mode": DATHON_MODE_TEMBA,
        "applied": True,
    }
    _log_event(
        sink,
        actor,
        DATHON_TEMBA_EVENT,
        f"{DATHON_NAME}: Temba granted +3/+3 and trample to {target.ref} until end of turn",
        details,
    )
    return actor, details


def _execute_dathon_shaka(
    sink: Any,
    intent: DathonShakaIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "mode": DATHON_MODE_SHAKA,
            "card_ref": None,
            "sacrificed": False,
            "reason": "no_legal_nontoken_artifact_or_enchantment",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or not _on_battlefield(card)
        or _card_controller(card) != actor
        or not _is_nontoken_artifact_or_enchantment(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "mode": DATHON_MODE_SHAKA,
            "card_ref": intent.card_ref,
            "sacrificed": False,
            "reason": "illegal_or_missing_permanent",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    moved = _sacrifice_permanent(sink, card)
    details = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "mode": DATHON_MODE_SHAKA,
        "card_ref": str(card.ref),
        "new_object_id": str(getattr(card, "object_id", "") or ""),
        "sacrificed": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DATHON_SHAKA_EVENT,
        f"{DATHON_NAME}: {actor} sacrificed {card.ref} (Shaka, When the Walls Fell)",
        details,
    )
    return actor, details


def execute_p2_b5_06_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CommonGoalIntent):
        return _execute_common_goal(sink, intent)
    if isinstance(intent, DathonTembaIntent):
        return _execute_dathon_temba(sink, intent)
    if isinstance(intent, DathonShakaIntent):
        return _execute_dathon_shaka(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_06 intent: {type(intent).__name__}")
