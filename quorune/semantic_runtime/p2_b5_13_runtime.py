"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-193`` (``p2-b5-13``).

Cards covered:
1. Vow to Erebor (``f8961618-ae68-4d13-84eb-8b5464ce4971``)
   - ``Untap target creature you control. It gets +2/+2 until end of turn.
     If it's a Dwarf, you may attach an Equipment you control to it.``

2. Go Nuts! (``0efe1357-bfbb-42c0-9cc9-6a919d686c66``)
   - ``Teamwork 3 (As an additional cost to cast this spell, you may tap any
     number of creatures you control with total power 3 or more.)``
   - ``Choose one. If this spell was cast using teamwork, choose both instead.
     • Put a +1/+1 counter on target creature.
     • Target creature you control fights target creature an opponent controls.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.activation_costs import FixedTapCostCandidate
from ..rules.casting.additional_tap_costs import TeamworkDeclaration
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VOW_TO_EREBOR_ORACLE_ID = "f8961618-ae68-4d13-84eb-8b5464ce4971"
VOW_TO_EREBOR_NAME = "Vow to Erebor"
VOW_TO_EREBOR_CAPABILITY = "spell.vow_to_erebor.untap_pump_dwarf_equip"
VOW_TO_EREBOR_TEMPLATE_ID = "p2-b5-13-vow-to-erebor-v1"
VOW_TO_EREBOR_OP = "p2_b5_13_vow_to_erebor"
VOW_TO_EREBOR_EQUIP_OP = "p2_b5_13_vow_to_erebor_equip"
VOW_TO_EREBOR_HANDLER_ID = "choice.p2_b5_13.vow_to_erebor.v1"
VOW_TO_EREBOR_EQUIP_HANDLER_ID = "choice.p2_b5_13.vow_to_erebor_equip.v1"
VOW_TO_EREBOR_EVENT = "p2.b5_13.vow_to_erebor.resolved"
VOW_TO_EREBOR_EQUIP_EVENT = "p2.b5_13.vow_to_erebor.equipped"
VOW_TO_EREBOR_ANNOTATION = "p2_b5_13_vow_to_erebor_pump"
VOW_TO_EREBOR_STATS_KEY = "p2_b5_13_vow_to_erebor_pumps"
VOW_TO_EREBOR_POWER_BONUS = 2
VOW_TO_EREBOR_TOUGHNESS_BONUS = 2

GO_NUTS_ORACLE_ID = "0efe1357-bfbb-42c0-9cc9-6a919d686c66"
GO_NUTS_NAME = "Go Nuts!"
GO_NUTS_CAPABILITY = "spell.go_nuts.teamwork_modal_counter_or_fight"
GO_NUTS_TEAMWORK_TEMPLATE_ID = "p2-b5-13-go-nuts-teamwork-v1"
GO_NUTS_TEMPLATE_ID = "p2-b5-13-go-nuts-v1"
GO_NUTS_TEAMWORK_OP = "p2_b5_13_go_nuts_teamwork"
GO_NUTS_OP = "p2_b5_13_go_nuts"
GO_NUTS_HANDLER_ID = "choice.p2_b5_13.go_nuts.v1"
GO_NUTS_EVENT = "p2.b5_13.go_nuts.resolved"
GO_NUTS_TEAMWORK_THRESHOLD = 3
GO_NUTS_MODE_COUNTER = "counter"
GO_NUTS_MODE_FIGHT = "fight"
GO_NUTS_MODES = (GO_NUTS_MODE_COUNTER, GO_NUTS_MODE_FIGHT)

P2_B5_13_ORACLE_IDS: dict[str, str] = {
    VOW_TO_EREBOR_NAME: VOW_TO_EREBOR_ORACLE_ID,
    GO_NUTS_NAME: GO_NUTS_ORACLE_ID,
}

P2_B5_13_OPS: frozenset[str] = frozenset(
    {
        VOW_TO_EREBOR_OP,
        VOW_TO_EREBOR_EQUIP_OP,
        GO_NUTS_TEAMWORK_OP,
        GO_NUTS_OP,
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


def _is_dwarf(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "dwarf" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("all_creature_types") is True:
            return True
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "dwarf" for s in subtypes):
                return True
    return False


def _is_equipment(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        if "equipment" in subtypes and ("artifact" in types or "equipment" in subtypes):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_equipment") is True:
            return True
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "equipment" for s in subtypes):
                return True
    return False


def _card_power(host_or_query: Any, card: Any) -> int:
    # Prefer engine/host effective_power if available.
    for obj in (host_or_query, getattr(host_or_query, "host", None)):
        if obj is not None and hasattr(obj, "effective_power"):
            try:
                return int(obj.effective_power(card.object_id))
            except Exception:
                pass
        if obj is not None and hasattr(obj, "_numeric_stat"):
            try:
                return int(obj._numeric_stat(card.object_id, "power"))
            except Exception:
                pass

    base_power = 0
    found = False
    raw_power = getattr(card, "power", None)
    if isinstance(raw_power, (int, float)) and not isinstance(raw_power, bool):
        base_power = int(raw_power)
        found = True
    elif isinstance(raw_power, str) and raw_power.lstrip("-").isdigit():
        base_power = int(raw_power)
        found = True

    if not found:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            ann_p = annotations.get("power")
            if isinstance(ann_p, (int, float)) and not isinstance(ann_p, bool):
                base_power = int(ann_p)
                found = True
            elif isinstance(ann_p, str) and ann_p.lstrip("-").isdigit():
                base_power = int(ann_p)
                found = True

    if not found:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rp = getattr(rec, "power", None)
            if isinstance(rp, (int, float)) and not isinstance(rp, bool):
                base_power = int(rp)
            elif isinstance(rp, str) and rp.lstrip("-").isdigit():
                base_power = int(rp)

    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        base_power += int(counters.get("+1/+1", 0) or 0)
        base_power -= int(counters.get("-1/-1", 0) or 0)

    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        base_power += int(annotations.get("power_mod", 0) or 0)

    return base_power


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    new_anns: dict[str, Any] = dict(anns) if isinstance(anns, Mapping) else {}
    setattr(card, "annotations", new_anns)
    return new_anns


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


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


def _attach_equipment(state: Any, equipment: Any, target: Any) -> None:
    """Attach ``equipment`` to ``target`` on the battlefield (CR 301.5 / 701.3)."""
    eq_oid = str(getattr(equipment, "object_id", "") or "")
    tgt_oid = str(getattr(target, "object_id", "") or "")
    if not eq_oid or not tgt_oid:
        return
    cards = getattr(state, "cards", None) or {}
    old_host_id = getattr(equipment, "attached_to", None)
    if old_host_id and old_host_id != tgt_oid:
        old_host = cards.get(old_host_id)
        if old_host is not None:
            old_atts = getattr(old_host, "attachments", None)
            if isinstance(old_atts, list):
                old_atts[:] = [a for a in old_atts if a != eq_oid]
    equipment.attached_to = tgt_oid
    tgt_atts = getattr(target, "attachments", None)
    if not isinstance(tgt_atts, list):
        tgt_atts = []
        setattr(target, "attachments", tgt_atts)
    if eq_oid not in tgt_atts:
        tgt_atts.append(eq_oid)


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
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def build_teamwork_declaration(
    host_or_query: Any,
    declared: bool,
    tap_refs: tuple[str, ...] = (),
    *,
    threshold: int = GO_NUTS_TEAMWORK_THRESHOLD,
) -> TeamworkDeclaration:
    """Build a ``TeamworkDeclaration`` reusing the canonical casting owner."""
    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in tap_refs:
        card = _card_by_object_id_or_ref(host_or_query, str(ref))
        if card is None:
            raise ValueError(f"Teamwork tap object not found: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(getattr(card, "object_id", "")),
                object_ref=str(getattr(card, "ref", "")),
                logical_object_id=str(
                    getattr(card, "logical_object_id", "")
                    or getattr(card, "object_id", "")
                ),
            )
        )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_controlled_by(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and _is_creature_card(host_or_query, card):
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
        if ref and _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_equipment_controlled_by(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all Equipment on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and _is_equipment(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VowToEreborIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    equipment_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class VowToEreborEquipIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    equipment_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GoNutsIntent:
    actor: str
    source_ref: str
    teamwork_declared: bool
    teamwork_tap_refs: tuple[str, ...]
    modes: tuple[str, ...]
    counter_target_ref: str | None
    fight_source_ref: str | None
    fight_target_ref: str | None
    turn_sequence: int


P2_B5_13_INTENT_TYPES = (
    VowToEreborIntent,
    VowToEreborEquipIntent,
    GoNutsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_13_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_13_OPS:
        return None
    if raw_effect.get("p2_b5_13_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_13_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op in (VOW_TO_EREBOR_OP, VOW_TO_EREBOR_EQUIP_OP):
            for key in ("target_ref", "equipment_ref"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op in (GO_NUTS_OP, GO_NUTS_TEAMWORK_OP):
            for key in (
                "teamwork_declared",
                "teamwork_tap_refs",
                "mode",
                "modes",
                "counter_target_ref",
                "fight_source_ref",
                "fight_target_ref",
            ):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op in (VOW_TO_EREBOR_OP, VOW_TO_EREBOR_EQUIP_OP):
        if "target_ref" not in bound and isinstance(targets[0], str):
            bound["target_ref"] = targets[0]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_vow_to_erebor(
    sink: Any,
    intent: VowToEreborIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref

    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "untapped": False,
            "pumped": False,
            "is_dwarf": False,
            "equipped_ref": None,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VOW_TO_EREBOR_EVENT,
            f"{VOW_TO_EREBOR_NAME}: no legal target creature",
            details,
        )
        return actor, details

    target = _card_by_ref(sink, target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or _card_controller(target) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "untapped": False,
            "pumped": False,
            "is_dwarf": False,
            "equipped_ref": None,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VOW_TO_EREBOR_EVENT,
            f"{VOW_TO_EREBOR_NAME}: illegal target {target_ref}",
            details,
        )
        return actor, details

    was_tapped = bool(getattr(target, "tapped", False))
    target.tapped = False

    # Layer 7c +2/+2 until end of turn pump annotation
    card_anns = _ensure_card_annotations(target)
    card_anns["power_mod"] = int(card_anns.get("power_mod", 0) or 0) + VOW_TO_EREBOR_POWER_BONUS
    card_anns["toughness_mod"] = int(card_anns.get("toughness_mod", 0) or 0) + VOW_TO_EREBOR_TOUGHNESS_BONUS

    pump_record = {
        "kind": VOW_TO_EREBOR_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": str(getattr(target, "object_id", "")),
        "power_bonus": VOW_TO_EREBOR_POWER_BONUS,
        "toughness_bonus": VOW_TO_EREBOR_TOUGHNESS_BONUS,
        "duration": "until_end_of_turn",
        "layer": "7c",
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
    }
    _ensure_annotations_list(state).append(pump_record)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, VOW_TO_EREBOR_STATS_KEY).append(dict(pump_record))

    target_is_dwarf = _is_dwarf(sink, target)
    equipped_ref: str | None = None
    reason: str | None = None

    if target_is_dwarf and intent.equipment_ref:
        eq = _card_by_ref(sink, intent.equipment_ref)
        if (
            eq is not None
            and _on_battlefield(eq)
            and _card_controller(eq) == actor
            and _is_equipment(sink, eq)
        ):
            _attach_equipment(state, eq, target)
            equipped_ref = intent.equipment_ref
        else:
            reason = "illegal_or_missing_equipment"
    elif not target_is_dwarf and intent.equipment_ref:
        reason = "target_not_dwarf"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "was_tapped": was_tapped,
        "untapped": True,
        "pumped": True,
        "power_bonus": VOW_TO_EREBOR_POWER_BONUS,
        "toughness_bonus": VOW_TO_EREBOR_TOUGHNESS_BONUS,
        "is_dwarf": target_is_dwarf,
        "equipped_ref": equipped_ref,
        "turn_sequence": intent.turn_sequence,
    }
    if reason is not None:
        details["reason"] = reason

    _log_event(
        sink,
        actor,
        VOW_TO_EREBOR_EVENT,
        (
            f"{VOW_TO_EREBOR_NAME}: untapped {target_ref}, +2/+2 until EOT"
            + (f", attached {equipped_ref}" if equipped_ref else "")
        ),
        details,
    )
    return actor, details


def _execute_vow_to_erebor_equip(
    sink: Any,
    intent: VowToEreborEquipIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    eq_ref = intent.equipment_ref

    if not target_ref or not eq_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "declined_or_missing",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, target_ref)
    eq = _card_by_ref(sink, eq_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or _card_controller(target) != actor
        or not _is_dwarf(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "target_not_legal_dwarf",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if (
        eq is None
        or not _on_battlefield(eq)
        or _card_controller(eq) != actor
        or not _is_equipment(sink, eq)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "illegal_or_missing_equipment",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    _attach_equipment(state, eq, target)
    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "equipment_ref": eq_ref,
        "attached": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VOW_TO_EREBOR_EQUIP_EVENT,
        f"{VOW_TO_EREBOR_NAME}: attached {eq_ref} to Dwarf {target_ref}",
        details,
    )
    return actor, details


def _execute_go_nuts(
    sink: Any,
    intent: GoNutsIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    tapped_refs: list[str] = []

    if intent.teamwork_declared:
        declaration = build_teamwork_declaration(
            sink,
            True,
            intent.teamwork_tap_refs,
            threshold=GO_NUTS_TEAMWORK_THRESHOLD,
        )
        source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
        if declaration.identities:
            # Validate power and tap creatures if not already tapped during casting.
            total_power = 0
            selected_cards = []
            for ident in declaration.identities:
                card = _card_by_object_id_or_ref(sink, ident.object_id)
                if (
                    card is None
                    or not _on_battlefield(card)
                    or _card_controller(card) != actor
                    or not _is_creature_card(sink, card)
                ):
                    raise ValueError(
                        f"Teamwork creature is no longer legal: {ident.object_ref}"
                    )
                if source_card is not None and card.object_id == source_card.object_id:
                    raise ValueError("Source spell cannot pay its own teamwork cost")
                selected_cards.append(card)
                total_power += _card_power(sink, card)
            if total_power < declaration.threshold:
                raise ValueError(
                    f"Insufficient total power for teamwork ({total_power} < {declaration.threshold})"
                )
            for card in selected_cards:
                if not getattr(card, "tapped", False):
                    card.tapped = True
                tapped_refs.append(str(getattr(card, "ref", "")))
        modes = GO_NUTS_MODES
    else:
        modes = intent.modes

    counter_applied = False
    counter_target_ref = intent.counter_target_ref
    counters_after: int | None = None

    # CR 608.2c: execute chosen modes in printed order.
    if GO_NUTS_MODE_COUNTER in modes and counter_target_ref:
        target = _card_by_ref(sink, counter_target_ref)
        if target is not None and _on_battlefield(target) and _is_creature_card(sink, target):
            counters = _ensure_counters_dict(target)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            counters_after = counters["+1/+1"]
            counter_applied = True

    fought = False
    fight_source_ref = intent.fight_source_ref
    fight_target_ref = intent.fight_target_ref
    damage_to_opponent_creature = 0
    damage_to_own_creature = 0

    if GO_NUTS_MODE_FIGHT in modes and fight_source_ref and fight_target_ref:
        own = _card_by_ref(sink, fight_source_ref)
        opp = _card_by_ref(sink, fight_target_ref)
        if (
            own is not None
            and opp is not None
            and _on_battlefield(own)
            and _on_battlefield(opp)
            and _is_creature_card(sink, own)
            and _is_creature_card(sink, opp)
            and _card_controller(own) == actor
            and _card_controller(opp) != actor
        ):
            own_power = max(0, _card_power(sink, own))
            opp_power = max(0, _card_power(sink, opp))
            opp.marked_damage = int(getattr(opp, "marked_damage", 0) or 0) + own_power
            own.marked_damage = int(getattr(own, "marked_damage", 0) or 0) + opp_power
            damage_to_opponent_creature = own_power
            damage_to_own_creature = opp_power
            fought = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "teamwork_declared": intent.teamwork_declared,
        "teamwork_threshold": GO_NUTS_TEAMWORK_THRESHOLD,
        "teamwork_tapped_refs": tapped_refs,
        "modes": list(modes),
        "counter_target_ref": counter_target_ref,
        "counter_applied": counter_applied,
        "counters_after": counters_after,
        "fight_source_ref": fight_source_ref,
        "fight_target_ref": fight_target_ref,
        "fought": fought,
        "damage_to_opponent_creature": damage_to_opponent_creature,
        "damage_to_own_creature": damage_to_own_creature,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GO_NUTS_EVENT,
        (
            f"{GO_NUTS_NAME}: teamwork={intent.teamwork_declared}, "
            f"modes={list(modes)}, counter={counter_applied}, fought={fought}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_13_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VowToEreborIntent):
        return _execute_vow_to_erebor(sink, intent)
    if isinstance(intent, VowToEreborEquipIntent):
        return _execute_vow_to_erebor_equip(sink, intent)
    if isinstance(intent, GoNutsIntent):
        return _execute_go_nuts(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_13 intent: {type(intent).__name__}")
