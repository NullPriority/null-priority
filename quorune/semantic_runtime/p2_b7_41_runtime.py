"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-341`` (``p2-b7-41``).

Cards covered:
1. Brightflame (Sorcery, {X}{R}{R}{W}{W})
   - ``Radiance — Brightflame deals X damage to target creature and each other
     creature that shares a color with it. You gain life equal to the damage
     dealt this way.``

2. Cerebral Vortex (Instant, {1}{U}{R})
   - ``Target player draws two cards, then Cerebral Vortex deals damage to
     that player equal to the number of cards they've drawn this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BRIGHTFLAME_NAME = "Brightflame"
BRIGHTFLAME_TEMPLATE_ID = "p2-b7-41-brightflame-v1"
BRIGHTFLAME_OP = "p2_b7_41_brightflame"
BRIGHTFLAME_HANDLER_ID = "choice.p2_b7_41.brightflame.v1"
BRIGHTFLAME_CAPABILITY = "spell.brightflame.radiance_damage_x_shared_color_gain_life"
BRIGHTFLAME_EVENT = "p2.b7_41.brightflame.resolved"
BRIGHTFLAME_STATS_KEY = "p2_b7_41_brightflame_records"

CEREBRAL_VORTEX_NAME = "Cerebral Vortex"
CEREBRAL_VORTEX_TEMPLATE_ID = "p2-b7-41-cerebral-vortex-v1"
CEREBRAL_VORTEX_OP = "p2_b7_41_cerebral_vortex"
CEREBRAL_VORTEX_HANDLER_ID = "choice.p2_b7_41.cerebral_vortex.v1"
CEREBRAL_VORTEX_CAPABILITY = (
    "spell.cerebral_vortex.target_player_draws_two_then_damage_drawn_this_turn"
)
CEREBRAL_VORTEX_EVENT = "p2.b7_41.cerebral_vortex.resolved"
CEREBRAL_VORTEX_STATS_KEY = "p2_b7_41_cerebral_vortex_records"
CEREBRAL_VORTEX_DRAW_COUNT = 2

_VALID_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})

P2_B7_41_OPS: frozenset[str] = frozenset({BRIGHTFLAME_OP, CEREBRAL_VORTEX_OP})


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
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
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
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _normalize_colors(raw: Any) -> frozenset[str]:
    if not raw:
        return frozenset()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        return frozenset()
    name_map = {
        "white": "W",
        "blue": "U",
        "black": "B",
        "red": "R",
        "green": "G",
        "w": "W",
        "u": "U",
        "b": "B",
        "r": "R",
        "g": "G",
    }
    colors: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            continue
        token = item.strip().lower()
        mapped = name_map.get(token)
        if mapped in _VALID_COLORS:
            colors.add(mapped)
    return frozenset(colors)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        if "colors" in annotations:
            return _normalize_colors(annotations.get("colors"))
        if "color" in annotations:
            return _normalize_colors(annotations.get("color"))
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                return _normalize_colors(getattr(entry, "colors", ()))
            except Exception:
                pass
    return frozenset()


def _resolve_x_value(effect: Mapping[str, Any], item: Any) -> int:
    for key in ("x_value", "chosen_x", "x", "value_x"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("x_value", "chosen_x", "x", "value_x"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    return 0


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "target_creature_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target_creature_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
            if isinstance(first, Mapping):
                for key in ("ref", "target_ref", "object_id"):
                    val = first.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
    return ""


def _resolve_target_player(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_player", "target_seat", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("seat", "player", "target_player", "ref"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_player", "target_seat", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
            if isinstance(first, Mapping):
                for key in ("seat", "player", "target_player", "ref"):
                    val = first.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
    return ""


def _battlefield_creatures_sharing_color(
    host_or_query: Any,
    target: Any,
) -> list[Any]:
    """Return [target] plus every other battlefield creature sharing a color with target."""
    target_oid = str(getattr(target, "object_id", "") or "")
    target_colors = _card_colors(host_or_query, target)
    affected: list[Any] = [target]
    if not target_colors:
        # CR 105.4: colorless is not a color; colorless creatures share no colors.
        return affected

    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    seen: set[str] = {target_oid}
    for card in cards.values():
        oid = str(getattr(card, "object_id", "") or "")
        if not oid or oid in seen:
            continue
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        colors = _card_colors(host_or_query, card)
        if colors and (colors & target_colors):
            affected.append(card)
            seen.add(oid)
    return affected


def _get_drawn_this_turn(state: Any, pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    tracker = stats.get("cards_drawn_by_turn")
    if not isinstance(tracker, Mapping):
        return 0
    turn_key = str(getattr(state, "turn_sequence", 0))
    raw = tracker.get(turn_key, 0)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return 0


def _increment_drawn_this_turn(state: Any, pstate: Any, count: int) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    tracker = stats.get("cards_drawn_by_turn")
    if not isinstance(tracker, dict):
        tracker = {}
        stats["cards_drawn_by_turn"] = tracker
    turn_key = str(getattr(state, "turn_sequence", 0))
    prev = tracker.get(turn_key, 0)
    if not isinstance(prev, int) or isinstance(prev, bool) or prev < 0:
        prev = 0
    updated = prev + max(0, count)
    tracker[turn_key] = updated
    return updated


def _move_card_to_hand(sink: Any, card: Any, seat: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "hand", controller=seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, "hand", controller=seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            library = zones.setdefault("library", [])
            hand = zones.setdefault("hand", [])
            if oid in library:
                library.remove(oid)
            if oid not in hand:
                hand.append(oid)
    card.zone = "hand"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BrightflameIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    x_value: int


@dataclass(frozen=True, slots=True)
class CerebralVortexIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_player: str


P2_B7_41_INTENT_TYPES = (
    BrightflameIntent,
    CerebralVortexIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_brightflame(
    sink: Any,
    intent: BrightflameIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    x_value = max(0, int(intent.x_value))
    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
    ):
        details: dict[str, Any] = {
            "card_name": BRIGHTFLAME_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_ref": intent.target_ref,
            "x_value": x_value,
            "fizzled": True,
            "damaged_refs": [],
            "total_damage_dealt": 0,
            "life_gained": 0,
        }
        _ensure_stats_list(pstate, BRIGHTFLAME_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            BRIGHTFLAME_EVENT,
            f"{BRIGHTFLAME_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    affected = _battlefield_creatures_sharing_color(sink, target)
    target_colors = sorted(_card_colors(sink, target))
    damaged_refs: list[str] = []
    total_damage_dealt = 0

    if x_value > 0:
        for creature in affected:
            prev = int(getattr(creature, "marked_damage", 0) or 0)
            creature.marked_damage = prev + x_value
            total_damage_dealt += x_value
            damaged_refs.append(str(getattr(creature, "ref", creature.object_id)))

    if total_damage_dealt > 0:
        pstate.life = int(getattr(pstate, "life", 0) or 0) + total_damage_dealt

    details = {
        "card_name": BRIGHTFLAME_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": str(getattr(target, "ref", target.object_id)),
        "target_colors": target_colors,
        "x_value": x_value,
        "fizzled": False,
        "affected_count": len(affected),
        "damaged_refs": damaged_refs,
        "total_damage_dealt": total_damage_dealt,
        "life_gained": total_damage_dealt,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, BRIGHTFLAME_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BRIGHTFLAME_EVENT,
        f"{BRIGHTFLAME_NAME}: dealt {x_value} damage to {len(affected)} creature(s) ({total_damage_dealt} total), gained {total_damage_dealt} life",
        details,
    )
    return intent.controller, details


def _execute_cerebral_vortex(
    sink: Any,
    intent: CerebralVortexIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target_state = players.get(intent.target_player)
    if target_state is None or not getattr(target_state, "in_game", True):
        details: dict[str, Any] = {
            "card_name": CEREBRAL_VORTEX_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_player": intent.target_player,
            "fizzled": True,
            "cards_drawn_now": 0,
            "drawn_refs": [],
            "cards_drawn_this_turn": 0,
            "damage_dealt": 0,
        }
        _ensure_stats_list(controller_state, CEREBRAL_VORTEX_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            CEREBRAL_VORTEX_EVENT,
            f"{CEREBRAL_VORTEX_NAME}: target player '{intent.target_player}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    prior_drawn = _get_drawn_this_turn(state, target_state)
    drawn_refs: list[str] = []

    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn) and callable(getattr(sink, "active_seats", None)):
        draw_fn(intent.target_player, CEREBRAL_VORTEX_DRAW_COUNT)
        after_drawn = _get_drawn_this_turn(state, target_state)
        cards_drawn_now = max(0, after_drawn - prior_drawn)
    else:
        zones = getattr(target_state, "zones", None)
        if not isinstance(zones, dict):
            zones = {}
            target_state.zones = zones
        library = zones.setdefault("library", [])
        hand = zones.setdefault("hand", [])
        cards = getattr(state, "cards", None) or {}
        for _ in range(CEREBRAL_VORTEX_DRAW_COUNT):
            if not library:
                break
            top_oid = library[-1]
            card = cards.get(top_oid)
            if card is not None:
                _move_card_to_hand(sink, card, intent.target_player)
                if top_oid in library:
                    library.remove(top_oid)
                if top_oid not in hand:
                    hand.append(top_oid)
                card.zone = "hand"
                drawn_refs.append(str(getattr(card, "ref", top_oid)))
            else:
                library.pop()
                hand.append(top_oid)
                drawn_refs.append(str(top_oid))
        cards_drawn_now = len(drawn_refs)
        after_drawn = _increment_drawn_this_turn(state, target_state, cards_drawn_now)

    damage_dealt = max(0, after_drawn)
    if damage_dealt > 0:
        target_state.life = int(getattr(target_state, "life", 0) or 0) - damage_dealt

    details = {
        "card_name": CEREBRAL_VORTEX_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_player": intent.target_player,
        "fizzled": False,
        "prior_drawn_this_turn": prior_drawn,
        "cards_drawn_now": cards_drawn_now,
        "drawn_refs": drawn_refs,
        "cards_drawn_this_turn": after_drawn,
        "damage_dealt": damage_dealt,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(controller_state, CEREBRAL_VORTEX_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CEREBRAL_VORTEX_EVENT,
        f"{CEREBRAL_VORTEX_NAME}: {intent.target_player} drew {cards_drawn_now} card(s) ({after_drawn} this turn), took {damage_dealt} damage",
        details,
    )
    return intent.controller, details


def execute_p2_b7_41_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BrightflameIntent):
        return _execute_brightflame(sink, intent)
    if isinstance(intent, CerebralVortexIntent):
        return _execute_cerebral_vortex(sink, intent)
    raise TypeError(f"Unsupported p2_b7_41 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_41_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_41_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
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
    if op == BRIGHTFLAME_OP:
        bound["x_value"] = _resolve_x_value(raw_effect, item)
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    elif op == CEREBRAL_VORTEX_OP:
        target_player = _resolve_target_player(raw_effect, item)
        if target_player:
            bound["target_player"] = target_player
    return bound
