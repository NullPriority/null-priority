"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-274`` (``p2-b6-34``).

Cards covered:
1. Lay Down Arms (``aa91d092-7f4a-4e4d-85db-e200692f3d9d``)
   - ``Exile target creature with mana value less than or equal to the number
     of Plains you control. Its controller gains 3 life.``

2. Volcanic Spite (``10426070-2e6f-47a5-bc8d-16dcfb058b26``)
   - ``Volcanic Spite deals 3 damage to target creature, planeswalker, or
     battle. You may put a card from your hand on the bottom of your library.
     If you do, draw a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LAY_DOWN_ARMS_ORACLE_ID = "aa91d092-7f4a-4e4d-85db-e200692f3d9d"
LAY_DOWN_ARMS_NAME = "Lay Down Arms"
LAY_DOWN_ARMS_TEMPLATE_ID = "p2-b6-34-lay-down-arms-v1"
LAY_DOWN_ARMS_OP = "p2_b6_34_lay_down_arms"
LAY_DOWN_ARMS_HANDLER_ID = "choice.p2_b6_34.lay_down_arms.v1"
LAY_DOWN_ARMS_CAPABILITY = "spell.lay_down_arms.exile_creature_mv_le_plains_gain_life"
LAY_DOWN_ARMS_EVENT = "p2.b6_34.lay_down_arms.resolved"
LAY_DOWN_ARMS_LIFE_GAIN = 3

VOLCANIC_SPITE_ORACLE_ID = "10426070-2e6f-47a5-bc8d-16dcfb058b26"
VOLCANIC_SPITE_NAME = "Volcanic Spite"
VOLCANIC_SPITE_TEMPLATE_ID = "p2-b6-34-volcanic-spite-v1"
VOLCANIC_SPITE_OP = "p2_b6_34_volcanic_spite"
VOLCANIC_SPITE_TUCK_OP = "p2_b6_34_volcanic_spite_tuck"
VOLCANIC_SPITE_HANDLER_ID = "choice.p2_b6_34.volcanic_spite.v1"
VOLCANIC_SPITE_TUCK_HANDLER_ID = "choice.p2_b6_34.volcanic_spite_tuck.v1"
VOLCANIC_SPITE_CAPABILITY = "spell.volcanic_spite.damage_3_optional_tuck_draw"
VOLCANIC_SPITE_DAMAGE_EVENT = "p2.b6_34.volcanic_spite.damage"
VOLCANIC_SPITE_TUCK_EVENT = "p2.b6_34.volcanic_spite.tuck"
VOLCANIC_SPITE_DAMAGE_AMOUNT = 3
VOLCANIC_SPITE_OPTION_DECLINE = "decline"
VOLCANIC_SPITE_STATS_KEY = "p2_b6_34_volcanic_spite_riders"

P2_B6_34_ORACLE_IDS: dict[str, str] = {
    LAY_DOWN_ARMS_NAME: LAY_DOWN_ARMS_ORACLE_ID,
    VOLCANIC_SPITE_NAME: VOLCANIC_SPITE_ORACLE_ID,
}

P2_B6_34_OPS: frozenset[str] = frozenset(
    {
        LAY_DOWN_ARMS_OP,
        VOLCANIC_SPITE_OP,
        VOLCANIC_SPITE_TUCK_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oid)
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


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _ = type_parts(tl)
    return frozenset(t.lower() for t in types), frozenset(s.lower() for s in subtypes)


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    if card is None:
        return None
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    if getattr(card, "is_token", False):
        return 0.0
    return None


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_volcanic_spite_target(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return bool(types & {"creature", "planeswalker", "battle"})


def _ensure_stats_dict(player_state: Any, key: str) -> dict[str, Any]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _move_card_to_exile(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to exile using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "exile", exiling_controller=actor)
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
        dest_zone = dest_player.zones.setdefault("exile", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "exile"
    card.controller = owner
    card.tapped = False


def _move_card_to_library_bottom(sink: Any, card: Any, controller: str) -> None:
    """Move ``card`` from hand to the bottom of its owner's library (index 0)."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "library",
            controller=owner,
            position="bottom",
        )
        return

    players = getattr(state, "players", {}) or {}
    for p in players.values():
        hand = p.zones.get("hand", [])
        if oid in hand:
            hand.remove(oid)
    dest_player = players.get(owner)
    if dest_player is not None:
        library = dest_player.zones.setdefault("library", [])
        if oid in library:
            library.remove(oid)
        library.insert(0, oid)
    card.zone = "library"
    card.controller = owner
    card.tapped = False


def _draw_one_card(sink: Any, controller: str) -> str | None:
    """Draw the top card of ``controller``'s library (end of library list)."""
    state = _resolve_state(sink)
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        before_hand = list(state.players[controller].zones.get("hand", ()))
        draw_fn(controller, 1)
        after_hand = list(state.players[controller].zones.get("hand", ()))
        new_oids = [oid for oid in after_hand if oid not in before_hand]
        return new_oids[0] if new_oids else None

    players = getattr(state, "players", {}) or {}
    pstate = players.get(controller)
    if pstate is None:
        return None
    library = pstate.zones.setdefault("library", [])
    if not library:
        return None
    oid = library.pop()
    hand = pstate.zones.setdefault("hand", [])
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        card.zone = "hand"
        card.controller = controller
    return oid


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def count_plains_controlled(host_or_query: Any, controller: str) -> int:
    """Count battlefield permanents controlled by ``controller`` with subtype Plains."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if not _is_battlefield_permanent(card):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "plains" in subtypes:
            count += 1
    return count


def legal_lay_down_arms_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures with MV <= Plains controlled."""
    state = _resolve_state(host_or_query)
    plains_count = count_plains_controlled(host_or_query, controller)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not getattr(card, "ref", None):
            continue
        if not _is_battlefield_creature(host_or_query, card):
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv is not None and mv <= float(plains_count):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_volcanic_spite_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures, planeswalkers, and battles."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not getattr(card, "ref", None):
            continue
        if _is_volcanic_spite_target(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_hand_card_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    hand_oids = list(pstate.zones.get("hand", ()))
    refs: list[str] = []
    for oid in hand_oids:
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def volcanic_spite_did_fizzle(host_or_query: Any, controller: str, source_ref: str) -> bool:
    """Return True if the preceding damage intent for ``source_ref`` fizzled."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None) or {}
    bucket = stats.get(VOLCANIC_SPITE_STATS_KEY)
    if isinstance(bucket, Mapping):
        return bool(bucket.get(source_ref, {}).get("fizzled", False))
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LayDownArmsIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = LAY_DOWN_ARMS_CAPABILITY


@dataclass(frozen=True)
class VolcanicSpiteDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    damage: int = VOLCANIC_SPITE_DAMAGE_AMOUNT
    capability: str = VOLCANIC_SPITE_CAPABILITY


@dataclass(frozen=True)
class VolcanicSpiteTuckIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = VOLCANIC_SPITE_CAPABILITY


P2_B6_34_INTENT_TYPES = (
    LayDownArmsIntent,
    VolcanicSpiteDamageIntent,
    VolcanicSpiteTuckIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_lay_down_arms(
    sink: Any,
    intent: LayDownArmsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    plains_count = count_plains_controlled(sink, actor)
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if target is None or not _is_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": "",
            "plains_count": plains_count,
            "target_mana_value": None,
            "exiled": False,
            "life_gained": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            LAY_DOWN_ARMS_EVENT,
            f"{LAY_DOWN_ARMS_NAME}: fizzled (target {intent.target_ref} is not a creature on the battlefield)",
            details,
        )
        return actor, details

    mv = _card_mana_value(sink, target)
    if mv is None or mv > float(plains_count):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": str(target.ref),
            "target_controller": str(getattr(target, "controller", "") or ""),
            "plains_count": plains_count,
            "target_mana_value": mv,
            "exiled": False,
            "life_gained": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            LAY_DOWN_ARMS_EVENT,
            f"{LAY_DOWN_ARMS_NAME}: fizzled (MV {mv} exceeds {plains_count} Plains)",
            details,
        )
        return actor, details

    # Capture controller before moving to exile (CR 608.2h).
    target_controller = str(getattr(target, "controller", None) or getattr(target, "owner", None) or "")
    target_ref = str(target.ref)
    _move_card_to_exile(sink, target, actor)

    life_gained = 0
    players = getattr(state, "players", None) or {}
    t_pstate = players.get(target_controller)
    if t_pstate is not None and bool(getattr(t_pstate, "in_game", True)):
        t_pstate.life = int(getattr(t_pstate, "life", 0) or 0) + LAY_DOWN_ARMS_LIFE_GAIN
        life_gained = LAY_DOWN_ARMS_LIFE_GAIN

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": target_ref,
        "target_controller": target_controller,
        "plains_count": plains_count,
        "target_mana_value": mv,
        "exiled": True,
        "life_gained": life_gained,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        LAY_DOWN_ARMS_EVENT,
        f"{LAY_DOWN_ARMS_NAME}: exiled {target_ref}; {target_controller} gained {life_gained} life",
        details,
    )
    return actor, details


def _execute_volcanic_spite_damage(
    sink: Any,
    intent: VolcanicSpiteDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    pstate = (getattr(state, "players", None) or {}).get(actor)

    if target is None or not _is_volcanic_spite_target(sink, target):
        if pstate is not None:
            bucket = _ensure_stats_dict(pstate, VOLCANIC_SPITE_STATS_KEY)
            bucket[intent.source_ref] = {"fizzled": True, "target_ref": intent.target_ref}
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "damage_dealt": 0,
            "loyalty_removed": 0,
            "defense_removed": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VOLCANIC_SPITE_DAMAGE_EVENT,
            f"{VOLCANIC_SPITE_NAME}: fizzled (target {intent.target_ref} is not a legal creature, planeswalker, or battle)",
            details,
        )
        return actor, details

    types, _ = _card_types_and_subtypes(sink, target)
    dmg = int(intent.damage)
    loyalty_removed = 0
    defense_removed = 0

    if "creature" in types:
        target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + dmg

    if "planeswalker" in types:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        before = int(counters.get("loyalty", 0) or 0)
        removed = min(before, dmg)
        counters["loyalty"] = max(0, before - dmg)
        loyalty_removed = removed

    if "battle" in types:
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        before = int(counters.get("defense", 0) or 0)
        removed = min(before, dmg)
        counters["defense"] = max(0, before - dmg)
        defense_removed = removed

    if pstate is not None:
        bucket = _ensure_stats_dict(pstate, VOLCANIC_SPITE_STATS_KEY)
        bucket[intent.source_ref] = {"fizzled": False, "target_ref": str(target.ref)}

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_types": sorted(types),
        "damage_dealt": dmg,
        "loyalty_removed": loyalty_removed,
        "defense_removed": defense_removed,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        VOLCANIC_SPITE_DAMAGE_EVENT,
        f"{VOLCANIC_SPITE_NAME}: dealt {dmg} damage to {target.ref}",
        details,
    )
    return actor, details


def _execute_volcanic_spite_tuck(
    sink: Any,
    intent: VolcanicSpiteTuckIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    # Clear the per-spell fizzle marker on completion of the optional step.
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, dict) and isinstance(stats.get(VOLCANIC_SPITE_STATS_KEY), dict):
            stats[VOLCANIC_SPITE_STATS_KEY].pop(intent.source_ref, None)

    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "tucked_card_ref": "",
            "drew_card": False,
            "drawn_object_id": None,
            "declined": True,
        }
        _log_event(
            sink,
            actor,
            VOLCANIC_SPITE_TUCK_EVENT,
            f"{VOLCANIC_SPITE_NAME}: declined to put a card on bottom of library",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if card is None or getattr(card, "zone", None) != "hand" or getattr(card, "owner", None) != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "tucked_card_ref": intent.card_ref,
            "drew_card": False,
            "drawn_object_id": None,
            "declined": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            VOLCANIC_SPITE_TUCK_EVENT,
            f"{VOLCANIC_SPITE_NAME}: card {intent.card_ref} not in {actor}'s hand",
            details,
        )
        return actor, details

    tucked_ref = str(card.ref)
    _move_card_to_library_bottom(sink, card, actor)
    drawn_oid = _draw_one_card(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "tucked_card_ref": tucked_ref,
        "drew_card": drawn_oid is not None,
        "drawn_object_id": drawn_oid,
        "declined": False,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        VOLCANIC_SPITE_TUCK_EVENT,
        f"{VOLCANIC_SPITE_NAME}: tucked {tucked_ref} to bottom of library and drew a card",
        details,
    )
    return actor, details


def execute_p2_b6_34_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LayDownArmsIntent):
        return _execute_lay_down_arms(sink, intent)
    if isinstance(intent, VolcanicSpiteDamageIntent):
        return _execute_volcanic_spite_damage(sink, intent)
    if isinstance(intent, VolcanicSpiteTuckIntent):
        return _execute_volcanic_spite_tuck(sink, intent)
    raise TypeError(f"Unsupported p2_b6_34 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_34_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
