"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-321`` (``p2-b7-21``).

Cards covered:
1. Pestilent Haze (Sorcery, {1}{B}{B})
   - ``Choose one —``
     ``• All creatures get -2/-2 until end of turn.``
     ``• Remove two loyalty counters from each planeswalker.``

2. Redcap Melee (Instant, {R})
   - ``Redcap Melee deals 4 damage to target creature or planeswalker. If a
     nonred permanent is dealt damage this way, you sacrifice a land.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PESTILENT_HAZE_NAME = "Pestilent Haze"
PESTILENT_HAZE_TEMPLATE_ID = "p2-b7-21-pestilent-haze-v1"
PESTILENT_HAZE_OP = "p2_b7_21_pestilent_haze"
PESTILENT_HAZE_HANDLER_ID = "choice.p2_b7_21.pestilent_haze.v1"
PESTILENT_HAZE_CAPABILITY = (
    "spell.pestilent_haze.modal_creatures_minus_2_or_remove_2_loyalty"
)
PESTILENT_HAZE_EVENT = "p2.b7_21.pestilent_haze.resolved"
PESTILENT_HAZE_STATS_KEY = "p2_b7_21_pestilent_haze_records"
PESTILENT_HAZE_MODE_MINUS_2 = "all_creatures_minus_2_minus_2"
PESTILENT_HAZE_MODE_REMOVE_LOYALTY = "remove_two_loyalty_counters_from_each_planeswalker"
PESTILENT_HAZE_MODES: tuple[str, ...] = (
    PESTILENT_HAZE_MODE_MINUS_2,
    PESTILENT_HAZE_MODE_REMOVE_LOYALTY,
)

REDCAP_MELEE_NAME = "Redcap Melee"
REDCAP_MELEE_TEMPLATE_ID = "p2-b7-21-redcap-melee-v1"
REDCAP_MELEE_OP = "p2_b7_21_redcap_melee"
REDCAP_MELEE_HANDLER_ID = "choice.p2_b7_21.redcap_melee.v1"
REDCAP_MELEE_CAPABILITY = "spell.redcap_melee.damage_4_nonred_sac_land"
REDCAP_MELEE_EVENT = "p2.b7_21.redcap_melee.resolved"
REDCAP_MELEE_STATS_KEY = "p2_b7_21_redcap_melee_records"
REDCAP_MELEE_DAMAGE = 4

P2_B7_21_OPS: frozenset[str] = frozenset(
    {
        PESTILENT_HAZE_OP,
        REDCAP_MELEE_OP,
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


def _card_by_ref(host_or_query: Any, ref: str) -> tuple[str | None, Any | None]:
    if not ref:
        return None, None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for oid, card in cards.items():
        if getattr(card, "ref", None) == ref:
            return str(oid), card
    return None, None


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


def card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added = ann.get("added_types")
        if isinstance(added, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added if str(t).strip())
    return frozenset(types_found)


def card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return effective color letters (uppercase, e.g. ``'R'``) for ``card``."""
    colors: set[str] = set()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "colors" in ann:
        raw = ann.get("colors")
        if isinstance(raw, (list, tuple, set, frozenset)):
            colors.update(str(c).strip().upper() for c in raw if str(c).strip())
            return frozenset(colors)
    direct = getattr(card, "colors", None)
    if isinstance(direct, (list, tuple, set, frozenset)):
        colors.update(str(c).strip().upper() for c in direct if str(c).strip())
        return frozenset(colors)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_colors = getattr(rec, "colors", None)
        if isinstance(rec_colors, (list, tuple, set, frozenset)):
            colors.update(str(c).strip().upper() for c in rec_colors if str(c).strip())
    if isinstance(ann, Mapping):
        added = ann.get("added_colors")
        if isinstance(added, (list, tuple, set, frozenset)):
            colors.update(str(c).strip().upper() for c in added if str(c).strip())
    return frozenset(colors)


def is_nonred_permanent(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` does not have the color red (CR 105.1 / 105.2c)."""
    return "R" not in card_colors(host_or_query, card)


def _battlefield_cards(host_or_query: Any) -> list[tuple[str, Any]]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return [
        (str(oid), card)
        for oid, card in cards.items()
        if getattr(card, "zone", None) == "battlefield"
    ]


def legal_redcap_melee_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures and planeswalkers on the battlefield."""
    refs: list[str] = []
    for _, card in _battlefield_cards(host_or_query):
        types = card_types(host_or_query, card)
        if "creature" in types or "planeswalker" in types:
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs)


def legal_controlled_lands(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of all lands on the battlefield controlled by ``controller``."""
    refs: list[str] = []
    for _, card in _battlefield_cards(host_or_query):
        if getattr(card, "controller", None) != controller:
            continue
        if "land" in card_types(host_or_query, card):
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs)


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


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def _ensure_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


def _remove_loyalty_counters(card: Any, amount: int) -> int:
    if amount <= 0:
        return 0
    counters = _ensure_counters(card)
    current = int(counters.get("loyalty", 0) or 0)
    removed = min(current, int(amount))
    counters["loyalty"] = current - removed
    return removed


def _sacrifice_card(sink: Any, oid: str, card: Any) -> bool:
    state = _resolve_state(sink)
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard")
        return True
    players = getattr(state, "players", None) or {}
    controller = str(getattr(card, "controller", "") or "")
    owner = str(getattr(card, "owner", controller) or controller)
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        bf = ctrl_state.zones.get("battlefield")
        if isinstance(bf, list) and oid in bf:
            bf.remove(oid)
    owner_state = players.get(owner)
    if owner_state is not None:
        gy = owner_state.zones.setdefault("graveyard", [])
        if oid not in gy:
            gy.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    return True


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


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PestilentHazeIntent:
    controller: str
    source_ref: str
    mode: str
    capability: str = PESTILENT_HAZE_CAPABILITY

    def __post_init__(self) -> None:
        if self.mode not in PESTILENT_HAZE_MODES:
            raise SemanticNodeError(
                f"Invalid {PESTILENT_HAZE_NAME} mode: {self.mode!r}"
            )


@dataclass(frozen=True)
class RedcapMeleeIntent:
    controller: str
    source_ref: str
    target_ref: str
    sacrifice_land_ref: str | None = None
    damage: int = REDCAP_MELEE_DAMAGE
    capability: str = REDCAP_MELEE_CAPABILITY


P2_B7_21_INTENT_TYPES = (
    PestilentHazeIntent,
    RedcapMeleeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_pestilent_haze(
    sink: Any,
    intent: PestilentHazeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    affected_refs: list[str] = []
    loyalty_removed: dict[str, int] = {}

    if intent.mode == PESTILENT_HAZE_MODE_MINUS_2:
        for _, card in _battlefield_cards(sink):
            if "creature" not in card_types(sink, card):
                continue
            ann = _ensure_annotations(card)
            ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0) or 0) - 2
            ann["temp_toughness_bonus"] = (
                int(ann.get("temp_toughness_bonus", 0) or 0) - 2
            )
            mods = ann.get("eot_modifiers")
            if not isinstance(mods, list):
                mods = []
                ann["eot_modifiers"] = mods
            mods.append(
                {
                    "source_ref": intent.source_ref,
                    "power_delta": -2,
                    "toughness_delta": -2,
                    "duration": "until_end_of_turn",
                    "turn_sequence": turn_seq,
                }
            )
            ref = getattr(card, "ref", None)
            if ref:
                affected_refs.append(str(ref))
        reason = "all_creatures_minus_2_minus_2"
    else:
        for _, card in _battlefield_cards(sink):
            if "planeswalker" not in card_types(sink, card):
                continue
            removed = _remove_loyalty_counters(card, 2)
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                affected_refs.append(ref)
                loyalty_removed[ref] = removed
        reason = "removed_loyalty_from_planeswalkers"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "affected_refs": affected_refs,
        "affected_count": len(affected_refs),
        "loyalty_removed": loyalty_removed,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PESTILENT_HAZE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PESTILENT_HAZE_EVENT,
        f"{PESTILENT_HAZE_NAME}: {intent.mode} ({len(affected_refs)} affected)",
        details,
    )
    return intent.controller, details


def _execute_redcap_melee(
    sink: Any,
    intent: RedcapMeleeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    _, target_card = _card_by_ref(sink, intent.target_ref)
    damage_dealt = 0
    target_kind = ""
    nonred = False
    sacrificed_land_ref: str | None = None
    reason = ""

    if target_card is None or getattr(target_card, "zone", None) != "battlefield":
        reason = "target_missing_or_left_battlefield"
    else:
        types = card_types(sink, target_card)
        if "creature" not in types and "planeswalker" not in types:
            reason = "target_illegal_type"
        else:
            damage = max(0, int(intent.damage))
            damage_dealt = damage
            if "creature" in types:
                target_card.marked_damage = (
                    int(getattr(target_card, "marked_damage", 0) or 0) + damage
                )
                target_kind = "creature"
            else:
                _remove_loyalty_counters(target_card, damage)
                target_kind = "planeswalker"

            nonred = is_nonred_permanent(sink, target_card)
            if damage_dealt > 0 and nonred:
                if intent.sacrifice_land_ref:
                    land_oid, land_card = _card_by_ref(sink, intent.sacrifice_land_ref)
                    if (
                        land_oid is not None
                        and land_card is not None
                        and getattr(land_card, "zone", None) == "battlefield"
                        and getattr(land_card, "controller", None) == intent.controller
                        and "land" in card_types(sink, land_card)
                    ):
                        _sacrifice_card(sink, land_oid, land_card)
                        sacrificed_land_ref = intent.sacrifice_land_ref
                        reason = "damaged_nonred_sacrificed_land"
                    else:
                        reason = "damaged_nonred_no_valid_land_selected"
                else:
                    reason = "damaged_nonred_no_land_to_sacrifice"
            else:
                reason = "damaged_red_no_sacrifice"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "damage_dealt": damage_dealt,
        "target_nonred": nonred,
        "sacrificed_land_ref": sacrificed_land_ref,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, REDCAP_MELEE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        REDCAP_MELEE_EVENT,
        f"{REDCAP_MELEE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_21_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PestilentHazeIntent):
        return _execute_pestilent_haze(sink, intent)
    if isinstance(intent, RedcapMeleeIntent):
        return _execute_redcap_melee(sink, intent)
    raise TypeError(f"Unsupported p2_b7_21 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_21_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == PESTILENT_HAZE_OP:
            if "mode" not in bound and "mode" in item_ctx:
                bound["mode"] = item_ctx["mode"]
        elif op == REDCAP_MELEE_OP:
            for key in ("target_ref", "sacrifice_land_ref", "targets"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "target_ref" not in bound and isinstance(bound.get("targets"), (list, tuple)):
                targets = bound["targets"]
                if targets and isinstance(targets[0], str):
                    bound["target_ref"] = targets[0]

    return bound
