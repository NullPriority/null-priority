"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-211`` (``p2-b5-31``).

Cards covered:
1. Powerful Broker (``2b3d76e7-faaa-4e6f-9e21-a88dd719247e``)
   - ``{T}: For each kind of counter on target permanent or player, give that
     permanent or player another counter of that kind. Activate only as a
     sorcery.``

2. Rhino's Rampage (``0a744206-04c4-46cb-b64d-cf192c9324df``)
   - ``Target creature you control gets +1/+0 until end of turn. It fights
     target creature an opponent controls. When excess damage is dealt to the
     creature an opponent controls this way, destroy up to one target
     noncreature artifact with mana value 3 or less.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

POWERFUL_BROKER_ORACLE_ID = "2b3d76e7-faaa-4e6f-9e21-a88dd719247e"
POWERFUL_BROKER_NAME = "Powerful Broker"
POWERFUL_BROKER_TEMPLATE_ID = "p2-b5-31-powerful-broker-v1"
POWERFUL_BROKER_OP = "p2_b5_31_powerful_broker"
POWERFUL_BROKER_HANDLER_ID = "choice.p2_b5_31.powerful_broker.v1"
POWERFUL_BROKER_CAPABILITY = "activated.powerful_broker.double_counter_kinds_on_target"
POWERFUL_BROKER_EVENT = "p2.b5_31.powerful_broker.resolved"

PLAYER_TARGET_PREFIX = "player:"

RHINOS_RAMPAGE_ORACLE_ID = "0a744206-04c4-46cb-b64d-cf192c9324df"
RHINOS_RAMPAGE_NAME = "Rhino's Rampage"
RHINOS_RAMPAGE_TEMPLATE_ID = "p2-b5-31-rhinos-rampage-v1"
RHINOS_RAMPAGE_OP = "p2_b5_31_rhinos_rampage"
RHINOS_RAMPAGE_RIVAL_OP = "p2_b5_31_rhinos_rampage_rival"
RHINOS_RAMPAGE_DESTROY_OP = "p2_b5_31_rhinos_rampage_destroy"
RHINOS_RAMPAGE_HANDLER_ID = "choice.p2_b5_31.rhinos_rampage.v1"
RHINOS_RAMPAGE_RIVAL_HANDLER_ID = "choice.p2_b5_31.rhinos_rampage_rival.v1"
RHINOS_RAMPAGE_DESTROY_HANDLER_ID = "choice.p2_b5_31.rhinos_rampage_destroy.v1"
RHINOS_RAMPAGE_CAPABILITY = "spell.rhinos_rampage.pump_fight_excess_destroy_artifact"
RHINOS_RAMPAGE_EVENT = "p2.b5_31.rhinos_rampage.resolved"
RHINOS_RAMPAGE_DESTROY_EVENT = "p2.b5_31.rhinos_rampage.artifact_destroyed"
RHINOS_RAMPAGE_PUMP_ANNOTATION = "p2_b5_31_rhinos_rampage_pump"
RHINOS_RAMPAGE_STATS_KEY = "p2_b5_31_rhinos_rampage_riders"
RHINOS_OPTION_DECLINE = "decline"

P2_B5_31_ORACLE_IDS: dict[str, str] = {
    POWERFUL_BROKER_NAME: POWERFUL_BROKER_ORACLE_ID,
    RHINOS_RAMPAGE_NAME: RHINOS_RAMPAGE_ORACLE_ID,
}

P2_B5_31_OPS: frozenset[str] = frozenset(
    {
        POWERFUL_BROKER_OP,
        RHINOS_RAMPAGE_OP,
        RHINOS_RAMPAGE_RIVAL_OP,
        RHINOS_RAMPAGE_DESTROY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
        if ann.get("deathtouch"):
            keywords.add("deathtouch")
        if ann.get("haste"):
            keywords.add("haste")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        for kw in ("deathtouch", "indestructible", "haste"):
            if kw in ot:
                keywords.add(kw)
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including Layer 7c deltas on annotations."""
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
        rec = _card_record_for(host_or_query, card)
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
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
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


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if ann is None:
        new_list: list[dict[str, Any]] = []
        setattr(state, "annotations", new_list)
        return new_list
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b5_31_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b5_31_riders"] = bucket
        return bucket
    return []


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _is_battlefield_permanent(card: Any) -> bool:
    return card is not None and getattr(card, "zone", None) == "battlefield"


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_in_game_player(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def _is_legal_noncreature_artifact_mv_le_3(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_permanent(card):
        return False
    types = _card_types(host_or_query, card)
    if "artifact" not in types or "creature" in types:
        return False
    mv = _card_mana_value(host_or_query, card)
    return mv is not None and mv <= 3.0


# ---------------------------------------------------------------------------
# Public legality & sorcery-speed helpers
# ---------------------------------------------------------------------------

def can_activate_powerful_broker_sorcery(
    host_or_query: Any,
    source_card: Any,
    controller: str,
) -> bool:
    """Return True if ``source_card`` can activate Powerful Broker's ability now.

    Checks CR 307.5 (controller's main phase, empty stack), battlefield control,
    untapped state, and summoning sickness (unless haste).
    """
    state = _resolve_state(host_or_query)
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(source_card, "controller", None) != controller:
        return False
    if getattr(source_card, "tapped", False):
        return False
    if getattr(state, "active_player", None) != controller:
        return False
    phase = str(getattr(state, "phase", "") or "").lower()
    if phase and phase not in ("main", "main1", "main2", "precombat_main", "postcombat_main"):
        return False
    stack = getattr(state, "stack", None) or ()
    if len(stack) > 0:
        return False
    if getattr(source_card, "summoning_sick", False):
        if "haste" not in _card_keywords_lower(host_or_query, source_card):
            return False
    return True


def legal_broker_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted legal targets: battlefield permanent refs and ``player:<seat>``."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if _is_battlefield_permanent(card) and getattr(card, "ref", None):
            targets.append(str(card.ref))
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            targets.append(f"{PLAYER_TARGET_PREFIX}{seat}")
    return tuple(sorted(set(targets)))


def parse_broker_target(host_or_query: Any, raw_target: str) -> tuple[str, str]:
    """Parse a target token into ``(target_kind, target_id)``."""
    state = _resolve_state(host_or_query)
    if raw_target.startswith(PLAYER_TARGET_PREFIX):
        seat = raw_target[len(PLAYER_TARGET_PREFIX):]
        return ("player", seat)
    if _card_by_object_id_or_ref(host_or_query, raw_target) is not None:
        return ("permanent", raw_target)
    if _is_in_game_player(state, raw_target):
        return ("player", raw_target)
    return ("permanent", raw_target)


def legal_own_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_noncreature_artifacts_mv_le_3(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_noncreature_artifact_mv_le_3(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def compute_rhinos_rampage_excess(
    host_or_query: Any,
    controller: str,
    own_creature_ref: str,
    opponent_creature_ref: str,
) -> int:
    """Compute excess damage dealt to ``opponent_creature_ref`` during fight
    after applying the +1/+0 pump to ``own_creature_ref`` (CR 120.4a / 701.12).
    """
    own = _card_by_object_id_or_ref(host_or_query, own_creature_ref)
    opp = _card_by_object_id_or_ref(host_or_query, opponent_creature_ref)
    if (
        own is None
        or opp is None
        or getattr(own, "controller", None) != controller
        or getattr(opp, "controller", None) == controller
        or not _is_legal_battlefield_creature(host_or_query, own)
        or not _is_legal_battlefield_creature(host_or_query, opp)
    ):
        return 0
    own_power = _effective_int_stat(host_or_query, own, "power") + 1
    if own_power <= 0:
        return 0
    opp_toughness = _effective_int_stat(host_or_query, opp, "toughness")
    opp_marked = int(getattr(opp, "marked_damage", 0) or 0)
    opp_deathtouch_marked = bool(getattr(opp, "deathtouch_damage", False))
    own_has_deathtouch = "deathtouch" in _card_keywords_lower(host_or_query, own)
    from _quorune_rules_native import committed_lethal_excess

    excess = committed_lethal_excess(
        own_power,
        (opp_toughness, opp_marked, opp_deathtouch_marked),
        None,
        None,
        own_has_deathtouch,
    )
    return int(excess) if isinstance(excess, int) and excess > 0 else 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PowerfulBrokerIntent:
    controller: str
    source_ref: str
    target_kind: str
    target_id: str
    capability: str = POWERFUL_BROKER_CAPABILITY


@dataclass(frozen=True)
class RhinosRampageIntent:
    controller: str
    source_ref: str
    own_creature_ref: str
    opponent_creature_ref: str
    turn_sequence: int
    capability: str = RHINOS_RAMPAGE_CAPABILITY


@dataclass(frozen=True)
class RhinosRampageDestroyArtifactIntent:
    controller: str
    source_ref: str
    artifact_ref: str
    capability: str = RHINOS_RAMPAGE_CAPABILITY


P2_B5_31_INTENT_TYPES = (
    PowerfulBrokerIntent,
    RhinosRampageIntent,
    RhinosRampageDestroyArtifactIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_powerful_broker(
    sink: Any,
    intent: PowerfulBrokerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    added: dict[str, int] = {}

    if intent.target_kind == "player":
        if not _is_in_game_player(state, intent.target_id):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_kind": "player",
                "target_id": intent.target_id,
                "added": {},
                "fizzled": True,
            }
            _log_event(
                sink,
                actor,
                POWERFUL_BROKER_EVENT,
                f"{POWERFUL_BROKER_NAME}: fizzled (player {intent.target_id} not in game)",
                details,
            )
            return actor, details
        pstate = state.players[intent.target_id]
        counters = getattr(pstate, "counters", None)
        if counters is None:
            counters = {}
            setattr(pstate, "counters", counters)
        for kind, count in list(counters.items()):
            if isinstance(count, int) and not isinstance(count, bool) and count > 0:
                counters[kind] = count + 1
                added[str(kind)] = 1
    else:
        target = _card_by_object_id_or_ref(sink, intent.target_id)
        if not _is_battlefield_permanent(target):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_kind": "permanent",
                "target_id": intent.target_id,
                "added": {},
                "fizzled": True,
            }
            _log_event(
                sink,
                actor,
                POWERFUL_BROKER_EVENT,
                f"{POWERFUL_BROKER_NAME}: fizzled (permanent {intent.target_id} not on battlefield)",
                details,
            )
            return actor, details
        counters = getattr(target, "counters", None)
        if counters is None:
            counters = {}
            setattr(target, "counters", counters)
        for kind, count in list(counters.items()):
            if isinstance(count, int) and not isinstance(count, bool) and count > 0:
                counters[kind] = count + 1
                added[str(kind)] = 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_kind": intent.target_kind,
        "target_id": intent.target_id,
        "added": added,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        POWERFUL_BROKER_EVENT,
        f"{POWERFUL_BROKER_NAME}: added {len(added)} counter kind(s) to {intent.target_kind} {intent.target_id}",
        details,
    )
    return actor, details


def _execute_rhinos_rampage(
    sink: Any,
    intent: RhinosRampageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    own = _card_by_object_id_or_ref(sink, intent.own_creature_ref)
    opp = _card_by_object_id_or_ref(sink, intent.opponent_creature_ref)

    own_legal = (
        own is not None
        and getattr(own, "controller", None) == actor
        and _is_legal_battlefield_creature(sink, own)
    )
    opp_legal = (
        opp is not None
        and getattr(opp, "controller", None) != actor
        and _is_legal_battlefield_creature(sink, opp)
    )

    pump_applied = False
    if own_legal:
        rider = {
            "kind": RHINOS_RAMPAGE_PUMP_ANNOTATION,
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_object_id": str(getattr(own, "object_id", "") or ""),
            "target_ref": str(own.ref),
            "power_delta": 1,
            "toughness_delta": 0,
            "granted_keywords": [],
            "expires": "end_of_turn",
            "turn_sequence": intent.turn_sequence,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, RHINOS_RAMPAGE_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(dict(rider))
        pump_applied = True

    fought = False
    damage_to_opponent = 0
    damage_to_own = 0
    excess_damage = 0

    if own_legal and opp_legal:
        # Compute effective power AFTER the +1/+0 pump just applied.
        own_power = _effective_int_stat(sink, own, "power")
        opp_power = _effective_int_stat(sink, opp, "power")
        opp_toughness = _effective_int_stat(sink, opp, "toughness")
        opp_marked_before = int(getattr(opp, "marked_damage", 0) or 0)
        opp_dt_before = bool(getattr(opp, "deathtouch_damage", False))
        own_has_dt = "deathtouch" in _card_keywords_lower(sink, own)
        opp_has_dt = "deathtouch" in _card_keywords_lower(sink, opp)

        if own_power > 0:
            damage_to_opponent = own_power
            opp.marked_damage = opp_marked_before + own_power
            if own_has_dt:
                opp.deathtouch_damage = True
            from _quorune_rules_native import committed_lethal_excess

            raw_excess = committed_lethal_excess(
                own_power,
                (opp_toughness, opp_marked_before, opp_dt_before),
                None,
                None,
                own_has_dt,
            )
            excess_damage = int(raw_excess) if isinstance(raw_excess, int) and raw_excess > 0 else 0

        if opp_power > 0:
            damage_to_own = opp_power
            own.marked_damage = int(getattr(own, "marked_damage", 0) or 0) + opp_power
            if opp_has_dt:
                own.deathtouch_damage = True

        fought = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "own_creature_ref": intent.own_creature_ref,
        "opponent_creature_ref": intent.opponent_creature_ref,
        "pump_applied": pump_applied,
        "fought": fought,
        "damage_to_opponent": damage_to_opponent,
        "damage_to_own": damage_to_own,
        "excess_damage": excess_damage,
        "turn_sequence": intent.turn_sequence,
        "fizzled": not own_legal and not opp_legal,
    }
    _log_event(
        sink,
        actor,
        RHINOS_RAMPAGE_EVENT,
        f"{RHINOS_RAMPAGE_NAME}: pump={pump_applied}, fought={fought}, excess={excess_damage}",
        details,
    )
    return actor, details


def _execute_rhinos_rampage_destroy_artifact(
    sink: Any,
    intent: RhinosRampageDestroyArtifactIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.artifact_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": "",
            "destroyed": False,
            "declined": True,
        }
        _log_event(
            sink,
            actor,
            RHINOS_RAMPAGE_DESTROY_EVENT,
            f"{RHINOS_RAMPAGE_NAME}: declined to destroy an artifact",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(sink, intent.artifact_ref)
    if not _is_legal_noncreature_artifact_mv_le_3(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": intent.artifact_ref,
            "destroyed": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            RHINOS_RAMPAGE_DESTROY_EVENT,
            f"{RHINOS_RAMPAGE_NAME}: destroy fizzled ({intent.artifact_ref} is not a legal noncreature artifact with MV <= 3)",
            details,
        )
        return actor, details

    if "indestructible" in _card_keywords_lower(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "artifact_ref": str(target.ref),
            "destroyed": False,
            "indestructible": True,
        }
        _log_event(
            sink,
            actor,
            RHINOS_RAMPAGE_DESTROY_EVENT,
            f"{RHINOS_RAMPAGE_NAME}: {target.ref} is indestructible and was not destroyed",
            details,
        )
        return actor, details

    _move_card_to_graveyard(sink, target, actor)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "artifact_ref": str(target.ref),
        "destroyed": True,
    }
    _log_event(
        sink,
        actor,
        RHINOS_RAMPAGE_DESTROY_EVENT,
        f"{RHINOS_RAMPAGE_NAME}: destroyed artifact {target.ref}",
        details,
    )
    return actor, details


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def execute_p2_b5_31_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PowerfulBrokerIntent):
        return _execute_powerful_broker(sink, intent)
    if isinstance(intent, RhinosRampageIntent):
        return _execute_rhinos_rampage(sink, intent)
    if isinstance(intent, RhinosRampageDestroyArtifactIntent):
        return _execute_rhinos_rampage_destroy_artifact(sink, intent)
    raise TypeError(f"Unsupported p2_b5_31 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_31_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
