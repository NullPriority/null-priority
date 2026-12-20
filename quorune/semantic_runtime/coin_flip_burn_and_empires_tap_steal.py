"""Semantic runtime handlers for Goblin Bangchuckers (tap: flip a coin; win ->
2 damage to any target, lose -> 2 damage to itself) and Crown of Empires
({3}, {T}: tap target creature; instead gain control of that creature if you
control artifacts named Scepter of Empires and Throne of Empires).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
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

GOBLIN_BANGCHUCKERS_NAME = "Goblin Bangchuckers"
GOBLIN_BANGCHUCKERS_ORACLE_ID = "f2561cc9-3840-4bd7-ad8b-a85d35e47f71"
GOBLIN_BANGCHUCKERS_TEMPLATE_ID = "goblin-bangchuckers-coin-flip-burn-v1"
GOBLIN_BANGCHUCKERS_OP = "goblin_bangchuckers_coin_flip_burn"
GOBLIN_BANGCHUCKERS_HANDLER_ID = "choice.coin_flip_burn.goblin_bangchuckers.v1"
GOBLIN_BANGCHUCKERS_CAPABILITY = "activated.coin_flip_burn_any_target_or_self"
GOBLIN_BANGCHUCKERS_EVENT = "coin_flip_burn.goblin_bangchuckers.resolved"
GOBLIN_BANGCHUCKERS_STATS_KEY = "goblin_bangchuckers_records"
GOBLIN_BANGCHUCKERS_DAMAGE = 2

CROWN_OF_EMPIRES_NAME = "Crown of Empires"
CROWN_OF_EMPIRES_ORACLE_ID = "b1298ce8-b318-4d5b-83f2-e274726dfca5"
CROWN_OF_EMPIRES_TEMPLATE_ID = "crown-of-empires-tap-or-steal-v1"
CROWN_OF_EMPIRES_OP = "crown_of_empires_tap_or_steal"
CROWN_OF_EMPIRES_HANDLER_ID = "choice.empires_tap_steal.crown_of_empires.v1"
CROWN_OF_EMPIRES_CAPABILITY = (
    "activated.tap_creature_or_gain_control_with_named_artifacts"
)
CROWN_OF_EMPIRES_EVENT = "empires_tap_steal.crown_of_empires.resolved"
CROWN_OF_EMPIRES_STATS_KEY = "crown_of_empires_records"
SCEPTER_OF_EMPIRES_NAME = "Scepter of Empires"
THRONE_OF_EMPIRES_NAME = "Throne of Empires"

COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS: frozenset[str] = frozenset(
    {
        GOBLIN_BANGCHUCKERS_OP,
        CROWN_OF_EMPIRES_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GoblinBangchuckersIntent:
    """Intent for Goblin Bangchuckers' activated ability.

    ``{T}: Flip a coin. If you win the flip, this creature deals 2 damage to
    any target. If you lose the flip, this creature deals 2 damage to itself.``
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_player: str = ""
    coin_call: str = "heads"
    coin_won: bool | None = None
    instruction_key: str = ""
    target_illegal: bool = False
    damage: int = GOBLIN_BANGCHUCKERS_DAMAGE


@dataclass(frozen=True)
class CrownOfEmpiresIntent:
    """Intent for Crown of Empires' activated ability.

    ``{3}, {T}: Tap target creature. Gain control of that creature instead if
    you control artifacts named Scepter of Empires and Throne of Empires.``
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_illegal: bool = False
    stack_ref: str = ""


COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_INTENT_TYPES: tuple[type[Any], ...] = (
    GoblinBangchuckersIntent,
    CrownOfEmpiresIntent,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _effective_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    eff_fn = getattr(card, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn()
            tl = getattr(eff, "type_line", "") if eff is not None else ""
            if tl:
                return type_parts(str(tl))
        except Exception:
            pass
    eff_host_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_host_fn):
        try:
            eff = eff_host_fn(card)
            tl = getattr(eff, "type_line", "") if eff is not None else ""
            if tl:
                return type_parts(str(tl))
        except Exception:
            pass
    tl = _card_type_line(host, card)
    return type_parts(str(tl or ""))


def _effective_card_name(host: Any, card: Any) -> str:
    eff_fn = getattr(card, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn()
            name = getattr(eff, "name", "") if eff is not None else ""
            if name:
                return str(name)
        except Exception:
            pass
    eff_host_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_host_fn):
        try:
            eff = eff_host_fn(card)
            name = getattr(eff, "name", "") if eff is not None else ""
            if name:
                return str(name)
        except Exception:
            pass
    rec = _card_record_for(host, card)
    if rec is not None:
        name = getattr(rec, "name", "")
        if name:
            return str(name)
    return str(getattr(card, "name", "") or getattr(card, "printed_name", "") or "")


def _is_on_battlefield(card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", "") != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    return True


def _battlefield_cards(state: Any) -> list[Any]:
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return [c for c in cards.values() if _is_on_battlefield(c)]
    return []


def _player_state(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _active_seats(host: Any, state: Any) -> tuple[str, ...]:
    seats = getattr(host, "active_seats", None)
    if seats:
        return tuple(str(s) for s in seats)
    players = getattr(state, "players", None)
    eliminated = set(getattr(state, "eliminated_players", ()) or ())
    if isinstance(players, Mapping):
        return tuple(str(s) for s in players.keys() if s not in eliminated)
    return ()


def _seed_for_sink(sink: Any, state: Any) -> Any:
    for obj in (state, sink):
        if obj is None:
            continue
        for attr in ("rng_seed", "seed"):
            val = getattr(obj, attr, None)
            if val is not None:
                return val
        cfg = getattr(obj, "config", None)
        if cfg is not None:
            val = getattr(cfg, "seed", None)
            if val is not None:
                return val
    return 0


def _is_creature(host: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _, _ = _effective_type_parts(host, card)
    return "creature" in types


def _is_any_target_permanent(host: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _, _ = _effective_type_parts(host, card)
    return bool(types & {"creature", "planeswalker", "battle"})


def _is_legal_player_target(host: Any, state: Any, seat: str) -> bool:
    if not seat:
        return False
    eliminated = set(getattr(state, "eliminated_players", ()) or ())
    if seat in eliminated:
        return False
    return _player_state(state, seat) is not None


def _controls_artifact_named(host: Any, state: Any, controller: str, name: str) -> bool:
    """Return True iff controller controls a phased-in artifact permanent with ``name``."""
    target_folded = name.strip().casefold()
    for card in _battlefield_cards(state):
        if _card_controller(card) != controller:
            continue
        if _effective_card_name(host, card).strip().casefold() != target_folded:
            continue
        types, _, _ = _effective_type_parts(host, card)
        if "artifact" in types:
            return True
    return False


def controls_empires_artifacts(host: Any, controller: str) -> tuple[bool, bool, bool]:
    """Return ``(has_scepter, has_throne, has_both)`` checked live at resolution."""
    state = _resolve_state(host)
    has_scepter = _controls_artifact_named(host, state, controller, SCEPTER_OF_EMPIRES_NAME)
    has_throne = _controls_artifact_named(host, state, controller, THRONE_OF_EMPIRES_NAME)
    return has_scepter, has_throne, (has_scepter and has_throne)


def _normalize_player_ref(raw: str) -> str:
    val = str(raw or "").strip()
    if val.startswith("player:"):
        return val[len("player:"):]
    return val


def _apply_damage_to_permanent(card: Any, amount: int) -> dict[str, Any]:
    types_raw = str(getattr(card, "type_line", "") or "")
    if not types_raw:
        eff_fn = getattr(card, "_effective_card_data", None)
        if callable(eff_fn):
            try:
                eff = eff_fn()
                types_raw = str(getattr(eff, "type_line", "") or "") if eff is not None else ""
            except Exception:
                types_raw = ""
    types, _, _ = type_parts(types_raw)
    if "creature" in types or not (types & {"planeswalker", "battle"}):
        before = int(getattr(card, "marked_damage", 0) or 0)
        card.marked_damage = before + amount
        return {"kind": "marked_damage", "before": before, "after": card.marked_damage}
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            before = int(counters.get("loyalty", 0) or 0)
            after = max(0, before - amount)
            counters["loyalty"] = after
            return {"kind": "loyalty_loss", "before": before, "after": after}
    if "battle" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            before = int(counters.get("defense", 0) or 0)
            after = max(0, before - amount)
            counters["defense"] = after
            return {"kind": "defense_loss", "before": before, "after": after}
    before = int(getattr(card, "marked_damage", 0) or 0)
    card.marked_damage = before + amount
    return {"kind": "marked_damage", "before": before, "after": card.marked_damage}


def _apply_gain_control(
    sink: Any,
    state: Any,
    card: Any,
    new_controller: str,
    *,
    stack_ref: str,
) -> None:
    previous_controller = _card_controller(card)
    if previous_controller == new_controller:
        return
    # Use canonical layer-two control owner when available on a real host.
    if (
        hasattr(sink, "_next_ref")
        and hasattr(sink, "_next_zone_timestamp")
        and hasattr(sink, "_resolve_object")
        and hasattr(sink, "_require_seat")
        and hasattr(state, "continuous_effects")
        and hasattr(state, "control_history_version")
    ):
        from ..continuous_effect_model import ContinuousEffectDuration
        from ..continuous_effect_state import ResolutionEffectSource
        from ..control_effects import gain_control_of_refs

        card_ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
        gain_control_of_refs(
            sink,
            actor=new_controller,
            object_refs=(card_ref,),
            controller=new_controller,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            source=ResolutionEffectSource(
                stack_ref=stack_ref or f"crown-of-empires:{card_ref}"
            ),
            reason="Crown of Empires: gain control of target creature",
        )
        return
    card.controller = new_controller


# ---------------------------------------------------------------------------
# Public legal-target helpers (shared by choice handlers and tests)
# ---------------------------------------------------------------------------


def legal_bangchuckers_targets(host: Any) -> list[str]:
    """Return legal targets for Goblin Bangchuckers (battlefield creatures,
    planeswalkers, battles, and active players as ``player:<seat>``).
    """
    state = _resolve_state(host)
    refs: list[str] = []
    for card in _battlefield_cards(state):
        if _is_any_target_permanent(host, card):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
            if ref:
                refs.append(ref)
    for seat in _active_seats(host, state):
        if _is_legal_player_target(host, state, seat):
            refs.append(f"player:{seat}")
    return refs


def legal_crown_targets(host: Any) -> list[str]:
    """Return legal creature targets on the battlefield for Crown of Empires."""
    state = _resolve_state(host)
    refs: list[str] = []
    for card in _battlefield_cards(state):
        if _is_creature(host, card):
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
            if ref:
                refs.append(ref)
    return refs


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------


def _execute_goblin_bangchuckers(sink: Any, intent: GoblinBangchuckersIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    pstate = _player_state(state, intent.controller)
    records = _ensure_stats_list(pstate, GOBLIN_BANGCHUCKERS_STATS_KEY) if pstate is not None else []

    raw_player = _normalize_player_ref(intent.target_player)
    target_is_player = bool(raw_player) or str(intent.target_ref or "").startswith("player:")
    if target_is_player and not raw_player:
        raw_player = _normalize_player_ref(intent.target_ref)

    # Ruling (2011-09-22): If the target is illegal when the ability tries to
    # resolve, it won't resolve and none of its effects happen (no coin flip,
    # no damage).
    if intent.target_illegal:
        rec = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "target_player": raw_player,
            "resolved": False,
            "reason": "illegal_target",
            "coin_flipped": False,
            "damage_dealt": 0,
        }
        records.append(rec)
        _log_event(
            sink,
            intent.controller,
            GOBLIN_BANGCHUCKERS_EVENT,
            "Goblin Bangchuckers ability fizzled due to illegal target (no coin flip).",
            rec,
        )
        return rec

    target_card = None
    if target_is_player:
        if not _is_legal_player_target(sink, state, raw_player):
            rec = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_ref": intent.target_ref,
                "target_player": raw_player,
                "resolved": False,
                "reason": "illegal_target",
                "coin_flipped": False,
                "damage_dealt": 0,
            }
            records.append(rec)
            _log_event(
                sink,
                intent.controller,
                GOBLIN_BANGCHUCKERS_EVENT,
                "Goblin Bangchuckers ability fizzled: player target is illegal.",
                rec,
            )
            return rec
    else:
        target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
        if target_card is None or not _is_any_target_permanent(sink, target_card):
            rec = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_ref": intent.target_ref,
                "target_player": "",
                "resolved": False,
                "reason": "illegal_target",
                "coin_flipped": False,
                "damage_dealt": 0,
            }
            records.append(rec)
            _log_event(
                sink,
                intent.controller,
                GOBLIN_BANGCHUCKERS_EVENT,
                "Goblin Bangchuckers ability fizzled: permanent target is illegal.",
                rec,
            )
            return rec

    # Resolve the coin flip NOW (at resolution, never on activation).
    if isinstance(intent.coin_won, bool):
        won = intent.coin_won
    else:
        key = intent.instruction_key or f"{GOBLIN_BANGCHUCKERS_TEMPLATE_ID}:{intent.source_ref}:{len(records)}"
        won = flip_fixed_coin(
            seed=_seed_for_sink(sink, state),
            instruction_key=key,
            seat=intent.controller,
        )

    damage_amount = int(intent.damage)
    if won:
        if target_is_player:
            target_ps = _player_state(state, raw_player)
            before_life = int(getattr(target_ps, "life", 20))
            target_ps.life = before_life - damage_amount
            damage_detail = {"kind": "player_life", "before": before_life, "after": target_ps.life}
            recipient = f"player:{raw_player}"
        else:
            damage_detail = _apply_damage_to_permanent(target_card, damage_amount)
            recipient = intent.target_ref
        rec = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "target_player": raw_player if target_is_player else "",
            "resolved": True,
            "coin_flipped": True,
            "coin_call": intent.coin_call,
            "coin_won": True,
            "damage_recipient": recipient,
            "damage_dealt": damage_amount,
            "damage_detail": damage_detail,
            "source_missing": False,
        }
        records.append(rec)
        _log_event(
            sink,
            intent.controller,
            GOBLIN_BANGCHUCKERS_EVENT,
            f"Won coin flip: Goblin Bangchuckers dealt {damage_amount} damage to {recipient}.",
            rec,
        )
        return rec

    # Lost the flip: Goblin Bangchuckers deals 2 damage to itself.
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if source_card is not None and _is_on_battlefield(source_card):
        damage_detail = _apply_damage_to_permanent(source_card, damage_amount)
        dealt = damage_amount
        source_missing = False
    else:
        damage_detail = {"kind": "source_left_battlefield"}
        dealt = 0
        source_missing = True
    rec = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_player": raw_player if target_is_player else "",
        "resolved": True,
        "coin_flipped": True,
        "coin_call": intent.coin_call,
        "coin_won": False,
        "damage_recipient": intent.source_ref,
        "damage_dealt": dealt,
        "damage_detail": damage_detail,
        "source_missing": source_missing,
    }
    records.append(rec)
    _log_event(
        sink,
        intent.controller,
        GOBLIN_BANGCHUCKERS_EVENT,
        f"Lost coin flip: Goblin Bangchuckers dealt {dealt} damage to itself.",
        rec,
    )
    return rec


def _execute_crown_of_empires(sink: Any, intent: CrownOfEmpiresIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    pstate = _player_state(state, intent.controller)
    records = _ensure_stats_list(pstate, CROWN_OF_EMPIRES_STATS_KEY) if pstate is not None else []

    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    if intent.target_illegal or target_card is None or not _is_creature(sink, target_card):
        rec = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "resolved": False,
            "reason": "illegal_target",
            "action": "none",
            "tapped_target": False,
            "gained_control": False,
        }
        records.append(rec)
        _log_event(
            sink,
            intent.controller,
            CROWN_OF_EMPIRES_EVENT,
            "Crown of Empires ability fizzled: target is not a legal creature.",
            rec,
        )
        return rec

    # Rulings (2011-09-22):
    # - Check whether you control artifacts named Scepter of Empires and Throne
    #   of Empires AT RESOLUTION.
    # - If any of the named cards stops being an artifact, it won't count.
    # - If you control both artifacts, do NOT tap the creature; gain control instead.
    has_scepter, has_throne, has_both = controls_empires_artifacts(sink, intent.controller)
    previous_controller = _card_controller(target_card)
    was_tapped = bool(getattr(target_card, "tapped", False))

    if has_both:
        _apply_gain_control(
            sink,
            state,
            target_card,
            intent.controller,
            stack_ref=intent.stack_ref,
        )
        rec = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "resolved": True,
            "has_scepter_artifact": True,
            "has_throne_artifact": True,
            "action": "gain_control",
            "tapped_target": False,
            "was_tapped": was_tapped,
            "target_tapped_after": bool(getattr(target_card, "tapped", False)),
            "gained_control": True,
            "previous_controller": previous_controller,
            "new_controller": intent.controller,
        }
        records.append(rec)
        _log_event(
            sink,
            intent.controller,
            CROWN_OF_EMPIRES_EVENT,
            f"Crown of Empires gained control of {intent.target_ref} without tapping it.",
            rec,
        )
        return rec

    target_card.tapped = True
    rec = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "resolved": True,
        "has_scepter_artifact": has_scepter,
        "has_throne_artifact": has_throne,
        "action": "tap",
        "tapped_target": True,
        "was_tapped": was_tapped,
        "target_tapped_after": True,
        "gained_control": False,
        "previous_controller": previous_controller,
        "new_controller": previous_controller,
    }
    records.append(rec)
    _log_event(
        sink,
        intent.controller,
        CROWN_OF_EMPIRES_EVENT,
        f"Crown of Empires tapped {intent.target_ref}.",
        rec,
    )
    return rec


def execute_coin_flip_burn_and_empires_tap_steal_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, GoblinBangchuckersIntent):
        return _execute_goblin_bangchuckers(sink, intent)
    if isinstance(intent, CrownOfEmpiresIntent):
        return _execute_crown_of_empires(sink, intent)
    raise SemanticNodeError(
        f"Unsupported coin_flip_burn_and_empires_tap_steal intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_coin_flip_burn_and_empires_tap_steal_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS:
        return None
    item_ctx = getattr(item, "context", None) or {}
    bound = dict(raw_effect)
    bound.setdefault("controller", getattr(item, "controller", ""))
    bound.setdefault("source_ref", getattr(item, "source_object_id", "") or getattr(item, "ref", ""))
    if hasattr(item, "ref") and getattr(item, "ref"):
        bound.setdefault("stack_ref", str(item.ref))
    targets = getattr(item, "targets", ()) or ()
    if targets and "target_ref" not in bound and "target_player" not in bound:
        first = str(targets[0])
        if first.startswith("player:"):
            bound["target_player"] = _normalize_player_ref(first)
        else:
            bound["target_ref"] = first
    for key in ("target_ref", "target_player", "coin_call", "coin_won", "instruction_key", "target_illegal"):
        if key in item_ctx and key not in bound:
            bound[key] = item_ctx[key]
    return bound


__all__ = [
    "GOBLIN_BANGCHUCKERS_NAME",
    "GOBLIN_BANGCHUCKERS_ORACLE_ID",
    "GOBLIN_BANGCHUCKERS_TEMPLATE_ID",
    "GOBLIN_BANGCHUCKERS_OP",
    "GOBLIN_BANGCHUCKERS_HANDLER_ID",
    "GOBLIN_BANGCHUCKERS_CAPABILITY",
    "GOBLIN_BANGCHUCKERS_EVENT",
    "GOBLIN_BANGCHUCKERS_STATS_KEY",
    "GOBLIN_BANGCHUCKERS_DAMAGE",
    "CROWN_OF_EMPIRES_NAME",
    "CROWN_OF_EMPIRES_ORACLE_ID",
    "CROWN_OF_EMPIRES_TEMPLATE_ID",
    "CROWN_OF_EMPIRES_OP",
    "CROWN_OF_EMPIRES_HANDLER_ID",
    "CROWN_OF_EMPIRES_CAPABILITY",
    "CROWN_OF_EMPIRES_EVENT",
    "CROWN_OF_EMPIRES_STATS_KEY",
    "SCEPTER_OF_EMPIRES_NAME",
    "THRONE_OF_EMPIRES_NAME",
    "COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS",
    "COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_INTENT_TYPES",
    "GoblinBangchuckersIntent",
    "CrownOfEmpiresIntent",
    "controls_empires_artifacts",
    "legal_bangchuckers_targets",
    "legal_crown_targets",
    "execute_coin_flip_burn_and_empires_tap_steal_intent",
    "bind_coin_flip_burn_and_empires_tap_steal_effect",
]
