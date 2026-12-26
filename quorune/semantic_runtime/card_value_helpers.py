"""Leaf helpers for card values, mana parsing, temporary P/T mods, library/seed/seat queries."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import re
from typing import Any

from .state_access import resolve_state
from .state_mutators import ensure_card_annotations_dict

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def card_colors_with_mana_fallback(
    host_or_query: Any,
    card: Any,
    *,
    lookup_card_record_fn: Callable[[Any, Any], Any],
) -> tuple[str, ...]:
    """Return normalized uppercase color letters (W/U/B/R/G) for ``card``."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = lookup_card_record_fn(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def effective_card_data_with_mana(host_or_query: Any, card: Any) -> dict[str, Any]:
    """Return effective card characteristics dict including ``mana_cost`` and ``mana_value``."""
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return dict(data)
    card_db = getattr(host_or_query, "card_db", None)
    name = str(getattr(card, "printed_name", "") or "")
    if card_db is not None and name:
        try:
            rec = card_db.lookup(name)
        except Exception:
            rec = None
        if rec is not None:
            return {
                "name": rec.name,
                "type_line": rec.type_line or "",
                "power": rec.power,
                "toughness": rec.toughness,
                "mana_cost": rec.mana_cost or "",
                "mana_value": rec.mana_value,
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "mana_cost": str(getattr(card, "mana_cost", "") or ""),
        "mana_value": getattr(card, "mana_value", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def parse_mana_value_from_cost(mana_cost: str) -> int:
    """Compute mana value by summing brace-delimited symbols in ``mana_cost``."""
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def apply_temp_pt_mod(
    card: Any,
    power_delta: int,
    toughness_delta: int,
    source_tag: str,
    turn_seq: int,
) -> dict[str, Any]:
    """Append an until-end-of-turn layer 7c P/T modifier entry to ``card.annotations``."""
    anns = ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": source_tag,
        "turn_sequence": turn_seq,
    }
    mods.append(entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + int(power_delta)
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + int(toughness_delta)
    return entry


def top_library_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    """Return refs for up to ``count`` cards from the top of ``controller``'s library."""
    if count <= 0:
        return ()
    state = resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def game_seed_host_or_state(host: Any) -> Any:
    """Return game seed from ``host.config``, ``host.state.config``, or ``host.state.seed``."""
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0


def game_seed_from_state_config(host_or_query: Any) -> int:
    """Return integer game seed from resolved ``state.config.seed``, defaulting to ``0``."""
    state = resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return int(seed) if isinstance(seed, int) and not isinstance(seed, bool) else 0


def graveyard_to_battlefield_zone_move_intent(
    intent: Any,
    card: Any,
    *,
    zone_move_cls: type[Any],
    entry_counter_cls: type[Any],
) -> Any:
    """Build a zone-move intent returning ``card`` from graveyard to battlefield with an entry counter."""
    return zone_move_cls(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            entry_counter_cls(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )


def is_targetable_by_combat_keywords(host: Any, card: Any, actor: str) -> bool:
    """Return whether ``card`` is targetable by ``actor`` considering shroud and hexproof keywords."""
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def numeric_power_from_effective_data(
    host_or_query: Any,
    card: Any,
    *,
    effective_card_data_fn: Callable[[Any, Any], Mapping[str, Any]],
) -> int:
    """Return numeric power for ``card`` using ``_numeric_stat`` or effective data plus counters."""
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, "power"))
    data = effective_card_data_fn(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def is_active_player_in_game(host_or_query: Any, seat: str) -> bool:
    """Return whether ``seat`` is in game, not eliminated, and in ``active_seats`` if provided."""
    state = getattr(host_or_query, "state", host_or_query)
    if state is None or not seat:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None and seat not in {str(s) for s in active_seats}:
        return False
    return True


__all__ = [
    "apply_temp_pt_mod",
    "card_colors_with_mana_fallback",
    "effective_card_data_with_mana",
    "game_seed_from_state_config",
    "game_seed_host_or_state",
    "graveyard_to_battlefield_zone_move_intent",
    "is_active_player_in_game",
    "is_targetable_by_combat_keywords",
    "numeric_power_from_effective_data",
    "parse_mana_value_from_cost",
    "top_library_refs",
]
