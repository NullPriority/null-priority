"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-270`` (``p2-b6-30``).

Cards covered:
1. Storm the Seedcore (``ae7643ea-ef1c-43a3-9605-4e8585239ea3``)
   - ``Distribute four +1/+1 counters among up to four target creatures you
     control. Creatures you control gain vigilance and trample until end of
     turn.``

2. Foray of Orcs (``60bfcaef-9014-4707-b681-cc3920bf223e``)
   - ``Amass Orcs 2. When you do, Foray of Orcs deals X damage to target
     creature an opponent controls, where X is the amassed Army's power.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from .op_guarded_effect_binder import make_op_guarded_effect_binder
from .card_type_queries import card_record_for as shared_card_record_for
from .zone_target_queries import legal_battlefield_creatures_for_relation as shared_legal_battlefield_creatures_for_relation

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STORM_SEEDCORE_ORACLE_ID = "ae7643ea-ef1c-43a3-9605-4e8585239ea3"
STORM_SEEDCORE_NAME = "Storm the Seedcore"
STORM_SEEDCORE_TEMPLATE_ID = "p2-b6-30-storm-the-seedcore-v1"
STORM_SEEDCORE_OP = "p2_b6_30_storm_the_seedcore"
STORM_SEEDCORE_HANDLER_ID = "choice.p2_b6_30.storm_the_seedcore.v1"
STORM_SEEDCORE_CAPABILITY = "spell.storm_the_seedcore.distribute_counters_vigilance_trample"
STORM_SEEDCORE_EVENT = "p2.b6_30.storm_the_seedcore.resolved"
STORM_SEEDCORE_STATS_KEY = "p2_b6_30_storm_the_seedcore_riders"
STORM_SEEDCORE_TOTAL_COUNTERS = 4
STORM_SEEDCORE_MAX_TARGETS = 4
STORM_SEEDCORE_KEYWORDS = ("vigilance", "trample")

FORAY_OF_ORCS_ORACLE_ID = "60bfcaef-9014-4707-b681-cc3920bf223e"
FORAY_OF_ORCS_NAME = "Foray of Orcs"
FORAY_OF_ORCS_TEMPLATE_ID = "p2-b6-30-foray-of-orcs-v1"
FORAY_OF_ORCS_OP = "p2_b6_30_foray_of_orcs"
FORAY_OF_ORCS_DAMAGE_OP = "p2_b6_30_foray_of_orcs_damage"
FORAY_OF_ORCS_HANDLER_ID = "choice.p2_b6_30.foray_of_orcs.v1"
FORAY_OF_ORCS_DAMAGE_HANDLER_ID = "choice.p2_b6_30.foray_of_orcs_damage.v1"
FORAY_OF_ORCS_CAPABILITY = "spell.foray_of_orcs.amass_orcs_2_reflexive_damage"
FORAY_OF_ORCS_AMASS_EVENT = "p2.b6_30.foray_of_orcs.amassed"
FORAY_OF_ORCS_DAMAGE_EVENT = "p2.b6_30.foray_of_orcs.damage_dealt"
FORAY_AMASS_STATS_KEY = "p2_b6_30_foray_of_orcs_amass"
FORAY_AMASS_AMOUNT = 2
FORAY_CREATE_ARMY_OPTION = "create_new_orc_army"

P2_B6_30_ORACLE_IDS: dict[str, str] = {
    STORM_SEEDCORE_NAME: STORM_SEEDCORE_ORACLE_ID,
    FORAY_OF_ORCS_NAME: FORAY_OF_ORCS_ORACLE_ID,
}

P2_B6_30_OPS: frozenset[str] = frozenset(
    {
        STORM_SEEDCORE_OP,
        FORAY_OF_ORCS_OP,
        FORAY_OF_ORCS_DAMAGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    seq = getattr(state, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    turn_history = getattr(state, "turn_history", None)
    hist_seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(hist_seq, int) and not isinstance(hist_seq, bool):
        return hist_seq
    return 0


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    return shared_card_record_for(host_or_query, card, by_oid_mode="direct", lookup_mode="direct")


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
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


from ..characteristic_evaluation import type_parts


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _card_subtypes(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    seen: set[str] = set()
    if tl:
        for st in type_parts(tl)[1]:
            val = str(st).lower()
            if val:
                seen.add(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("subtypes", "granted_subtypes"):
            raw = ann.get(key)
            if isinstance(raw, (list, tuple, set, frozenset)):
                for st in raw:
                    val = str(st).strip().lower()
                    if val:
                        seen.add(val)
    return frozenset(seen)


def _effective_power(host_or_query: Any, card: Any) -> int:
    """Compute effective power including +1/+1, -1/-1 counters and EOT deltas."""
    def _parse_int(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    total = 0
    if card is not None:
        base: int | None = None
        oid = getattr(card, "object_id", None)
        if host_or_query is not None and oid and callable(fn := getattr(host_or_query, "effective_power", None)):
            try:
                base = _parse_int(fn(str(oid)))
            except Exception:
                pass
        if base is None:
            ann = getattr(card, "annotations", None)
            if isinstance(ann, Mapping):
                base = _parse_int(ann.get("power"))
        if base is None and (rec := _card_record_for(host_or_query, card)) is not None:
            base = _parse_int(getattr(rec, "power", None))
        total = 0 if base is None else base
        cmap = getattr(card, "counters", None)
        if isinstance(cmap, Mapping):
            total += (_parse_int(cmap.get("+1/+1")) or 0) - (_parse_int(cmap.get("-1/-1")) or 0)
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping) or entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get("power_delta")
            if isinstance(d, int) and not isinstance(d, bool):
                total += d
    return total


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    ann = getattr(state, "annotations", None)
    if isinstance(ann, list):
        return ann
    if isinstance(ann, dict):
        bucket = ann.setdefault("p2_b6_30_riders", [])
        if not isinstance(bucket, list):
            bucket = []
            ann["p2_b6_30_riders"] = bucket
        return bucket
    return []


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event
from ..characteristic_evaluation import type_parts
from ..object_query import is_battlefield_creature


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    return is_battlefield_creature(host_or_query, card, types_fn=_card_types)


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    return shared_legal_battlefield_creatures_for_relation(host_or_query, controller, match_controller=True, resolve_state_fn=_resolve_state, is_battlefield_creature_fn=_is_battlefield_creature)


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    return shared_legal_battlefield_creatures_for_relation(host_or_query, controller, match_controller=False, resolve_state_fn=_resolve_state, is_battlefield_creature_fn=_is_battlefield_creature)


def legal_controlled_armies(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and "army" in _card_subtypes(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def storm_seedcore_granted_keywords(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    turn_sequence: int | None = None,
) -> frozenset[str]:
    """Return keywords granted to ``card_ref`` by Storm the Seedcore this turn."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return frozenset()
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(STORM_SEEDCORE_STATS_KEY) or ()
    granted: set[str] = set()
    for rider in riders:
        if not isinstance(rider, Mapping):
            continue
        if rider.get("target_ref") != card_ref:
            continue
        if rider.get("expires") == "end_of_turn" and rider.get("turn_sequence") != cur_turn:
            continue
        for kw in rider.get("granted_keywords") or ():
            granted.add(str(kw).lower())
    return frozenset(granted)


def latest_foray_amass_record(host_or_query: Any, controller: str, source_ref: str) -> Mapping[str, Any] | None:
    """Return the latest Foray of Orcs amass record for ``source_ref``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    records = stats.get(FORAY_AMASS_STATS_KEY) or ()
    for rec in reversed(records):
        if isinstance(rec, Mapping) and rec.get("source_ref") == source_ref:
            return rec
    return None


def predict_amassed_army_power(host_or_query: Any, controller: str, army_ref: str) -> int:
    """Predict the Army's power right after amassing Orcs 2."""
    if not army_ref:
        return FORAY_AMASS_AMOUNT
    army = _card_by_object_id_or_ref(host_or_query, army_ref)
    if army is None or getattr(army, "controller", None) != controller:
        return FORAY_AMASS_AMOUNT
    return _effective_power(host_or_query, army) + FORAY_AMASS_AMOUNT


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StormTheSeedcoreIntent:
    controller: str
    source_ref: str
    allocations: tuple[tuple[str, int], ...]
    turn_sequence: int
    capability: str = STORM_SEEDCORE_CAPABILITY


@dataclass(frozen=True)
class ForayOfOrcsAmassIntent:
    controller: str
    source_ref: str
    army_ref: str
    turn_sequence: int
    capability: str = FORAY_OF_ORCS_CAPABILITY


@dataclass(frozen=True)
class ForayOfOrcsDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    army_ref: str
    damage: int
    turn_sequence: int
    capability: str = FORAY_OF_ORCS_CAPABILITY


P2_B6_30_INTENT_TYPES = (
    StormTheSeedcoreIntent,
    ForayOfOrcsAmassIntent,
    ForayOfOrcsDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_storm_the_seedcore(
    sink: Any,
    intent: StormTheSeedcoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    counters_placed: dict[str, int] = {}
    skipped_targets: list[str] = []

    for target_ref, amount in intent.allocations:
        if amount <= 0:
            continue
        card = _card_by_object_id_or_ref(sink, target_ref)
        if (
            card is None
            or getattr(card, "controller", None) != actor
            or not _is_battlefield_creature(sink, card)
        ):
            # CR 601.2d / 608.2b: illegal targets are skipped; counters are not reassigned.
            skipped_targets.append(target_ref)
            continue
        counters = getattr(card, "counters", None)
        if counters is None:
            counters = {}
            setattr(card, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + amount
        counters_placed[str(card.ref)] = counters_placed.get(str(card.ref), 0) + amount

    granted_refs: list[str] = []
    pstate = (getattr(state, "players", None) or {}).get(actor)
    all_controlled = legal_controlled_creatures(sink, actor)
    for ref in all_controlled:
        card = _card_by_ref(sink, ref)
        rider = {
            "kind": "storm_the_seedcore_keywords",
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_object_id": str(getattr(card, "object_id", "") or ""),
            "target_ref": ref,
            "granted_keywords": list(STORM_SEEDCORE_KEYWORDS),
            "expires": "end_of_turn",
            "turn_sequence": intent.turn_sequence,
        }
        if pstate is not None:
            _ensure_stats_list(pstate, STORM_SEEDCORE_STATS_KEY).append(rider)
        _ensure_annotations_list(state).append(dict(rider))
        granted_refs.append(ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "counters_placed": counters_placed,
        "total_counters_placed": sum(counters_placed.values()),
        "skipped_targets": skipped_targets,
        "granted_keywords": list(STORM_SEEDCORE_KEYWORDS),
        "granted_refs": granted_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        STORM_SEEDCORE_EVENT,
        f"{STORM_SEEDCORE_NAME}: placed {details['total_counters_placed']} +1/+1 counter(s); granted vigilance & trample to {len(granted_refs)} creature(s)",
        details,
    )
    return actor, details


def _create_orc_army_token(
    sink: Any,
    actor: str,
    source_ref: str,
    turn_sequence: int,
) -> Any:
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    cards = state.cards
    source_card = _card_by_object_id_or_ref(sink, source_ref)
    token_oracle_id = (
        str(getattr(source_card, "oracle_id", "") or "")
        or FORAY_OF_ORCS_ORACLE_ID
    )
    idx = 1
    while f"token_orc_army_{idx}" in cards:
        idx += 1
    oid = f"token_orc_army_{idx}"
    token = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=token_oracle_id,
        printed_name="Orc Army",
        marked_damage=0,
        annotations={
            "type_line": "Token Creature \u2014 Orc Army",
            "colors": ["B"],
            "power": 0,
            "toughness": 0,
            "subtypes": ["Orc", "Army"],
            "is_token": True,
        },
        zone="battlefield",
        owner=actor,
        controller=actor,
        is_token=True,
        entered_battlefield_turn_sequence=turn_sequence,
    )
    token.counters = {"+1/+1": FORAY_AMASS_AMOUNT}
    cards[oid] = token
    pstate = state.players.get(actor)
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _execute_foray_of_orcs_amass(
    sink: Any,
    intent: ForayOfOrcsAmassIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    created_token = False
    army_card: Any | None = None

    if intent.army_ref:
        candidate = _card_by_object_id_or_ref(sink, intent.army_ref)
        if (
            candidate is not None
            and getattr(candidate, "controller", None) == actor
            and _is_battlefield_creature(sink, candidate)
            and "army" in _card_subtypes(sink, candidate)
        ):
            army_card = candidate

    if army_card is None:
        army_card = _create_orc_army_token(sink, actor, intent.source_ref, intent.turn_sequence)
        created_token = True
    else:
        counters = getattr(army_card, "counters", None)
        if counters is None:
            counters = {}
            setattr(army_card, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + FORAY_AMASS_AMOUNT
        ann = getattr(army_card, "annotations", None)
        if isinstance(ann, dict):
            granted_subs = list(ann.get("granted_subtypes") or [])
            if "Orc" not in granted_subs and "orc" not in _card_subtypes(sink, army_card):
                granted_subs.append("Orc")
            ann["granted_subtypes"] = granted_subs

    amassed_power = _effective_power(sink, army_card)
    record = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "army_ref": str(army_card.ref),
        "army_object_id": str(army_card.object_id),
        "created_token": created_token,
        "counters_added": FORAY_AMASS_AMOUNT,
        "amassed_power": amassed_power,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, FORAY_AMASS_STATS_KEY).append(record)

    _log_event(
        sink,
        actor,
        FORAY_OF_ORCS_AMASS_EVENT,
        f"{FORAY_OF_ORCS_NAME}: amassed Orcs {FORAY_AMASS_AMOUNT} onto {army_card.ref} (power {amassed_power})",
        record,
    )
    return actor, record


def _execute_foray_of_orcs_damage(
    sink: Any,
    intent: ForayOfOrcsDamageIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "controller", None) == actor
        or not _is_battlefield_creature(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "army_ref": intent.army_ref,
            "damage": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FORAY_OF_ORCS_DAMAGE_EVENT,
            f"{FORAY_OF_ORCS_NAME}: damage fizzled ({intent.target_ref} is not a legal opponent creature)",
            details,
        )
        return actor, details

    # Determine X: prefer live power of the amassed Army, else LKI from amass record.
    damage = intent.damage
    rec = latest_foray_amass_record(sink, actor, intent.source_ref)
    army_ref = intent.army_ref or (str(rec.get("army_ref", "")) if rec else "")
    army = _card_by_object_id_or_ref(sink, army_ref) if army_ref else None
    if army is not None and _is_battlefield_creature(sink, army):
        damage = _effective_power(sink, army)
    elif rec is not None and isinstance(rec.get("amassed_power"), int):
        damage = int(rec["amassed_power"])

    damage = max(0, int(damage))
    if damage > 0:
        target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + damage

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "army_ref": army_ref,
        "damage": damage,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FORAY_OF_ORCS_DAMAGE_EVENT,
        f"{FORAY_OF_ORCS_NAME}: dealt {damage} damage to {target.ref}",
        details,
    )
    return actor, details


def execute_p2_b6_30_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StormTheSeedcoreIntent):
        return _execute_storm_the_seedcore(sink, intent)
    if isinstance(intent, ForayOfOrcsAmassIntent):
        return _execute_foray_of_orcs_amass(sink, intent)
    if isinstance(intent, ForayOfOrcsDamageIntent):
        return _execute_foray_of_orcs_damage(sink, intent)
    raise TypeError(f"Unsupported p2_b6_30 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

bind_p2_b6_30_effect = make_op_guarded_effect_binder(P2_B6_30_OPS, _bind_source_fields)
