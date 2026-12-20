"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-290`` (``p2-b6-50``).

Cards covered:
1. Wizard Mentor (Creature — Human Wizard)
   - ``{T}: Return this creature and target creature you control to their
     owner's hand.``

2. Dread Slaver (Creature — Zombie Horror)
   - ``Whenever a creature dealt damage by this creature this turn dies,
     return it to the battlefield under your control. That creature is a black
     Zombie in addition to its other colors and types.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WIZARD_MENTOR_NAME = "Wizard Mentor"
WIZARD_MENTOR_TEMPLATE_ID = "p2-b6-50-wizard-mentor-v1"
WIZARD_MENTOR_OP = "p2_b6_50_wizard_mentor"
WIZARD_MENTOR_HANDLER_ID = "choice.p2_b6_50.wizard_mentor.v1"
WIZARD_MENTOR_CAPABILITY = "activated.wizard_mentor.bounce_self_and_target_creature"
WIZARD_MENTOR_EVENT = "p2.b6_50.wizard_mentor.resolved"
WIZARD_MENTOR_STATS_KEY = "p2_b6_50_wizard_mentor_records"

DREAD_SLAVER_NAME = "Dread Slaver"
DREAD_SLAVER_TEMPLATE_ID = "p2-b6-50-dread-slaver-v1"
DREAD_SLAVER_OP = "p2_b6_50_dread_slaver"
DREAD_SLAVER_HANDLER_ID = "choice.p2_b6_50.dread_slaver.v1"
DREAD_SLAVER_CAPABILITY = "trigger.dies.dread_slaver_reanimate_black_zombie"
DREAD_SLAVER_EVENT = "p2.b6_50.dread_slaver.resolved"
DREAD_SLAVER_STATS_KEY = "p2_b6_50_dread_slaver_records"
DREAD_SLAVER_DAMAGE_STATS_KEY = "p2_b6_50_dread_slaver_damage_marks"
DREAD_SLAVER_ZOMBIE_ANNOTATION = "p2_b6_50_dread_slaver_zombie"

P2_B6_50_OPS: frozenset[str] = frozenset(
    {
        WIZARD_MENTOR_OP,
        DREAD_SLAVER_OP,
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


def _card_subtypes(host_or_query: Any, card: Any) -> tuple[str, ...]:
    tl = _card_type_line(host_or_query, card)
    result: list[str] = []
    if tl:
        _, subtypes, _ = type_parts(tl)
        for st in subtypes:
            if st and st not in result:
                result.append(st)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for extra in ann.get("added_subtypes") or ():
            val = str(extra).lower()
            if val and val not in result:
                result.append(val)
    return tuple(result)


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    colors: list[str] = []
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if rec_colors:
            for c in rec_colors:
                val = str(c).upper()
                if val and val not in colors:
                    colors.append(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for base in ann.get("colors") or ():
            val = str(base).upper()
            if val and val not in colors:
                colors.append(val)
        for extra in ann.get("added_colors") or ():
            val = str(extra).upper()
            if val and val not in colors:
                colors.append(val)
    return tuple(colors)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "")) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


def _ensure_stats_list(pstate: Any, key: str) -> list[Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats) if isinstance(stats, Mapping) else {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))


def _move_cards_to_owners_hand(sink: Any, cards: list[Any]) -> list[str]:
    if not cards:
        return []
    oids: list[str] = []
    dest_controllers: dict[str, str] = {}
    for card in cards:
        oid = str(getattr(card, "object_id", ""))
        if not oid or oid in dest_controllers:
            continue
        owner = str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")
        oids.append(oid)
        dest_controllers[oid] = owner
    if not oids:
        return []

    if callable(getattr(sink, "active_seats", None)) and hasattr(sink, "move_card"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            owner_helper = ZoneTransitionOwner(sink)
            owner_helper.move_cards_simultaneously(
                oids,
                "hand",
                destination_controllers=dest_controllers,
            )
            return oids
        except Exception:
            pass

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    for card in cards:
        oid = str(getattr(card, "object_id", ""))
        if oid not in dest_controllers:
            continue
        owner = dest_controllers[oid]
        if hasattr(sink, "move_card"):
            try:
                sink.move_card(oid, "hand", controller=owner, tapped=False)
                continue
            except Exception:
                pass
        old_zone = str(getattr(card, "zone", ""))
        old_controller = str(getattr(card, "controller", "") or owner)
        for pseat in (old_controller, owner):
            ps = players.get(pseat)
            if ps is not None and old_zone in ps.zones:
                while oid in ps.zones[old_zone]:
                    ps.zones[old_zone].remove(oid)
        card.zone = "hand"
        card.controller = owner
        if hasattr(card, "tapped"):
            card.tapped = False
        owner_ps = players.get(owner)
        if owner_ps is not None:
            hand_zone = owner_ps.zones.setdefault("hand", [])
            if oid not in hand_zone:
                hand_zone.append(oid)
    return oids


def _move_card_to_battlefield(
    sink: Any,
    card: Any,
    controller: str,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    if not oid:
        return
    if callable(getattr(sink, "active_seats", None)) and hasattr(sink, "move_card"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(
                oid,
                "battlefield",
                controller=controller,
                tapped=False,
            )
            return
        except Exception:
            pass
    if hasattr(sink, "move_card"):
        try:
            sink.move_card(oid, "battlefield", controller=controller, tapped=False)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", ""))
    old_owner = str(getattr(card, "owner", "") or controller)
    old_controller = str(getattr(card, "controller", "") or old_owner)
    players = getattr(state, "players", None) or {}
    for pseat in (old_controller, old_owner, controller):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = "battlefield"
    card.controller = controller
    if hasattr(card, "tapped"):
        card.tapped = False
    ctrl_ps = players.get(controller)
    if ctrl_ps is not None:
        bf_zone = ctrl_ps.zones.setdefault("battlefield", [])
        if oid not in bf_zone:
            bf_zone.append(oid)


# ---------------------------------------------------------------------------
# Public legality & tracking helpers
# ---------------------------------------------------------------------------

def legal_controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def record_dread_slaver_damage(
    host_or_query: Any,
    source_ref: str,
    damaged_ref: str,
    *,
    turn_sequence: int | None = None,
    controller: str | None = None,
) -> None:
    """Record that Dread Slaver (``source_ref``) dealt damage to ``damaged_ref`` this turn."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    if controller is None:
        src = _card_by_ref(state, source_ref)
        controller = str(getattr(src, "controller", "") or "") if src is not None else ""
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) if controller else None
    if pstate is not None:
        marks = _ensure_stats_list(pstate, DREAD_SLAVER_DAMAGE_STATS_KEY)
        entry = {
            "source_ref": str(source_ref),
            "damaged_ref": str(damaged_ref),
            "turn_sequence": turn_seq,
        }
        if entry not in marks:
            marks.append(entry)
    target = _card_by_ref(state, damaged_ref)
    if target is not None:
        ann = getattr(target, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            target.annotations = ann
        damaged_by = ann.get("p2_b6_50_damaged_by")
        if not isinstance(damaged_by, list):
            damaged_by = []
            ann["p2_b6_50_damaged_by"] = damaged_by
        mark = {"source_ref": str(source_ref), "turn_sequence": turn_seq}
        if mark not in damaged_by:
            damaged_by.append(mark)


def was_damaged_by_dread_slaver_this_turn(
    host_or_query: Any,
    source_ref: str,
    target_card: Any,
    *,
    controller: str = "",
    turn_sequence: int | None = None,
) -> bool:
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    target_ref = str(getattr(target_card, "ref", "") or "")
    ann = getattr(target_card, "annotations", None)
    if isinstance(ann, Mapping):
        for entry in ann.get("p2_b6_50_damaged_by") or ():
            if (
                isinstance(entry, Mapping)
                and str(entry.get("source_ref", "")) == str(source_ref)
                and int(entry.get("turn_sequence", -1)) == turn_seq
            ):
                return True
    players = getattr(state, "players", None) or {}
    seats = [controller] if controller and controller in players else list(players.keys())
    for seat in seats:
        ps = players.get(seat)
        if ps is None:
            continue
        stats = getattr(ps, "stats", None) or {}
        for entry in stats.get(DREAD_SLAVER_DAMAGE_STATS_KEY) or ():
            if (
                isinstance(entry, Mapping)
                and str(entry.get("source_ref", "")) == str(source_ref)
                and str(entry.get("damaged_ref", "")) == target_ref
                and int(entry.get("turn_sequence", -1)) == turn_seq
            ):
                return True
    return False


def dread_slaver_reanimate_colors_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> dict[str, tuple[str, ...]]:
    return {
        "colors": _card_colors(host_or_query, card),
        "subtypes": _card_subtypes(host_or_query, card),
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WizardMentorIntent:
    controller: str
    source_ref: str
    target_ref: str
    source_object_id: str = ""
    capability: str = WIZARD_MENTOR_CAPABILITY


@dataclass(frozen=True)
class DreadSlaverIntent:
    controller: str
    source_ref: str
    target_ref: str
    target_object_id: str = ""
    turn_sequence: int | None = None
    damaged_by_source: bool = False
    capability: str = DREAD_SLAVER_CAPABILITY


P2_B6_50_INTENT_TYPES = (
    WizardMentorIntent,
    DreadSlaverIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wizard_mentor(
    sink: Any,
    intent: WizardMentorIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target = _card_by_ref(sink, intent.target_ref)
    source = _card_by_object_id_or_ref(sink, intent.source_object_id or intent.source_ref)
    if source is None and intent.source_ref:
        source = _card_by_ref(sink, intent.source_ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "returned_object_ids": [],
        "source_returned": False,
        "target_returned": False,
        "reason": "",
    }

    if (
        target is None
        or not _is_battlefield_creature(sink, target)
        or str(getattr(target, "controller", "") or "") != intent.controller
    ):
        details["reason"] = "target_illegal_at_resolution"
    else:
        to_bounce: list[Any] = []
        seen_oids: set[str] = set()
        if source is not None and str(getattr(source, "zone", "")) == "battlefield":
            src_oid = str(getattr(source, "object_id", ""))
            if src_oid and src_oid not in seen_oids:
                to_bounce.append(source)
                seen_oids.add(src_oid)
        tgt_oid = str(getattr(target, "object_id", ""))
        if tgt_oid and tgt_oid not in seen_oids:
            to_bounce.append(target)
            seen_oids.add(tgt_oid)
        returned_oids = _move_cards_to_owners_hand(sink, to_bounce)
        details["returned_object_ids"] = returned_oids
        src_id = str(getattr(source, "object_id", "")) if source is not None else ""
        details["source_returned"] = bool(src_id and src_id in returned_oids)
        details["target_returned"] = bool(tgt_oid and tgt_oid in returned_oids)
        if src_id and src_id == tgt_oid:
            details["reason"] = "bounced_self_only"
        elif details["source_returned"] and details["target_returned"]:
            details["reason"] = "bounced_self_and_target"
        elif details["target_returned"]:
            details["reason"] = "bounced_target_source_left"
        else:
            details["reason"] = "nothing_returned"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, WIZARD_MENTOR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WIZARD_MENTOR_EVENT,
        f"{WIZARD_MENTOR_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def _execute_dread_slaver(
    sink: Any,
    intent: DreadSlaverIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target = _card_by_object_id_or_ref(sink, intent.target_object_id or intent.target_ref)
    if target is None and intent.target_ref:
        target = _card_by_ref(sink, intent.target_ref)

    turn_seq = _current_turn_sequence(state) if intent.turn_sequence is None else int(intent.turn_sequence)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "")) if target is not None else intent.target_object_id,
        "reanimated": False,
        "controller": intent.controller,
        "added_colors": [],
        "added_subtypes": [],
        "reason": "",
    }

    if target is None or str(getattr(target, "zone", "")) != "graveyard":
        details["reason"] = "target_not_in_graveyard"
    elif not (
        intent.damaged_by_source
        or was_damaged_by_dread_slaver_this_turn(
            sink,
            intent.source_ref,
            target,
            controller=intent.controller,
            turn_sequence=turn_seq,
        )
    ):
        details["reason"] = "not_damaged_by_source_this_turn"
    else:
        _move_card_to_battlefield(sink, target, intent.controller)
        ann = getattr(target, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann) if isinstance(ann, Mapping) else {}
            target.annotations = ann
        added_colors = list(ann.get("added_colors") or [])
        if "B" not in added_colors:
            added_colors.append("B")
        ann["added_colors"] = added_colors

        added_subtypes = list(ann.get("added_subtypes") or [])
        if "Zombie" not in added_subtypes and "zombie" not in [s.lower() for s in added_subtypes]:
            added_subtypes.append("Zombie")
        ann["added_subtypes"] = added_subtypes

        ann[DREAD_SLAVER_ZOMBIE_ANNOTATION] = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "add_colors": ["B"],
            "add_subtypes": ["Zombie"],
            "turn_sequence": turn_seq,
        }
        details["reanimated"] = True
        details["added_colors"] = ["B"]
        details["added_subtypes"] = ["Zombie"]
        details["reason"] = "reanimated_as_black_zombie"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, DREAD_SLAVER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DREAD_SLAVER_EVENT,
        f"{DREAD_SLAVER_NAME}: {details['reason']} ({intent.target_ref})",
        details,
    )
    return intent.controller, details


def execute_p2_b6_50_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WizardMentorIntent):
        return _execute_wizard_mentor(sink, intent)
    if isinstance(intent, DreadSlaverIntent):
        return _execute_dread_slaver(sink, intent)
    raise TypeError(f"Unsupported p2_b6_50 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_50_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_50_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_ref", "")
        or getattr(item, "ref", "")
        or ""
    )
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
