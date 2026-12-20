"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-257`` (``p2-b6-17``).

Cards covered:
1. Druidic Ritual (Sorcery)
   - ``You may mill three cards. Then return up to one creature card and up to
     one land card from your graveyard to your hand.``

2. Faerie Fencing (Instant)
   - ``Target creature gets -X/-X until end of turn. That creature gets an
     additional -3/-3 until end of turn if you controlled a Faerie as you cast
     this spell.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DRUIDIC_RITUAL_NAME = "Druidic Ritual"
DRUIDIC_RITUAL_TEMPLATE_ID = "p2-b6-17-druidic-ritual-v1"
DRUIDIC_RITUAL_OP = "p2_b6_17_druidic_ritual"
DRUIDIC_RITUAL_CREATURE_OP = "p2_b6_17_druidic_ritual_creature"
DRUIDIC_RITUAL_LAND_OP = "p2_b6_17_druidic_ritual_land"
DRUIDIC_RITUAL_HANDLER_ID = "choice.p2_b6_17.druidic_ritual.v1"
DRUIDIC_RITUAL_CREATURE_HANDLER_ID = "choice.p2_b6_17.druidic_ritual_creature.v1"
DRUIDIC_RITUAL_LAND_HANDLER_ID = "choice.p2_b6_17.druidic_ritual_land.v1"
DRUIDIC_RITUAL_CAPABILITY = "spell.druidic_ritual.optional_mill_three_return_creature_and_land"
DRUIDIC_RITUAL_MILL_EVENT = "p2.b6_17.druidic_ritual.milled"
DRUIDIC_RITUAL_RETURN_EVENT = "p2.b6_17.druidic_ritual.returned"
DRUIDIC_RITUAL_MILL_COUNT = 3
DRUIDIC_RITUAL_OPTION_YES = "yes"
DRUIDIC_RITUAL_OPTION_NO = "no"

FAERIE_FENCING_NAME = "Faerie Fencing"
FAERIE_FENCING_TEMPLATE_ID = "p2-b6-17-faerie-fencing-v1"
FAERIE_FENCING_OP = "p2_b6_17_faerie_fencing"
FAERIE_FENCING_HANDLER_ID = "choice.p2_b6_17.faerie_fencing.v1"
FAERIE_FENCING_CAPABILITY = "spell.faerie_fencing.minus_x_bonus_if_faerie_on_cast"
FAERIE_FENCING_EVENT = "p2.b6_17.faerie_fencing.resolved"
FAERIE_FENCING_ANNOTATION = "p2_b6_17_faerie_fencing_debuff"
FAERIE_FENCING_STATS_KEY = "p2_b6_17_faerie_fencing_riders"
FAERIE_FENCING_BONUS = 3

P2_B6_17_OPS: frozenset[str] = frozenset(
    {
        DRUIDIC_RITUAL_OP,
        DRUIDIC_RITUAL_CREATURE_OP,
        DRUIDIC_RITUAL_LAND_OP,
        FAERIE_FENCING_OP,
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


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[set[str], set[str]]:
    types: set[str] = set()
    subtypes: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        t, st, _ = type_parts(tl)
        types.update(t)
        subtypes.update(st)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_types = ann.get("types")
        if isinstance(ann_types, (list, tuple, set, frozenset)):
            types.update(str(v).lower() for v in ann_types)
        ann_subtypes = ann.get("subtypes")
        if isinstance(ann_subtypes, (list, tuple, set, frozenset)):
            subtypes.update(str(v).lower() for v in ann_subtypes)
    return types, subtypes


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if stats is None:
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        ann = []
        setattr(state, "annotations", ann)
        return ann
    return []


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_graveyard_card_of_type(
    host_or_query: Any,
    card: Any,
    owner: str,
    required_type: str,
) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "graveyard":
        return False
    card_owner = str(getattr(card, "owner", None) or getattr(card, "controller", "") or "")
    if card_owner != owner:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return required_type.lower() in types


def _move_card_zone(sink: Any, card: Any, dest_zone: str, actor: str) -> None:
    """Move ``card`` to ``dest_zone`` under its owner using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_list = dest_player.zones.setdefault(dest_zone, [])
        if oid not in dest_list:
            dest_list.append(oid)
    card.zone = dest_zone
    card.controller = owner
    if dest_zone != "battlefield":
        card.tapped = False


def extract_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    """Extract non-negative X value from effect or stack item context (CR 107.1b / 107.3)."""
    for source in (effect, getattr(item, "context", None)):
        if isinstance(source, Mapping):
            for key in ("x_value", "x", "chosen_x"):
                raw = source.get(key)
                if isinstance(raw, int) and not isinstance(raw, bool):
                    return max(0, raw)
    return 0


def controller_controls_faerie(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` currently controls a permanent with subtype Faerie."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "faerie" in subtypes:
            return True
    return False


def extract_controlled_faerie_on_cast(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    controller: str,
) -> bool:
    """Read cast-time Faerie control snapshot (CR 608.2h), falling back to live check if absent."""
    for source in (effect, getattr(item, "context", None)):
        if isinstance(source, Mapping):
            for key in ("controlled_faerie_on_cast", "controlled_faerie", "faerie_on_cast"):
                if key in source and isinstance(source[key], bool):
                    return source[key]
    return controller_controls_faerie(host_or_query, controller)


# ---------------------------------------------------------------------------
# Public legality helpers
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


def legal_graveyard_cards_of_type(
    host_or_query: Any,
    owner: str,
    required_type: str,
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_graveyard_card_of_type(host_or_query, card, owner, required_type)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DruidicRitualMillIntent:
    controller: str
    source_ref: str
    count: int = DRUIDIC_RITUAL_MILL_COUNT
    capability: str = DRUIDIC_RITUAL_CAPABILITY


@dataclass(frozen=True)
class DruidicRitualReturnIntent:
    controller: str
    source_ref: str
    target_card_ref: str
    required_type: str
    capability: str = DRUIDIC_RITUAL_CAPABILITY


@dataclass(frozen=True)
class FaerieFencingIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    x_value: int
    controlled_faerie: bool
    turn_sequence: int
    capability: str = FAERIE_FENCING_CAPABILITY


P2_B6_17_INTENT_TYPES = (
    DruidicRitualMillIntent,
    DruidicRitualReturnIntent,
    FaerieFencingIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_druidic_ritual_mill(
    sink: Any,
    intent: DruidicRitualMillIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    count = max(0, int(intent.count))
    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    milled_refs: list[str] = []

    if pstate is not None and count > 0:
        library = list(pstate.zones.get("library", []))
        top_oids = list(reversed(library[-count:])) if library else []
        for oid in top_oids:
            card = _card_by_object_id_or_ref(sink, str(oid))
            if card is None:
                continue
            ref = str(getattr(card, "ref", oid))
            _move_card_zone(sink, card, "graveyard", actor)
            milled_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "requested_count": count,
        "milled_count": len(milled_refs),
        "milled_refs": milled_refs,
    }
    _log_event(
        sink,
        actor,
        DRUIDIC_RITUAL_MILL_EVENT,
        f"{DRUIDIC_RITUAL_NAME}: milled {len(milled_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_druidic_ritual_return(
    sink: Any,
    intent: DruidicRitualReturnIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    req_type = str(intent.required_type).lower()
    card = _card_by_object_id_or_ref(sink, intent.target_card_ref)

    if not _is_graveyard_card_of_type(sink, card, actor, req_type):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_card_ref": intent.target_card_ref,
            "required_type": req_type,
            "returned": False,
        }
        _log_event(
            sink,
            actor,
            DRUIDIC_RITUAL_RETURN_EVENT,
            f"{DRUIDIC_RITUAL_NAME}: skipped return of {intent.target_card_ref} (not a {req_type} in graveyard)",
            details,
        )
        return actor, details

    ref = str(getattr(card, "ref", intent.target_card_ref))
    _move_card_zone(sink, card, "hand", actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_card_ref": ref,
        "required_type": req_type,
        "returned": True,
    }
    _log_event(
        sink,
        actor,
        DRUIDIC_RITUAL_RETURN_EVENT,
        f"{DRUIDIC_RITUAL_NAME}: returned {req_type} card {ref} to hand",
        details,
    )
    return actor, details


def _execute_faerie_fencing(
    sink: Any,
    intent: FaerieFencingIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    clamped_x = max(0, int(intent.x_value))
    bonus_applied = bool(intent.controlled_faerie)
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)

    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "x_value": clamped_x,
            "controlled_faerie": bonus_applied,
            "bonus_applied": False,
            "power_delta": 0,
            "toughness_delta": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FAERIE_FENCING_EVENT,
            f"{FAERIE_FENCING_NAME}: fizzled (target creature {intent.target_creature_ref} illegal)",
            details,
        )
        return actor, details

    total_penalty = clamped_x + (FAERIE_FENCING_BONUS if bonus_applied else 0)
    delta = -total_penalty
    rider = {
        "kind": FAERIE_FENCING_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "x_value": clamped_x,
        "controlled_faerie": bonus_applied,
        "power_delta": delta,
        "toughness_delta": delta,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, FAERIE_FENCING_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "x_value": clamped_x,
        "controlled_faerie": bonus_applied,
        "bonus_applied": bonus_applied,
        "power_delta": delta,
        "toughness_delta": delta,
        "turn_sequence": intent.turn_sequence,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FAERIE_FENCING_EVENT,
        f"{FAERIE_FENCING_NAME}: {target.ref} gets {delta}/{delta} (X={clamped_x}, faerie={bonus_applied})",
        details,
    )
    return actor, details


def execute_p2_b6_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DruidicRitualMillIntent):
        return _execute_druidic_ritual_mill(sink, intent)
    if isinstance(intent, DruidicRitualReturnIntent):
        return _execute_druidic_ritual_return(sink, intent)
    if isinstance(intent, FaerieFencingIntent):
        return _execute_faerie_fencing(sink, intent)
    raise TypeError(f"Unsupported p2_b6_17 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_17_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_17_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == FAERIE_FENCING_OP:
        if "x_value" not in bound:
            bound["x_value"] = extract_x_value(item, raw_effect)
        if "controlled_faerie_on_cast" not in bound:
            bound["controlled_faerie_on_cast"] = extract_controlled_faerie_on_cast(
                host, item, raw_effect, controller
            )
    return bound
