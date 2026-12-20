"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-240`` (``p2-b5-60``).

Cards covered:
1. Band Together (``a8631e87-bfc3-463b-bdd1-974ea1d79ae4``)
   - ``Up to two target creatures you control each deal damage equal to their
     power to another target creature.``

2. Time to Feed (``59642d6f-8a25-4f79-9e81-643eac775658``)
   - ``Choose target creature an opponent controls. When that creature dies this
     turn, you gain 3 life. Target creature you control fights that creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BAND_TOGETHER_ORACLE_ID = "a8631e87-bfc3-463b-bdd1-974ea1d79ae4"
BAND_TOGETHER_NAME = "Band Together"
BAND_TOGETHER_TEMPLATE_ID = "p2-b5-60-band-together-v1"
BAND_TOGETHER_OP = "p2_b5_60_band_together"
BAND_TOGETHER_ATTACKERS_OP = "p2_b5_60_band_together_attackers"
BAND_TOGETHER_HANDLER_ID = "choice.p2_b5_60.band_together.v1"
BAND_TOGETHER_ATTACKERS_HANDLER_ID = "choice.p2_b5_60.band_together_attackers.v1"
BAND_TOGETHER_CAPABILITY = "spell.band_together.up_to_two_deal_power_damage_to_another"
BAND_TOGETHER_EVENT = "p2.b5_60.band_together.resolved"

TIME_TO_FEED_ORACLE_ID = "59642d6f-8a25-4f79-9e81-643eac775658"
TIME_TO_FEED_NAME = "Time to Feed"
TIME_TO_FEED_TEMPLATE_ID = "p2-b5-60-time-to-feed-v1"
TIME_TO_FEED_OP = "p2_b5_60_time_to_feed"
TIME_TO_FEED_FIGHTER_OP = "p2_b5_60_time_to_feed_fighter"
TIME_TO_FEED_HANDLER_ID = "choice.p2_b5_60.time_to_feed.v1"
TIME_TO_FEED_FIGHTER_HANDLER_ID = "choice.p2_b5_60.time_to_feed_fighter.v1"
TIME_TO_FEED_CAPABILITY = "spell.time_to_feed.delayed_die_gain_life_and_fight"
TIME_TO_FEED_EVENT = "p2.b5_60.time_to_feed.resolved"
TIME_TO_FEED_DEATH_EVENT = "p2.b5_60.time_to_feed.death_triggered"
TIME_TO_FEED_RIDER_KIND = "p2_b5_60_time_to_feed_death_rider"
TIME_TO_FEED_STATS_KEY = "p2_b5_60_time_to_feed_riders"
TIME_TO_FEED_LIFE_GAIN = 3

P2_B5_60_ORACLE_IDS: dict[str, str] = {
    BAND_TOGETHER_NAME: BAND_TOGETHER_ORACLE_ID,
    TIME_TO_FEED_NAME: TIME_TO_FEED_ORACLE_ID,
}

P2_B5_60_OPS: frozenset[str] = frozenset(
    {
        BAND_TOGETHER_OP,
        BAND_TOGETHER_ATTACKERS_OP,
        TIME_TO_FEED_OP,
        TIME_TO_FEED_FIGHTER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf as _card_record_for


from .semantic_runtime_helpers_02 import shared_card_type_line_4b00b89e as _card_type_line


from .semantic_runtime_helpers_03 import shared_card_types_2a1d806a as _card_types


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
        if ann.get("deathtouch"):
            keywords.add("deathtouch")
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        for kw in ("deathtouch", "indestructible"):
            if kw in ot:
                keywords.add(kw)
    return keywords


from .semantic_runtime_helpers_03 import shared_effective_int_stat_a7bb913a as _effective_int_stat


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


from .semantic_runtime_helpers_01 import shared_is_battlefield_permanent_dba5647e as _is_battlefield_permanent


from .semantic_runtime_helpers_03 import shared_is_legal_battlefield_creature_d5c06a33 as _is_legal_battlefield_creature


# ---------------------------------------------------------------------------
# Public target legality helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_legal_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_own_creatures(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and str(card.ref) != exclude_ref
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


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BandTogetherIntent:
    controller: str
    source_ref: str
    target_creature_ref: str
    attacker_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class TimeToFeedIntent:
    controller: str
    source_ref: str
    opponent_creature_ref: str
    own_creature_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True)
class TimeToFeedDeathTriggerIntent:
    controller: str
    source_ref: str
    target_ref: str
    target_object_id: str
    turn_sequence: int = 0


P2_B5_60_INTENT_TYPES: tuple[type[Any], ...] = (
    BandTogetherIntent,
    TimeToFeedIntent,
    TimeToFeedDeathTriggerIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_band_together(
    sink: Any,
    intent: BandTogetherIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_creature_ref)
    target_legal = _is_legal_battlefield_creature(sink, target)

    if not target_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_creature_ref": intent.target_creature_ref,
            "attacker_refs": list(intent.attacker_refs),
            "damage_dealt": [],
            "total_damage": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            BAND_TOGETHER_EVENT,
            f"{BAND_TOGETHER_NAME}: fizzled (target creature {intent.target_creature_ref} is no longer legal)",
            details,
        )
        return actor, details

    seen: set[str] = set()
    damage_dealt: list[dict[str, Any]] = []
    total_damage = 0

    for attacker_ref in intent.attacker_refs[:2]:
        if attacker_ref in seen or attacker_ref == str(target.ref):
            continue
        seen.add(attacker_ref)
        attacker = _card_by_object_id_or_ref(sink, attacker_ref)
        if (
            attacker is None
            or getattr(attacker, "controller", None) != actor
            or not _is_legal_battlefield_creature(sink, attacker)
        ):
            continue
        power = _effective_int_stat(sink, attacker, "power")
        deathtouch = "deathtouch" in _card_keywords_lower(sink, attacker)
        dealt = power if power > 0 else 0
        if dealt > 0:
            target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + dealt
            if deathtouch:
                target.deathtouch_damage = True
            total_damage += dealt
        damage_dealt.append(
            {
                "attacker_ref": str(attacker.ref),
                "amount": dealt,
                "deathtouch": deathtouch,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_creature_ref": str(target.ref),
        "attacker_refs": list(intent.attacker_refs),
        "damage_dealt": damage_dealt,
        "total_damage": total_damage,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        BAND_TOGETHER_EVENT,
        f"{BAND_TOGETHER_NAME}: dealt {total_damage} total damage to {target.ref} from {len(damage_dealt)} creature(s)",
        details,
    )
    return actor, details


def _execute_time_to_feed(
    sink: Any,
    intent: TimeToFeedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    opp = _card_by_object_id_or_ref(sink, intent.opponent_creature_ref)
    own = _card_by_object_id_or_ref(sink, intent.own_creature_ref)

    opp_legal = (
        opp is not None
        and getattr(opp, "controller", None) != actor
        and _is_legal_battlefield_creature(sink, opp)
    )
    own_legal = (
        own is not None
        and getattr(own, "controller", None) == actor
        and _is_legal_battlefield_creature(sink, own)
    )

    rider_created = False
    if opp_legal:
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            rider = {
                "kind": TIME_TO_FEED_RIDER_KIND,
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_object_id": str(getattr(opp, "object_id", "") or ""),
                "target_ref": str(opp.ref),
                "turn_sequence": intent.turn_sequence,
                "life_gain": TIME_TO_FEED_LIFE_GAIN,
                "triggered": False,
            }
            _ensure_stats_list(pstate, TIME_TO_FEED_STATS_KEY).append(rider)
            rider_created = True

    fought = False
    damage_to_opponent = 0
    damage_to_own = 0
    if own_legal and opp_legal:
        own_power = _effective_int_stat(sink, own, "power")
        opp_power = _effective_int_stat(sink, opp, "power")
        own_has_dt = "deathtouch" in _card_keywords_lower(sink, own)
        opp_has_dt = "deathtouch" in _card_keywords_lower(sink, opp)

        if own_power > 0:
            damage_to_opponent = own_power
            opp.marked_damage = int(getattr(opp, "marked_damage", 0) or 0) + own_power
            if own_has_dt:
                opp.deathtouch_damage = True

        if opp_power > 0:
            damage_to_own = opp_power
            own.marked_damage = int(getattr(own, "marked_damage", 0) or 0) + opp_power
            if opp_has_dt:
                own.deathtouch_damage = True

        fought = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_creature_ref": intent.opponent_creature_ref,
        "own_creature_ref": intent.own_creature_ref,
        "rider_created": rider_created,
        "fought": fought,
        "damage_to_opponent": damage_to_opponent,
        "damage_to_own": damage_to_own,
        "turn_sequence": intent.turn_sequence,
        "fizzled": not opp_legal and not own_legal,
    }
    _log_event(
        sink,
        actor,
        TIME_TO_FEED_EVENT,
        f"{TIME_TO_FEED_NAME}: rider_created={rider_created}, fought={fought}",
        details,
    )
    return actor, details


def _execute_time_to_feed_death_trigger(
    sink: Any,
    intent: TimeToFeedDeathTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)
    pstate = getattr(state, "players", {}).get(actor)
    gained = 0
    if pstate is not None:
        riders = _ensure_stats_list(pstate, TIME_TO_FEED_STATS_KEY)
        for rider in riders:
            if rider.get("triggered"):
                continue
            if rider.get("source_ref") != intent.source_ref:
                continue
            if rider.get("turn_sequence") != cur_turn:
                continue
            if intent.target_ref and rider.get("target_ref") == intent.target_ref:
                rider["triggered"] = True
                gained += int(rider.get("life_gain", TIME_TO_FEED_LIFE_GAIN) or 0)
                break
            if intent.target_object_id and rider.get("target_object_id") == intent.target_object_id:
                rider["triggered"] = True
                gained += int(rider.get("life_gain", TIME_TO_FEED_LIFE_GAIN) or 0)
                break
        if gained > 0:
            pstate.life = int(getattr(pstate, "life", 0) or 0) + gained

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "target_object_id": intent.target_object_id,
        "turn_sequence": cur_turn,
        "life_gained": gained,
    }
    _log_event(
        sink,
        actor,
        TIME_TO_FEED_DEATH_EVENT,
        f"{TIME_TO_FEED_NAME}: delayed death trigger gained {gained} life",
        details,
    )
    return actor, details


def trigger_time_to_feed_riders_for_death(
    sink: Any,
    *,
    target_ref: str = "",
    target_object_id: str = "",
    turn_sequence: int | None = None,
) -> int:
    """Resolve any active Time to Feed delayed triggers matching a creature death.

    Returns total life gained across all matching untriggered riders this turn.
    """
    state = _resolve_state(sink)
    cur_turn = _current_turn_sequence(sink) if turn_sequence is None else turn_sequence
    total_gained = 0
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(TIME_TO_FEED_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or rider.get("triggered"):
                continue
            if rider.get("turn_sequence") != cur_turn:
                continue
            ref_match = bool(target_ref) and rider.get("target_ref") == target_ref
            oid_match = bool(target_object_id) and rider.get("target_object_id") == target_object_id
            if not (ref_match or oid_match):
                continue
            _, details = _execute_time_to_feed_death_trigger(
                sink,
                TimeToFeedDeathTriggerIntent(
                    controller=str(rider.get("controller") or seat),
                    source_ref=str(rider.get("source_ref") or ""),
                    target_ref=str(rider.get("target_ref") or target_ref),
                    target_object_id=str(rider.get("target_object_id") or target_object_id),
                    turn_sequence=cur_turn,
                ),
            )
            total_gained += int(details.get("life_gained", 0) or 0)
    return total_gained


def execute_p2_b5_60_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BandTogetherIntent):
        return _execute_band_together(sink, intent)
    if isinstance(intent, TimeToFeedIntent):
        return _execute_time_to_feed(sink, intent)
    if isinstance(intent, TimeToFeedDeathTriggerIntent):
        return _execute_time_to_feed_death_trigger(sink, intent)
    raise TypeError(f"Unsupported p2_b5_60 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_60_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_60_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
