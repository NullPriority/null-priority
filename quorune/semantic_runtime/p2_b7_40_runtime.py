"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-340`` (``p2-b7-40``).

Cards covered:
1. Invoke the Firemind (Sorcery, {X}{U}{U}{R})
   - ``Choose one —``
     ``• Draw X cards.``
     ``• Invoke the Firemind deals X damage to any target.``

2. Savra, Queen of the Golgari (Legendary Creature — Elf Shaman, {2}{B}{G})
   - ``Whenever you sacrifice a black creature, you may pay 2 life. If you do,
     each other player sacrifices a creature of their choice.``
   - ``Whenever you sacrifice a green creature, you may gain 2 life.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

INVOKE_THE_FIREMIND_NAME = "Invoke the Firemind"
INVOKE_THE_FIREMIND_TEMPLATE_ID = "p2-b7-40-invoke-the-firemind-v1"
INVOKE_THE_FIREMIND_OP = "p2_b7_40_invoke_the_firemind"
INVOKE_THE_FIREMIND_HANDLER_ID = "choice.p2_b7_40.invoke_the_firemind.v1"
INVOKE_THE_FIREMIND_CAPABILITY = (
    "spell.invoke_the_firemind.modal_draw_x_or_deal_x_damage_any_target"
)
INVOKE_THE_FIREMIND_EVENT = "p2.b7_40.invoke_the_firemind.resolved"
INVOKE_THE_FIREMIND_STATS_KEY = "p2_b7_40_invoke_the_firemind_records"
INVOKE_THE_FIREMIND_MODE_DRAW = "draw_x"
INVOKE_THE_FIREMIND_MODE_DAMAGE = "deal_x_damage"

SAVRA_NAME = "Savra, Queen of the Golgari"

SAVRA_BLACK_TEMPLATE_ID = "p2-b7-40-savra-black-sacrifice-v1"
SAVRA_BLACK_OP = "p2_b7_40_savra_black_sacrifice"
SAVRA_BLACK_HANDLER_ID = "choice.p2_b7_40.savra_black_sacrifice.v1"
SAVRA_BLACK_CAPABILITY = (
    "trigger.sacrifice.savra_black_creature_pay_2_life_others_sacrifice"
)
SAVRA_BLACK_EVENT = "p2.b7_40.savra_black_sacrifice.resolved"
SAVRA_BLACK_STATS_KEY = "p2_b7_40_savra_black_sacrifice_records"
SAVRA_BLACK_LIFE_COST = 2

SAVRA_GREEN_TEMPLATE_ID = "p2-b7-40-savra-green-sacrifice-v1"
SAVRA_GREEN_OP = "p2_b7_40_savra_green_sacrifice"
SAVRA_GREEN_HANDLER_ID = "choice.p2_b7_40.savra_green_sacrifice.v1"
SAVRA_GREEN_CAPABILITY = (
    "trigger.sacrifice.savra_green_creature_may_gain_2_life"
)
SAVRA_GREEN_EVENT = "p2.b7_40.savra_green_sacrifice.resolved"
SAVRA_GREEN_STATS_KEY = "p2_b7_40_savra_green_sacrifice_records"
SAVRA_GREEN_LIFE_GAIN = 2

P2_B7_40_OPS: frozenset[str] = frozenset(
    {
        INVOKE_THE_FIREMIND_OP,
        SAVRA_BLACK_OP,
        SAVRA_GREEN_OP,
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


def _card_types(host_or_query: Any, card: Any) -> set[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set()
    types, _subtypes, _supertypes = type_parts(tl)
    return set(types)


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_query, card)


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    types = _card_types(host_or_query, card)
    return bool(types & {"creature", "planeswalker", "battle"})


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return uppercase mana color symbols (e.g. 'B', 'G') for a card."""
    if card is None:
        return frozenset()
    result: set[str] = set()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_colors = annotations.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)):
            for c in ann_colors:
                if isinstance(c, str) and c.strip():
                    result.add(c.strip().upper())
            if result or "colors" in annotations:
                return frozenset(result)
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                if entry is not None:
                    entry_colors = getattr(entry, "colors", None)
                    if isinstance(entry_colors, (list, tuple, set, frozenset)):
                        for c in entry_colors:
                            if isinstance(c, str) and c.strip():
                                result.add(c.strip().upper())
                    mana_cost = str(getattr(entry, "mana_cost", "") or "")
                    if not result and mana_cost:
                        for sym in ("W", "U", "B", "R", "G"):
                            if sym in mana_cost:
                                result.add(sym)
            except Exception:
                pass
    return frozenset(result)


def _card_has_color(
    host_or_query: Any,
    card: Any,
    color: str,
    *,
    fallback_colors: Any = None,
) -> bool:
    want = color.strip().upper()
    if isinstance(fallback_colors, (list, tuple, set, frozenset)):
        if any(isinstance(c, str) and c.strip().upper() == want for c in fallback_colors):
            return True
    if card is None:
        return False
    return want in _card_colors(host_or_query, card)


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


def _resolve_invoke_mode(effect: Mapping[str, Any], item: Any) -> str | None:
    raw_sources: list[Any] = [effect]
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        raw_sources.append(context)
    for src in raw_sources:
        raw_mode = src.get("mode")
        if isinstance(raw_mode, str):
            norm = raw_mode.strip().lower()
            if norm in (INVOKE_THE_FIREMIND_MODE_DRAW, "draw", "0", "mode_0"):
                return INVOKE_THE_FIREMIND_MODE_DRAW
            if norm in (
                INVOKE_THE_FIREMIND_MODE_DAMAGE,
                "damage",
                "deal_damage",
                "1",
                "mode_1",
            ):
                return INVOKE_THE_FIREMIND_MODE_DAMAGE
        if isinstance(raw_mode, int) and not isinstance(raw_mode, bool):
            if raw_mode == 0:
                return INVOKE_THE_FIREMIND_MODE_DRAW
            if raw_mode == 1:
                return INVOKE_THE_FIREMIND_MODE_DAMAGE
        selected_modes = src.get("selected_modes") or src.get("modes")
        if isinstance(selected_modes, (list, tuple)) and selected_modes:
            first = selected_modes[0]
            if first in (0, "0", "draw", INVOKE_THE_FIREMIND_MODE_DRAW):
                return INVOKE_THE_FIREMIND_MODE_DRAW
            if first in (1, "1", "damage", "deal_damage", INVOKE_THE_FIREMIND_MODE_DAMAGE):
                return INVOKE_THE_FIREMIND_MODE_DAMAGE
        if src.get("target_ref") or src.get("target"):
            return INVOKE_THE_FIREMIND_MODE_DAMAGE
    return None


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "target", "target_player", "target_seat"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "seat", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target", "target_player", "target_seat"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _legal_any_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs/seats for all legal 'any target' objects (players + damageable permanents)."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    turn_order = getattr(state, "turn_order", None) or tuple(players.keys())
    for seat in turn_order:
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            targets.append(str(seat))
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if _is_damageable_permanent(host_or_query, card):
            targets.append(str(getattr(card, "ref", card.object_id)))
    return tuple(targets)


def _legal_creatures_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not getattr(pstate, "in_game", True):
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    bf = (getattr(pstate, "zones", None) or {}).get("battlefield") or []
    for oid in bf:
        card = cards.get(oid)
        if (
            card is not None
            and str(getattr(card, "zone", "") or "") == "battlefield"
            and str(getattr(card, "controller", "") or "") == seat
            and _is_creature_card(host_or_query, card)
        ):
            ref = str(getattr(card, "ref", oid))
            if ref not in seen:
                refs.append(ref)
                seen.add(ref)
    for card in cards.values():
        if (
            str(getattr(card, "zone", "") or "") == "battlefield"
            and str(getattr(card, "controller", "") or "") == seat
            and _is_creature_card(host_or_query, card)
        ):
            ref = str(getattr(card, "ref", card.object_id))
            if ref not in seen:
                refs.append(ref)
                seen.add(ref)
    return tuple(refs)


def _other_players_apnap(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or tuple(players.keys()))
    if not turn_order:
        return ()
    ordered = apnap_order(turn_order, controller)
    result: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            result.append(str(seat))
    return tuple(result)


def _move_card_to_zone(sink: Any, card: Any, dest_zone: str, *, owner_seat: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", "") or owner_seat)
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    for seat_key in (old_controller, old_owner):
        old_pstate = players.get(seat_key)
        if old_pstate is not None and old_zone:
            old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
            if isinstance(old_list, list) and oid in old_list:
                old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone
    card.controller = owner_seat


def _draw_x_cards(sink: Any, seat: str, count: int) -> tuple[list[str], int]:
    """Draw ``count`` cards for ``seat``. Returns (drawn_refs, empty_draw_attempts)."""
    if count <= 0:
        return [], 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{seat}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])
    hand = zones.setdefault("hand", [])

    drawn_refs: list[str] = []
    empty_attempts = 0
    for _ in range(count):
        if not library:
            empty_attempts += 1
            continue
        oid = library[-1]
        card = _card_by_oid(sink, oid)
        if card is None:
            library.pop()
            empty_attempts += 1
            continue
        _move_card_to_zone(sink, card, "hand", owner_seat=seat)
        if oid in library:
            library.remove(oid)
        if oid not in hand:
            hand.append(oid)
        card.zone = "hand"
        drawn_refs.append(str(getattr(card, "ref", oid)))
    return drawn_refs, empty_attempts


def _extract_sacrificed_card_info(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> tuple[Any | None, str, tuple[str, ...]]:
    """Extract (sacrificed_card, sacrificed_ref, fallback_colors) from effect/context."""
    ctx = getattr(item, "context", None)
    sources: list[Mapping[str, Any]] = [effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    sac_ref = ""
    fallback_colors: tuple[str, ...] = ()
    for src in sources:
        if not sac_ref:
            for key in ("sacrificed_ref", "sacrificed_object_id", "object_id", "target_ref"):
                val = src.get(key)
                if isinstance(val, str) and val.strip():
                    sac_ref = val.strip()
                    break
        if not fallback_colors:
            raw_colors = src.get("sacrificed_colors") or src.get("colors")
            if isinstance(raw_colors, (list, tuple, set, frozenset)):
                fallback_colors = tuple(
                    str(c).strip().upper()
                    for c in raw_colors
                    if isinstance(c, str) and c.strip()
                )
    card = (_card_by_ref(host_or_query, sac_ref) or _card_by_oid(host_or_query, sac_ref)) if sac_ref else None
    return card, sac_ref, fallback_colors


def _normalize_opponent_choices(raw: Any) -> tuple[tuple[str, str], ...]:
    if not raw:
        return ()
    if isinstance(raw, Mapping):
        return tuple(
            (str(seat), str(ref))
            for seat, ref in raw.items()
            if isinstance(seat, str) and isinstance(ref, str) and seat and ref
        )
    if isinstance(raw, (list, tuple)):
        pairs: list[tuple[str, str]] = []
        for entry in raw:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                seat, ref = entry
                if isinstance(seat, str) and isinstance(ref, str) and seat and ref:
                    pairs.append((seat, ref))
        return tuple(pairs)
    return ()


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class InvokeTheFiremindDrawIntent:
    controller: str
    source_ref: str
    source_object_id: str
    x_value: int


@dataclass(frozen=True, slots=True)
class InvokeTheFiremindDamageIntent:
    controller: str
    source_ref: str
    source_object_id: str
    x_value: int
    target_ref: str


@dataclass(frozen=True, slots=True)
class SavraBlackSacrificeIntent:
    controller: str
    source_ref: str
    source_object_id: str
    sacrificed_ref: str
    pay_life: bool
    opponent_choices: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class SavraGreenSacrificeIntent:
    controller: str
    source_ref: str
    source_object_id: str
    sacrificed_ref: str
    gain_life: bool


P2_B7_40_INTENT_TYPES = (
    InvokeTheFiremindDrawIntent,
    InvokeTheFiremindDamageIntent,
    SavraBlackSacrificeIntent,
    SavraGreenSacrificeIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_invoke_the_firemind_draw(
    sink: Any,
    intent: InvokeTheFiremindDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    x_value = max(0, int(intent.x_value))
    drawn_refs, empty_attempts = _draw_x_cards(sink, intent.controller, x_value)
    details: dict[str, Any] = {
        "card_name": INVOKE_THE_FIREMIND_NAME,
        "mode": INVOKE_THE_FIREMIND_MODE_DRAW,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "x_value": x_value,
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "empty_draw_attempts": empty_attempts,
    }
    _ensure_stats_list(pstate, INVOKE_THE_FIREMIND_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        INVOKE_THE_FIREMIND_EVENT,
        f"{INVOKE_THE_FIREMIND_NAME}: drew {len(drawn_refs)} card(s) (X={x_value})",
        details,
    )
    return intent.controller, details


def _execute_invoke_the_firemind_damage(
    sink: Any,
    intent: InvokeTheFiremindDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    x_value = max(0, int(intent.x_value))
    target_ref = intent.target_ref
    target_player = players.get(target_ref)
    target_card = None if target_player is not None else (_card_by_ref(sink, target_ref) or _card_by_oid(sink, target_ref))

    target_kind = "none"
    fizzled = False
    damage_dealt = 0

    if target_player is not None:
        if not getattr(target_player, "in_game", True):
            fizzled = True
        else:
            target_kind = "player"
            if x_value > 0:
                target_player.life = int(getattr(target_player, "life", 0)) - x_value
                damage_dealt = x_value
    elif target_card is not None and _is_damageable_permanent(sink, target_card):
        types = _card_types(sink, target_card)
        if "creature" in types:
            target_kind = "creature"
            if x_value > 0:
                target_card.marked_damage = int(getattr(target_card, "marked_damage", 0) or 0) + x_value
                damage_dealt = x_value
        elif "planeswalker" in types:
            target_kind = "planeswalker"
            if x_value > 0:
                anns = getattr(target_card, "annotations", None)
                if not isinstance(anns, dict):
                    anns = dict(anns) if isinstance(anns, Mapping) else {}
                    target_card.annotations = anns
                if "loyalty" in anns:
                    anns["loyalty"] = max(0, int(anns["loyalty"]) - x_value)
                elif hasattr(target_card, "counters") and isinstance(target_card.counters, dict):
                    cur = int(target_card.counters.get("loyalty", 0) or 0)
                    target_card.counters["loyalty"] = max(0, cur - x_value)
                damage_dealt = x_value
        elif "battle" in types:
            target_kind = "battle"
            if x_value > 0:
                anns = getattr(target_card, "annotations", None)
                if not isinstance(anns, dict):
                    anns = dict(anns) if isinstance(anns, Mapping) else {}
                    target_card.annotations = anns
                if "defense" in anns:
                    anns["defense"] = max(0, int(anns["defense"]) - x_value)
                elif hasattr(target_card, "counters") and isinstance(target_card.counters, dict):
                    cur = int(target_card.counters.get("defense", 0) or 0)
                    target_card.counters["defense"] = max(0, cur - x_value)
                damage_dealt = x_value
    else:
        fizzled = True

    details: dict[str, Any] = {
        "card_name": INVOKE_THE_FIREMIND_NAME,
        "mode": INVOKE_THE_FIREMIND_MODE_DAMAGE,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": target_ref,
        "target_kind": target_kind,
        "x_value": x_value,
        "damage_dealt": damage_dealt,
        "fizzled": fizzled,
    }
    _ensure_stats_list(pstate, INVOKE_THE_FIREMIND_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        INVOKE_THE_FIREMIND_EVENT,
        (
            f"{INVOKE_THE_FIREMIND_NAME}: target '{target_ref}' illegal on resolution (fizzled)"
            if fizzled
            else f"{INVOKE_THE_FIREMIND_NAME}: dealt {damage_dealt} damage to {target_kind} '{target_ref}'"
        ),
        details,
    )
    return intent.controller, details


def _execute_savra_black_sacrifice(
    sink: Any,
    intent: SavraBlackSacrificeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    life_paid = 0
    sacrificed_by_player: dict[str, str] = {}
    current_life = int(getattr(pstate, "life", 0))
    did_pay = bool(intent.pay_life) and current_life >= SAVRA_BLACK_LIFE_COST

    if did_pay:
        pstate.life = current_life - SAVRA_BLACK_LIFE_COST
        life_paid = SAVRA_BLACK_LIFE_COST
        choices_map = dict(intent.opponent_choices)
        for opp_seat in _other_players_apnap(sink, intent.controller):
            legal_refs = _legal_creatures_controlled_by(sink, opp_seat)
            if not legal_refs:
                continue
            chosen_ref = choices_map.get(opp_seat)
            if chosen_ref not in legal_refs:
                chosen_ref = legal_refs[0]
            card = _card_by_ref(sink, chosen_ref) or _card_by_oid(sink, chosen_ref)
            if card is None:
                continue
            owner = str(getattr(card, "owner", None) or opp_seat)
            _move_card_to_zone(sink, card, "graveyard", owner_seat=owner)
            sacrificed_by_player[opp_seat] = str(getattr(card, "ref", chosen_ref))

    details: dict[str, Any] = {
        "card_name": SAVRA_NAME,
        "ability": "black_sacrifice",
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "sacrificed_ref": intent.sacrificed_ref,
        "paid_life": did_pay,
        "life_paid": life_paid,
        "sacrificed_by_player": sacrificed_by_player,
    }
    _ensure_stats_list(pstate, SAVRA_BLACK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SAVRA_BLACK_EVENT,
        (
            f"{SAVRA_NAME}: paid {life_paid} life; {len(sacrificed_by_player)} opponent(s) sacrificed a creature"
            if did_pay
            else f"{SAVRA_NAME}: declined to pay 2 life (black creature trigger)"
        ),
        details,
    )
    return intent.controller, details


def _execute_savra_green_sacrifice(
    sink: Any,
    intent: SavraGreenSacrificeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    life_gained = 0
    if intent.gain_life:
        pstate.life = int(getattr(pstate, "life", 0)) + SAVRA_GREEN_LIFE_GAIN
        life_gained = SAVRA_GREEN_LIFE_GAIN

    details: dict[str, Any] = {
        "card_name": SAVRA_NAME,
        "ability": "green_sacrifice",
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "sacrificed_ref": intent.sacrificed_ref,
        "gained_life": bool(intent.gain_life),
        "life_gained": life_gained,
    }
    _ensure_stats_list(pstate, SAVRA_GREEN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SAVRA_GREEN_EVENT,
        (
            f"{SAVRA_NAME}: gained {life_gained} life (green creature trigger)"
            if intent.gain_life
            else f"{SAVRA_NAME}: declined to gain 2 life (green creature trigger)"
        ),
        details,
    )
    return intent.controller, details


def execute_p2_b7_40_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, InvokeTheFiremindDrawIntent):
        return _execute_invoke_the_firemind_draw(sink, intent)
    if isinstance(intent, InvokeTheFiremindDamageIntent):
        return _execute_invoke_the_firemind_damage(sink, intent)
    if isinstance(intent, SavraBlackSacrificeIntent):
        return _execute_savra_black_sacrifice(sink, intent)
    if isinstance(intent, SavraGreenSacrificeIntent):
        return _execute_savra_green_sacrifice(sink, intent)
    raise TypeError(f"Unsupported p2_b7_40 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_40_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_40_OPS:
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
    if op == INVOKE_THE_FIREMIND_OP:
        bound["x_value"] = _resolve_x_value(raw_effect, item)
        mode = _resolve_invoke_mode(raw_effect, item)
        if mode is not None:
            bound["mode"] = mode
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    elif op in (SAVRA_BLACK_OP, SAVRA_GREEN_OP):
        _card, sac_ref, fallback_colors = _extract_sacrificed_card_info(host, raw_effect, item)
        if sac_ref:
            bound["sacrificed_ref"] = sac_ref
        if fallback_colors:
            bound["sacrificed_colors"] = fallback_colors
    return bound
