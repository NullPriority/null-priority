"""Semantic runtime handlers for target-creature power-plus-toughness life gain
(Predator's Rapport) and turn-long monocolored blocking lock (Awe for the Guilds).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_annotations_list_bd992ab6 as _ensure_state_annotations,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
    from .semantic_runtime_helpers_01 import (
        shared_card_record_for_371592cf,
        shared_resolve_state_87928090,
    )
    from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f

    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                base = val
        except Exception:
            base = None
    if base is None:
        raw = getattr(card, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str) and raw.lstrip("-").isdigit():
            base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = shared_card_record_for_371592cf(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = shared_resolve_state_87928090(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = shared_current_turn_sequence_d6fcaa9f(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from .semantic_runtime_helpers_05 import shared_iter_card_refs_for_seat_sorted
from ..characteristic_evaluation import type_parts

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PREDATORS_RAPPORT_NAME = "Predator's Rapport"
PREDATORS_RAPPORT_ORACLE_ID = "7121b877-d262-4627-acd8-a159f8a779b1"
PREDATORS_RAPPORT_TEMPLATE_ID = "predators-rapport-gain-life-power-plus-toughness-v1"
PREDATORS_RAPPORT_OP = "predators_rapport_gain_life_power_plus_toughness"
PREDATORS_RAPPORT_HANDLER_ID = "choice.power_toughness_lifegain.predators_rapport.v1"
PREDATORS_RAPPORT_CAPABILITY = "spell.gain_life.target_creature_power_plus_toughness"
PREDATORS_RAPPORT_EVENT = "power_toughness_lifegain.predators_rapport.resolved"
PREDATORS_RAPPORT_STATS_KEY = "predators_rapport_records"

AWE_FOR_THE_GUILDS_NAME = "Awe for the Guilds"
AWE_FOR_THE_GUILDS_ORACLE_ID = "cb50ec2e-cb27-4ee5-a7de-64ab93619cea"
AWE_FOR_THE_GUILDS_TEMPLATE_ID = "awe-for-the-guilds-monocolored-cant-block-this-turn-v1"
AWE_FOR_THE_GUILDS_OP = "awe_for_the_guilds_monocolored_cant_block_this_turn"
AWE_FOR_THE_GUILDS_HANDLER_ID = "choice.monocolor_block_lock.awe_for_the_guilds.v1"
AWE_FOR_THE_GUILDS_CAPABILITY = "spell.cant_block.monocolored_creatures_this_turn"
AWE_FOR_THE_GUILDS_EVENT = "monocolor_block_lock.awe_for_the_guilds.resolved"
AWE_FOR_THE_GUILDS_STATS_KEY = "awe_for_the_guilds_records"
AWE_FOR_THE_GUILDS_RESTRICTION_KIND = "monocolored_cant_block_this_turn"

POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS: frozenset[str] = frozenset(
    {
        PREDATORS_RAPPORT_OP,
        AWE_FOR_THE_GUILDS_OP,
    }
)

_MTG_COLOR_MAP: dict[str, str] = {
    "w": "W",
    "white": "W",
    "u": "U",
    "blue": "U",
    "b": "B",
    "black": "B",
    "r": "R",
    "red": "R",
    "g": "G",
    "green": "G",
}

# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PredatorsRapportIntent:
    """Intent for Predator's Rapport: gain life equal to target controlled
    creature's power plus its toughness as evaluated at resolution.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = False


@dataclass(frozen=True)
class AweForTheGuildsIntent:
    """Intent for Awe for the Guilds: monocolored creatures can't block for
    the rest of the turn (evaluated dynamically when blockers are declared).
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None


POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_INTENT_TYPES: tuple[type[Any], ...] = (
    PredatorsRapportIntent,
    AweForTheGuildsIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, color, and turn helpers
# ---------------------------------------------------------------------------


from .semantic_runtime_helpers_01 import shared_state_cards_list_tuple as _iter_state_cards


def _card_types_normalized(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        rec = _card_record_for(host_or_query, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    ann = getattr(card, "annotations", None)
    if not tl and isinstance(ann, Mapping):
        tl = str(ann.get("type_line") or "")
    if tl:
        return frozenset(str(t).casefold() for t in type_parts(tl)[0] if str(t))
    if isinstance(ann, Mapping):
        return frozenset(str(t).casefold() for t in (ann.get("types") or ()) if str(t))
    return frozenset()


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return "creature" in _card_types_normalized(host_or_query, card)


def is_controlled_creature_on_battlefield(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    if not controller or not is_creature_on_battlefield(host_or_query, card):
        return False
    return _card_controller(card) == controller


def legal_controlled_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    return shared_iter_card_refs_for_seat_sorted(
        host_or_query,
        controller,
        iter_state_cards_fn=_iter_state_cards,
        predicate_fn=is_controlled_creature_on_battlefield,
    )


from .semantic_runtime_helpers_01 import shared_current_turn_sequence_with_default as current_turn_sequence


def _normalize_colors(raw: Any) -> frozenset[str]:
    if not raw:
        return frozenset()
    if isinstance(raw, str):
        raw = [ch for ch in raw]
    out: set[str] = set()
    for item in raw:
        key = str(item or "").strip().casefold()
        mapped = _MTG_COLOR_MAP.get(key)
        if mapped:
            out.add(mapped)
    return frozenset(out)


def _colors_from_mana_cost(mana_cost: str) -> frozenset[str]:
    out: set[str] = set()
    in_symbol = False
    buf: list[str] = []
    for ch in mana_cost:
        if ch == "{":
            in_symbol = True
            buf = []
        elif ch == "}":
            in_symbol = False
            sym = "".join(buf)
            for part in sym.split("/"):
                mapped = _MTG_COLOR_MAP.get(part.strip().casefold())
                if mapped:
                    out.add(mapped)
        elif in_symbol:
            buf.append(ch)
    return frozenset(out)


def effective_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return the normalized effective color set ({W, U, B, R, G}) for ``card``."""
    if card is None:
        return frozenset()
    colors: set[str] | None = None
    oid = str(getattr(card, "object_id", "") or "")
    eff_fn = getattr(host_or_query, "effective_colors", None)
    if callable(eff_fn) and oid:
        try:
            raw = eff_fn(oid)
            if raw is not None:
                colors = set(_normalize_colors(raw))
        except Exception:
            colors = None

    if colors is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and "colors" in ann and ann["colors"] is not None:
            colors = set(_normalize_colors(ann["colors"]))

    if colors is None:
        raw_card_colors = getattr(card, "colors", None)
        if raw_card_colors is not None:
            colors = set(_normalize_colors(raw_card_colors))

    if colors is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if rec_colors is not None:
                colors = set(_normalize_colors(rec_colors))
            else:
                mc = str(getattr(rec, "mana_cost", "") or "")
                if mc:
                    colors = set(_colors_from_mana_cost(mc))

    if colors is None:
        colors = set()

    # Apply active end-of-turn color-setting/adding annotations on state.
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if "set_colors" in entry and entry["set_colors"] is not None:
                colors = set(_normalize_colors(entry["set_colors"]))
            if "add_colors" in entry and entry["add_colors"] is not None:
                colors.update(_normalize_colors(entry["add_colors"]))

    return frozenset(colors)


def is_monocolored_creature(host_or_query: Any, card: Any) -> bool:
    """True iff ``card`` is a creature on the battlefield with exactly one color.
    Colorless (0 colors) and multicolored (2+ colors) creatures return False.
    """
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    return len(effective_colors(host_or_query, card)) == 1


def is_monocolor_block_lock_active(
    host_or_query: Any,
    turn_sequence: int | None = None,
) -> bool:
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    cur_turn = current_turn_sequence(host_or_query, turn_sequence)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("kind") != AWE_FOR_THE_GUILDS_RESTRICTION_KIND:
                continue
            if entry.get("turn_sequence") == cur_turn:
                return True
    return False


def can_block_under_monocolor_lock(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    """Dynamic legality check for blocking under Awe for the Guilds.
    Re-evaluates the creature's current colors at block-declaration time so
    newly entered monocolored creatures can't block, while creatures that became
    multicolored or colorless can block.
    """
    if card is None:
        return False
    if not is_monocolor_block_lock_active(host_or_query, turn_sequence=turn_sequence):
        return True
    return not is_monocolored_creature(host_or_query, card)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_predators_rapport(
    sink: Any,
    intent: PredatorsRapportIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target_ref = str(intent.target_ref or "")
    had_target = bool(intent.had_target or target_ref)
    target_card = _card_by_ref(sink, target_ref) if target_ref else None
    legal_at_resolution = (
        target_card is not None
        and is_controlled_creature_on_battlefield(sink, target_card, intent.controller)
    )

    fizzled = bool(had_target and not legal_at_resolution)
    power: int | None = None
    toughness: int | None = None
    raw_total = 0
    life_gained = 0

    if not fizzled and target_card is not None:
        # Ruling (2013-01-24): use the creature's power and toughness when
        # Predator's Rapport resolves to determine how much life you gain.
        power = _effective_int_stat(sink, target_card, "power")
        toughness = _effective_int_stat(sink, target_card, "toughness")
        raw_total = int(power) + int(toughness)
        # CR 107.1b / 119.4b: you can't gain a negative amount of life.
        life_gained = max(0, raw_total)
        players = getattr(state, "players", None) or {}
        ctrl_state = players.get(intent.controller)
        if ctrl_state is not None and hasattr(ctrl_state, "life") and life_gained > 0:
            ctrl_state.life = int(ctrl_state.life) + life_gained

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": target_ref,
        "had_target": had_target,
        "fizzled": fizzled,
        "power_at_resolution": power,
        "toughness_at_resolution": toughness,
        "raw_total": raw_total,
        "life_gained": life_gained,
    }
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, PREDATORS_RAPPORT_STATS_KEY).append(dict(details))
    reason = "fizzled_illegal_target" if fizzled else f"gained_{life_gained}_life"
    _log_event(
        sink,
        intent.controller,
        PREDATORS_RAPPORT_EVENT,
        f"{PREDATORS_RAPPORT_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_awe_for_the_guilds(
    sink: Any,
    intent: AweForTheGuildsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = current_turn_sequence(sink, intent.turn_sequence)

    if state is not None:
        annotations = _ensure_state_annotations(state)
        annotations.append(
            {
                "kind": AWE_FOR_THE_GUILDS_RESTRICTION_KIND,
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "turn_sequence": turn_seq,
                "expires": "end_of_turn",
            }
        )

    affected_preview = sorted(
        str(getattr(c, "ref", "") or "")
        for c in _iter_state_cards(sink)
        if str(getattr(c, "ref", "") or "") and is_monocolored_creature(sink, c)
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": turn_seq,
        "restriction_kind": AWE_FOR_THE_GUILDS_RESTRICTION_KIND,
        "expires": "end_of_turn",
        "dynamic_evaluation": True,
        "monocolored_on_battlefield_at_resolution": affected_preview,
    }
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, AWE_FOR_THE_GUILDS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        AWE_FOR_THE_GUILDS_EVENT,
        f"{AWE_FOR_THE_GUILDS_NAME}: monocolored creatures can't block this turn (turn {turn_seq})",
        details,
    )
    return intent.controller, details


def execute_power_toughness_lifegain_and_monocolor_block_lock_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PredatorsRapportIntent):
        return _execute_predators_rapport(sink, intent)
    if isinstance(intent, AweForTheGuildsIntent):
        return _execute_awe_for_the_guilds(sink, intent)
    raise TypeError(
        f"Unsupported power_toughness_lifegain_and_monocolor_block_lock intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_power_toughness_lifegain_and_monocolor_block_lock_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)

    item_ctx = getattr(item, "context", None)
    if op == PREDATORS_RAPPORT_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "target_refs", "had_target"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound and "target_refs" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == AWE_FOR_THE_GUILDS_OP:
        if isinstance(item_ctx, Mapping) and "turn_sequence" not in bound and "turn_sequence" in item_ctx:
            bound["turn_sequence"] = item_ctx["turn_sequence"]
    return bound


__all__: Sequence[str] = (
    "AWE_FOR_THE_GUILDS_CAPABILITY",
    "AWE_FOR_THE_GUILDS_EVENT",
    "AWE_FOR_THE_GUILDS_HANDLER_ID",
    "AWE_FOR_THE_GUILDS_NAME",
    "AWE_FOR_THE_GUILDS_OP",
    "AWE_FOR_THE_GUILDS_ORACLE_ID",
    "AWE_FOR_THE_GUILDS_RESTRICTION_KIND",
    "AWE_FOR_THE_GUILDS_STATS_KEY",
    "AWE_FOR_THE_GUILDS_TEMPLATE_ID",
    "AweForTheGuildsIntent",
    "POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_INTENT_TYPES",
    "POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS",
    "PREDATORS_RAPPORT_CAPABILITY",
    "PREDATORS_RAPPORT_EVENT",
    "PREDATORS_RAPPORT_HANDLER_ID",
    "PREDATORS_RAPPORT_NAME",
    "PREDATORS_RAPPORT_OP",
    "PREDATORS_RAPPORT_ORACLE_ID",
    "PREDATORS_RAPPORT_STATS_KEY",
    "PREDATORS_RAPPORT_TEMPLATE_ID",
    "PredatorsRapportIntent",
    "bind_power_toughness_lifegain_and_monocolor_block_lock_effect",
    "can_block_under_monocolor_lock",
    "current_turn_sequence",
    "effective_colors",
    "execute_power_toughness_lifegain_and_monocolor_block_lock_intent",
    "is_controlled_creature_on_battlefield",
    "is_creature_on_battlefield",
    "is_monocolor_block_lock_active",
    "is_monocolored_creature",
    "legal_controlled_creature_refs",
)
