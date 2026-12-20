"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-247`` (``p2-b6-07``).

Cards covered:
1. Pyrophobia (``fa70903d-3c8b-49f7-8817-f708b5ba250f``)
   - ``Pyrophobia deals 3 damage to target creature. Cowards can't block this
     turn.``

2. Trueheart Twins (``5d3be0d2-0940-4904-9f12-de592c990bdb``)
   - ``You may exert this creature as it attacks.``
   - ``Whenever you exert a creature, creatures you control get +1/+0 until end
     of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PYROPHOBIA_ORACLE_ID = "fa70903d-3c8b-49f7-8817-f708b5ba250f"
PYROPHOBIA_NAME = "Pyrophobia"
PYROPHOBIA_TEMPLATE_ID = "p2-b6-07-pyrophobia-v1"
PYROPHOBIA_OP = "p2_b6_07_pyrophobia"
PYROPHOBIA_HANDLER_ID = "choice.p2_b6_07.pyrophobia.v1"
PYROPHOBIA_CAPABILITY = "spell.pyrophobia.deal_3_damage_cowards_cant_block"
PYROPHOBIA_EVENT = "p2.b6_07.pyrophobia.resolved"
PYROPHOBIA_DAMAGE_AMOUNT = 3
PYROPHOBIA_STATS_KEY = "p2_b6_07_cowards_cant_block"

TRUEHEART_TWINS_ORACLE_ID = "5d3be0d2-0940-4904-9f12-de592c990bdb"
TRUEHEART_TWINS_NAME = "Trueheart Twins"
TRUEHEART_TWINS_EXERT_TEMPLATE_ID = "p2-b6-07-trueheart-twins-exert-v1"
TRUEHEART_TWINS_PUMP_TEMPLATE_ID = "p2-b6-07-trueheart-twins-pump-v1"
TRUEHEART_TWINS_EXERT_OP = "p2_b6_07_trueheart_twins_exert"
TRUEHEART_TWINS_PUMP_OP = "p2_b6_07_trueheart_twins_pump"
TRUEHEART_TWINS_EXERT_HANDLER_ID = "choice.p2_b6_07.trueheart_twins_exert.v1"
TRUEHEART_TWINS_PUMP_HANDLER_ID = "choice.p2_b6_07.trueheart_twins_pump.v1"
TRUEHEART_TWINS_EXERT_CAPABILITY = "static.trueheart_twins.optional_attack_exert"
TRUEHEART_TWINS_PUMP_CAPABILITY = "trigger.trueheart_twins.exert_creature_team_pump"
TRUEHEART_TWINS_EXERT_EVENT = "p2.b6_07.trueheart_twins.exerted"
TRUEHEART_TWINS_PUMP_EVENT = "p2.b6_07.trueheart_twins.pumped"
TRUEHEART_TWINS_PUMP_ANNOTATION = "p2_b6_07_trueheart_twins_pump"
TRUEHEART_TWINS_STATS_KEY = "p2_b6_07_trueheart_twins_riders"
TRUEHEART_OPTION_EXERT = "exert"
TRUEHEART_OPTION_DECLINE = "decline"

P2_B6_07_ORACLE_IDS: dict[str, str] = {
    PYROPHOBIA_NAME: PYROPHOBIA_ORACLE_ID,
    TRUEHEART_TWINS_NAME: TRUEHEART_TWINS_ORACLE_ID,
}

P2_B6_07_OPS: frozenset[str] = frozenset(
    {
        PYROPHOBIA_OP,
        TRUEHEART_TWINS_EXERT_OP,
        TRUEHEART_TWINS_PUMP_OP,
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


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    type_line = ""
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        type_line = str(getattr(rec, "type_line", "") or "")
    if not type_line:
        annotations = getattr(card, "annotations", None) or {}
        if isinstance(annotations, Mapping):
            type_line = str(annotations.get("type_line", "") or "")
    if not type_line:
        type_line = str(getattr(card, "type_line", "") or "")
    types, subtypes, supertypes = type_parts(type_line)
    return set(types), set(subtypes), set(supertypes)


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_coward(host_or_query: Any, card: Any) -> bool:
    _, subtypes, _ = _card_type_parts(host_or_query, card)
    return "coward" in subtypes


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_creature_on_battlefield(host_or_query, card)
    ]
    return tuple(sorted(refs))


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def cowards_cant_block_active(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a Pyrophobia 'Cowards can't block this turn' rider is active."""
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(PYROPHOBIA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if isinstance(rider, Mapping) and rider.get("turn_sequence") == cur_turn:
                return True
    return False


def cowards_can_block(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return False if ``card`` is a Coward while Pyrophobia's restriction is active."""
    if not _is_coward(host_or_query, card):
        return True
    return not cowards_cant_block_active(host_or_query, turn_sequence=turn_sequence)


def trueheart_twins_pump_bonus(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return total ``(power_delta, toughness_delta)`` from Trueheart Twins for this turn."""
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return (0, 0)
    entries = annotations.get(TRUEHEART_TWINS_PUMP_ANNOTATION)
    if not isinstance(entries, list):
        return (0, 0)
    power_total = 0
    toughness_total = 0
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("turn_sequence") != cur_turn:
            continue
        power_total += int(entry.get("power_delta", 0) or 0)
        toughness_total += int(entry.get("toughness_delta", 0) or 0)
    return (power_total, toughness_total)


def _apply_damage_to_creature(sink: Any, actor: str, target: Any, amount: int) -> int:
    if amount <= 0:
        return 0
    current = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = current + amount
    return amount


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyrophobiaIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    turn_sequence: int | None = None


@dataclass(frozen=True, slots=True)
class TrueheartTwinsExertIntent:
    controller: str
    source_ref: str
    turn_sequence: int | None = None


@dataclass(frozen=True, slots=True)
class TrueheartTwinsPumpIntent:
    controller: str
    source_ref: str
    exerted_ref: str = ""
    turn_sequence: int | None = None


P2_B6_07_INTENT_TYPES = (
    PyrophobiaIntent,
    TrueheartTwinsExertIntent,
    TrueheartTwinsPumpIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_pyrophobia(sink: Any, intent: PyrophobiaIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    target = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    target_legal = target is not None and _is_creature_on_battlefield(sink, target)

    if not target_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "damage_dealt": 0,
            "cowards_cant_block": False,
            "fizzled": True,
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            PYROPHOBIA_EVENT,
            f"{PYROPHOBIA_NAME}: target creature missing or illegal (fizzled)",
            details,
        )
        return actor, details

    damage_dealt = _apply_damage_to_creature(sink, actor, target, PYROPHOBIA_DAMAGE_AMOUNT)

    # Record CR 400.7-durable turn-scoped blocking restriction on PlayerState.stats
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        riders = stats.get(PYROPHOBIA_STATS_KEY)
        if not isinstance(riders, list):
            riders = []
            stats[PYROPHOBIA_STATS_KEY] = riders
        riders.append(
            {
                "turn_sequence": cur_turn,
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_ref": intent.target_ref,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(getattr(target, "ref", intent.target_ref)),
        "target_object_id": str(getattr(target, "object_id", "")),
        "damage_dealt": damage_dealt,
        "marked_damage_after": int(getattr(target, "marked_damage", 0) or 0),
        "cowards_cant_block": True,
        "fizzled": False,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        PYROPHOBIA_EVENT,
        f"{PYROPHOBIA_NAME}: dealt {damage_dealt} damage to {details['target_ref']}; Cowards can't block this turn",
        details,
    )
    return actor, details


def _execute_trueheart_twins_exert(
    sink: Any,
    intent: TrueheartTwinsExertIntent,
) -> tuple[str, dict[str, Any]]:
    from ..exert_model import EXERT_PLAYER_ANNOTATION
    from ..tap_state import exert_permanent

    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if source is None or not _is_creature_on_battlefield(sink, source):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "exerted": False,
            "reason": "source_not_battlefield_creature",
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            TRUEHEART_TWINS_EXERT_EVENT,
            f"{TRUEHEART_TWINS_NAME}: exert skipped (source not a battlefield creature)",
            details,
        )
        return actor, details

    if getattr(source, "controller", None) != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "exerted": False,
            "reason": "source_not_controlled_by_actor",
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            TRUEHEART_TWINS_EXERT_EVENT,
            f"{TRUEHEART_TWINS_NAME}: exert skipped (source not controlled by actor)",
            details,
        )
        return actor, details

    used_engine_exert = False
    if hasattr(sink, "active_seats") and hasattr(sink, "_dispatch_semantic_event"):
        exert_permanent(
            sink,
            source,
            actor=actor,
            linked_program=None,
            trigger_batch=None,
            activation_price=False,
        )
        used_engine_exert = True
    else:
        annotations = getattr(source, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            source.annotations = annotations
        existing = annotations.get(EXERT_PLAYER_ANNOTATION, [])
        if not isinstance(existing, list):
            existing = []
        annotations[EXERT_PLAYER_ANNOTATION] = sorted({*existing, actor})

    details = {
        "source_ref": str(getattr(source, "ref", intent.source_ref)),
        "source_object_id": str(getattr(source, "object_id", "")),
        "controller": actor,
        "exerted": True,
        "used_engine_exert": used_engine_exert,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        TRUEHEART_TWINS_EXERT_EVENT,
        f"{TRUEHEART_TWINS_NAME}: exerted {details['source_ref']} as it attacks",
        details,
    )
    return actor, details


def _execute_trueheart_twins_pump(
    sink: Any,
    intent: TrueheartTwinsPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    cards = getattr(state, "cards", None) or {}
    pumped_refs: list[str] = []

    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "ref", "") or "")):
        if getattr(card, "controller", None) != actor:
            continue
        if not _is_creature_on_battlefield(sink, card):
            continue
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            card.annotations = annotations
        entries = annotations.get(TRUEHEART_TWINS_PUMP_ANNOTATION)
        if not isinstance(entries, list):
            entries = []
            annotations[TRUEHEART_TWINS_PUMP_ANNOTATION] = entries
        entries.append(
            {
                "turn_sequence": cur_turn,
                "power_delta": 1,
                "toughness_delta": 0,
                "source_ref": intent.source_ref,
                "exerted_ref": intent.exerted_ref,
            }
        )
        pumped_refs.append(str(getattr(card, "ref", "")))

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        riders = stats.get(TRUEHEART_TWINS_STATS_KEY)
        if not isinstance(riders, list):
            riders = []
            stats[TRUEHEART_TWINS_STATS_KEY] = riders
        riders.append(
            {
                "turn_sequence": cur_turn,
                "source_ref": intent.source_ref,
                "exerted_ref": intent.exerted_ref,
                "pumped_refs": pumped_refs,
                "power_delta": 1,
                "toughness_delta": 0,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "exerted_ref": intent.exerted_ref,
        "pumped_refs": pumped_refs,
        "power_delta": 1,
        "toughness_delta": 0,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        TRUEHEART_TWINS_PUMP_EVENT,
        f"{TRUEHEART_TWINS_NAME}: {len(pumped_refs)} creature(s) got +1/+0 until end of turn",
        details,
    )
    return actor, details


def execute_p2_b6_07_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PyrophobiaIntent):
        return _execute_pyrophobia(sink, intent)
    if isinstance(intent, TrueheartTwinsExertIntent):
        return _execute_trueheart_twins_exert(sink, intent)
    if isinstance(intent, TrueheartTwinsPumpIntent):
        return _execute_trueheart_twins_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b6_07 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_07_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_07_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
