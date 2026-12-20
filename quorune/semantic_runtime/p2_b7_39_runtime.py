"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-339`` (``p2-b7-39``).

Cards covered:
1. Vigor Mortis (Sorcery, {2}{B}{B})
   - ``Return target creature card from your graveyard to the battlefield.
     If {G} was spent to cast this spell, that creature enters with an
     additional +1/+1 counter on it.``

2. Agrus Kos, Wojek Veteran (Legendary Creature — Human Soldier, {3}{R}{W}, 3/3)
   - ``Whenever Agrus Kos attacks, attacking red creatures get +2/+0 and
     attacking white creatures get +0/+2 until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VIGOR_MORTIS_NAME = "Vigor Mortis"
VIGOR_MORTIS_TEMPLATE_ID = "p2-b7-39-vigor-mortis-v1"
VIGOR_MORTIS_OP = "p2_b7_39_vigor_mortis"
VIGOR_MORTIS_HANDLER_ID = "choice.p2_b7_39.vigor_mortis.v1"
VIGOR_MORTIS_CAPABILITY = (
    "spell.vigor_mortis.reanimate_creature_green_plus_one_counter"
)
VIGOR_MORTIS_EVENT = "p2.b7_39.vigor_mortis.resolved"
VIGOR_MORTIS_STATS_KEY = "p2_b7_39_vigor_mortis_records"

AGRUS_KOS_NAME = "Agrus Kos, Wojek Veteran"
AGRUS_KOS_TEMPLATE_ID = "p2-b7-39-agrus-kos-wojek-veteran-v1"
AGRUS_KOS_OP = "p2_b7_39_agrus_kos_attack_pump"
AGRUS_KOS_HANDLER_ID = "choice.p2_b7_39.agrus_kos.v1"
AGRUS_KOS_CAPABILITY = "trigger.attacks.agrus_kos_red_white_attacking_pump"
AGRUS_KOS_EVENT = "p2.b7_39.agrus_kos.resolved"
AGRUS_KOS_STATS_KEY = "p2_b7_39_agrus_kos_records"
AGRUS_KOS_RED_POWER_DELTA = 2
AGRUS_KOS_WHITE_TOUGHNESS_DELTA = 2

P2_B7_39_OPS: frozenset[str] = frozenset({VIGOR_MORTIS_OP, AGRUS_KOS_OP})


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


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping) and "colors" in annotations:
        raw_colors = annotations.get("colors")
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return frozenset(
                str(c).strip().upper()
                for c in raw_colors
                if isinstance(c, str) and str(c).strip()
            )
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                raw_colors = getattr(entry, "colors", None)
                if isinstance(raw_colors, (list, tuple, set, frozenset)):
                    return frozenset(
                        str(c).strip().upper()
                        for c in raw_colors
                        if isinstance(c, str) and str(c).strip()
                    )
            except Exception:
                pass
    return frozenset()


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "target_card_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "card_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "target_card_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _green_mana_in_counts(counts: Any) -> bool:
    if counts is None:
        return False
    if isinstance(counts, Mapping):
        for key in ("G", "g", "green"):
            val = counts.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                return True
        return False
    for attr in ("G", "g", "green"):
        val = getattr(counts, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return True
    to_dict = getattr(counts, "to_dict", None)
    if callable(to_dict):
        try:
            mapped = to_dict()
            if isinstance(mapped, Mapping):
                for key in ("G", "g", "green"):
                    val = mapped.get(key)
                    if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                        return True
        except Exception:
            pass
    return False


def _was_green_spent(effect: Mapping[str, Any], item: Any) -> bool:
    """Return True if {G} mana was spent to cast this Vigor Mortis spell."""
    for src in (effect, getattr(item, "context", None)):
        if not isinstance(src, Mapping):
            continue
        if "green_mana_spent" in src and isinstance(src["green_mana_spent"], bool):
            if src["green_mana_spent"]:
                return True
        if "green_spent" in src and isinstance(src["green_spent"], bool):
            if src["green_spent"]:
                return True
        colors = src.get("mana_colors_spent")
        if isinstance(colors, (list, tuple, set, frozenset)):
            if any(str(c).strip().upper() == "G" for c in colors):
                return True
        if _green_mana_in_counts(src.get("mana_spent_counts")):
            return True
        if _green_mana_in_counts(src.get("spent_mana")):
            return True

    item_colors = getattr(item, "mana_colors_spent", None)
    if isinstance(item_colors, (list, tuple, set, frozenset)):
        if any(str(c).strip().upper() == "G" for c in item_colors):
            return True
    if _green_mana_in_counts(getattr(item, "mana_spent_counts", None)):
        return True
    return False


def _legal_graveyard_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    graveyard = zones.get("graveyard") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is None:
            continue
        if str(getattr(card, "zone", "") or "") != "graveyard":
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _move_to_battlefield(sink: Any, card: Any, controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(oid, "battlefield", controller=controller)
        return
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(oid, "battlefield", controller=controller)
        return
    # Pure unit-test fake fallback
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner_seat = str(getattr(card, "owner", "") or controller)
    old_player = players.get(old_owner_seat)
    if old_player is not None:
        old_list = old_player.zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_player = players.get(controller)
    if dest_player is not None:
        bf = dest_player.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    card.zone = "battlefield"
    card.controller = controller
    card.entered_battlefield_turn_sequence = _current_turn_sequence(sink)


# ---------------------------------------------------------------------------
# Intent dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VigorMortisIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    green_spent: bool


@dataclass(frozen=True)
class AgrusKosAttackPumpIntent:
    controller: str
    source_ref: str
    source_object_id: str


P2_B7_39_INTENT_TYPES: tuple[type, ...] = (
    VigorMortisIntent,
    AgrusKosAttackPumpIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_vigor_mortis(
    sink: Any,
    intent: VigorMortisIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    target_oid = str(getattr(target, "object_id", "") or "") if target is not None else ""
    in_controller_gy = (
        target is not None
        and str(getattr(target, "zone", "") or "") == "graveyard"
        and (
            str(getattr(target, "owner", "") or "") == intent.controller
            or target_oid in (getattr(pstate, "zones", None) or {}).get("graveyard", ())
        )
        and _is_creature_card(sink, target)
    )
    if not in_controller_gy:
        details: dict[str, Any] = {
            "card_name": VIGOR_MORTIS_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "target_ref": intent.target_ref,
            "green_spent": intent.green_spent,
            "fizzled": True,
            "returned_object_id": None,
            "plus_one_counters_added": 0,
        }
        _ensure_stats_list(pstate, VIGOR_MORTIS_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            VIGOR_MORTIS_EVENT,
            f"{VIGOR_MORTIS_NAME}: target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    _move_to_battlefield(sink, target, intent.controller)

    counters_added = 0
    if intent.green_spent:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target.counters = counters
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counters_added = 1

    details = {
        "card_name": VIGOR_MORTIS_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "returned_object_id": target_oid,
        "green_spent": intent.green_spent,
        "fizzled": False,
        "plus_one_counters_added": counters_added,
        "turn_sequence": _current_turn_sequence(sink),
    }
    _ensure_stats_list(pstate, VIGOR_MORTIS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        VIGOR_MORTIS_EVENT,
        f"{VIGOR_MORTIS_NAME}: returned '{target_oid}' to battlefield"
        + (" with a +1/+1 counter" if counters_added else ""),
        details,
    )
    return intent.controller, details


def _execute_agrus_kos_attack_pump(
    sink: Any,
    intent: AgrusKosAttackPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    cards = getattr(state, "cards", None) or {}
    turn_seq = _current_turn_sequence(sink)
    affected: list[dict[str, Any]] = []

    for card in cards.values():
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if not _is_creature_card(sink, card):
            continue
        if not getattr(card, "attacking", None):
            continue

        colors = _card_colors(sink, card)
        power_delta = AGRUS_KOS_RED_POWER_DELTA if "R" in colors else 0
        toughness_delta = AGRUS_KOS_WHITE_TOUGHNESS_DELTA if "W" in colors else 0
        if power_delta == 0 and toughness_delta == 0:
            continue

        anns = getattr(card, "annotations", None)
        if not isinstance(anns, dict):
            anns = dict(anns) if isinstance(anns, Mapping) else {}
            card.annotations = anns

        if power_delta:
            anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
        if toughness_delta:
            anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta

        temp_mods = anns.get("temporary_modifiers")
        if not isinstance(temp_mods, list):
            temp_mods = []
            anns["temporary_modifiers"] = temp_mods
        temp_mods.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
                "duration": "until_end_of_turn",
                "source_tag": AGRUS_KOS_TEMPLATE_ID,
                "turn_sequence": turn_seq,
            }
        )
        affected.append(
            {
                "object_id": str(getattr(card, "object_id", "") or ""),
                "ref": str(getattr(card, "ref", "") or ""),
                "colors": sorted(colors),
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
            }
        )

    details: dict[str, Any] = {
        "card_name": AGRUS_KOS_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "affected_count": len(affected),
        "affected": affected,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(pstate, AGRUS_KOS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AGRUS_KOS_EVENT,
        f"{AGRUS_KOS_NAME}: pumped {len(affected)} attacking creature(s) until end of turn",
        details,
    )
    return intent.controller, details


def execute_p2_b7_39_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VigorMortisIntent):
        return _execute_vigor_mortis(sink, intent)
    if isinstance(intent, AgrusKosAttackPumpIntent):
        return _execute_agrus_kos_attack_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b7_39 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_39_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_39_OPS:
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
    if op == VIGOR_MORTIS_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
        bound["green_spent"] = _was_green_spent(raw_effect, item)
    return bound
