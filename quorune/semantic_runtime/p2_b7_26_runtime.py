"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-326`` (``p2-b7-26``).

Cards covered:
1. Sarkhan's Unsealing (Enchantment)
   - ``Whenever you cast a creature spell with power 4, 5, or 6, this
     enchantment deals 4 damage to any target.``
   - ``Whenever you cast a creature spell with power 7 or greater, this
     enchantment deals 4 damage to each opponent and each creature and
     planeswalker they control.``

2. Settle the Score (Sorcery)
   - ``Exile target creature. Put two loyalty counters on a planeswalker you
     control.``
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

SARKHANS_UNSEALING_NAME = "Sarkhan's Unsealing"

SARKHANS_UNSEALING_4_6_TEMPLATE_ID = "p2-b7-26-sarkhans-unsealing-power-4-6-v1"
SARKHANS_UNSEALING_4_6_OP = "p2_b7_26_sarkhans_unsealing_power_4_6"
SARKHANS_UNSEALING_4_6_HANDLER_ID = "choice.p2_b7_26.sarkhans_unsealing_power_4_6.v1"
SARKHANS_UNSEALING_4_6_CAPABILITY = (
    "trigger.sarkhans_unsealing.cast_creature_power_4_to_6_deal_4_any_target"
)
SARKHANS_UNSEALING_4_6_EVENT = "p2.b7_26.sarkhans_unsealing.power_4_6_resolved"
SARKHANS_UNSEALING_4_6_STATS_KEY = "p2_b7_26_sarkhans_unsealing_4_6_records"

SARKHANS_UNSEALING_7_PLUS_TEMPLATE_ID = "p2-b7-26-sarkhans-unsealing-power-7-plus-v1"
SARKHANS_UNSEALING_7_PLUS_OP = "p2_b7_26_sarkhans_unsealing_power_7_plus"
SARKHANS_UNSEALING_7_PLUS_HANDLER_ID = "choice.p2_b7_26.sarkhans_unsealing_power_7_plus.v1"
SARKHANS_UNSEALING_7_PLUS_CAPABILITY = (
    "trigger.sarkhans_unsealing.cast_creature_power_7_plus_deal_4_each_opponent_and_creatures_planeswalkers"
)
SARKHANS_UNSEALING_7_PLUS_EVENT = "p2.b7_26.sarkhans_unsealing.power_7_plus_resolved"
SARKHANS_UNSEALING_7_PLUS_STATS_KEY = "p2_b7_26_sarkhans_unsealing_7_plus_records"

SARKHANS_UNSEALING_DAMAGE = 4

SETTLE_THE_SCORE_NAME = "Settle the Score"
SETTLE_THE_SCORE_TEMPLATE_ID = "p2-b7-26-settle-the-score-v1"
SETTLE_THE_SCORE_OP = "p2_b7_26_settle_the_score"
SETTLE_THE_SCORE_HANDLER_ID = "choice.p2_b7_26.settle_the_score.v1"
SETTLE_THE_SCORE_CAPABILITY = (
    "spell.settle_the_score.exile_creature_put_two_loyalty_on_planeswalker"
)
SETTLE_THE_SCORE_EVENT = "p2.b7_26.settle_the_score.resolved"
SETTLE_THE_SCORE_STATS_KEY = "p2_b7_26_settle_the_score_records"
SETTLE_THE_SCORE_LOYALTY_COUNTERS = 2

P2_B7_26_OPS: frozenset[str] = frozenset(
    {
        SARKHANS_UNSEALING_4_6_OP,
        SARKHANS_UNSEALING_7_PLUS_OP,
        SETTLE_THE_SCORE_OP,
    }
)

_PLAYER_TARGET_PREFIX = "player:"


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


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
    if entry is not None:
        tl = getattr(entry, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(types)


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_query, card)


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    return "planeswalker" in _card_types(host_or_query, card)


def _is_battle(host_or_query: Any, card: Any) -> bool:
    return "battle" in _card_types(host_or_query, card)


def _card_power(host_or_query: Any, card: Any, explicit_power: int | None = None) -> int | None:
    if isinstance(explicit_power, int) and not isinstance(explicit_power, bool):
        return explicit_power
    if card is None:
        return None
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        raw_ann = annotations.get("power")
        if isinstance(raw_ann, int) and not isinstance(raw_ann, bool):
            return raw_ann
        if isinstance(raw_ann, str) and raw_ann.strip().lstrip("-").isdigit():
            return int(raw_ann.strip())
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        raw_p = getattr(entry, "power", None)
        if isinstance(raw_p, int) and not isinstance(raw_p, bool):
            return raw_p
        if isinstance(raw_p, str) and raw_p.strip().lstrip("-").isdigit():
            return int(raw_p.strip())
    return None


def matches_sarkhans_unsealing_power_4_6(
    host_or_query: Any,
    spell_card: Any,
    spell_power: int | None = None,
) -> bool:
    """True when ``spell_card`` is a creature spell with power 4, 5, or 6."""
    if not _is_creature(host_or_query, spell_card):
        return False
    power = _card_power(host_or_query, spell_card, spell_power)
    return power is not None and 4 <= power <= 6


def matches_sarkhans_unsealing_power_7_plus(
    host_or_query: Any,
    spell_card: Any,
    spell_power: int | None = None,
) -> bool:
    """True when ``spell_card`` is a creature spell with power 7 or greater."""
    if not _is_creature(host_or_query, spell_card):
        return False
    power = _card_power(host_or_query, spell_card, spell_power)
    return power is not None and power >= 7


def _active_seat(state: Any, fallback: str) -> str:
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        seat = getattr(current_turn, "active_player", None) or getattr(current_turn, "player", None)
        if isinstance(seat, str) and seat:
            return seat
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if turn_order:
        return str(turn_order[0])
    return fallback


def _in_game_opponents_apnap(state: Any, controller: str) -> tuple[str, ...]:
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    ordered = (
        apnap_order(turn_order, _active_seat(state, controller))
        if turn_order
        else tuple(players.keys())
    )
    opponents: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            opponents.append(seat)
    return tuple(opponents)


def _legal_any_targets(host_or_query: Any) -> tuple[str, ...]:
    """Legal targets for 'deals 4 damage to any target' (CR 115.4)."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    seats = turn_order if turn_order else tuple(players.keys())
    targets: list[str] = []
    for seat in seats:
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            targets.append(f"{_PLAYER_TARGET_PREFIX}{seat}")
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types = _card_types(host_or_query, card)
        if "creature" in types or "planeswalker" in types or "battle" in types:
            targets.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
    return tuple(targets)


def _legal_controlled_planeswalker_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _is_planeswalker(host_or_query, card):
            refs.append(str(getattr(card, "ref", getattr(card, "object_id", ""))))
    return tuple(refs)


def _ensure_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    return counters


def _deal_damage_to_permanent(
    host_or_query: Any,
    card: Any,
    amount: int,
) -> dict[str, Any]:
    types = _card_types(host_or_query, card)
    ref = str(getattr(card, "ref", getattr(card, "object_id", "")))
    record: dict[str, Any] = {"ref": ref, "damage": amount}
    if "creature" in types:
        card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        record["marked_damage"] = card.marked_damage
    if "planeswalker" in types:
        counters = _ensure_counters(card)
        before = int(counters.get("loyalty", 0) or 0)
        after = max(0, before - amount)
        counters["loyalty"] = after
        record["loyalty_before"] = before
        record["loyalty_after"] = after
    if "battle" in types:
        counters = _ensure_counters(card)
        before = int(counters.get("defense", 0) or 0)
        after = max(0, before - amount)
        counters["defense"] = after
        record["defense_before"] = before
        record["defense_after"] = after
    return record


def _resolve_target_creature_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_creature_ref", "target_ref", "target"):
        val = effect.get(key)
        if isinstance(val, str) and val:
            return val
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_creature_ref", "target_ref", "target"):
            val = context.get(key)
            if isinstance(val, str) and val:
                return val
    targets = getattr(item, "targets", None) or ()
    if targets:
        first = targets[0]
        if isinstance(first, str) and first:
            return first
    return ""


def _resolve_preset_target(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target", "target_ref"):
        val = effect.get(key)
        if isinstance(val, str) and val:
            return val
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target", "target_ref"):
            val = context.get(key)
            if isinstance(val, str) and val:
                return val
    return ""


def _exile_card_from_battlefield(sink: Any, card: Any, exiling_controller: str) -> None:
    oid = str(getattr(card, "object_id", ""))
    if callable(getattr(sink, "active_seats", None)):
        from quorune.zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            exiling_controller=exiling_controller,
        )
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_controller = getattr(card, "controller", None)
    owner = getattr(card, "owner", None)
    if old_controller in players:
        bf = players[old_controller].zones.get("battlefield")
        if isinstance(bf, list) and oid in bf:
            bf.remove(oid)
    card.zone = "exile"
    if owner in players:
        exile_zone = players[owner].zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SarkhansUnsealingPower4To6DamageIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target: str
    damage: int = SARKHANS_UNSEALING_DAMAGE


@dataclass(frozen=True, slots=True)
class SarkhansUnsealingPower7PlusDamageIntent:
    controller: str
    source_ref: str
    source_object_id: str
    damage: int = SARKHANS_UNSEALING_DAMAGE


@dataclass(frozen=True, slots=True)
class SettleTheScoreResolveIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_creature_ref: str
    planeswalker_ref: str
    loyalty_counters: int = SETTLE_THE_SCORE_LOYALTY_COUNTERS


P2_B7_26_INTENT_TYPES: tuple[type, ...] = (
    SarkhansUnsealingPower4To6DamageIntent,
    SarkhansUnsealingPower7PlusDamageIntent,
    SettleTheScoreResolveIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_sarkhans_unsealing_power_4_6(
    sink: Any,
    intent: SarkhansUnsealingPower4To6DamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {SARKHANS_UNSEALING_NAME}: {intent.controller!r}"
        )

    damage_result: dict[str, Any] = {
        "card_name": SARKHANS_UNSEALING_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target": intent.target,
        "damage": intent.damage,
        "applied": False,
    }

    target = intent.target
    if target.startswith(_PLAYER_TARGET_PREFIX):
        seat = target[len(_PLAYER_TARGET_PREFIX):]
        target_player = players.get(seat)
        if target_player is not None and getattr(target_player, "in_game", True):
            life_before = int(getattr(target_player, "life", 0) or 0)
            target_player.life = life_before - intent.damage
            damage_result["applied"] = True
            damage_result["target_kind"] = "player"
            damage_result["target_seat"] = seat
            damage_result["life_before"] = life_before
            damage_result["life_after"] = target_player.life
    elif target in players:
        target_player = players.get(target)
        if target_player is not None and getattr(target_player, "in_game", True):
            life_before = int(getattr(target_player, "life", 0) or 0)
            target_player.life = life_before - intent.damage
            damage_result["applied"] = True
            damage_result["target_kind"] = "player"
            damage_result["target_seat"] = target
            damage_result["life_before"] = life_before
            damage_result["life_after"] = target_player.life
    elif target:
        card = _card_by_ref(sink, target)
        if card is not None and getattr(card, "zone", None) == "battlefield":
            perm_rec = _deal_damage_to_permanent(sink, card, intent.damage)
            damage_result["applied"] = True
            damage_result["target_kind"] = "permanent"
            damage_result.update(perm_rec)

    _ensure_stats_list(pstate, SARKHANS_UNSEALING_4_6_STATS_KEY).append(dict(damage_result))
    _log_event(
        sink,
        intent.controller,
        SARKHANS_UNSEALING_4_6_EVENT,
        f"{SARKHANS_UNSEALING_NAME}: dealt {intent.damage} damage to {target or 'no target'}",
        damage_result,
    )
    return intent.controller, damage_result


def _execute_sarkhans_unsealing_power_7_plus(
    sink: Any,
    intent: SarkhansUnsealingPower7PlusDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {SARKHANS_UNSEALING_NAME}: {intent.controller!r}"
        )

    opponents = _in_game_opponents_apnap(state, intent.controller)
    opponent_set = set(opponents)

    damaged_opponents: list[dict[str, Any]] = []
    for seat in opponents:
        opp = players.get(seat)
        if opp is None:
            continue
        life_before = int(getattr(opp, "life", 0) or 0)
        opp.life = life_before - intent.damage
        damaged_opponents.append(
            {
                "seat": seat,
                "damage": intent.damage,
                "life_before": life_before,
                "life_after": opp.life,
            }
        )

    damaged_permanents: list[dict[str, Any]] = []
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) not in opponent_set:
            continue
        types = _card_types(sink, card)
        if "creature" in types or "planeswalker" in types:
            perm_rec = _deal_damage_to_permanent(sink, card, intent.damage)
            perm_rec["controller"] = getattr(card, "controller", None)
            damaged_permanents.append(perm_rec)

    details: dict[str, Any] = {
        "card_name": SARKHANS_UNSEALING_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "damage": intent.damage,
        "damaged_opponents": damaged_opponents,
        "damaged_permanents": damaged_permanents,
    }
    _ensure_stats_list(pstate, SARKHANS_UNSEALING_7_PLUS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SARKHANS_UNSEALING_7_PLUS_EVENT,
        f"{SARKHANS_UNSEALING_NAME}: dealt {intent.damage} damage to "
        f"{len(damaged_opponents)} opponent(s) and {len(damaged_permanents)} permanent(s)",
        details,
    )
    return intent.controller, details


def _execute_settle_the_score_resolve(
    sink: Any,
    intent: SettleTheScoreResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {SETTLE_THE_SCORE_NAME}: {intent.controller!r}"
        )

    exiled = False
    if intent.target_creature_ref:
        target_card = _card_by_ref(sink, intent.target_creature_ref)
        if (
            target_card is not None
            and getattr(target_card, "zone", None) == "battlefield"
            and _is_creature(sink, target_card)
        ):
            _exile_card_from_battlefield(sink, target_card, intent.controller)
            exiled = True

    loyalty_added = 0
    loyalty_after: int | None = None
    if intent.planeswalker_ref:
        pw_card = _card_by_ref(sink, intent.planeswalker_ref)
        if (
            pw_card is not None
            and getattr(pw_card, "zone", None) == "battlefield"
            and getattr(pw_card, "controller", None) == intent.controller
            and _is_planeswalker(sink, pw_card)
        ):
            counters = _ensure_counters(pw_card)
            before = int(counters.get("loyalty", 0) or 0)
            after = before + intent.loyalty_counters
            counters["loyalty"] = after
            loyalty_added = intent.loyalty_counters
            loyalty_after = after

    details: dict[str, Any] = {
        "card_name": SETTLE_THE_SCORE_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "target_creature_ref": intent.target_creature_ref,
        "exiled": exiled,
        "planeswalker_ref": intent.planeswalker_ref,
        "loyalty_added": loyalty_added,
        "loyalty_after": loyalty_after,
    }
    _ensure_stats_list(pstate, SETTLE_THE_SCORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SETTLE_THE_SCORE_EVENT,
        f"{SETTLE_THE_SCORE_NAME}: exiled={exiled}, "
        f"added {loyalty_added} loyalty counter(s) to {intent.planeswalker_ref or 'none'}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_26_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SarkhansUnsealingPower4To6DamageIntent):
        return _execute_sarkhans_unsealing_power_4_6(sink, intent)
    if isinstance(intent, SarkhansUnsealingPower7PlusDamageIntent):
        return _execute_sarkhans_unsealing_power_7_plus(sink, intent)
    if isinstance(intent, SettleTheScoreResolveIntent):
        return _execute_settle_the_score_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_26 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_26_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_26_OPS:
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
    if op == SETTLE_THE_SCORE_OP:
        target_ref = _resolve_target_creature_ref(raw_effect, item)
        if target_ref:
            bound["target_creature_ref"] = target_ref
    if op == SARKHANS_UNSEALING_4_6_OP:
        preset_target = _resolve_preset_target(raw_effect, item)
        if preset_target:
            bound["target"] = preset_target
    return bound
