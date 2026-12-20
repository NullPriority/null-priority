"""Consolidated P2 Stage B runtime module: combat_triggers_15_runtime.

Bundles: p2_b3_38_runtime, p2_b5_33_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import card_has_semantic_capability, SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_ab9b1f3a as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_290c0436 as _ensure_annotations_list
from .semantic_runtime_helpers_02 import shared_ensure_counters_e15ad74f as _ensure_counters


# === p2_b3_38_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRIARCH_STALKER_ORACLE_ID = "1b3ae9c3-1940-4fb8-a47c-2d9e1790f4a3"
TRIARCH_STALKER_NAME = "Triarch Stalker"
TRIARCH_STALKER_RELAY_CAPABILITY = "trigger.triarch_stalker.targeting_relay_choose_opponent"
TRIARCH_STALKER_MENACE_CAPABILITY = "static.triarch_stalker.attackers_last_chosen_menace"
TRIARCH_STALKER_RELAY_TEMPLATE_ID = "p2-b3-38-triarch-stalker-relay-v1"
TRIARCH_STALKER_MENACE_TEMPLATE_ID = "p2-b3-38-triarch-stalker-menace-v1"
TRIARCH_STALKER_RELAY_OP = "p2_b3_38_triarch_stalker_relay"
TRIARCH_STALKER_MENACE_OP = "p2_b3_38_triarch_stalker_menace"
TRIARCH_STALKER_RELAY_HANDLER_ID = "choice.p2_b3_38.triarch_stalker_relay.v1"
TRIARCH_STALKER_CHOSEN_EVENT = "p2.b3_38.triarch_stalker.opponent_chosen"
TRIARCH_STALKER_ANNOTATION_KIND = "triarch_stalker_targeting_relay"

ASHLING_THE_PILGRIM_ORACLE_ID = "bc92f0ba-2cf0-453c-a0d3-98a8784fe55b"
ASHLING_THE_PILGRIM_NAME = "Ashling the Pilgrim"
ASHLING_THE_PILGRIM_CAPABILITY = "activated.ashling_the_pilgrim.counter_and_third_resolution_sweep"
ASHLING_THE_PILGRIM_TEMPLATE_ID = "p2-b3-38-ashling-the-pilgrim-v1"
ASHLING_THE_PILGRIM_OP = "p2_b3_38_ashling_the_pilgrim"
ASHLING_THE_PILGRIM_HANDLER_ID = "choice.p2_b3_38.ashling_the_pilgrim.v1"
ASHLING_THE_PILGRIM_EVENT = "p2.b3_38.ashling_the_pilgrim.resolved"
ASHLING_THE_PILGRIM_ANNOTATION_KIND = "ashling_the_pilgrim_resolution_count"
ASHLING_THE_PILGRIM_TRIGGER_COUNT = 3

P2_B3_38_ORACLE_IDS: dict[str, str] = {
    TRIARCH_STALKER_NAME: TRIARCH_STALKER_ORACLE_ID,
    ASHLING_THE_PILGRIM_NAME: ASHLING_THE_PILGRIM_ORACLE_ID,
}

P2_B3_38_OPS: frozenset[str] = frozenset(
    {
        TRIARCH_STALKER_RELAY_OP,
        TRIARCH_STALKER_MENACE_OP,
        ASHLING_THE_PILGRIM_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _active_opponent_order(host: Any, controller: str) -> tuple[str, ...]:
    state = host.state
    seat_order = tuple(getattr(state.config, "players", ()) or tuple(state.players.keys()))
    active = [p for p in seat_order if p in state.players and state.players[p].in_game]
    ordered = apnap_order(active, controller) if controller in active else tuple(active)
    return tuple(p for p in ordered if p != controller)


def _card_by_object_id(state: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    card = state.cards.get(object_id)
    if card is not None:
        return card
    return next(
        (c for c in state.cards.values() if getattr(c, "object_id", None) == object_id),
        None,
    )


def _is_on_battlefield(state: Any, card: Any | None, *, logical_object_id: str | None = None) -> bool:
    if card is None:
        return False
    if logical_object_id and getattr(card, "logical_object_id", None) != logical_object_id:
        return False
    if getattr(card, "zone", None) == "battlefield":
        return True
    owner_id = getattr(card, "controller", None) or getattr(card, "owner", None)
    if owner_id and owner_id in state.players:
        bf = state.players[owner_id].zones.get("battlefield", ())
        if card.object_id in bf or card.ref in bf:
            return True
    for player in state.players.values():
        bf = player.zones.get("battlefield", ())
        if card.object_id in bf or card.ref in bf:
            return True
    return False


def _card_type_line(state: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    return ""


def _is_creature_on_battlefield(state: Any, card: Any) -> bool:
    if not _is_on_battlefield(state, card):
        return False
    tl = _card_type_line(state, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "Creature" in types or "creature" in {t.lower() for t in types}


def _emit_event(sink: Any, code: str, summary: str, details: dict[str, Any], *, actor: str, changed_players: list[str] | None = None) -> None:
    emit = getattr(sink, "emit_event", None)
    if callable(emit):
        emit(code, summary, details, changed_players=changed_players or [actor], actor=actor)
        return
    record = getattr(sink, "record_event", None)
    if callable(record):
        record(code, summary, details)


# ---------------------------------------------------------------------------
# Triarch Stalker state queries (Layer 6 menace grant)
# ---------------------------------------------------------------------------

def triarch_stalker_last_chosen_player(
    state: Any,
    source_object_id: str,
    *,
    logical_object_id: str | None = None,
) -> str | None:
    """Return the last chosen active opponent for a battlefield Triarch Stalker."""
    card = _card_by_object_id(state, source_object_id)
    if not _is_on_battlefield(state, card, logical_object_id=logical_object_id):
        return None
    card_logical = logical_object_id or getattr(card, "logical_object_id", None)
    annotations = getattr(state, "annotations", None) or ()
    chosen: str | None = None
    for entry in annotations:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") != TRIARCH_STALKER_ANNOTATION_KIND:
            continue
        if entry.get("source_object_id") != source_object_id:
            continue
        if card_logical and entry.get("source_logical_object_id") not in (None, card_logical):
            continue
        candidate = entry.get("chosen_opponent")
        chosen = candidate if isinstance(candidate, str) and candidate else None
    if chosen is None:
        return None
    player = state.players.get(chosen)
    if player is None or not getattr(player, "in_game", False):
        return None
    return chosen


def active_triarch_stalker_targets(state: Any) -> frozenset[str]:
    """Return all active players currently marked by a battlefield Triarch Stalker."""
    targets: set[str] = set()
    for card in state.cards.values():
        if not card_has_semantic_capability(card, (TRIARCH_STALKER_RELAY_CAPABILITY, TRIARCH_STALKER_MENACE_CAPABILITY)):
            continue
        if not _is_on_battlefield(state, card):
            continue
        chosen = triarch_stalker_last_chosen_player(
            state,
            card.object_id,
            logical_object_id=getattr(card, "logical_object_id", None),
        )
        if chosen is not None:
            targets.add(chosen)
    return frozenset(targets)


def triarch_stalker_grants_menace(
    state: Any,
    *,
    attacker_id: str,
    defending_player: str,
) -> bool:
    """Return True iff a creature attacking ``defending_player`` gets menace from Triarch Stalker."""
    if not attacker_id or not defending_player:
        return False
    if defending_player not in active_triarch_stalker_targets(state):
        return False
    attacker = _card_by_object_id(state, attacker_id)
    if attacker is None:
        attacker = next(
            (c for c in state.cards.values() if getattr(c, "ref", None) == attacker_id),
            None,
        )
    if attacker is None or not _is_creature_on_battlefield(state, attacker):
        return False
    return True


def ashling_resolution_count_this_turn(
    state: Any,
    source_object_id: str,
    *,
    logical_object_id: str | None = None,
    turn_sequence: int | None = None,
) -> int:
    """Return how many times Ashling's activated ability resolved this turn."""
    turn = int(getattr(state, "turn_sequence", 0) if turn_sequence is None else turn_sequence)
    annotations = getattr(state, "annotations", None) or ()
    total = 0
    for entry in annotations:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") != ASHLING_THE_PILGRIM_ANNOTATION_KIND:
            continue
        if entry.get("source_object_id") != source_object_id:
            continue
        if logical_object_id and entry.get("source_logical_object_id") not in (None, logical_object_id):
            continue
        if int(entry.get("turn_sequence", -1)) != turn:
            continue
        total = max(total, int(entry.get("resolution_count", 0)))
    return total


# ---------------------------------------------------------------------------
# Intents & execution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TriarchStalkerRelayIntent:
    """Record the opponent chosen by Triarch Stalker's Targeting Relay trigger."""

    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    chosen_opponent: str | None
    reason: str = "Triarch Stalker — Targeting Relay"


@dataclass(frozen=True, slots=True)
class AshlingThePilgrimIntent:
    """Resolve Ashling the Pilgrim's {1}{R} activated ability."""

    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str = "Ashling the Pilgrim"


P2_B3_38_INTENT_TYPES: tuple[type, ...] = (
    TriarchStalkerRelayIntent,
    AshlingThePilgrimIntent,
)


def execute_triarch_stalker_relay_intent(sink: Any, intent: TriarchStalkerRelayIntent) -> dict[str, Any]:
    state = sink.state
    card = _card_by_object_id(state, intent.source_object_id)
    on_battlefield = _is_on_battlefield(state, card, logical_object_id=intent.source_logical_object_id)
    chosen = intent.chosen_opponent
    recorded = False
    if (
        on_battlefield
        and card is not None
        and chosen is not None
        and chosen != intent.actor
        and chosen in state.players
        and getattr(state.players[chosen], "in_game", False)
    ):
        state.annotations.append(
            {
                "kind": TRIARCH_STALKER_ANNOTATION_KIND,
                "source_object_id": card.object_id,
                "source_logical_object_id": getattr(card, "logical_object_id", None),
                "controller": intent.actor,
                "chosen_opponent": chosen,
                "turn_sequence": int(getattr(state, "turn_sequence", 0)),
            }
        )
        recorded = True

    summary = (
        f"{TRIARCH_STALKER_NAME}: Targeting Relay chose {chosen}."
        if recorded
        else f"{TRIARCH_STALKER_NAME}: Targeting Relay resolved with no opponent chosen."
    )
    details = {
        "actor": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_logical_object_id": intent.source_logical_object_id,
        "chosen_opponent": chosen if recorded else None,
        "recorded": recorded,
        "on_battlefield": on_battlefield,
    }
    _emit_event(sink, TRIARCH_STALKER_CHOSEN_EVENT, summary, details, actor=intent.actor)
    return details


def execute_ashling_the_pilgrim_intent(sink: Any, intent: AshlingThePilgrimIntent) -> dict[str, Any]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    source_id = intent.source_object_id or ""
    source_logical = intent.source_logical_object_id
    card = _card_by_object_id(state, source_id)
    on_battlefield = _is_on_battlefield(state, card, logical_object_id=source_logical)

    # Track resolutions per permanent instance per turn (counts even if Ashling left).
    previous_count = (
        ashling_resolution_count_this_turn(
            state,
            source_id,
            logical_object_id=source_logical,
            turn_sequence=turn_seq,
        )
        if source_id
        else 0
    )
    resolution_count = previous_count + 1
    if source_id:
        state.annotations.append(
            {
                "kind": ASHLING_THE_PILGRIM_ANNOTATION_KIND,
                "source_object_id": source_id,
                "source_logical_object_id": source_logical,
                "controller": intent.actor,
                "turn_sequence": turn_seq,
                "resolution_count": resolution_count,
            }
        )

    # Step 1: Put a +1/+1 counter on Ashling (if still on the battlefield).
    counter_added = False
    if on_battlefield and card is not None:
        card.counters["+1/+1"] = int(card.counters.get("+1/+1", 0)) + 1
        counter_added = True

    # Step 2: If this is EXACTLY the third time this ability has resolved this turn,
    # remove all +1/+1 counters from Ashling, and it deals that much damage to each
    # creature and each player.
    triggered_sweep = resolution_count == ASHLING_THE_PILGRIM_TRIGGER_COUNT
    counters_removed = 0
    damage_amount = 0
    damaged_creature_refs: list[str] = []
    damaged_players: list[str] = []

    if triggered_sweep and on_battlefield and card is not None:
        counters_removed = int(card.counters.get("+1/+1", 0))
        if counters_removed > 0:
            card.counters["+1/+1"] = 0
            if "+1/+1" in card.counters and card.counters["+1/+1"] == 0:
                del card.counters["+1/+1"]
            damage_amount = counters_removed

            # Deal damage to each creature on the battlefield (including Ashling).
            for target in sorted(state.cards.values(), key=lambda c: str(getattr(c, "ref", c.object_id))):
                if not _is_creature_on_battlefield(state, target):
                    continue
                target.marked_damage = int(getattr(target, "marked_damage", 0)) + damage_amount
                damaged_creature_refs.append(str(getattr(target, "ref", target.object_id)))

            # Deal damage to each active player.
            seat_order = tuple(getattr(state.config, "players", ()) or tuple(state.players.keys()))
            for pid in seat_order:
                player = state.players.get(pid)
                if player is None or not getattr(player, "in_game", False):
                    continue
                player.life -= damage_amount
                damaged_players.append(pid)

    changed = list(damaged_players) if damaged_players else [intent.actor]
    if intent.actor not in changed:
        changed.insert(0, intent.actor)

    details = {
        "actor": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_logical_object_id": intent.source_logical_object_id,
        "turn_sequence": turn_seq,
        "resolution_count": resolution_count,
        "on_battlefield": on_battlefield,
        "counter_added": counter_added,
        "triggered_sweep": triggered_sweep,
        "counters_removed": counters_removed,
        "damage_amount": damage_amount,
        "damaged_creature_refs": tuple(damaged_creature_refs),
        "damaged_players": tuple(damaged_players),
    }
    summary = (
        f"{ASHLING_THE_PILGRIM_NAME} resolved ({resolution_count}/3): removed {counters_removed} +1/+1 counters and dealt {damage_amount} damage to {len(damaged_creature_refs)} creature(s) and {len(damaged_players)} player(s)."
        if triggered_sweep
        else f"{ASHLING_THE_PILGRIM_NAME} resolved ({resolution_count}/3): added a +1/+1 counter."
    )
    _emit_event(sink, ASHLING_THE_PILGRIM_EVENT, summary, details, actor=intent.actor, changed_players=changed)
    return details


def execute_p2_b3_38_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, TriarchStalkerRelayIntent):
        return execute_triarch_stalker_relay_intent(sink, intent)
    if isinstance(intent, AshlingThePilgrimIntent):
        return execute_ashling_the_pilgrim_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b3_38 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    ctx = getattr(item, "context", None) or {}
    source_object_id = raw_effect.get("_source_object_id") or getattr(item, "source_object_id", None)
    source_card = _card_by_object_id(host.state, source_object_id) if source_object_id else None
    source_logical_id = (
        raw_effect.get("_source_logical_object_id")
        or ctx.get("source_logical_object_id")
        or (getattr(source_card, "logical_object_id", None) if source_card is not None else None)
    )

    if op == TRIARCH_STALKER_RELAY_OP:
        if raw_effect.get("p2_b3_38_version") != 1:
            raise ValueError("Triarch Stalker Targeting Relay requires p2_b3_38_version == 1")
        opponents = _active_opponent_order(host, item.controller)
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_id,
            "_opponent_candidates": opponents,
        }

    if op == ASHLING_THE_PILGRIM_OP:
        if raw_effect.get("p2_b3_38_version") != 1:
            raise ValueError("Ashling the Pilgrim ability requires p2_b3_38_version == 1")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": source_object_id,
            "_source_logical_object_id": source_logical_id,
        }

    return None


# === p2_b5_33_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STUNNING_SHOT_ORACLE_ID = "0c0bb9b0-e7e0-465e-826b-2e56032aed1b"
STUNNING_SHOT_NAME = "Stunning Shot"
STUNNING_SHOT_CAPABILITY = "spell.stunning_shot.plus_counters_and_tap_stun"
STUNNING_SHOT_TEMPLATE_ID = "p2-b5-33-stunning-shot-v1"
STUNNING_SHOT_OP = "p2_b5_33_stunning_shot"
STUNNING_SHOT_TAP_STUN_OP = "p2_b5_33_stunning_shot_tap_stun"
STUNNING_SHOT_HANDLER_ID = "choice.p2_b5_33.stunning_shot.v1"
STUNNING_SHOT_TAP_STUN_HANDLER_ID = "choice.p2_b5_33.stunning_shot_tap_stun.v1"
STUNNING_SHOT_COUNTERS_EVENT = "p2.b5_33.stunning_shot.counters_placed"
STUNNING_SHOT_TAP_STUN_EVENT = "p2.b5_33.stunning_shot.tapped_and_stunned"
STUNNING_SHOT_PLUS_ONE_COUNT = 2
STUNNING_SHOT_STUN_COUNT = 1

TEAM_TACTICS_ORACLE_ID = "98b99d7c-d006-471a-8583-0468743c1597"
TEAM_TACTICS_NAME = "Team Tactics"
TEAM_TACTICS_THRESHOLD = 1
TEAM_TACTICS_CAPABILITY = "spell.team_tactics.target_double_strike_teamwork_trample"
TEAM_TACTICS_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"
TEAM_TACTICS_KEYWORD_TEMPLATE_ID = "p2-b5-33-team-tactics-keyword-v1"
TEAM_TACTICS_TEMPLATE_ID = "p2-b5-33-team-tactics-v1"
TEAM_TACTICS_KEYWORD_OP = "p2_b5_33_team_tactics_keyword"
TEAM_TACTICS_OP = "p2_b5_33_team_tactics"
TEAM_TACTICS_KEYWORD_HANDLER_ID = "choice.p2_b5_33.team_tactics_keyword.v1"
TEAM_TACTICS_HANDLER_ID = "choice.p2_b5_33.team_tactics.v1"
TEAM_TACTICS_ANNOTATION = "p2_b5_33_team_tactics_keywords"
TEAM_TACTICS_STATS_KEY = "p2_b5_33_team_tactics_riders"
TEAM_TACTICS_EVENT = "p2.b5_33.team_tactics.resolved"

P2_B5_33_ORACLE_IDS: dict[str, str] = {
    STUNNING_SHOT_NAME: STUNNING_SHOT_ORACLE_ID,
    TEAM_TACTICS_NAME: TEAM_TACTICS_ORACLE_ID,
}

P2_B5_33_OPS: frozenset[str] = frozenset(
    {
        STUNNING_SHOT_OP,
        STUNNING_SHOT_TAP_STUN_OP,
        TEAM_TACTICS_KEYWORD_OP,
        TEAM_TACTICS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _effective_card_data(host_or_query: Any, card: Any) -> dict[str, Any]:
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
                "keywords": list(getattr(rec, "keywords", ()) or ()),
                "colors": list(getattr(rec, "colors", ()) or ()),
            }
    annotations = getattr(card, "annotations", None)
    ann_map = annotations if isinstance(annotations, Mapping) else {}
    return {
        "name": name,
        "type_line": str(ann_map.get("type_line") or getattr(card, "type_line", "") or ""),
        "power": ann_map.get("power") if "power" in ann_map else getattr(card, "printed_power", None),
        "toughness": ann_map.get("toughness") if "toughness" in ann_map else getattr(card, "printed_toughness", None),
        "keywords": list(ann_map.get("keywords") or getattr(card, "keywords", ()) or ()),
        "colors": list(ann_map.get("colors") or getattr(card, "colors", ()) or ()),
    }


def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    if type_line:
        types, _subtypes, _supertypes = type_parts(type_line)
        if card_type.lower() in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get(f"is_{card_type.lower()}") is True:
        return True
    return False


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return card is not None and _on_battlefield(card) and _card_is_creature(host_or_query, card)


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, "power"))
    data = _effective_card_data(host_or_query, card)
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


class _TeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(self, host_or_query: Any) -> None:
        self._inner = host_or_query
        self.state = _resolve_state(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return _effective_card_data(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return _numeric_power(self._inner, card)
        return 0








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
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_legal_battlefield_creature(host_or_query, card):
            continue
        if _card_controller(card) == seat:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_opponent_creatures(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by an opponent of ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_legal_battlefield_creature(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        if ctrl and ctrl != seat:
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _is_legal_battlefield_creature(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if _card_controller(card) != seat:
            continue
        if _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: Sequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
) -> tuple[Any, ...]:
    """Validate teamwork payment through :meth:`TeamworkDeclaration.payment`."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else _TeamworkReadHostAdapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def _extract_teamwork_context(
    item: Any,
    raw_effect: Mapping[str, Any],
    threshold: int,
) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[Mapping[str, Any]] = [raw_effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StunningShotCountersIntent:
    actor: str
    source_ref: str
    ally_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class StunningShotTapStunIntent:
    actor: str
    source_ref: str
    opponent_target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TeamTacticsIntent:
    controller: str
    source_ref: str
    target_ref: str
    used_teamwork: bool
    teamwork_threshold: int
    teamwork_refs: tuple[str, ...]
    teamwork_already_paid: bool
    turn_sequence: int


P2_B5_33_INTENT_TYPES = (
    StunningShotCountersIntent,
    StunningShotTapStunIntent,
    TeamTacticsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_33_OPS:
        return None
    if raw_effect.get("p2_b5_33_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_33_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op in (STUNNING_SHOT_OP, STUNNING_SHOT_TAP_STUN_OP):
        if isinstance(item_ctx, Mapping):
            for key in (
                "ally_target_ref",
                "ally_target_refs",
                "opponent_target_ref",
                "opponent_target_refs",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op in (TEAM_TACTICS_KEYWORD_OP, TEAM_TACTICS_OP):
        threshold = int(bound.get("threshold", TEAM_TACTICS_THRESHOLD))
        bound["threshold"] = threshold
        used_tw, tw_refs, already_paid = _extract_teamwork_context(item, raw_effect, threshold)
        bound["used_teamwork"] = used_tw
        bound["teamwork_refs"] = list(tw_refs)
        bound["teamwork_already_paid"] = already_paid
        if op == TEAM_TACTICS_OP and "target_ref" not in bound and isinstance(item_ctx, Mapping):
            if "target_ref" in item_ctx:
                bound["target_ref"] = item_ctx["target_ref"]
            elif "target_refs" in item_ctx and item_ctx["target_refs"]:
                raw_targets = item_ctx["target_refs"]
                if isinstance(raw_targets, (list, tuple)) and raw_targets:
                    bound["target_ref"] = str(raw_targets[0])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _pay_teamwork_if_needed(
    sink: Any,
    *,
    actor: str,
    source_card: Any,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: tuple[str, ...],
    teamwork_already_paid: bool,
) -> list[str]:
    if not used_teamwork or teamwork_already_paid:
        return []
    declaration = build_teamwork_declaration(sink, actor, threshold, teamwork_refs)
    candidates = validate_teamwork_payment(sink, actor, source_card, declaration)
    tapped_refs: list[str] = []
    for cand in candidates:
        card = _card_by_object_id_or_ref(sink, cand.object_id)
        if card is not None and not bool(getattr(card, "tapped", False)):
            card.tapped = True
            tapped_refs.append(str(card.ref))
    return tapped_refs


def _execute_stunning_shot_counters(
    sink: Any,
    intent: StunningShotCountersIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_ref = intent.ally_target_ref
    placed = 0
    fizzled = False

    if target_ref:
        target = _card_by_object_id_or_ref(sink, target_ref)
        if _is_legal_battlefield_creature(sink, target) and _card_controller(target) == actor:
            counters = _ensure_counters(target)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + STUNNING_SHOT_PLUS_ONE_COUNT
            placed = STUNNING_SHOT_PLUS_ONE_COUNT
        else:
            fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "ally_target_ref": target_ref,
        "plus_one_counters_placed": placed,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if target_ref and not fizzled:
        summary = f"{STUNNING_SHOT_NAME}: put {placed} +1/+1 counters on {target_ref}"
    elif fizzled:
        summary = f"{STUNNING_SHOT_NAME}: ally target {target_ref} is no longer legal"
    else:
        summary = f"{STUNNING_SHOT_NAME}: no creature you control targeted"
    _log_event(sink, actor, STUNNING_SHOT_COUNTERS_EVENT, summary, details)
    return actor, details


def _execute_stunning_shot_tap_stun(
    sink: Any,
    intent: StunningShotTapStunIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_ref = intent.opponent_target_ref
    tapped = False
    stun_placed = 0
    fizzled = False

    if target_ref:
        target = _card_by_object_id_or_ref(sink, target_ref)
        if (
            _is_legal_battlefield_creature(sink, target)
            and _card_controller(target)
            and _card_controller(target) != actor
        ):
            target.tapped = True
            tapped = True
            counters = _ensure_counters(target)
            counters["stun"] = int(counters.get("stun", 0) or 0) + STUNNING_SHOT_STUN_COUNT
            stun_placed = STUNNING_SHOT_STUN_COUNT
        else:
            fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "opponent_target_ref": target_ref,
        "tapped": tapped,
        "stun_counters_placed": stun_placed,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    if target_ref and not fizzled:
        summary = f"{STUNNING_SHOT_NAME}: tapped {target_ref} and put {stun_placed} stun counter on it"
    elif fizzled:
        summary = f"{STUNNING_SHOT_NAME}: opponent target {target_ref} is no longer legal"
    else:
        summary = f"{STUNNING_SHOT_NAME}: no opponent creature targeted"
    _log_event(sink, actor, STUNNING_SHOT_TAP_STUN_EVENT, summary, details)
    return actor, details


def _execute_team_tactics(
    sink: Any,
    intent: TeamTacticsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    tapped_refs = _pay_teamwork_if_needed(
        sink,
        actor=actor,
        source_card=source_card,
        threshold=intent.teamwork_threshold,
        used_teamwork=intent.used_teamwork,
        teamwork_refs=intent.teamwork_refs,
        teamwork_already_paid=intent.teamwork_already_paid,
    )

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "tapped_teamwork_refs": tapped_refs,
            "granted_keywords": [],
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            TEAM_TACTICS_EVENT,
            f"{TEAM_TACTICS_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    granted_keywords = ["double strike"]
    if intent.used_teamwork:
        granted_keywords.append("trample")

    rider = {
        "kind": TEAM_TACTICS_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "power_delta": 0,
        "toughness_delta": 0,
        "granted_keywords": granted_keywords,
        "used_teamwork": intent.used_teamwork,
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TEAM_TACTICS_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": False,
    }
    kw_label = " and ".join(granted_keywords)
    _log_event(
        sink,
        actor,
        TEAM_TACTICS_EVENT,
        f"{TEAM_TACTICS_NAME}: gave {target.ref} {kw_label} until end of turn",
        details,
    )
    return actor, details


def execute_p2_b5_33_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StunningShotCountersIntent):
        return _execute_stunning_shot_counters(sink, intent)
    if isinstance(intent, StunningShotTapStunIntent):
        return _execute_stunning_shot_tap_stun(sink, intent)
    if isinstance(intent, TeamTacticsIntent):
        return _execute_team_tactics(sink, intent)
    raise TypeError(f"Unsupported p2_b5_33 intent type: {type(intent).__name__}")


__all__ = [
    "ASHLING_THE_PILGRIM_ANNOTATION_KIND",
    "ASHLING_THE_PILGRIM_CAPABILITY",
    "ASHLING_THE_PILGRIM_EVENT",
    "ASHLING_THE_PILGRIM_HANDLER_ID",
    "ASHLING_THE_PILGRIM_NAME",
    "ASHLING_THE_PILGRIM_OP",
    "ASHLING_THE_PILGRIM_ORACLE_ID",
    "ASHLING_THE_PILGRIM_TEMPLATE_ID",
    "ASHLING_THE_PILGRIM_TRIGGER_COUNT",
    "AshlingThePilgrimIntent",
    "P2_B3_38_INTENT_TYPES",
    "P2_B3_38_OPS",
    "P2_B3_38_ORACLE_IDS",
    "TRIARCH_STALKER_ANNOTATION_KIND",
    "TRIARCH_STALKER_CHOSEN_EVENT",
    "TRIARCH_STALKER_MENACE_CAPABILITY",
    "TRIARCH_STALKER_MENACE_OP",
    "TRIARCH_STALKER_MENACE_TEMPLATE_ID",
    "TRIARCH_STALKER_NAME",
    "TRIARCH_STALKER_ORACLE_ID",
    "TRIARCH_STALKER_RELAY_CAPABILITY",
    "TRIARCH_STALKER_RELAY_HANDLER_ID",
    "TRIARCH_STALKER_RELAY_OP",
    "TRIARCH_STALKER_RELAY_TEMPLATE_ID",
    "TriarchStalkerRelayIntent",
    "active_triarch_stalker_targets",
    "ashling_resolution_count_this_turn",
    "bind_p2_b3_38_effect",
    "execute_ashling_the_pilgrim_intent",
    "execute_p2_b3_38_intent",
    "execute_triarch_stalker_relay_intent",
    "triarch_stalker_grants_menace",
    "triarch_stalker_last_chosen_player",
]
