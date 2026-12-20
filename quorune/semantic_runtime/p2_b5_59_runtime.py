"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-239`` (``p2-b5-59``).

Cards covered:
1. Joraga Invocation (``216d3eed-cb07-40c5-869a-962e074e757d``)
   - ``Each creature you control gets +3/+3 until end of turn and must be
     blocked this turn if able.``

2. Fiery Annihilation (``d44f3724-17b7-48f0-885d-75292669f971``)
   - ``Fiery Annihilation deals 5 damage to target creature. Exile up to one
     target Equipment attached to that creature. If that creature would die this
     turn, exile it instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

JORAGA_INVOCATION_ORACLE_ID = "216d3eed-cb07-40c5-869a-962e074e757d"
JORAGA_INVOCATION_NAME = "Joraga Invocation"
JORAGA_INVOCATION_TEMPLATE_ID = "p2-b5-59-joraga-invocation-v1"
JORAGA_INVOCATION_OP = "p2_b5_59_joraga_invocation"
JORAGA_INVOCATION_HANDLER_ID = "choice.p2_b5_59.joraga_invocation.v1"
JORAGA_INVOCATION_CAPABILITY = "spell.joraga_invocation.team_pump_must_be_blocked"
JORAGA_INVOCATION_EVENT = "p2.b5_59.joraga_invocation.resolved"
JORAGA_INVOCATION_RIDER_KIND = "p2_b5_59_joraga_invocation_pump_must_block"
JORAGA_INVOCATION_STATS_KEY = "p2_b5_59_joraga_invocation_riders"
JORAGA_PUMP_POWER = 3
JORAGA_PUMP_TOUGHNESS = 3

FIERY_ANNIHILATION_ORACLE_ID = "d44f3724-17b7-48f0-885d-75292669f971"
FIERY_ANNIHILATION_NAME = "Fiery Annihilation"
FIERY_ANNIHILATION_TEMPLATE_ID = "p2-b5-59-fiery-annihilation-v1"
FIERY_ANNIHILATION_OP = "p2_b5_59_fiery_annihilation"
FIERY_ANNIHILATION_EQUIPMENT_OP = "p2_b5_59_fiery_annihilation_equipment"
FIERY_ANNIHILATION_HANDLER_ID = "choice.p2_b5_59.fiery_annihilation.v1"
FIERY_ANNIHILATION_EQUIPMENT_HANDLER_ID = "choice.p2_b5_59.fiery_annihilation_equipment.v1"
FIERY_ANNIHILATION_CAPABILITY = "spell.fiery_annihilation.damage_exile_equipment_death_replacement"
FIERY_ANNIHILATION_EVENT = "p2.b5_59.fiery_annihilation.resolved"
FIERY_ANNIHILATION_REPLACEMENT_EVENT = "p2.b5_59.fiery_annihilation.exiled_instead_of_dying"
FIERY_ANNIHILATION_RIDER_KIND = "p2_b5_59_fiery_annihilation_exile_on_die"
FIERY_ANNIHILATION_STATS_KEY = "p2_b5_59_fiery_annihilation_riders"
FIERY_ANNIHILATION_DAMAGE = 5
FIERY_OPTION_DECLINE = "decline"

P2_B5_59_ORACLE_IDS: dict[str, str] = {
    JORAGA_INVOCATION_NAME: JORAGA_INVOCATION_ORACLE_ID,
    FIERY_ANNIHILATION_NAME: FIERY_ANNIHILATION_ORACLE_ID,
}

P2_B5_59_OPS: frozenset[str] = frozenset(
    {
        JORAGA_INVOCATION_OP,
        FIERY_ANNIHILATION_OP,
        FIERY_ANNIHILATION_EQUIPMENT_OP,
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


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
    )


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_equipment_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "equipment" in subtypes


def _is_attached_to(equipment: Any, creature: Any) -> bool:
    if equipment is None or creature is None:
        return False
    creature_oid = str(getattr(creature, "object_id", "") or "")
    creature_ref = str(getattr(creature, "ref", "") or "")
    attached_to = getattr(equipment, "attached_to", None)
    if isinstance(attached_to, str) and attached_to:
        if attached_to in {creature_oid, creature_ref}:
            return True
    ann = getattr(equipment, "annotations", None)
    if isinstance(ann, Mapping):
        ann_attached = ann.get("attached_to")
        if isinstance(ann_attached, str) and ann_attached in {creature_oid, creature_ref}:
            return True
    attachments = getattr(creature, "attachments", None)
    if isinstance(attachments, (list, tuple, set, frozenset)):
        eq_oid = str(getattr(equipment, "object_id", "") or "")
        eq_ref = str(getattr(equipment, "ref", "") or "")
        for entry in attachments:
            if str(entry) in {eq_oid, eq_ref}:
                return True
    return False


def _detach_equipment(equipment: Any, creature: Any | None) -> None:
    if getattr(equipment, "attached_to", None) is not None:
        try:
            equipment.attached_to = None
        except Exception:
            pass
    ann = getattr(equipment, "annotations", None)
    if isinstance(ann, dict) and "attached_to" in ann:
        ann.pop("attached_to", None)
    if creature is not None:
        attachments = getattr(creature, "attachments", None)
        if isinstance(attachments, list):
            eq_oid = str(getattr(equipment, "object_id", "") or "")
            eq_ref = str(getattr(equipment, "ref", "") or "")
            for ident in (eq_oid, eq_ref):
                while ident and ident in attachments:
                    attachments.remove(ident)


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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        return []
    return []


def _iter_player_riders(state: Any, stats_key: str) -> list[Mapping[str, Any]]:
    riders: list[Mapping[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        bucket = stats.get(stats_key)
        if isinstance(bucket, list):
            for entry in bucket:
                if isinstance(entry, Mapping):
                    riders.append(entry)
    return riders


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _move_card_to_exile(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's exile zone using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            controller=owner,
            exiling_controller=actor,
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for pstate in players.values():
            src_zone = pstate.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("exile", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "exile"
    card.controller = owner
    card.tapped = False


def _card_has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    kw_lower = keyword.lower()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        if any(str(k).lower() == kw_lower for k in raw):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in ann_kw):
                return True
        if ann.get(kw_lower):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in rec_kw):
                return True
    return False


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_attached_equipment(host_or_query: Any, creature_ref: str) -> tuple[str, ...]:
    creature = _card_by_object_id_or_ref(host_or_query, creature_ref)
    if not _is_legal_battlefield_creature(host_or_query, creature):
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_equipment_permanent(host_or_query, card)
        and _is_attached_to(card, creature)
    ]
    return tuple(sorted(set(refs)))


def joraga_invocation_pump_delta(host_or_query: Any, card: Any) -> tuple[int, int]:
    """Return active ``(power_delta, toughness_delta)`` from Joraga Invocation riders (CR 611.2c / 613.4c)."""
    if card is None or not _is_battlefield_permanent(card):
        return (0, 0)
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    p_total = 0
    t_total = 0
    for rider in _iter_player_riders(state, JORAGA_INVOCATION_STATS_KEY):
        if rider.get("kind") != JORAGA_INVOCATION_RIDER_KIND:
            continue
        if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
            continue
        if rider.get("target_object_id") != oid or rider.get("target_ref") != ref:
            continue
        p_delta = rider.get("power_delta", 0)
        t_delta = rider.get("toughness_delta", 0)
        if isinstance(p_delta, int) and not isinstance(p_delta, bool):
            p_total += p_delta
        if isinstance(t_delta, int) and not isinstance(t_delta, bool):
            t_total += t_delta
    return (p_total, t_total)


def must_be_blocked_this_turn(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` currently has an active Joraga Invocation blocking requirement (CR 509.1c)."""
    if card is None or not _is_battlefield_permanent(card):
        return False
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for rider in _iter_player_riders(state, JORAGA_INVOCATION_STATS_KEY):
        if rider.get("kind") != JORAGA_INVOCATION_RIDER_KIND:
            continue
        if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
            continue
        if rider.get("target_object_id") == oid and rider.get("target_ref") == ref and rider.get("must_be_blocked"):
            return True
    return False


def should_exile_instead_of_dying(host_or_query: Any, card: Any) -> bool:
    """Return True if Fiery Annihilation's death-replacement rider applies to ``card`` (CR 400.7 / 614.1a)."""
    if card is None:
        return False
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    for rider in _iter_player_riders(state, FIERY_ANNIHILATION_STATS_KEY):
        if rider.get("kind") != FIERY_ANNIHILATION_RIDER_KIND:
            continue
        if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
            continue
        if rider.get("target_object_id") == oid and rider.get("target_ref") == ref:
            return True
    return False


def apply_fiery_annihilation_die_replacement(sink: Any, card: Any, actor: str | None = None) -> bool:
    """If ``card`` would die this turn under Fiery Annihilation's replacement effect,
    exile it instead and return True.
    """
    if not should_exile_instead_of_dying(sink, card):
        return False
    state = _resolve_state(sink)
    cur_turn = _current_turn_sequence(sink)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    exiler = actor or str(getattr(card, "controller", None) or getattr(card, "owner", ""))
    for rider in _iter_player_riders(state, FIERY_ANNIHILATION_STATS_KEY):
        if (
            rider.get("kind") == FIERY_ANNIHILATION_RIDER_KIND
            and rider.get("target_object_id") == oid
            and rider.get("target_ref") == ref
            and (rider.get("expires") != "end_of_turn" or rider.get("turn_sequence") == cur_turn)
        ):
            exiler = str(rider.get("controller") or exiler)
            break
    _move_card_to_exile(sink, card, exiler)
    _log_event(
        sink,
        exiler,
        FIERY_ANNIHILATION_REPLACEMENT_EVENT,
        f"{FIERY_ANNIHILATION_NAME}: exiled {ref} instead of dying",
        {
            "controller": exiler,
            "target_object_id": oid,
            "target_ref": ref,
            "turn_sequence": cur_turn,
            "replaced_destination": "exile",
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class JoragaInvocationIntent:
    controller: str
    source_ref: str
    turn_sequence: int
    capability: str = JORAGA_INVOCATION_CAPABILITY


@dataclass(frozen=True)
class FieryAnnihilationIntent:
    controller: str
    source_ref: str
    creature_ref: str
    equipment_ref: str
    turn_sequence: int
    capability: str = FIERY_ANNIHILATION_CAPABILITY


P2_B5_59_INTENT_TYPES = (
    JoragaInvocationIntent,
    FieryAnnihilationIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_joraga_invocation(
    sink: Any,
    intent: JoragaInvocationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []

    pstate = getattr(state, "players", {}).get(actor)
    stats_bucket = _ensure_stats_list(pstate, JORAGA_INVOCATION_STATS_KEY) if pstate is not None else None
    ann_list = _ensure_annotations_list(state)

    # CR 611.2c: lock in creatures controlled by actor at resolution time.
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "controller", None) != actor:
            continue
        if not _is_legal_battlefield_creature(sink, card):
            continue
        oid = str(getattr(card, "object_id", "") or "")
        ref = str(getattr(card, "ref", "") or "")
        rider = {
            "kind": JORAGA_INVOCATION_RIDER_KIND,
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_object_id": oid,
            "target_ref": ref,
            "power_delta": JORAGA_PUMP_POWER,
            "toughness_delta": JORAGA_PUMP_TOUGHNESS,
            "must_be_blocked": True,
            "expires": "end_of_turn",
            "turn_sequence": intent.turn_sequence,
        }
        if stats_bucket is not None:
            stats_bucket.append(rider)
        ann_list.append(dict(rider))
        affected_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "affected_refs": affected_refs,
        "power_delta": JORAGA_PUMP_POWER,
        "toughness_delta": JORAGA_PUMP_TOUGHNESS,
        "must_be_blocked": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        JORAGA_INVOCATION_EVENT,
        f"{JORAGA_INVOCATION_NAME}: gave {len(affected_refs)} creature(s) +3/+3 and must-be-blocked until end of turn",
        details,
    )
    return actor, details


def _execute_fiery_annihilation(
    sink: Any,
    intent: FieryAnnihilationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    creature = _card_by_object_id_or_ref(sink, intent.creature_ref)
    creature_legal = _is_legal_battlefield_creature(sink, creature)

    if not creature_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "creature_ref": intent.creature_ref,
            "equipment_ref": intent.equipment_ref,
            "damage_dealt": 0,
            "equipment_exiled": False,
            "rider_installed": False,
            "turn_sequence": intent.turn_sequence,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FIERY_ANNIHILATION_EVENT,
            f"{FIERY_ANNIHILATION_NAME}: fizzled (creature {intent.creature_ref} is not a legal battlefield creature)",
            details,
        )
        return actor, details

    # 1. Deal 5 damage to target creature.
    damage_dealt = FIERY_ANNIHILATION_DAMAGE
    current_marked = int(getattr(creature, "marked_damage", 0) or 0)
    creature.marked_damage = current_marked + damage_dealt
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source_card is not None and _card_has_keyword(sink, source_card, "deathtouch"):
        creature.deathtouch_damage = True

    # 2. Exile up to one target Equipment attached to that creature.
    equipment_exiled = False
    if intent.equipment_ref:
        equipment = _card_by_object_id_or_ref(sink, intent.equipment_ref)
        if (
            equipment is not None
            and _is_equipment_permanent(sink, equipment)
            and _is_attached_to(equipment, creature)
        ):
            _detach_equipment(equipment, creature)
            _move_card_to_exile(sink, equipment, actor)
            equipment_exiled = True

    # 3. Install CR 614.1a / 400.7 death-replacement rider ("If that creature would die this turn, exile it instead").
    oid = str(getattr(creature, "object_id", "") or "")
    ref = str(getattr(creature, "ref", "") or "")
    rider = {
        "kind": FIERY_ANNIHILATION_RIDER_KIND,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": oid,
        "target_ref": ref,
        "replaces": "die",
        "destination": "exile",
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, FIERY_ANNIHILATION_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "creature_ref": ref,
        "equipment_ref": intent.equipment_ref,
        "damage_dealt": damage_dealt,
        "equipment_exiled": equipment_exiled,
        "rider_installed": True,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FIERY_ANNIHILATION_EVENT,
        f"{FIERY_ANNIHILATION_NAME}: dealt {damage_dealt} damage to {ref}, equipment_exiled={equipment_exiled}",
        details,
    )
    return actor, details


def execute_p2_b5_59_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, JoragaInvocationIntent):
        return _execute_joraga_invocation(sink, intent)
    if isinstance(intent, FieryAnnihilationIntent):
        return _execute_fiery_annihilation(sink, intent)
    raise TypeError(f"Unsupported p2_b5_59 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_59_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_59_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
