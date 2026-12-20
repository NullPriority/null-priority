"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-221`` (``p2-b5-41``).

Cards covered:
1. Splinter & Leo, Father & Son (``c01095ba-b9c9-44e0-97d1-35cc47c4ed04``)
   - ``When Splinter & Leo enter, choose one or both. Each mode must target a different player.``
     - ``Target player creates a 2/2 red Mutant creature token.``
     - ``Put a +1/+1 counter on each other creature target player controls.``

2. Study the Classics (``bfff503e-3d16-436c-afe5-ec6a03794725``)
   - ``Put a +1/+1 counter on target creature, then double the number of +1/+1 counters on it. You gain life equal to the number of +1/+1 counters on that creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..model import CardInstance

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPLINTER_LEO_ORACLE_ID = "c01095ba-b9c9-44e0-97d1-35cc47c4ed04"
SPLINTER_LEO_NAME = "Splinter & Leo, Father & Son"
SPLINTER_LEO_TEMPLATE_ID = "p2-b5-41-splinter-leo-v1"
SPLINTER_LEO_TOKEN_TEMPLATE_ID = "p2-b5-41-splinter-leo-token-v1"
SPLINTER_LEO_COUNTERS_TEMPLATE_ID = "p2-b5-41-splinter-leo-counters-v1"
SPLINTER_LEO_OP = "p2_b5_41_splinter_leo"
SPLINTER_LEO_TOKEN_OP = "p2_b5_41_splinter_leo_token"
SPLINTER_LEO_COUNTERS_OP = "p2_b5_41_splinter_leo_counters"
SPLINTER_LEO_HANDLER_ID = "choice.p2_b5_41.splinter_leo.v1"
SPLINTER_LEO_TOKEN_HANDLER_ID = "choice.p2_b5_41.splinter_leo_token.v1"
SPLINTER_LEO_COUNTERS_HANDLER_ID = "choice.p2_b5_41.splinter_leo_counters.v1"
SPLINTER_LEO_CAPABILITY = "trigger.etb.splinter_leo_choose_one_or_both_distinct_players"
SPLINTER_LEO_STATS_KEY = "p2_b5_41_splinter_leo_records"
SPLINTER_LEO_EVENT = "p2.b5_41.splinter_leo.resolved"

SPLINTER_MODE_TOKEN_ONLY = "token_only"
SPLINTER_MODE_COUNTERS_ONLY = "counters_only"
SPLINTER_MODE_BOTH = "both"
SPLINTER_SINGLE_MODES: tuple[str, ...] = (SPLINTER_MODE_TOKEN_ONLY, SPLINTER_MODE_COUNTERS_ONLY)
SPLINTER_ALL_MODES: tuple[str, ...] = (
    SPLINTER_MODE_TOKEN_ONLY,
    SPLINTER_MODE_COUNTERS_ONLY,
    SPLINTER_MODE_BOTH,
)

STUDY_CLASSICS_ORACLE_ID = "bfff503e-3d16-436c-afe5-ec6a03794725"
STUDY_CLASSICS_NAME = "Study the Classics"
STUDY_CLASSICS_TEMPLATE_ID = "p2-b5-41-study-the-classics-v1"
STUDY_CLASSICS_OP = "p2_b5_41_study_the_classics"
STUDY_CLASSICS_HANDLER_ID = "choice.p2_b5_41.study_the_classics.v1"
STUDY_CLASSICS_CAPABILITY = "spell.study_the_classics.counter_double_gain_life"
STUDY_CLASSICS_STATS_KEY = "p2_b5_41_study_the_classics_records"
STUDY_CLASSICS_EVENT = "p2.b5_41.study_the_classics.resolved"

P2_B5_41_ORACLE_IDS: dict[str, str] = {
    SPLINTER_LEO_NAME: SPLINTER_LEO_ORACLE_ID,
    STUDY_CLASSICS_NAME: STUDY_CLASSICS_ORACLE_ID,
}

P2_B5_41_OPS: frozenset[str] = frozenset(
    {
        SPLINTER_LEO_OP,
        SPLINTER_LEO_TOKEN_OP,
        SPLINTER_LEO_COUNTERS_OP,
        STUDY_CLASSICS_OP,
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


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
    ann_type_line = ""
    if isinstance(annotations, Mapping):
        ann_type_line = str(annotations.get("type_line") or "")
    return {
        "name": name,
        "type_line": str(getattr(card, "type_line", "") or ann_type_line or ""),
        "power": getattr(card, "printed_power", None),
        "toughness": getattr(card, "printed_toughness", None),
        "keywords": list(getattr(card, "keywords", ()) or ()),
        "colors": list(getattr(card, "colors", ()) or ()),
    }


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return "creature" in types


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(host_or_query, card)


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        card.counters = counters
    return counters


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _next_token_id_and_ref(state: Any) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while str(idx) in cards or f"tok_{idx}" in cards:
        idx += 1
    oid = f"tok_{idx}"
    return oid, f"token:{oid}"


def _create_mutant_token(sink: Any, target_player: str) -> str:
    """Create a 2/2 red Mutant creature token under ``target_player``'s control."""
    state = _resolve_state(sink)
    if callable(getattr(sink, "create_token_intent", None)) and callable(
        getattr(sink, "_next_object_id", None)
    ):
        from ..token_creation import create_tokens

        created = create_tokens(
            sink,
            target_player,
            name="Mutant",
            quantity=1,
            tapped=False,
            characteristics={
                "types": ["Creature"],
                "subtypes": ["Mutant"],
                "colors": ["R"],
                "power": 2,
                "toughness": 2,
            },
            reason=SPLINTER_LEO_NAME,
        )
        if created:
            return str(created[0])

    oid, ref = _next_token_id_and_ref(state)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name="Mutant",
        owner=target_player,
        controller=target_player,
        zone="battlefield",
        is_token=True,
        marked_damage=0,
        annotations={
            "type_line": "Creature — Mutant",
            "power": 2,
            "toughness": 2,
            "colors": ["R"],
            "token_source": SPLINTER_LEO_NAME,
        },
    )
    state.cards[oid] = token
    pstate = state.players.get(target_player)
    if pstate is not None:
        pstate.zones.setdefault("battlefield", []).append(oid)
    return ref


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_in_game(
    host_or_query: Any,
    *,
    excluded_players: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return in-game player seats in turn order, excluding ``excluded_players``."""
    state = _resolve_state(host_or_query)
    excluded = {str(s) for s in excluded_players if s}
    players = getattr(state, "players", None) or {}
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    seats: list[str] = []
    seen: set[str] = set()
    for seat in turn_order:
        if seat in seen or seat in excluded:
            continue
        seen.add(seat)
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            seats.append(str(seat))
    for seat, pstate in players.items():
        if seat in seen or seat in excluded:
            continue
        if pstate is not None and getattr(pstate, "in_game", True):
            seats.append(str(seat))
    return tuple(seats)


def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoTokenIntent:
    source_ref: str
    controller: str
    target_player: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class SplinterLeoCountersIntent:
    source_ref: str
    controller: str
    target_player: str
    excluded_players: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class StudyTheClassicsIntent:
    source_ref: str
    controller: str
    target_ref: str
    turn_sequence: int = 0


P2_B5_41_INTENT_TYPES = (
    SplinterLeoTokenIntent,
    SplinterLeoCountersIntent,
    StudyTheClassicsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_41_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_41_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op in (SPLINTER_LEO_OP, SPLINTER_LEO_TOKEN_OP, SPLINTER_LEO_COUNTERS_OP):
        excluded = tuple(str(s) for s in (raw_effect.get("excluded_players") or ()) if s)
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_players": list(legal_players_in_game(host, excluded_players=excluded)),
            "turn_sequence": turn_seq,
        }

    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_splinter_leo_token(
    sink: Any,
    intent: SplinterLeoTokenIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target_player = intent.target_player
    pstate = getattr(state, "players", {}).get(target_player)
    if pstate is None or not getattr(pstate, "in_game", True):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": "token",
            "target_player": target_player,
            "fizzled": True,
            "token_ref": None,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            SPLINTER_LEO_EVENT,
            f"{SPLINTER_LEO_NAME} (token): fizzled (player {target_player!r} is not in game)",
            details,
        )
        return actor, details

    token_ref = _create_mutant_token(sink, target_player)
    record = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": "token",
        "target_player": target_player,
        "token_ref": token_ref,
        "token_name": "Mutant",
        "token_power": 2,
        "token_toughness": 2,
        "token_colors": ["R"],
        "token_subtypes": ["Mutant"],
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = getattr(state, "players", {}).get(actor)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, SPLINTER_LEO_STATS_KEY).append(record)
    _log_event(
        sink,
        actor,
        SPLINTER_LEO_EVENT,
        f"{SPLINTER_LEO_NAME}: {target_player} created a 2/2 red Mutant token ({token_ref})",
        record,
    )
    return actor, record


def _execute_splinter_leo_counters(
    sink: Any,
    intent: SplinterLeoCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target_player = intent.target_player
    pstate = getattr(state, "players", {}).get(target_player)
    if (
        pstate is None
        or not getattr(pstate, "in_game", True)
        or (target_player in intent.excluded_players)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": "counters",
            "target_player": target_player,
            "fizzled": True,
            "affected_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            SPLINTER_LEO_EVENT,
            f"{SPLINTER_LEO_NAME} (counters): fizzled (player {target_player!r} is illegal)",
            details,
        )
        return actor, details

    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    source_oid = str(getattr(source_card, "object_id", "") or "")
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []
    for oid in list(pstate.zones.get("battlefield", ())):
        card = cards.get(oid)
        if card is None:
            continue
        if getattr(card, "controller", None) != target_player:
            continue
        if not _card_is_creature(sink, card):
            continue
        # Exclude Splinter & Leo itself ("each other creature")
        card_oid = str(getattr(card, "object_id", "") or "")
        card_ref = str(getattr(card, "ref", "") or "")
        if (source_oid and card_oid == source_oid) or (
            intent.source_ref and card_ref == intent.source_ref
        ):
            continue
        counters = _ensure_counters_dict(card)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        affected_refs.append(card_ref)

    record = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": "counters",
        "target_player": target_player,
        "affected_refs": affected_refs,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = getattr(state, "players", {}).get(actor)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, SPLINTER_LEO_STATS_KEY).append(record)
    _log_event(
        sink,
        actor,
        SPLINTER_LEO_EVENT,
        f"{SPLINTER_LEO_NAME}: put a +1/+1 counter on {len(affected_refs)} other creature(s) {target_player} controls",
        record,
    )
    return actor, record


def _execute_study_the_classics(
    sink: Any,
    intent: StudyTheClassicsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "counters_before": 0,
            "counters_after_add": 0,
            "counters_added_by_double": 0,
            "counters_final": 0,
            "life_gained": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            STUDY_CLASSICS_EVENT,
            f"{STUDY_CLASSICS_NAME}: fizzled (target {intent.target_ref!r} is not a legal creature)",
            details,
        )
        return actor, details

    counters = _ensure_counters_dict(target)
    before = int(counters.get("+1/+1", 0) or 0)
    # 1. Put a +1/+1 counter on target creature.
    after_add = before + 1
    # 2. Double the number of +1/+1 counters on it.
    added_by_double = after_add
    final_count = after_add + added_by_double
    counters["+1/+1"] = final_count

    # 3. You gain life equal to the number of +1/+1 counters on that creature.
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        pstate.life = int(getattr(pstate, "life", 0) or 0) + final_count

    record = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "counters_before": before,
        "counters_after_add": after_add,
        "counters_added_by_double": added_by_double,
        "counters_final": final_count,
        "life_gained": final_count,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STUDY_CLASSICS_STATS_KEY).append(record)
    _log_event(
        sink,
        actor,
        STUDY_CLASSICS_EVENT,
        f"{STUDY_CLASSICS_NAME}: {target.ref} went from {before} to {final_count} +1/+1 counter(s); {actor} gained {final_count} life",
        record,
    )
    return actor, record


def execute_p2_b5_41_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SplinterLeoTokenIntent):
        return _execute_splinter_leo_token(sink, intent)
    if isinstance(intent, SplinterLeoCountersIntent):
        return _execute_splinter_leo_counters(sink, intent)
    if isinstance(intent, StudyTheClassicsIntent):
        return _execute_study_the_classics(sink, intent)
    raise TypeError(f"Unsupported p2_b5_41 intent: {type(intent).__name__}")
