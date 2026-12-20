"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-263`` (``p2-b6-23``).

Cards covered:
1. Battlefield Improvisation (``c5b85aa7-6a76-4fe2-a63e-4f376b6c9af7``)
   - ``Target creature gets +2/+2 until end of turn. If that creature is
     attacking, you may attach any number of Equipment you control to it.``

2. Misthios's Fury (``e99c088e-1326-4844-b932-fb51802656f5``)
   - ``Misthios's Fury deals 3 damage to target creature. If you control an
     Equipment, Misthios's Fury also deals 2 damage to that creature's
     controller.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BATTLEFIELD_IMPROVISATION_ORACLE_ID = "c5b85aa7-6a76-4fe2-a63e-4f376b6c9af7"
BATTLEFIELD_IMPROVISATION_NAME = "Battlefield Improvisation"
BATTLEFIELD_IMPROVISATION_TEMPLATE_ID = "p2-b6-23-battlefield-improvisation-v1"
BATTLEFIELD_IMPROVISATION_OP = "p2_b6_23_battlefield_improvisation"
BATTLEFIELD_IMPROVISATION_ATTACH_OP = "p2_b6_23_battlefield_improvisation_attach"
BATTLEFIELD_IMPROVISATION_HANDLER_ID = "choice.p2_b6_23.battlefield_improvisation.v1"
BATTLEFIELD_IMPROVISATION_ATTACH_HANDLER_ID = "choice.p2_b6_23.battlefield_improvisation_attach.v1"
BATTLEFIELD_IMPROVISATION_CAPABILITY = "spell.battlefield_improvisation.pump_and_attach_equipment"
BATTLEFIELD_IMPROVISATION_EVENT = "p2.b6_23.battlefield_improvisation.resolved"
BATTLEFIELD_IMPROVISATION_ATTACH_EVENT = "p2.b6_23.battlefield_improvisation.attached"
BATTLEFIELD_IMPROVISATION_PUMP_ANNOTATION = "p2_b6_23_battlefield_improvisation_pump"
BATTLEFIELD_IMPROVISATION_STATS_KEY = "p2_b6_23_battlefield_improvisation_riders"

MISTHIOSS_FURY_ORACLE_ID = "e99c088e-1326-4844-b932-fb51802656f5"
MISTHIOSS_FURY_NAME = "Misthios's Fury"
MISTHIOSS_FURY_TEMPLATE_ID = "p2-b6-23-misthioss-fury-v1"
MISTHIOSS_FURY_OP = "p2_b6_23_misthioss_fury"
MISTHIOSS_FURY_HANDLER_ID = "choice.p2_b6_23.misthioss_fury.v1"
MISTHIOSS_FURY_CAPABILITY = "spell.misthioss_fury.damage_creature_and_controller_if_equipment"
MISTHIOSS_FURY_EVENT = "p2.b6_23.misthioss_fury.resolved"

P2_B6_23_ORACLE_IDS: dict[str, str] = {
    BATTLEFIELD_IMPROVISATION_NAME: BATTLEFIELD_IMPROVISATION_ORACLE_ID,
    MISTHIOSS_FURY_NAME: MISTHIOSS_FURY_ORACLE_ID,
}

P2_B6_23_OPS: frozenset[str] = frozenset(
    {
        BATTLEFIELD_IMPROVISATION_OP,
        BATTLEFIELD_IMPROVISATION_ATTACH_OP,
        MISTHIOSS_FURY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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
    by_oid = getattr(card_db, "by_oracle_id", None)
    if oracle_id and callable(by_oid):
        rec = by_oid(oracle_id)
        if rec is not None:
            return rec
    elif oracle_id and isinstance(by_oid, Mapping) and oracle_id in by_oid:
        return by_oid[oracle_id]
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _card_subtypes(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    _, subtypes, _ = type_parts(tl)
    return frozenset(st.lower() for st in subtypes)


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_equipment_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    if "equipment" in _card_subtypes(host_or_query, card):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        subtypes = ann.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "equipment" for s in subtypes):
                return True
    return False


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_23_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_23_riders"] = bucket
        return bucket
    return []


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_equipment(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_equipment_permanent(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def controls_equipment(host_or_query: Any, controller: str) -> bool:
    return bool(legal_controlled_equipment(host_or_query, controller))


def is_creature_attacking(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently an attacking creature."""
    if not _is_battlefield_permanent(card):
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    if getattr(card, "attacking", False):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("attacking"):
        return True
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if attackers is None and isinstance(combat, Mapping):
            attackers = combat.get("attackers")
        if isinstance(attackers, Mapping):
            if oid in attackers or ref in attackers:
                return True
        elif isinstance(attackers, (list, tuple, set, frozenset)):
            if oid in attackers or ref in attackers:
                return True
            for entry in attackers:
                entry_oid = getattr(entry, "object_id", None)
                entry_ref = getattr(entry, "ref", None)
                if (oid and entry_oid == oid) or (ref and entry_ref == ref):
                    return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BattlefieldImprovisationPumpIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    capability: str = BATTLEFIELD_IMPROVISATION_CAPABILITY


@dataclass(frozen=True)
class BattlefieldImprovisationAttachIntent:
    controller: str
    source_ref: str
    target_ref: str
    equipment_refs: tuple[str, ...]
    capability: str = BATTLEFIELD_IMPROVISATION_CAPABILITY


@dataclass(frozen=True)
class MisthiossFuryIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = MISTHIOSS_FURY_CAPABILITY


P2_B6_23_INTENT_TYPES = (
    BattlefieldImprovisationPumpIntent,
    BattlefieldImprovisationAttachIntent,
    MisthiossFuryIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _attach_equipment_to_creature(state: Any, equipment: Any, target: Any) -> None:
    cards = getattr(state, "cards", None) or {}
    equip_oid = str(getattr(equipment, "object_id", "") or "")
    target_oid = str(getattr(target, "object_id", "") or "")
    prev_host_oid = getattr(equipment, "attached_to", None)
    if prev_host_oid and prev_host_oid != target_oid:
        prev_host = cards.get(prev_host_oid)
        if prev_host is not None:
            prev_attachments = getattr(prev_host, "attachments", None)
            if isinstance(prev_attachments, list) and equip_oid in prev_attachments:
                prev_attachments.remove(equip_oid)
    equipment.attached_to = target_oid
    target_attachments = getattr(target, "attachments", None)
    if isinstance(target_attachments, list):
        if equip_oid not in target_attachments:
            target_attachments.append(equip_oid)


def _execute_battlefield_improvisation_pump(
    sink: Any,
    intent: BattlefieldImprovisationPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "pump_applied": False,
            "attacking": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BATTLEFIELD_IMPROVISATION_EVENT,
            f"{BATTLEFIELD_IMPROVISATION_NAME}: fizzled ({intent.target_ref} is not a creature on battlefield)",
            details,
        )
        return actor, details

    rider = {
        "kind": BATTLEFIELD_IMPROVISATION_PUMP_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 2,
        "toughness_delta": 2,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, BATTLEFIELD_IMPROVISATION_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))
    attacking = is_creature_attacking(sink, target)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "pump_applied": True,
        "power_delta": 2,
        "toughness_delta": 2,
        "attacking": attacking,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BATTLEFIELD_IMPROVISATION_EVENT,
        f"{BATTLEFIELD_IMPROVISATION_NAME}: {target.ref} gets +2/+2 until end of turn (attacking={attacking})",
        details,
    )
    return actor, details


def _execute_battlefield_improvisation_attach(
    sink: Any,
    intent: BattlefieldImprovisationAttachIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target) or not is_creature_attacking(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "attached_refs": [],
            "skipped": True,
        }
        _log_event(
            sink,
            actor,
            BATTLEFIELD_IMPROVISATION_ATTACH_EVENT,
            f"{BATTLEFIELD_IMPROVISATION_NAME}: skipped attach (target not attacking creature)",
            details,
        )
        return actor, details

    attached_refs: list[str] = []
    for equip_ref in intent.equipment_refs:
        equip = _card_by_object_id_or_ref(sink, equip_ref)
        if (
            equip is None
            or getattr(equip, "controller", None) != actor
            or not _is_equipment_permanent(sink, equip)
        ):
            continue
        _attach_equipment_to_creature(state, equip, target)
        attached_refs.append(str(equip.ref))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "attached_refs": attached_refs,
        "skipped": False,
    }
    _log_event(
        sink,
        actor,
        BATTLEFIELD_IMPROVISATION_ATTACH_EVENT,
        f"{BATTLEFIELD_IMPROVISATION_NAME}: attached {len(attached_refs)} Equipment to {target.ref}",
        details,
    )
    return actor, details


def _execute_misthioss_fury(
    sink: Any,
    intent: MisthiossFuryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": "",
            "creature_damage": 0,
            "controller_damage": 0,
            "equipment_controlled": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            MISTHIOSS_FURY_EVENT,
            f"{MISTHIOSS_FURY_NAME}: fizzled ({intent.target_ref} is not a creature on battlefield)",
            details,
        )
        return actor, details

    target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + 3
    target_controller = str(getattr(target, "controller", "") or "")
    has_equipment = controls_equipment(sink, actor)
    controller_damage = 0
    if has_equipment and target_controller:
        players = getattr(state, "players", None) or {}
        pstate = players.get(target_controller)
        if pstate is not None and bool(getattr(pstate, "in_game", True)):
            pstate.life = int(getattr(pstate, "life", 0) or 0) - 2
            controller_damage = 2

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_controller": target_controller,
        "creature_damage": 3,
        "controller_damage": controller_damage,
        "equipment_controlled": has_equipment,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        MISTHIOSS_FURY_EVENT,
        f"{MISTHIOSS_FURY_NAME}: dealt 3 damage to {target.ref} and {controller_damage} damage to {target_controller}",
        details,
    )
    return actor, details


def execute_p2_b6_23_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BattlefieldImprovisationPumpIntent):
        return _execute_battlefield_improvisation_pump(sink, intent)
    if isinstance(intent, BattlefieldImprovisationAttachIntent):
        return _execute_battlefield_improvisation_attach(sink, intent)
    if isinstance(intent, MisthiossFuryIntent):
        return _execute_misthioss_fury(sink, intent)
    raise TypeError(f"Unsupported p2_b6_23 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_23_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
