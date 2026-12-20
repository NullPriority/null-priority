"""Semantic runtime handlers for Coral Fighters (unblocked attack trigger: look at
top card of defending player's library, may put it on the bottom) and Hex
Parasite ({X}{B/P}: remove up to X counters from target permanent; gets +1/+0
until end of turn for each counter actually removed).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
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

CORAL_FIGHTERS_NAME = "Coral Fighters"
CORAL_FIGHTERS_ORACLE_ID = "8a397a64-542f-43fb-bf54-27ac651e1819"
CORAL_FIGHTERS_TEMPLATE_ID = "coral-fighters-unblocked-top-library-peek-v1"
CORAL_FIGHTERS_OP = "coral_fighters_unblocked_top_library_peek"
CORAL_FIGHTERS_HANDLER_ID = "choice.unblocked_top_library_peek.coral_fighters.v1"
CORAL_FIGHTERS_CAPABILITY = "trigger.unblocked_look_top_defending_library_may_bottom"
CORAL_FIGHTERS_EVENT = "unblocked_top_library_peek.coral_fighters.resolved"
CORAL_FIGHTERS_STATS_KEY = "coral_fighters_records"

HEX_PARASITE_NAME = "Hex Parasite"
HEX_PARASITE_ORACLE_ID = "c180f21b-f553-4839-80c7-a3ce2fae9b5a"
HEX_PARASITE_TEMPLATE_ID = "hex-parasite-counter-strip-pump-v1"
HEX_PARASITE_OP = "hex_parasite_counter_strip_pump"
HEX_PARASITE_HANDLER_ID = "choice.counter_strip_pump.hex_parasite.v1"
HEX_PARASITE_CAPABILITY = "activated.phyrexian_x_remove_counters_pump_eot"
HEX_PARASITE_EVENT = "counter_strip_pump.hex_parasite.resolved"
HEX_PARASITE_STATS_KEY = "hex_parasite_records"
HEX_PARASITE_BONUS_KEY = "hex_parasite_power_bonus_eot"
HEX_PARASITE_PHYREXIAN_LIFE_COST = 2

UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS: frozenset[str] = frozenset(
    {
        CORAL_FIGHTERS_OP,
        HEX_PARASITE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CoralFightersIntent:
    """Intent for Coral Fighters' unblocked attack trigger.

    Look at the top card of defending player's library; optionally put that card
    on the bottom of that player's library.
    """

    controller: str
    source_ref: str
    defending_player: str = ""
    top_card_ref: str = ""
    put_on_bottom: bool = False
    library_empty: bool = False
    entered_attacking: bool = False


@dataclass(frozen=True)
class HexParasiteIntent:
    """Intent for Hex Parasite's activated ability.

    ``{X}{B/P}``: Remove up to X counters from target permanent. For each counter
    actually removed this way, Hex Parasite gets +1/+0 until end of turn.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    x_value: int = 0
    counter_removals: tuple[tuple[str, int], ...] = ()
    phyrexian_mode: str = "mana"
    pay_phyrexian_cost: bool = False
    target_illegal: bool = False
    turn_sequence: int | None = None


UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_INTENT_TYPES: tuple[type[Any], ...] = (
    CoralFightersIntent,
    HexParasiteIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, state, and turn helpers
# ---------------------------------------------------------------------------


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    tl = _card_type_line(host_or_query, card)
    if tl:
        return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _effective_type_line(host_or_query, card)
    if tl:
        types, subtypes, supertypes = type_parts(tl)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None) or {}
    return players.get(seat)


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    pstate = _player_state(host_or_query, seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    return True


def _library_list_for(host_or_query: Any, seat: str) -> list[str] | None:
    pstate = _player_state(host_or_query, seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        lib = zones.get("library")
        if isinstance(lib, list):
            return lib
        if lib is None:
            zones["library"] = []
            return zones["library"]
    return None


def _ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def _resolve_card_obj(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    card = _card_by_ref(host_or_query, ref)
    if card is not None:
        return card
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        if ref in cards:
            return cards[ref]
        for c in cards.values():
            if str(getattr(c, "object_id", "") or "") == ref or str(getattr(c, "ref", "") or "") == ref:
                return c
    return None


def _card_ref_or_id(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _iter_battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    iterable = cards.values() if isinstance(cards, Mapping) else (cards or ())
    return [c for c in iterable if str(getattr(c, "zone", "") or "") == "battlefield"]


# ---------------------------------------------------------------------------
# Coral Fighters helpers
# ---------------------------------------------------------------------------


def coral_fighters_triggers_on_unblocked(
    *,
    is_attacking: bool,
    blockers_declared_for_source: Sequence[str] | int = 0,
    entered_attacking: bool = False,
) -> bool:
    """Return True iff Coral Fighters triggers in declare blockers step.

    Per Ruling 2013-04-15, an 'attacks and isn't blocked' ability triggers in
    the declare blockers step after blockers are declared if (1) the creature is
    attacking and (2) no creatures are declared to block it — even if it entered
    the battlefield attacking rather than being declared as an attacker.
    """
    del entered_attacking  # Both declared attackers and put-into-play attackers qualify.
    if not is_attacking:
        return False
    if isinstance(blockers_declared_for_source, int):
        return blockers_declared_for_source == 0
    return len(tuple(blockers_declared_for_source)) == 0


def top_library_card_ref(host_or_query: Any, seat: str) -> str:
    """Return the ref/object_id of the top card (index 0) of ``seat``'s library."""
    lib = _library_list_for(host_or_query, seat)
    if not lib:
        return ""
    raw = str(lib[0] or "")
    card = _resolve_card_obj(host_or_query, raw)
    if card is not None:
        return _card_ref_or_id(card)
    return raw


# ---------------------------------------------------------------------------
# Hex Parasite helpers
# ---------------------------------------------------------------------------


def permanent_counters_map(host_or_query: Any, target_ref: str) -> dict[str, int]:
    """Return a clean ``{counter_type: positive_count}`` dict for a permanent."""
    card = _resolve_card_obj(host_or_query, target_ref)
    if card is None:
        return {}
    raw = getattr(card, "counters", None)
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, int] = {}
    for k, v in raw.items():
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            out[str(k)] = v
    return out


def is_legal_hex_parasite_target(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> bool:
    """Return True iff ``target_ref`` is a targetable permanent on the battlefield."""
    card = _resolve_card_obj(host_or_query, target_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud")):
            return False
        if bool(ann.get("hexproof")) and _card_controller(card) != controller:
            return False
    return True


def legal_hex_parasite_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all legal target permanents for Hex Parasite."""
    out: list[str] = []
    for card in _iter_battlefield_cards(host_or_query):
        ref = _card_ref_or_id(card)
        if ref and is_legal_hex_parasite_target(host_or_query, controller, ref):
            out.append(ref)
    return tuple(sorted(out))


def validate_counter_removals(
    available: Mapping[str, int],
    removals: Mapping[str, int],
    x_value: int,
) -> dict[str, int]:
    """Validate and normalize a counter-removal selection against ``x_value``
    and currently available counters on the target permanent.
    """
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        raise SemanticNodeError(f"{HEX_PARASITE_NAME}: X must be a non-negative integer, got {x_value!r}")
    normalized: dict[str, int] = {}
    total = 0
    for ctype, count in removals.items():
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise SemanticNodeError(
                f"{HEX_PARASITE_NAME}: invalid removal count {count!r} for counter {ctype!r}"
            )
        if count == 0:
            continue
        avail = int(available.get(str(ctype), 0))
        if count > avail:
            raise SemanticNodeError(
                f"{HEX_PARASITE_NAME}: cannot remove {count} {ctype!r} counter(s); only {avail} available"
            )
        normalized[str(ctype)] = count
        total += count
    if total > x_value:
        raise SemanticNodeError(
            f"{HEX_PARASITE_NAME}: cannot remove {total} counter(s) when X={x_value}"
        )
    return normalized


def hex_parasite_power_bonus_for_turn(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    turn_sequence: int | None = None,
) -> int:
    """Return the accumulated until-end-of-turn power bonus for ``source_ref``."""
    pstate = _player_state(host_or_query, controller)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    by_turn = stats.get(HEX_PARASITE_BONUS_KEY)
    if not isinstance(by_turn, Mapping):
        return 0
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    bucket = by_turn.get(turn_key)
    if not isinstance(bucket, Mapping):
        return 0
    val = bucket.get(source_ref, 0)
    return int(val) if isinstance(val, int) and not isinstance(val, bool) else 0


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_coral_fighters(
    sink: Any,
    intent: CoralFightersIntent,
) -> tuple[str, dict[str, Any]]:
    ctrl_state = _player_state(sink, intent.controller)
    defending = intent.defending_player
    moved_to_bottom = False
    looked_at = False
    actual_top_ref = ""

    if not intent.library_empty and _player_in_game(sink, defending):
        lib = _library_list_for(sink, defending)
        if lib:
            looked_at = True
            target_id = intent.top_card_ref
            match_idx = -1
            for idx, entry in enumerate(lib):
                entry_s = str(entry or "")
                if entry_s == target_id:
                    match_idx = idx
                    break
                card_obj = _resolve_card_obj(sink, entry_s)
                if card_obj is not None and _card_ref_or_id(card_obj) == target_id:
                    match_idx = idx
                    break
            if match_idx == -1:
                match_idx = 0
            actual_entry = lib[match_idx]
            card_obj = _resolve_card_obj(sink, str(actual_entry))
            actual_top_ref = _card_ref_or_id(card_obj) if card_obj is not None else str(actual_entry)
            if intent.put_on_bottom and len(lib) >= 1:
                lib.pop(match_idx)
                lib.append(actual_entry)
                moved_to_bottom = True

    # Public details omit card identity/ref to preserve hidden information.
    public_details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "defending_player": defending,
        "looked_at": looked_at,
        "put_on_bottom": moved_to_bottom,
        "library_empty": intent.library_empty or not looked_at,
        "entered_attacking": intent.entered_attacking,
    }
    if ctrl_state is not None:
        private_record = dict(public_details)
        if looked_at:
            private_record["looked_at_card_ref"] = actual_top_ref
        _ensure_stats_list(ctrl_state, CORAL_FIGHTERS_STATS_KEY).append(private_record)

    summary = (
        f"{CORAL_FIGHTERS_NAME}: library empty"
        if not looked_at
        else (
            f"{CORAL_FIGHTERS_NAME}: looked at top card of {defending}'s library "
            f"and put it on the bottom"
            if moved_to_bottom
            else f"{CORAL_FIGHTERS_NAME}: looked at top card of {defending}'s library "
            f"and left it on top"
        )
    )
    _log_event(sink, intent.controller, CORAL_FIGHTERS_EVENT, summary, public_details)
    return intent.controller, public_details


def _execute_hex_parasite(
    sink: Any,
    intent: HexParasiteIntent,
) -> tuple[str, dict[str, Any]]:
    ctrl_state = _player_state(sink, intent.controller)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    if intent.pay_phyrexian_cost and intent.phyrexian_mode == "life" and ctrl_state is not None:
        current_life = int(getattr(ctrl_state, "life", 0))
        if current_life < HEX_PARASITE_PHYREXIAN_LIFE_COST:
            raise SemanticNodeError(
                f"{HEX_PARASITE_NAME}: cannot pay {HEX_PARASITE_PHYREXIAN_LIFE_COST} life for {{B/P}} "
                f"(life is {current_life})"
            )
        ctrl_state.life = current_life - HEX_PARASITE_PHYREXIAN_LIFE_COST

    removed_by_type: dict[str, int] = {}
    removed_total = 0
    target_illegal = intent.target_illegal or not is_legal_hex_parasite_target(
        sink, intent.controller, intent.target_ref
    )

    if not target_illegal:
        target_card = _resolve_card_obj(sink, intent.target_ref)
        if target_card is not None:
            available = permanent_counters_map(sink, intent.target_ref)
            req_map = dict(intent.counter_removals)
            validated = validate_counter_removals(available, req_map, intent.x_value)
            if validated:
                existing = dict(getattr(target_card, "counters", None) or {})
                for ctype, qty in validated.items():
                    new_val = int(existing.get(ctype, 0)) - qty
                    if new_val > 0:
                        existing[ctype] = new_val
                    else:
                        existing.pop(ctype, None)
                    removed_by_type[ctype] = qty
                    removed_total += qty
                target_card.counters = existing

    new_bonus_total = 0
    if removed_total > 0 and ctrl_state is not None:
        by_turn = _ensure_stats_dict(ctrl_state, HEX_PARASITE_BONUS_KEY)
        turn_key = str(turn_seq)
        bucket = dict(by_turn.get(turn_key) or {})
        new_bonus_total = int(bucket.get(intent.source_ref, 0)) + removed_total
        bucket[intent.source_ref] = new_bonus_total
        by_turn[turn_key] = bucket

        source_card = _resolve_card_obj(sink, intent.source_ref)
        if source_card is not None:
            ann = getattr(source_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                source_card.annotations = ann
            ann["hex_parasite_power_bonus_eot"] = new_bonus_total
            ann["hex_parasite_power_bonus_turn"] = turn_seq

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "x_value": intent.x_value,
        "phyrexian_mode": intent.phyrexian_mode,
        "removed_counters": removed_by_type,
        "removed_total": removed_total,
        "power_bonus_granted": removed_total,
        "power_bonus_total_eot": new_bonus_total,
        "target_illegal": target_illegal,
        "turn_sequence": turn_seq,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, HEX_PARASITE_STATS_KEY).append(dict(details))

    summary = (
        f"{HEX_PARASITE_NAME}: target became illegal; no counters removed"
        if target_illegal
        else (
            f"{HEX_PARASITE_NAME}: X={intent.x_value}, removed {removed_total} counter(s) "
            f"from {intent.target_ref}; +{removed_total}/+0 until end of turn"
        )
    )
    _log_event(sink, intent.controller, HEX_PARASITE_EVENT, summary, details)
    return intent.controller, details


def execute_unblocked_top_library_peek_and_counter_strip_pump_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CoralFightersIntent):
        return _execute_coral_fighters(sink, intent)
    if isinstance(intent, HexParasiteIntent):
        return _execute_hex_parasite(sink, intent)
    raise TypeError(
        "Unsupported unblocked_top_library_peek_and_counter_strip_pump intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_unblocked_top_library_peek_and_counter_strip_pump_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == CORAL_FIGHTERS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "defending_player",
                "put_on_bottom",
                "entered_attacking",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "defending_player" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["defending_player"] = str(item_targets[0])
    elif op == HEX_PARASITE_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_ref",
                "x_value",
                "counter_removals",
                "phyrexian_mode",
                "pay_phyrexian_cost",
                "target_illegal",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "CORAL_FIGHTERS_CAPABILITY",
    "CORAL_FIGHTERS_EVENT",
    "CORAL_FIGHTERS_HANDLER_ID",
    "CORAL_FIGHTERS_NAME",
    "CORAL_FIGHTERS_OP",
    "CORAL_FIGHTERS_ORACLE_ID",
    "CORAL_FIGHTERS_STATS_KEY",
    "CORAL_FIGHTERS_TEMPLATE_ID",
    "CoralFightersIntent",
    "HEX_PARASITE_BONUS_KEY",
    "HEX_PARASITE_CAPABILITY",
    "HEX_PARASITE_EVENT",
    "HEX_PARASITE_HANDLER_ID",
    "HEX_PARASITE_NAME",
    "HEX_PARASITE_OP",
    "HEX_PARASITE_ORACLE_ID",
    "HEX_PARASITE_PHYREXIAN_LIFE_COST",
    "HEX_PARASITE_STATS_KEY",
    "HEX_PARASITE_TEMPLATE_ID",
    "HexParasiteIntent",
    "UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_INTENT_TYPES",
    "UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS",
    "bind_unblocked_top_library_peek_and_counter_strip_pump_effect",
    "coral_fighters_triggers_on_unblocked",
    "execute_unblocked_top_library_peek_and_counter_strip_pump_intent",
    "hex_parasite_power_bonus_for_turn",
    "is_legal_hex_parasite_target",
    "legal_hex_parasite_targets",
    "permanent_counters_map",
    "top_library_card_ref",
    "validate_counter_removals",
)
