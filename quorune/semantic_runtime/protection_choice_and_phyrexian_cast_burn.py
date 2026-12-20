"""Semantic runtime handlers for:
- Apostle's Blessing: Target artifact or creature you control gains protection
  from artifacts or from the color of your choice until end of turn.
- Rage Extractor: Whenever you cast a spell with {H} (any Phyrexian mana
  symbol) in its mana cost, this artifact deals damage equal to that spell's
  mana value to any target.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

APOSTLES_BLESSING_NAME = "Apostle's Blessing"
APOSTLES_BLESSING_ORACLE_ID = "ea393815-0202-4edc-aa1e-6885fe9b20ab"
APOSTLES_BLESSING_TEMPLATE_ID = "apostles-blessing-protection-choice-eot-v1"
APOSTLES_BLESSING_OP = "apostles_blessing_protection_choice_eot"
APOSTLES_BLESSING_HANDLER_ID = "choice.apostles_blessing.protection_choice_eot.v1"
APOSTLES_BLESSING_CAPABILITY = (
    "spell.target_artifact_or_creature_protection_from_artifacts_or_chosen_color_eot"
)
APOSTLES_BLESSING_EVENT = "protection.apostles_blessing.resolved"
APOSTLES_BLESSING_FIZZLE_EVENT = "protection.apostles_blessing.fizzled"
APOSTLES_BLESSING_STATS_KEY = "apostles_blessing_grants"
APOSTLES_BLESSING_ANNOTATION_KIND = "protection_from_quality_eot"

PROTECTION_QUALITY_OPTIONS: tuple[str, ...] = (
    "artifacts",
    "white",
    "blue",
    "black",
    "red",
    "green",
)

_COLOR_NAME_TO_CODE: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}

_COLOR_CODE_TO_NAME: dict[str, str] = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}

RAGE_EXTRACTOR_NAME = "Rage Extractor"
RAGE_EXTRACTOR_ORACLE_ID = "e45f0a12-e1ca-432f-a208-9359dd18513d"
RAGE_EXTRACTOR_TEMPLATE_ID = "rage-extractor-phyrexian-cast-burn-v1"
RAGE_EXTRACTOR_OP = "rage_extractor_phyrexian_cast_burn"
RAGE_EXTRACTOR_HANDLER_ID = "choice.rage_extractor.phyrexian_cast_burn.v1"
RAGE_EXTRACTOR_CAPABILITY = "trigger.phyrexian_cast_mana_value_damage_any_target"
RAGE_EXTRACTOR_EVENT = "damage.rage_extractor.resolved"
RAGE_EXTRACTOR_FIZZLE_EVENT = "damage.rage_extractor.fizzled"
RAGE_EXTRACTOR_STATS_KEY = "rage_extractor_damage"
RAGE_EXTRACTOR_ANNOTATION_KIND = "phyrexian_cast_burn_damage"

_MANA_SYMBOL_RE = re.compile(r"\{([^{}]+)\}")

PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS: frozenset[str] = frozenset(
    {
        APOSTLES_BLESSING_OP,
        RAGE_EXTRACTOR_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ApostlesBlessingProtectionIntent:
    """Resolution intent for Apostle's Blessing: grants protection from
    artifacts or a chosen color until end of turn to a targeted artifact or
    creature you control (CR 702.16, CR 702.16d, CR 704.5n, CR 608.2b).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    quality: str = ""
    target_legal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class RageExtractorDamageIntent:
    """Resolution intent for Rage Extractor's triggered ability: deals damage
    equal to the triggering Phyrexian-cost spell's mana value to any target
    (CR 107.4f, CR 202.3, CR 603.2, CR 120.3, CR 608.2b).
    """

    controller: str
    source_ref: str
    spell_ref: str = ""
    spell_mana_cost: str = ""
    damage_amount: int = 0
    target_ref: str = ""
    target_kind: str = ""
    target_legal: bool = False
    turn_sequence: int | None = None


PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES: tuple[type[Any], ...] = (
    ApostlesBlessingProtectionIntent,
    RageExtractorDamageIntent,
)


# ---------------------------------------------------------------------------
# Phyrexian mana helpers (CR 107.4f, CR 202.3, 2011-06-01 rulings)
# ---------------------------------------------------------------------------


def has_phyrexian_mana_symbol(mana_cost: str) -> bool:
    """Return True if *mana_cost* contains any Phyrexian mana symbol such as
    ``{W/P}``, ``{U/P}``, ``{B/P}``, ``{R/P}``, ``{G/P}``, ``{C/P}``,
    ``{G/W/P}``, ``{2/W/P}``, or the generic Oracle token ``{H}``.
    """
    if not mana_cost:
        return False
    for match in _MANA_SYMBOL_RE.finditer(mana_cost):
        token = match.group(1).strip().upper()
        if token == "H":
            return True
        parts = [p.strip() for p in token.split("/") if p.strip()]
        if "P" in parts:
            return True
    return False


def phyrexian_mana_value(mana_cost: str, *, x_value: int = 0) -> int:
    """Compute the mana value of a mana cost string, counting every Phyrexian
    mana symbol (e.g. ``{W/P}``, ``{R/P}``, ``{G/W/P}``) as 1 (CR 107.4f,
    CR 202.3, 2011-06-01 ruling).
    """
    if not mana_cost:
        return 0
    total = 0
    safe_x = max(0, int(x_value)) if isinstance(x_value, int) and not isinstance(x_value, bool) else 0
    for match in _MANA_SYMBOL_RE.finditer(mana_cost):
        token = match.group(1).strip().upper()
        if not token:
            continue
        if token == "X":
            total += safe_x
        elif token.isdigit():
            total += int(token)
        elif "/" in token:
            parts = [p.strip() for p in token.split("/") if p.strip()]
            if "P" in parts:
                # Two-brid Phyrexian like {2/W/P} is not standard, but generic
                # hybrid digits take the max numeric part; standard {C/P} is 1.
                nums = [int(p) for p in parts if p.isdigit()]
                total += max(nums) if nums else 1
            else:
                nums = [int(p) for p in parts if p.isdigit()]
                total += max(nums) if nums else 1
        else:
            total += 1
    return total


def mana_cost_colors(mana_cost: str) -> tuple[str, ...]:
    """Return canonical WUBRG color codes present in *mana_cost*, including
    colors inside Phyrexian mana symbols regardless of how paid (2011-06-01
    ruling).
    """
    if not mana_cost:
        return ()
    found: set[str] = set()
    for match in _MANA_SYMBOL_RE.finditer(mana_cost):
        token = match.group(1).strip().upper()
        for part in token.split("/"):
            p = part.strip()
            if p in _COLOR_CODE_TO_NAME:
                found.add(p)
    return tuple(code for code in ("W", "U", "B", "R", "G") if code in found)


def can_pay_phyrexian_life(life_total: int, *, symbol_count: int = 1) -> bool:
    """Return True if a player with *life_total* can pay 2 life per Phyrexian
    mana symbol (2011-06-01 ruling: at 1 life or less, you cannot pay 2 life).
    """
    count = max(0, int(symbol_count))
    return int(life_total) >= 2 * count


# ---------------------------------------------------------------------------
# Internal card/state helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _card_object_id(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _card_by_ref_or_id(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    card = _card_by_ref(host_or_query, ref)
    if card is not None:
        return card
    for candidate in _iter_state_cards(host_or_query):
        if _card_ref(candidate) == ref or _card_object_id(candidate) == ref:
            return candidate
    return None


def _effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                return data
        except Exception:
            pass
    return {}


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    data = _effective_data(host_or_query, card)
    tl = data.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    tl = _card_type_line(host_or_query, card)
    if tl:
        return str(tl)
    return str(getattr(card, "type_line", "") or "")


def _effective_mana_cost(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    data = _effective_data(host_or_query, card)
    mc = data.get("mana_cost")
    if isinstance(mc, str) and mc.strip():
        return mc
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str) and mc.strip():
        return mc
    db = getattr(host_or_query, "card_db", None)
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if db is not None and name and hasattr(db, "lookup"):
        try:
            rec = db.lookup(name)
            if rec is not None:
                rmc = getattr(rec, "mana_cost", None)
                if isinstance(rmc, str):
                    return rmc
        except Exception:
            pass
    return ""


def _effective_mana_value(host_or_query: Any, card: Any, *, x_value: int = 0) -> int:
    if card is None:
        return 0
    mc = _effective_mana_cost(host_or_query, card)
    if mc:
        return phyrexian_mana_value(mc, x_value=x_value)
    data = _effective_data(host_or_query, card)
    for key in ("mana_value", "cmc"):
        val = data.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    return 0


def _effective_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    if card is None:
        return ()
    found: set[str] = set()
    data = _effective_data(host_or_query, card)
    raw_colors = data.get("colors")
    if isinstance(raw_colors, (list, tuple, set, frozenset)):
        for c in raw_colors:
            s = str(c).strip().upper()
            if s in _COLOR_CODE_TO_NAME:
                found.add(s)
            elif s.lower() in _COLOR_NAME_TO_CODE:
                found.add(_COLOR_NAME_TO_CODE[s.lower()])
    card_colors = getattr(card, "colors", ()) or ()
    for c in card_colors:
        s = str(c).strip().upper()
        if s in _COLOR_CODE_TO_NAME:
            found.add(s)
        elif s.lower() in _COLOR_NAME_TO_CODE:
            found.add(_COLOR_NAME_TO_CODE[s.lower()])
    for code in mana_cost_colors(_effective_mana_cost(host_or_query, card)):
        found.add(code)
    return tuple(code for code in ("W", "U", "B", "R", "G") if code in found)


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _card_types(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _effective_type_line(host_or_query, card)
    types, subtypes, supertypes = type_parts(tl)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _current_turn_sequence(host_or_query: Any, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return None


def _player_state(host_or_query: Any, seat: str) -> Any:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _record_stats(sink: Any, seat: str, key: str, entry: dict[str, Any]) -> None:
    pstate = _player_state(sink, seat)
    if pstate is None:
        return
    bucket = _ensure_stats_list(pstate, key)
    bucket.append(dict(entry))


def _append_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = _resolve_state(sink)
    if state is None:
        return
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        anns.append(dict(entry))


def _active_seats(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(s) for s in active)
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    turn_order = getattr(state, "turn_order", None)
    if turn_order:
        return tuple(str(s) for s in turn_order)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys())
    return ()


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_target_ref(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_ref", "target", "target_player"):
        val = effect.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, Mapping):
            ref = val.get("ref") or val.get("object_id") or val.get("seat")
            if ref:
                return str(ref).strip()
    targets = getattr(item, "targets", ()) or ()
    for target in targets:
        if isinstance(target, str) and target.strip():
            return target.strip()
        if isinstance(target, Mapping):
            ref = target.get("ref") or target.get("object_id") or target.get("seat")
            if ref:
                return str(ref).strip()
        ref = getattr(target, "ref", None) or getattr(target, "object_id", None)
        if ref:
            return str(ref).strip()
    return ""


# ---------------------------------------------------------------------------
# Apostle's Blessing helpers
# ---------------------------------------------------------------------------


def is_apostles_blessing_target_legal(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> bool:
    """Return True if *target_ref* is a phased-in artifact or creature on the
    battlefield controlled by *controller*.
    """
    if not controller or not target_ref:
        return False
    card = _card_by_ref_or_id(host_or_query, target_ref)
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    if _card_controller(card) != controller:
        return False
    types, _, _ = _card_types(host_or_query, card)
    return "artifact" in types or "creature" in types


def _source_matches_quality(host_or_query: Any, source_card: Any, quality: str) -> bool:
    q = str(quality or "").strip().lower()
    if q == "artifacts":
        types, _, _ = _card_types(host_or_query, source_card)
        return "artifact" in types
    code = _COLOR_NAME_TO_CODE.get(q)
    if code:
        return code in _effective_colors(host_or_query, source_card)
    return False


def _unattach_illegal_attachments(
    sink: Any,
    target_card: Any,
    quality: str,
) -> tuple[str, ...]:
    """Unattach any Equipment/Aura attached to *target_card* that matches the
    granted protection *quality* (CR 702.16c, CR 702.16d, CR 704.5m, CR 704.5n,
    2011-06-01 ruling on Apostle's Blessing).
    """
    target_ids = {
        t
        for t in (_card_ref(target_card), _card_object_id(target_card))
        if t
    }
    if not target_ids:
        return ()
    unattached: list[str] = []
    for candidate in _iter_state_cards(sink):
        if getattr(candidate, "zone", None) != "battlefield":
            continue
        if _is_phased_out(candidate):
            continue
        attached_to = str(getattr(candidate, "attached_to", "") or "")
        if not attached_to or attached_to not in target_ids:
            continue
        types, subtypes, _ = _card_types(sink, candidate)
        is_equipment = "equipment" in subtypes
        is_aura = "aura" in subtypes
        if not (is_equipment or is_aura):
            continue
        if _source_matches_quality(sink, candidate, quality):
            candidate.attached_to = None
            unattached.append(_card_ref(candidate) or _card_object_id(candidate))
    return tuple(unattached)


def permanent_has_protection_from_source(
    host_or_query: Any,
    target_card: Any,
    source_card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if *target_card* currently has an Apostle's Blessing
    protection grant matching *source_card*.
    """
    state = _resolve_state(host_or_query)
    if state is None or target_card is None or source_card is None:
        return False
    target_ids = {
        t
        for t in (_card_ref(target_card), _card_object_id(target_card))
        if t
    }
    if not target_ids:
        return False
    current_turn = _current_turn_sequence(host_or_query, turn_sequence)
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        return False
    for ann in anns:
        if not isinstance(ann, Mapping):
            continue
        if ann.get("kind") != APOSTLES_BLESSING_ANNOTATION_KIND:
            continue
        if str(ann.get("target_ref") or "") not in target_ids:
            continue
        ann_turn = ann.get("turn_sequence")
        if current_turn is not None and isinstance(ann_turn, int) and ann_turn != current_turn:
            continue
        if _source_matches_quality(host_or_query, source_card, str(ann.get("quality") or "")):
            return True
    return False


# ---------------------------------------------------------------------------
# Rage Extractor helpers
# ---------------------------------------------------------------------------


def should_trigger_rage_extractor(
    host_or_query: Any,
    *,
    controller: str,
    caster: str,
    spell_card: Any = None,
    mana_cost: str = "",
) -> bool:
    """Return True if casting *spell_card* (or a spell with *mana_cost*) by
    *caster* triggers a Rage Extractor controlled by *controller*.
    Checks for ANY Phyrexian mana symbol regardless of color or payment method
    (2011-06-01 ruling).
    """
    if not controller or controller != caster:
        return False
    cost = mana_cost or _effective_mana_cost(host_or_query, spell_card)
    return has_phyrexian_mana_symbol(cost)


def spell_mana_value_for_rage_extractor(
    host_or_query: Any,
    spell_card: Any = None,
    *,
    mana_cost: str = "",
    x_value: int = 0,
    explicit_mana_value: Any = None,
) -> int:
    """Compute the damage amount for Rage Extractor equal to the triggering
    spell's mana value (counting each Phyrexian mana symbol as 1).
    """
    if isinstance(explicit_mana_value, (int, float)) and not isinstance(explicit_mana_value, bool):
        return max(0, int(explicit_mana_value))
    if mana_cost:
        return phyrexian_mana_value(mana_cost, x_value=x_value)
    return max(0, _effective_mana_value(host_or_query, spell_card, x_value=x_value))


def classify_any_target(host_or_query: Any, target_ref: str) -> str:
    """Return ``'player'``, ``'permanent'``, or ``''`` if *target_ref* is not
    a legal damage target (any player, creature, planeswalker, or battle).
    """
    if not target_ref:
        return ""
    seats = _active_seats(host_or_query)
    if target_ref in seats or _player_state(host_or_query, target_ref) is not None:
        return "player"
    card = _card_by_ref_or_id(host_or_query, target_ref)
    if card is None:
        return ""
    if getattr(card, "zone", None) != "battlefield":
        return ""
    if _is_phased_out(card):
        return ""
    types, _, _ = _card_types(host_or_query, card)
    if types & {"creature", "planeswalker", "battle"}:
        return "permanent"
    return ""


def legal_any_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return deterministic ordered legal targets for 'any target' damage."""
    refs: list[str] = list(_active_seats(host_or_query))
    for card in _iter_state_cards(host_or_query):
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _is_phased_out(card):
            continue
        types, _, _ = _card_types(host_or_query, card)
        if types & {"creature", "planeswalker", "battle"}:
            ref = _card_ref(card)
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def _apply_damage_to_player(pstate: Any, amount: int) -> None:
    if amount <= 0 or pstate is None:
        return
    if hasattr(pstate, "life"):
        pstate.life = int(getattr(pstate, "life", 0)) - amount


def _apply_damage_to_permanent(sink: Any, card: Any, amount: int) -> dict[str, int]:
    """Apply noncombat damage to a creature, planeswalker, and/or battle."""
    results: dict[str, int] = {}
    if amount <= 0 or card is None:
        return results
    types, _, _ = _card_types(sink, card)
    if "creature" in types and hasattr(card, "marked_damage"):
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        results["marked_damage"] = int(card.marked_damage)
    if "planeswalker" in types:
        if hasattr(card, "loyalty") and isinstance(getattr(card, "loyalty", None), int):
            card.loyalty = max(0, int(card.loyalty) - amount)
            results["loyalty"] = int(card.loyalty)
        elif hasattr(card, "counters") and isinstance(card.counters, dict):
            cur = int(card.counters.get("loyalty", 0) or 0)
            card.counters["loyalty"] = max(0, cur - amount)
            results["loyalty"] = int(card.counters["loyalty"])
    if "battle" in types:
        if hasattr(card, "defense") and isinstance(getattr(card, "defense", None), int):
            card.defense = max(0, int(card.defense) - amount)
            results["defense"] = int(card.defense)
        elif hasattr(card, "counters") and isinstance(card.counters, dict):
            cur = int(card.counters.get("defense", 0) or 0)
            card.counters["defense"] = max(0, cur - amount)
            results["defense"] = int(card.counters["defense"])
    return results


# ---------------------------------------------------------------------------
# Binding
# ---------------------------------------------------------------------------


def bind_protection_choice_and_phyrexian_cast_burn_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack effect dictionaries for Apostle's Blessing and Rage Extractor."""
    op = raw_effect.get("op")
    if op not in PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))
    bound: dict[str, Any] = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    bound["turn_sequence"] = turn_seq

    target_ref = _extract_target_ref(item, raw_effect)
    if target_ref and not bound.get("target_ref"):
        bound["target_ref"] = target_ref

    if op == RAGE_EXTRACTOR_OP:
        ctx = getattr(item, "context", None)
        if not isinstance(ctx, Mapping):
            ctx = {}
        spell_ref = str(raw_effect.get("spell_ref") or ctx.get("spell_ref") or "")
        spell_card = _card_by_ref_or_id(host, spell_ref) if spell_ref else None
        mana_cost = str(
            raw_effect.get("spell_mana_cost")
            or ctx.get("spell_mana_cost")
            or _effective_mana_cost(host, spell_card)
            or ""
        )
        x_val = _optional_int(raw_effect.get("x_value", ctx.get("x_value"))) or 0
        explicit_mv = raw_effect.get("damage_amount", ctx.get("spell_mana_value"))
        amount = spell_mana_value_for_rage_extractor(
            host,
            spell_card,
            mana_cost=mana_cost,
            x_value=x_val,
            explicit_mana_value=explicit_mv,
        )
        bound["spell_ref"] = spell_ref
        bound["spell_mana_cost"] = mana_cost
        bound["damage_amount"] = amount
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_protection_choice_and_phyrexian_cast_burn_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Execute an intent produced by this module's choice handlers."""
    if isinstance(intent, ApostlesBlessingProtectionIntent):
        return _execute_apostles_blessing(sink, intent)
    if isinstance(intent, RageExtractorDamageIntent):
        return _execute_rage_extractor(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for protection_choice_and_phyrexian_cast_burn: {type(intent).__name__}"
    )


def _execute_apostles_blessing(
    sink: Any,
    intent: ApostlesBlessingProtectionIntent,
) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    if not intent.target_legal or not is_apostles_blessing_target_legal(
        sink, intent.controller, intent.target_ref
    ):
        details = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "reason": "illegal_target",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.controller,
            APOSTLES_BLESSING_FIZZLE_EVENT,
            f"{APOSTLES_BLESSING_NAME} fizzled (target no longer legal).",
            details,
        )
        return {"resolved": False, "fizzled": True, **details}

    quality = str(intent.quality or "").strip().lower()
    if quality not in PROTECTION_QUALITY_OPTIONS:
        raise SemanticNodeError(
            f"{APOSTLES_BLESSING_NAME} received invalid protection quality: {quality!r}"
        )

    target_card = _card_by_ref_or_id(sink, intent.target_ref)
    unattached_refs = _unattach_illegal_attachments(sink, target_card, quality)

    record: dict[str, Any] = {
        "kind": APOSTLES_BLESSING_ANNOTATION_KIND,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "quality": quality,
        "until": "end_of_turn",
        "unattached_refs": list(unattached_refs),
        "turn_sequence": turn_seq,
    }
    _append_annotation(sink, record)
    _record_stats(sink, intent.controller, APOSTLES_BLESSING_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        APOSTLES_BLESSING_EVENT,
        f"{APOSTLES_BLESSING_NAME} granted protection from {quality} until end of turn.",
        record,
    )
    return {"resolved": True, "fizzled": False, **record}


def _execute_rage_extractor(
    sink: Any,
    intent: RageExtractorDamageIntent,
) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    target_kind = intent.target_kind or classify_any_target(sink, intent.target_ref)
    if not intent.target_legal or not target_kind:
        details = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "spell_ref": intent.spell_ref,
            "target_ref": intent.target_ref,
            "damage_amount": intent.damage_amount,
            "reason": "illegal_target",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.controller,
            RAGE_EXTRACTOR_FIZZLE_EVENT,
            f"{RAGE_EXTRACTOR_NAME} trigger fizzled (target no longer legal).",
            details,
        )
        return {"resolved": False, "fizzled": True, **details}

    amount = max(0, int(intent.damage_amount))
    damage_results: dict[str, int] = {}
    if target_kind == "player":
        pstate = _player_state(sink, intent.target_ref)
        _apply_damage_to_player(pstate, amount)
        if pstate is not None and hasattr(pstate, "life"):
            damage_results["life"] = int(pstate.life)
    else:
        target_card = _card_by_ref_or_id(sink, intent.target_ref)
        damage_results = _apply_damage_to_permanent(sink, target_card, amount)

    record: dict[str, Any] = {
        "kind": RAGE_EXTRACTOR_ANNOTATION_KIND,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "spell_mana_cost": intent.spell_mana_cost,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "damage_amount": amount,
        "damage_results": damage_results,
        "turn_sequence": turn_seq,
    }
    _append_annotation(sink, record)
    _record_stats(sink, intent.controller, RAGE_EXTRACTOR_STATS_KEY, record)
    _log_event(
        sink,
        intent.controller,
        RAGE_EXTRACTOR_EVENT,
        f"{RAGE_EXTRACTOR_NAME} dealt {amount} damage to {intent.target_ref}.",
        record,
    )
    return {"resolved": True, "fizzled": False, **record}


__all__ = [
    "APOSTLES_BLESSING_ANNOTATION_KIND",
    "APOSTLES_BLESSING_CAPABILITY",
    "APOSTLES_BLESSING_EVENT",
    "APOSTLES_BLESSING_FIZZLE_EVENT",
    "APOSTLES_BLESSING_HANDLER_ID",
    "APOSTLES_BLESSING_NAME",
    "APOSTLES_BLESSING_OP",
    "APOSTLES_BLESSING_ORACLE_ID",
    "APOSTLES_BLESSING_STATS_KEY",
    "APOSTLES_BLESSING_TEMPLATE_ID",
    "PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES",
    "PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS",
    "PROTECTION_QUALITY_OPTIONS",
    "RAGE_EXTRACTOR_ANNOTATION_KIND",
    "RAGE_EXTRACTOR_CAPABILITY",
    "RAGE_EXTRACTOR_EVENT",
    "RAGE_EXTRACTOR_FIZZLE_EVENT",
    "RAGE_EXTRACTOR_HANDLER_ID",
    "RAGE_EXTRACTOR_NAME",
    "RAGE_EXTRACTOR_OP",
    "RAGE_EXTRACTOR_ORACLE_ID",
    "RAGE_EXTRACTOR_STATS_KEY",
    "RAGE_EXTRACTOR_TEMPLATE_ID",
    "ApostlesBlessingProtectionIntent",
    "RageExtractorDamageIntent",
    "bind_protection_choice_and_phyrexian_cast_burn_effect",
    "can_pay_phyrexian_life",
    "classify_any_target",
    "execute_protection_choice_and_phyrexian_cast_burn_intent",
    "has_phyrexian_mana_symbol",
    "is_apostles_blessing_target_legal",
    "legal_any_target_refs",
    "mana_cost_colors",
    "permanent_has_protection_from_source",
    "phyrexian_mana_value",
    "should_trigger_rage_extractor",
    "spell_mana_value_for_rage_extractor",
]
