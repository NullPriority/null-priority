"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-342`` (``p2-b7-42``).

Cards covered:
1. Dimir Charm (Instant, {U}{B})
   - ``Choose one —``
     ``• Counter target sorcery spell.``
     ``• Destroy target creature with power 2 or less.``
     ``• Look at the top three cards of target player's library. Put one back
       and the rest into that player's graveyard.``

2. Drown in Filth (Sorcery, {B}{G})
   - ``Choose target creature. Mill four cards, then that creature gets -1/-1
     until end of turn for each land card in your graveyard.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DIMIR_CHARM_NAME = "Dimir Charm"
DIMIR_CHARM_TEMPLATE_ID = "p2-b7-42-dimir-charm-v1"
DIMIR_CHARM_OP = "p2_b7_42_dimir_charm"
DIMIR_CHARM_HANDLER_ID = "choice.p2_b7_42.dimir_charm.v1"
DIMIR_CHARM_CAPABILITY = (
    "spell.dimir_charm.modal_counter_sorcery_destroy_power_le_2_or_look_three_put_one_back"
)
DIMIR_CHARM_EVENT_COUNTER = "p2.b7_42.dimir_charm.counter_resolved"
DIMIR_CHARM_EVENT_DESTROY = "p2.b7_42.dimir_charm.destroy_resolved"
DIMIR_CHARM_EVENT_LOOK = "p2.b7_42.dimir_charm.look_resolved"
DIMIR_CHARM_STATS_KEY = "p2_b7_42_dimir_charm_records"
DIMIR_CHARM_MODE_COUNTER = "counter_sorcery"
DIMIR_CHARM_MODE_DESTROY = "destroy_power_2_or_less"
DIMIR_CHARM_MODE_LOOK = "look_three_put_one_back"
DIMIR_CHARM_LOOK_COUNT = 3
DIMIR_CHARM_MAX_POWER = 2

DROWN_IN_FILTH_NAME = "Drown in Filth"
DROWN_IN_FILTH_TEMPLATE_ID = "p2-b7-42-drown-in-filth-v1"
DROWN_IN_FILTH_OP = "p2_b7_42_drown_in_filth"
DROWN_IN_FILTH_HANDLER_ID = "choice.p2_b7_42.drown_in_filth.v1"
DROWN_IN_FILTH_CAPABILITY = (
    "spell.drown_in_filth.target_creature_mill_four_shrink_per_land_in_graveyard"
)
DROWN_IN_FILTH_EVENT = "p2.b7_42.drown_in_filth.resolved"
DROWN_IN_FILTH_STATS_KEY = "p2_b7_42_drown_in_filth_records"
DROWN_IN_FILTH_MILL_COUNT = 4

P2_B7_42_OPS: frozenset[str] = frozenset({DIMIR_CHARM_OP, DROWN_IN_FILTH_OP})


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


def _card_db_entry(host_or_query: Any, card: Any) -> Any | None:
    if card is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                return by_oid(oracle_id)
            except Exception:
                return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    entry = _card_db_entry(host_or_query, card)
    tl = getattr(entry, "type_line", None) if entry is not None else None
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "land" in types


def _is_sorcery_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "sorcery" in types


def _parse_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _creature_power(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    base: int | None = None
    anns = getattr(card, "annotations", None) or {}
    if isinstance(anns, Mapping):
        for key in ("power", "base_power"):
            parsed = _parse_int(anns.get(key))
            if parsed is not None:
                base = parsed
                break
    if base is None:
        entry = _card_db_entry(host_or_query, card)
        if entry is not None:
            parsed = _parse_int(getattr(entry, "power", None))
            if parsed is not None:
                base = parsed
    if base is None:
        return None
    power_mod = 0
    if isinstance(anns, Mapping):
        mod = _parse_int(anns.get("power_mod"))
        if mod is not None:
            power_mod = mod
        plus_one = _parse_int((anns.get("counters") or {}).get("+1/+1")) if isinstance(anns.get("counters"), Mapping) else None
        minus_one = _parse_int((anns.get("counters") or {}).get("-1/-1")) if isinstance(anns.get("counters"), Mapping) else None
        if plus_one:
            power_mod += plus_one
        if minus_one:
            power_mod -= minus_one
    return base + power_mod


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    anns = getattr(card, "annotations", None) or {}
    if isinstance(anns, Mapping):
        if anns.get("indestructible") or anns.get("cant_be_destroyed"):
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "indestructible" for k in kws):
                return True
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        entry_kws = getattr(entry, "keywords", None) or ()
        if any(str(k).strip().lower() == "indestructible" for k in entry_kws):
            return True
    return False


def _resolve_dimir_charm_mode(effect: Mapping[str, Any], item: Any) -> str:
    raw_sources: list[Any] = [effect]
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        raw_sources.append(context)
    for src in raw_sources:
        raw_mode = src.get("mode")
        if isinstance(raw_mode, str):
            norm = raw_mode.strip().lower()
            if norm in (DIMIR_CHARM_MODE_COUNTER, "counter", "0", "mode_0"):
                return DIMIR_CHARM_MODE_COUNTER
            if norm in (DIMIR_CHARM_MODE_DESTROY, "destroy", "1", "mode_1"):
                return DIMIR_CHARM_MODE_DESTROY
            if norm in (DIMIR_CHARM_MODE_LOOK, "look", "look_three", "2", "mode_2"):
                return DIMIR_CHARM_MODE_LOOK
        if isinstance(raw_mode, int) and not isinstance(raw_mode, bool):
            if raw_mode == 0:
                return DIMIR_CHARM_MODE_COUNTER
            if raw_mode == 1:
                return DIMIR_CHARM_MODE_DESTROY
            if raw_mode == 2:
                return DIMIR_CHARM_MODE_LOOK
        selected_modes = src.get("selected_modes") or src.get("modes")
        if isinstance(selected_modes, (list, tuple)) and selected_modes:
            first = selected_modes[0]
            if first in (0, "0", "counter", DIMIR_CHARM_MODE_COUNTER):
                return DIMIR_CHARM_MODE_COUNTER
            if first in (1, "1", "destroy", DIMIR_CHARM_MODE_DESTROY):
                return DIMIR_CHARM_MODE_DESTROY
            if first in (2, "2", "look", "look_three", DIMIR_CHARM_MODE_LOOK):
                return DIMIR_CHARM_MODE_LOOK
    return DIMIR_CHARM_MODE_COUNTER


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "target_spell_ref", "target_creature_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "stack_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target_spell_ref", "target_creature_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _resolve_target_player(effect: Mapping[str, Any], item: Any, default_seat: str) -> str:
    for key in ("target_player", "target_seat", "target_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_player", "target_seat", "target_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
    return default_seat


def _top_library_refs(host_or_query: Any, seat: str, count: int) -> tuple[str, ...]:
    """Return refs of the top ``count`` cards in ``seat``'s library (top-first)."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    # Library convention: index -1 is the top, index 0 is the bottom.
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _find_stack_item(host_or_query: Any, target_ref: str) -> tuple[int, Any] | tuple[None, None]:
    if not target_ref:
        return None, None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return None, None
    for idx, entry in enumerate(stack):
        ref = str(getattr(entry, "ref", "") or "")
        sid = str(getattr(entry, "stack_id", "") or "")
        if ref == target_ref or sid == target_ref:
            return idx, entry
    return None, None


def _is_spell_stack_item(entry: Any) -> bool:
    if entry is None:
        return False
    kind = str(getattr(entry, "kind", "") or "").lower()
    if "ability" in kind:
        return False
    return True


def _is_sorcery_spell_stack_item(host_or_query: Any, entry: Any) -> bool:
    if not _is_spell_stack_item(entry):
        return False
    ctx = getattr(entry, "context", None)
    if isinstance(ctx, Mapping):
        tl = ctx.get("type_line")
        if isinstance(tl, str) and tl.strip():
            types, _subtypes, _supertypes = type_parts(tl)
            return "sorcery" in types
    card_oid = getattr(entry, "card_object_id", None) or getattr(entry, "source_object_id", None)
    if card_oid:
        card = _card_by_oid(host_or_query, str(card_oid)) or _card_by_ref(host_or_query, str(card_oid))
        if card is not None:
            return _is_sorcery_card(host_or_query, card)
    return False


def _is_uncounterable(host_or_query: Any, item: Any) -> bool:
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("cant_be_countered"):
        return True
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered"):
        return True
    src_oid = getattr(item, "card_object_id", None) or getattr(item, "source_object_id", None)
    if src_oid:
        card = _card_by_oid(host_or_query, str(src_oid)) or _card_by_ref(host_or_query, str(src_oid))
        if card is not None:
            card_ann = getattr(card, "annotations", None)
            if isinstance(card_ann, Mapping) and card_ann.get("cant_be_countered"):
                return True
    return False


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
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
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


def _counter_stack_entry(sink: Any, item: Any, *, countered_by: str, reason: str) -> bool:
    stack_ref = str(getattr(item, "ref", None) or getattr(item, "stack_id", "") or "")
    counter_fn = getattr(sink, "_counter_stack_item", None)
    if callable(counter_fn):
        try:
            counter_fn(stack_ref, reason=reason, countered_by=countered_by)
            return True
        except TypeError:
            pass

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return False
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is item or (stack_ref and str(getattr(entry, "ref", "") or "") == stack_ref):
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    if not _is_spell_stack_item(removed):
        return True

    card_oid = getattr(removed, "card_object_id", None) or getattr(removed, "source_object_id", None)
    card = _card_by_oid(sink, str(card_oid)) if card_oid else None
    if card is None and card_oid:
        card = _card_by_ref(sink, str(card_oid))
    if card is not None and getattr(card, "zone", None) == "stack":
        owner = str(getattr(card, "owner", None) or getattr(removed, "controller", "") or "")
        _move_card_to_zone(sink, card, "graveyard", owner_seat=owner)
    return True


def _count_lands_in_graveyard(host_or_query: Any, seat: str) -> int:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return 0
    zones = getattr(pstate, "zones", None) or {}
    graveyard = zones.get("graveyard") or []
    cards = getattr(state, "cards", None) or {}
    count = 0
    for oid in graveyard:
        card = cards.get(oid)
        if card is not None and _is_land_card(host_or_query, card):
            count += 1
    return count


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DimirCharmCounterSorceryIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


@dataclass(frozen=True, slots=True)
class DimirCharmDestroyIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


@dataclass(frozen=True, slots=True)
class DimirCharmLookIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_player: str
    looked_refs: tuple[str, ...]
    put_back_ref: str


@dataclass(frozen=True, slots=True)
class DrownInFilthIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


P2_B7_42_INTENT_TYPES = (
    DimirCharmCounterSorceryIntent,
    DimirCharmDestroyIntent,
    DimirCharmLookIntent,
    DrownInFilthIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_dimir_charm_counter(
    sink: Any,
    intent: DimirCharmCounterSorceryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    _idx, target_item = _find_stack_item(sink, intent.target_ref)
    if target_item is None or not _is_sorcery_spell_stack_item(sink, target_item):
        details: dict[str, Any] = {
            "card_name": DIMIR_CHARM_NAME,
            "mode": DIMIR_CHARM_MODE_COUNTER,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "countered": False,
            "uncounterable": False,
        }
        _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DIMIR_CHARM_EVENT_COUNTER,
            f"{DIMIR_CHARM_NAME}: target '{intent.target_ref}' is not a legal sorcery spell (fizzled)",
            details,
        )
        return intent.controller, details

    uncounterable = False
    countered = False
    if _is_uncounterable(sink, target_item):
        uncounterable = True
    else:
        countered = _counter_stack_entry(
            sink,
            target_item,
            countered_by=intent.controller,
            reason=DIMIR_CHARM_TEMPLATE_ID,
        )

    details = {
        "card_name": DIMIR_CHARM_NAME,
        "mode": DIMIR_CHARM_MODE_COUNTER,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_controller": str(getattr(target_item, "controller", "") or ""),
        "fizzled": False,
        "uncounterable": uncounterable,
        "countered": countered,
    }
    _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DIMIR_CHARM_EVENT_COUNTER,
        f"{DIMIR_CHARM_NAME}: countered={countered}, uncounterable={uncounterable}",
        details,
    )
    return intent.controller, details


def _execute_dimir_charm_destroy(
    sink: Any,
    intent: DimirCharmDestroyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    power = _creature_power(sink, target) if target is not None else None
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
        or power is None
        or power > DIMIR_CHARM_MAX_POWER
    ):
        details: dict[str, Any] = {
            "card_name": DIMIR_CHARM_NAME,
            "mode": DIMIR_CHARM_MODE_DESTROY,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "target_power": power,
            "fizzled": True,
            "destroyed": False,
            "indestructible": False,
        }
        _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DIMIR_CHARM_EVENT_DESTROY,
            f"{DIMIR_CHARM_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    indestructible = _is_indestructible(sink, target)
    destroyed = False
    if not indestructible:
        owner = str(getattr(target, "owner", None) or getattr(target, "controller", "") or "")
        _move_card_to_zone(sink, target, "graveyard", owner_seat=owner)
        destroyed = True

    details = {
        "card_name": DIMIR_CHARM_NAME,
        "mode": DIMIR_CHARM_MODE_DESTROY,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_power": power,
        "fizzled": False,
        "destroyed": destroyed,
        "indestructible": indestructible,
    }
    _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DIMIR_CHARM_EVENT_DESTROY,
        f"{DIMIR_CHARM_NAME}: destroyed={destroyed}, indestructible={indestructible} (power={power})",
        details,
    )
    return intent.controller, details


def _execute_dimir_charm_look(
    sink: Any,
    intent: DimirCharmLookIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")
    target_pstate = players.get(intent.target_player)
    if target_pstate is None:
        details: dict[str, Any] = {
            "card_name": DIMIR_CHARM_NAME,
            "mode": DIMIR_CHARM_MODE_LOOK,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_player": intent.target_player,
            "fizzled": True,
            "looked_count": 0,
            "put_back_ref": "",
            "graveyard_refs": [],
        }
        _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DIMIR_CHARM_EVENT_LOOK,
            f"{DIMIR_CHARM_NAME}: target player '{intent.target_player}' missing (fizzled)",
            details,
        )
        return intent.controller, details

    zones = getattr(target_pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        target_pstate.zones = zones
    library = zones.setdefault("library", [])
    graveyard = zones.setdefault("graveyard", [])

    if intent.looked_refs:
        looked_cards: list[Any] = []
        seen_oids: set[str] = set()
        for ref in intent.looked_refs:
            card = _card_by_ref(sink, ref)
            if card is not None and card.object_id in library and str(card.object_id) not in seen_oids:
                looked_cards.append(card)
                seen_oids.add(str(card.object_id))
    else:
        take = min(DIMIR_CHARM_LOOK_COUNT, len(library))
        top_oids = list(reversed(library[-take:])) if take > 0 else []
        looked_cards = [c for oid in top_oids if (c := _card_by_oid(sink, oid)) is not None]

    if not looked_cards:
        details = {
            "card_name": DIMIR_CHARM_NAME,
            "mode": DIMIR_CHARM_MODE_LOOK,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_player": intent.target_player,
            "fizzled": False,
            "looked_count": 0,
            "put_back_ref": "",
            "graveyard_refs": [],
        }
        _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DIMIR_CHARM_EVENT_LOOK,
            f"{DIMIR_CHARM_NAME}: target player's library was empty",
            details,
        )
        return intent.controller, details

    # Pick put-back card (fallback to first looked card if unspecified).
    put_back_card = None
    if intent.put_back_ref:
        for card in looked_cards:
            if str(getattr(card, "ref", card.object_id)) == intent.put_back_ref:
                put_back_card = card
                break
    if put_back_card is None:
        put_back_card = looked_cards[0]

    put_back_oid = str(put_back_card.object_id)
    put_back_ref_actual = str(getattr(put_back_card, "ref", put_back_oid))

    # Move the rest into target player's graveyard.
    graveyard_refs_moved: list[str] = []
    for card in looked_cards:
        oid = str(card.object_id)
        if oid == put_back_oid:
            continue
        _move_card_to_zone(sink, card, "graveyard", owner_seat=intent.target_player)
        if oid in library:
            library.remove(oid)
        if oid not in graveyard:
            graveyard.append(oid)
        card.zone = "graveyard"
        graveyard_refs_moved.append(str(getattr(card, "ref", oid)))

    # Ensure put-back card stays on top of target player's library (index -1).
    if put_back_oid in library:
        library.remove(put_back_oid)
    library.append(put_back_oid)
    put_back_card.zone = "library"

    details = {
        "card_name": DIMIR_CHARM_NAME,
        "mode": DIMIR_CHARM_MODE_LOOK,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_player": intent.target_player,
        "fizzled": False,
        "looked_count": len(looked_cards),
        "put_back_ref": put_back_ref_actual,
        "graveyard_refs": graveyard_refs_moved,
    }
    _ensure_stats_list(pstate, DIMIR_CHARM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DIMIR_CHARM_EVENT_LOOK,
        f"{DIMIR_CHARM_NAME}: looked at {len(looked_cards)}, put 1 back on top, {len(graveyard_refs_moved)} into graveyard",
        details,
    )
    return intent.controller, details


def _execute_drown_in_filth(
    sink: Any,
    intent: DrownInFilthIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
    ):
        # CR 608.2b: if the sole target is illegal on resolution, the spell fizzles
        # and does not mill.
        details: dict[str, Any] = {
            "card_name": DROWN_IN_FILTH_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "milled_refs": [],
            "land_count": 0,
            "power_delta": 0,
            "toughness_delta": 0,
        }
        _ensure_stats_list(pstate, DROWN_IN_FILTH_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DROWN_IN_FILTH_EVENT,
            f"{DROWN_IN_FILTH_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    # 1. Mill four cards from controller's library (top = index -1).
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])
    graveyard = zones.setdefault("graveyard", [])

    take = min(DROWN_IN_FILTH_MILL_COUNT, len(library))
    top_oids = list(reversed(library[-take:])) if take > 0 else []
    milled_refs: list[str] = []
    for oid in top_oids:
        card = _card_by_oid(sink, oid)
        if card is None:
            continue
        _move_card_to_zone(sink, card, "graveyard", owner_seat=intent.controller)
        if oid in library:
            library.remove(oid)
        if oid not in graveyard:
            graveyard.append(oid)
        card.zone = "graveyard"
        milled_refs.append(str(getattr(card, "ref", oid)))

    # 2. Count land cards in controller's graveyard (after milling).
    land_count = _count_lands_in_graveyard(sink, intent.controller)
    delta = -land_count

    # 3. Apply -1/-1 per land card until end of turn.
    if land_count > 0:
        anns = getattr(target, "annotations", None)
        if not isinstance(anns, dict):
            anns = dict(anns) if isinstance(anns, Mapping) else {}
            target.annotations = anns

        anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + delta
        anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + delta

        temp_mods = anns.get("temporary_modifiers")
        if not isinstance(temp_mods, list):
            temp_mods = []
            anns["temporary_modifiers"] = temp_mods
        temp_mods.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": delta,
                "toughness_delta": delta,
                "duration": "until_end_of_turn",
                "source_tag": DROWN_IN_FILTH_TEMPLATE_ID,
                "turn_sequence": _current_turn_sequence(sink),
            }
        )

    details = {
        "card_name": DROWN_IN_FILTH_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_controller": str(getattr(target, "controller", "") or ""),
        "fizzled": False,
        "milled_refs": milled_refs,
        "milled_count": len(milled_refs),
        "land_count": land_count,
        "power_delta": delta,
        "toughness_delta": delta,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, DROWN_IN_FILTH_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DROWN_IN_FILTH_EVENT,
        f"{DROWN_IN_FILTH_NAME}: milled {len(milled_refs)}, {delta}/{delta} until end of turn ({land_count} lands in graveyard)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_42_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DimirCharmCounterSorceryIntent):
        return _execute_dimir_charm_counter(sink, intent)
    if isinstance(intent, DimirCharmDestroyIntent):
        return _execute_dimir_charm_destroy(sink, intent)
    if isinstance(intent, DimirCharmLookIntent):
        return _execute_dimir_charm_look(sink, intent)
    if isinstance(intent, DrownInFilthIntent):
        return _execute_drown_in_filth(sink, intent)
    raise TypeError(f"Unsupported p2_b7_42 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_42_OPS:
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
    if op == DIMIR_CHARM_OP:
        mode = _resolve_dimir_charm_mode(raw_effect, item)
        bound["mode"] = mode
        if mode == DIMIR_CHARM_MODE_LOOK:
            bound["target_player"] = _resolve_target_player(raw_effect, item, controller)
        else:
            target_ref = _resolve_target_ref(raw_effect, item)
            if target_ref:
                bound["target_ref"] = target_ref
    elif op == DROWN_IN_FILTH_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    return bound
