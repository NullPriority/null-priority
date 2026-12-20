"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-314`` (``p2-b7-14``).

Cards covered:
1. Prismari Apprentice (Creature — Human Shaman)
   - ``Magecraft — Whenever you cast or copy an instant or sorcery spell, this
     creature can't be blocked this turn. If that spell has mana value 5 or
     greater, put a +1/+1 counter on this creature.``

2. Resolute Strike (Instant)
   - ``Target creature gets +2/+2 until end of turn. If it's a Warrior, you may
     attach an Equipment you control to it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRISMARI_APPRENTICE_NAME = "Prismari Apprentice"
PRISMARI_APPRENTICE_TEMPLATE_ID = "p2-b7-14-prismari-apprentice-v1"
PRISMARI_APPRENTICE_OP = "p2_b7_14_prismari_apprentice"
PRISMARI_APPRENTICE_HANDLER_ID = "choice.p2_b7_14.prismari_apprentice.v1"
PRISMARI_APPRENTICE_CAPABILITY = (
    "trigger.prismari_apprentice.magecraft_unblockable_conditional_counter"
)
PRISMARI_APPRENTICE_EVENT = "p2.b7_14.prismari_apprentice.resolved"
PRISMARI_APPRENTICE_STATS_KEY = "p2_b7_14_prismari_apprentice_records"
_MAGECRAFT_SPELL_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})

RESOLUTE_STRIKE_NAME = "Resolute Strike"
RESOLUTE_STRIKE_TEMPLATE_ID = "p2-b7-14-resolute-strike-v1"
RESOLUTE_STRIKE_OP = "p2_b7_14_resolute_strike"
RESOLUTE_STRIKE_HANDLER_ID = "choice.p2_b7_14.resolute_strike.v1"
RESOLUTE_STRIKE_CAPABILITY = (
    "spell.resolute_strike.pump_warrior_optional_attach_equipment"
)
RESOLUTE_STRIKE_EVENT = "p2.b7_14.resolute_strike.resolved"
RESOLUTE_STRIKE_STATS_KEY = "p2_b7_14_resolute_strike_records"

P2_B7_14_OPS: frozenset[str] = frozenset(
    {
        PRISMARI_APPRENTICE_OP,
        RESOLUTE_STRIKE_OP,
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


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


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


def _card_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str]]:
    types_found: set[str] = set()
    subtypes_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
        subtypes_found.update(s.lower() for s in subtypes)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
        added_subtypes = ann.get("added_subtypes")
        if isinstance(added_subtypes, (list, tuple, set, frozenset)):
            subtypes_found.update(
                str(s).strip().lower() for s in added_subtypes if str(s).strip()
            )
    return frozenset(types_found), frozenset(subtypes_found)


def _card_mana_value(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        mv = ann.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    return None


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


def _find_card_for_item(host_or_query: Any, source_ref: str, item: Any | None = None) -> Any | None:
    if source_ref:
        card = _card_by_ref(host_or_query, source_ref)
        if card is not None:
            return card
    if item is not None:
        source_oid = getattr(item, "source_object_id", None)
        if source_oid:
            card = _card_by_oid(host_or_query, str(source_oid))
            if card is not None:
                return card
    return None


# ---------------------------------------------------------------------------
# Prismari Apprentice helpers
# ---------------------------------------------------------------------------

def prismari_apprentice_should_trigger(
    host_or_query: Any,
    controller: str,
    *,
    spell_controller: str = "",
    spell_ref: str = "",
    spell_types: Sequence[str] = (),
    is_copy: bool = False,
) -> bool:
    """Return True iff Prismari Apprentice's Magecraft triggers (CR 603.2, CR 707.10)."""
    _ = is_copy
    spell_card = _card_by_ref(host_or_query, spell_ref) if spell_ref else None
    eff_ctrl = spell_controller or str(getattr(spell_card, "controller", "") or "")
    if not eff_ctrl or eff_ctrl != controller:
        return False
    types_seen = {str(t).strip().lower() for t in spell_types if str(t).strip()}
    if spell_card is not None:
        card_types, _ = _card_types_and_subtypes(host_or_query, spell_card)
        types_seen.update(card_types)
    return bool(types_seen & _MAGECRAFT_SPELL_TYPES)


def resolve_spell_mana_value(
    host_or_query: Any,
    effect: Mapping[str, Any],
    *,
    spell_ref: str = "",
) -> int:
    """Resolve the mana value of the spell that triggered Magecraft (CR 202.3)."""
    raw = effect.get("spell_mana_value")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    if spell_ref:
        spell_card = _card_by_ref(host_or_query, spell_ref)
        mv = _card_mana_value(host_or_query, spell_card)
        if mv is not None:
            return mv
    return 0


def is_cant_be_blocked_this_turn(card: Any, turn_sequence: int) -> bool:
    """Return True iff ``card`` has an active can't-be-blocked-this-turn grant."""
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    turns = ann.get("cant_be_blocked_turns")
    if isinstance(turns, (list, tuple, set, frozenset)) and turn_sequence in turns:
        return True
    return ann.get("cant_be_blocked_until_turn") == turn_sequence


# ---------------------------------------------------------------------------
# Resolute Strike helpers
# ---------------------------------------------------------------------------

def is_warrior_creature(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is a Warrior permanent."""
    if card is None:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "warrior" in subtypes


def controlled_equipment_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all Equipment permanents controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "equipment" not in subtypes:
            continue
        ref = getattr(card, "ref", None)
        if ref:
            refs.append(str(ref))
    return tuple(refs)


def attach_equipment_to_creature(
    state: Any,
    equipment_card: Any,
    target_card: Any,
) -> str | None:
    """Attach ``equipment_card`` to ``target_card`` (CR 301.5, CR 701.3a).

    Returns the previous host ``object_id`` if detached from another permanent.
    """
    cards = getattr(state, "cards", None) or {}
    eq_oid = str(getattr(equipment_card, "object_id", "") or "")
    target_oid = str(getattr(target_card, "object_id", "") or "")
    target_ref = str(getattr(target_card, "ref", "") or "")

    previous_host_oid = getattr(equipment_card, "attached_to", None)
    if previous_host_oid and previous_host_oid != target_oid:
        prev_host = cards.get(previous_host_oid)
        if prev_host is not None:
            prev_attachments = getattr(prev_host, "attachments", None)
            if isinstance(prev_attachments, list) and eq_oid in prev_attachments:
                prev_attachments.remove(eq_oid)

    equipment_card.attached_to = target_oid
    eq_ann = getattr(equipment_card, "annotations", None)
    if not isinstance(eq_ann, dict):
        eq_ann = {}
        equipment_card.annotations = eq_ann
    eq_ann["attached_to_ref"] = target_ref

    attachments = getattr(target_card, "attachments", None)
    if isinstance(attachments, list):
        if eq_oid and eq_oid not in attachments:
            attachments.append(eq_oid)
    else:
        target_card.attachments = [eq_oid] if eq_oid else []

    return str(previous_host_oid) if previous_host_oid else None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PrismariApprenticeMagecraftIntent:
    controller: str
    source_ref: str
    spell_ref: str = ""
    spell_mana_value: int = 0
    is_copy: bool = False
    capability: str = PRISMARI_APPRENTICE_CAPABILITY


@dataclass(frozen=True)
class ResoluteStrikeIntent:
    controller: str
    source_ref: str
    target_ref: str
    equipment_ref: str | None = None
    capability: str = RESOLUTE_STRIKE_CAPABILITY


P2_B7_14_INTENT_TYPES = (
    PrismariApprenticeMagecraftIntent,
    ResoluteStrikeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_prismari_apprentice(
    sink: Any,
    intent: PrismariApprenticeMagecraftIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None

    granted_unblockable = False
    added_counter = False
    reason = ""

    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        reason = "source_not_on_battlefield"
    else:
        ann = getattr(source_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            source_card.annotations = ann
        turns = ann.get("cant_be_blocked_turns")
        if not isinstance(turns, list):
            turns = []
            ann["cant_be_blocked_turns"] = turns
        if tseq not in turns:
            turns.append(tseq)
        ann["cant_be_blocked_until_turn"] = tseq
        granted_unblockable = True

        if int(intent.spell_mana_value) >= 5:
            counters = getattr(source_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                source_card.counters = counters
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            added_counter = True
            reason = "unblockable_and_counter"
        else:
            reason = "unblockable_only"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "spell_mana_value": int(intent.spell_mana_value),
        "is_copy": bool(intent.is_copy),
        "turn_sequence": tseq,
        "granted_unblockable": granted_unblockable,
        "added_counter": added_counter,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PRISMARI_APPRENTICE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PRISMARI_APPRENTICE_EVENT,
        f"{PRISMARI_APPRENTICE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_resolute_strike(
    sink: Any,
    intent: ResoluteStrikeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None

    pumped = False
    is_warrior = False
    attached = False
    previous_host_oid: str | None = None
    reason = ""

    if target_card is None or getattr(target_card, "zone", None) != "battlefield":
        reason = "target_not_on_battlefield"
    else:
        t_ann = getattr(target_card, "annotations", None)
        if not isinstance(t_ann, dict):
            t_ann = {}
            target_card.annotations = t_ann
        eot_mods = t_ann.get("eot_modifiers")
        if not isinstance(eot_mods, list):
            eot_mods = []
            t_ann["eot_modifiers"] = eot_mods
        eot_mods.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": 2,
                "toughness_delta": 2,
                "turn_sequence": tseq,
            }
        )
        pumped = True

        is_warrior = is_warrior_creature(sink, target_card)
        if not is_warrior:
            reason = "pumped_not_warrior"
        elif not intent.equipment_ref:
            reason = "pumped_warrior_no_attach"
        else:
            eq_card = _card_by_ref(sink, intent.equipment_ref)
            if (
                eq_card is None
                or getattr(eq_card, "zone", None) != "battlefield"
                or getattr(eq_card, "controller", None) != intent.controller
                or "equipment" not in _card_types_and_subtypes(sink, eq_card)[1]
            ):
                reason = "pumped_warrior_equipment_illegal"
            else:
                previous_host_oid = attach_equipment_to_creature(state, eq_card, target_card)
                attached = True
                reason = "pumped_warrior_attached_equipment"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "equipment_ref": intent.equipment_ref,
        "turn_sequence": tseq,
        "power_delta": 2 if pumped else 0,
        "toughness_delta": 2 if pumped else 0,
        "pumped": pumped,
        "is_warrior": is_warrior,
        "attached": attached,
        "previous_host_oid": previous_host_oid,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, RESOLUTE_STRIKE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        RESOLUTE_STRIKE_EVENT,
        f"{RESOLUTE_STRIKE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PrismariApprenticeMagecraftIntent):
        return _execute_prismari_apprentice(sink, intent)
    if isinstance(intent, ResoluteStrikeIntent):
        return _execute_resolute_strike(sink, intent)
    raise TypeError(f"Unsupported p2_b7_14 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_14_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_14_OPS:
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
        if op == PRISMARI_APPRENTICE_OP:
            for key in (
                "spell_ref",
                "spell_controller",
                "spell_types",
                "spell_mana_value",
                "is_copy",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == RESOLUTE_STRIKE_OP:
            for key in ("target_ref", "targets", "equipment_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
