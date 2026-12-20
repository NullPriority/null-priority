"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-216`` (``p2-b5-36``).

Cards covered:
1. Requiting Hex (``eda16b31-33db-4ad2-901a-80fbe6273733``)
   - ``As an additional cost to cast this spell, you may blight 1. (You may put
     a -1/-1 counter on a creature you control.)``
   - ``Destroy target creature with mana value 2 or less. If this spell's
     additional cost was paid, you gain 2 life.``

2. Magical Hack (``cba229fa-9035-405b-b091-3798898a37ee``)
   - ``Change the text of target spell or permanent by replacing all instances
     of one basic land type with another. (For example, you may change
     "swampwalk" to "plainswalk." This effect lasts indefinitely.)``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..landwalk_vocabulary import BASIC_LAND_TYPES
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

REQUITING_HEX_ORACLE_ID = "eda16b31-33db-4ad2-901a-80fbe6273733"
REQUITING_HEX_NAME = "Requiting Hex"
REQUITING_HEX_ADDITIONAL_COST_CAPABILITY = "casting.additional_cost.optional_blight"
REQUITING_HEX_CAPABILITY = "spell.requiting_hex.destroy_mv_le_2_conditional_gain_life"
REQUITING_HEX_ADDITIONAL_COST_TEMPLATE_ID = "p2-b5-36-requiting-hex-additional-cost-v1"
REQUITING_HEX_TEMPLATE_ID = "p2-b5-36-requiting-hex-v1"
REQUITING_HEX_ADDITIONAL_COST_OP = "p2_b5_36_requiting_hex_additional_cost"
REQUITING_HEX_OP = "p2_b5_36_requiting_hex"
REQUITING_HEX_ADDITIONAL_COST_HANDLER_ID = "choice.p2_b5_36.requiting_hex_additional_cost.v1"
REQUITING_HEX_HANDLER_ID = "choice.p2_b5_36.requiting_hex.v1"
REQUITING_HEX_ADDITIONAL_COST_EVENT = "p2.b5_36.requiting_hex.additional_cost"
REQUITING_HEX_EVENT = "p2.b5_36.requiting_hex.resolved"
REQUITING_HEX_BLIGHT_AMOUNT = 1
REQUITING_HEX_MAX_MV = 2
REQUITING_HEX_LIFE_GAIN = 2
REQUITING_HEX_STATS_KEY = "p2_b5_36_requiting_hex_additional_cost_paid"

MAGICAL_HACK_ORACLE_ID = "cba229fa-9035-405b-b091-3798898a37ee"
MAGICAL_HACK_NAME = "Magical Hack"
MAGICAL_HACK_CAPABILITY = "spell.magical_hack.change_basic_land_type_text"
MAGICAL_HACK_TEMPLATE_ID = "p2-b5-36-magical-hack-v1"
MAGICAL_HACK_OP = "p2_b5_36_magical_hack"
MAGICAL_HACK_FROM_TYPE_OP = "p2_b5_36_magical_hack_from_type"
MAGICAL_HACK_APPLY_OP = "p2_b5_36_magical_hack_apply"
MAGICAL_HACK_HANDLER_ID = "choice.p2_b5_36.magical_hack.v1"
MAGICAL_HACK_FROM_TYPE_HANDLER_ID = "choice.p2_b5_36.magical_hack_from_type.v1"
MAGICAL_HACK_APPLY_HANDLER_ID = "choice.p2_b5_36.magical_hack_apply.v1"
MAGICAL_HACK_EVENT = "p2.b5_36.magical_hack.resolved"

BASIC_LAND_TYPE_OPTIONS: tuple[str, ...] = (
    "plains",
    "island",
    "swamp",
    "mountain",
    "forest",
)

_PLURAL_BY_LAND_TYPE: dict[str, str] = {
    "plains": "plains",
    "island": "islands",
    "swamp": "swamps",
    "mountain": "mountains",
    "forest": "forests",
}

P2_B5_36_ORACLE_IDS: dict[str, str] = {
    REQUITING_HEX_NAME: REQUITING_HEX_ORACLE_ID,
    MAGICAL_HACK_NAME: MAGICAL_HACK_ORACLE_ID,
}

P2_B5_36_OPS: frozenset[str] = frozenset(
    {
        REQUITING_HEX_ADDITIONAL_COST_OP,
        REQUITING_HEX_OP,
        MAGICAL_HACK_OP,
        MAGICAL_HACK_FROM_TYPE_OP,
        MAGICAL_HACK_APPLY_OP,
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


def _stack_item_by_ref_or_id(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    for item in getattr(state, "stack", None) or ():
        if getattr(item, "ref", None) == identifier or str(getattr(item, "stack_id", "")) == identifier:
            return item
    return None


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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _card_mana_value(host_or_query: Any, card: Any) -> float:
    mv = getattr(card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
        return float(mv)
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_mv = annotations.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return float(ann_mv)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return float(rec_mv)
    return 0.0


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        kws = annotations.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None) or ()
        if any(str(k).lower() == "indestructible" for k in kws):
            return True
    return False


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


def _destroy_permanent(sink: Any, card: Any) -> bool:
    """Move ``card`` from battlefield to its owner's graveyard (CR 701.7)."""
    if not _on_battlefield(card):
        return False
    if _card_has_indestructible(sink, card):
        return False
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_owner = _card_owner(card)
    if not object_id or not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=card_owner)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            gy_list = zones.setdefault("graveyard", [])
            if isinstance(gy_list, list) and object_id not in gy_list:
                gy_list.append(object_id)

    card.zone = "graveyard"
    card.controller = card_owner
    card.tapped = False
    return True


def _apply_case(src: str, dst: str) -> str:
    if src.isupper():
        return dst.upper()
    if src[0:1].isupper():
        return dst[0:1].upper() + dst[1:]
    return dst


def apply_basic_land_type_text_change(text: str, from_type: str, to_type: str) -> str:
    """Replace all instances of ``from_type`` with ``to_type`` in ``text`` (CR 612.2)."""
    src = from_type.strip().lower()
    dst = to_type.strip().lower()
    if src not in BASIC_LAND_TYPES or dst not in BASIC_LAND_TYPES:
        raise ValueError(f"Basic land type required: {from_type!r} -> {to_type!r}")
    if src == dst or not text:
        return text

    src_plural = _PLURAL_BY_LAND_TYPE[src]
    dst_plural = _PLURAL_BY_LAND_TYPE[dst]

    # Replace landwalk forms first (e.g. "swampwalk" -> "plainswalk").
    pattern_walk = re.compile(rf"\b({re.escape(src)})walk\b", re.IGNORECASE)
    result = pattern_walk.sub(lambda m: _apply_case(m.group(1), dst) + "walk", text)

    # Replace plural form when distinct (e.g. "Swamps" -> "Plains").
    if src_plural != src:
        pattern_plural = re.compile(rf"\b({re.escape(src_plural)})\b", re.IGNORECASE)
        result = pattern_plural.sub(lambda m: _apply_case(m.group(1), dst_plural), result)

    # Replace singular form (e.g. "Swamp" -> "Plains", "swamp" -> "plains").
    pattern_singular = re.compile(rf"\b({re.escape(src)})\b", re.IGNORECASE)
    result = pattern_singular.sub(lambda m: _apply_case(m.group(1), dst), result)
    return result


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_blight_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_requiting_hex_targets(
    host_or_query: Any,
    *,
    max_mana_value: int = REQUITING_HEX_MAX_MV,
) -> tuple[str, ...]:
    """Return sorted refs of creatures on the battlefield with MV <= ``max_mana_value``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature(host_or_query, card):
            continue
        if _card_mana_value(host_or_query, card) <= float(max_mana_value):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def requiting_hex_additional_cost_was_paid(
    host_or_query: Any,
    actor: str,
    source_ref: str,
) -> bool:
    """Read whether Requiting Hex's optional blight 1 additional cost was paid."""
    if not source_ref:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if isinstance(stats, Mapping):
        paid_map = stats.get(REQUITING_HEX_STATS_KEY)
        if isinstance(paid_map, Mapping):
            return bool(paid_map.get(source_ref, False))
    return False


def legal_magical_hack_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of spells on the stack and permanents on the battlefield."""
    state = _resolve_state(host_or_query)
    refs: set[str] = set()
    for item in getattr(state, "stack", None) or ():
        ref = str(getattr(item, "ref", "") or "")
        if ref:
            refs.add(ref)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if _on_battlefield(card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.add(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RequitingHexAdditionalCostIntent:
    actor: str
    source_ref: str
    blight_ref: str
    amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class RequitingHexIntent:
    actor: str
    source_ref: str
    target_ref: str
    additional_cost_paid: bool
    life_gain: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MagicalHackIntent:
    actor: str
    source_ref: str
    target_ref: str
    from_land_type: str
    to_land_type: str
    turn_sequence: int


P2_B5_36_INTENT_TYPES = (
    RequitingHexAdditionalCostIntent,
    RequitingHexIntent,
    MagicalHackIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_36_OPS:
        return None
    if raw_effect.get("p2_b5_36_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_36_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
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
        if op == REQUITING_HEX_ADDITIONAL_COST_OP:
            if "blight_ref" not in bound and "blight_ref" in item_ctx:
                bound["blight_ref"] = str(item_ctx.get("blight_ref") or "")
        elif op == REQUITING_HEX_OP:
            for key in ("target_ref", "additional_cost_paid"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op in {MAGICAL_HACK_OP, MAGICAL_HACK_FROM_TYPE_OP, MAGICAL_HACK_APPLY_OP}:
            for key in ("target_ref", "from_land_type", "to_land_type"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_requiting_hex_additional_cost(
    sink: Any,
    intent: RequitingHexAdditionalCostIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    paid = False
    blighted_ref = ""

    if intent.blight_ref:
        card = _card_by_object_id_or_ref(state, intent.blight_ref)
        if card is not None and _on_battlefield(card) and _card_controller(card) == actor and _is_creature(sink, card):
            counters = getattr(card, "counters", None)
            if isinstance(counters, dict):
                counters["-1/-1"] = int(counters.get("-1/-1", 0)) + intent.amount
            else:
                card.counters = {"-1/-1": intent.amount}
            paid = True
            blighted_ref = str(getattr(card, "ref", intent.blight_ref))

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None and intent.source_ref:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        paid_map = stats.setdefault(REQUITING_HEX_STATS_KEY, {})
        if isinstance(paid_map, dict):
            paid_map[intent.source_ref] = paid

    details = {
        "source_ref": intent.source_ref,
        "blighted_ref": blighted_ref,
        "amount": intent.amount if paid else 0,
        "additional_cost_paid": paid,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{REQUITING_HEX_NAME}: blighted {blighted_ref} (additional cost paid)"
        if paid
        else f"{REQUITING_HEX_NAME}: declined optional blight 1 additional cost"
    )
    _log_event(sink, actor, REQUITING_HEX_ADDITIONAL_COST_EVENT, summary, details)
    return actor, details


def _execute_requiting_hex(
    sink: Any,
    intent: RequitingHexIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    destroyed = False
    target_ref = intent.target_ref

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card) and _is_creature(sink, card):
            if _card_mana_value(sink, card) <= float(REQUITING_HEX_MAX_MV):
                destroyed = _destroy_permanent(sink, card)
                target_ref = str(getattr(card, "ref", target_ref))

    paid = intent.additional_cost_paid or requiting_hex_additional_cost_was_paid(
        state, actor, intent.source_ref
    )
    life_gained = 0
    if paid:
        players = getattr(state, "players", None) or {}
        pstate = players.get(actor)
        if pstate is not None:
            pstate.life = int(getattr(pstate, "life", 0)) + intent.life_gain
            life_gained = intent.life_gain

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "destroyed": destroyed,
        "additional_cost_paid": paid,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{REQUITING_HEX_NAME}: target={target_ref} destroyed={destroyed} "
        f"additional_cost_paid={paid} life_gained={life_gained}"
    )
    _log_event(sink, actor, REQUITING_HEX_EVENT, summary, details)
    return actor, details


def _record_text_change_entry(target_mapping: dict[str, Any], entry: dict[str, Any]) -> None:
    existing = target_mapping.get("text_changes")
    if isinstance(existing, list):
        existing.append(entry)
    else:
        target_mapping["text_changes"] = [entry]


def _execute_magical_hack(
    sink: Any,
    intent: MagicalHackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    applied = False
    target_kind = ""
    target_ref = intent.target_ref
    from_type = intent.from_land_type.strip().lower()
    to_type = intent.to_land_type.strip().lower()

    entry = {
        "source_ref": intent.source_ref,
        "from_land_type": from_type,
        "to_land_type": to_type,
        "duration": "indefinite",
        "layer": 3,
        "turn_sequence": intent.turn_sequence,
    }

    stack_item = _stack_item_by_ref_or_id(state, target_ref)
    if stack_item is not None:
        ctx = getattr(stack_item, "context", None)
        if not isinstance(ctx, dict):
            ctx = dict(ctx) if isinstance(ctx, Mapping) else {}
            stack_item.context = ctx
        _record_text_change_entry(ctx, dict(entry))
        card_oid = str(
            getattr(stack_item, "card_object_id", "")
            or getattr(stack_item, "source_object_id", "")
            or ""
        )
        if card_oid:
            card = _card_by_object_id_or_ref(state, card_oid)
            if card is not None:
                ann = getattr(card, "annotations", None)
                if not isinstance(ann, dict):
                    ann = dict(ann) if isinstance(ann, Mapping) else {}
                    card.annotations = ann
                _record_text_change_entry(ann, dict(entry))
        applied = True
        target_kind = "spell"
        target_ref = str(getattr(stack_item, "ref", target_ref))
    else:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card):
            ann = getattr(card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                card.annotations = ann
            _record_text_change_entry(ann, dict(entry))
            applied = True
            target_kind = "permanent"
            target_ref = str(getattr(card, "ref", target_ref))

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_kind": target_kind,
        "from_land_type": from_type,
        "to_land_type": to_type,
        "duration": "indefinite",
        "applied": applied,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{MAGICAL_HACK_NAME}: replaced '{from_type}' with '{to_type}' on {target_kind} {target_ref}"
        if applied
        else f"{MAGICAL_HACK_NAME}: target {target_ref} no longer legal"
    )
    _log_event(sink, actor, MAGICAL_HACK_EVENT, summary, details)
    return actor, details


def execute_p2_b5_36_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RequitingHexAdditionalCostIntent):
        return _execute_requiting_hex_additional_cost(sink, intent)
    if isinstance(intent, RequitingHexIntent):
        return _execute_requiting_hex(sink, intent)
    if isinstance(intent, MagicalHackIntent):
        return _execute_magical_hack(sink, intent)
    raise TypeError(f"Unsupported p2_b5_36 intent type: {type(intent).__name__}")
