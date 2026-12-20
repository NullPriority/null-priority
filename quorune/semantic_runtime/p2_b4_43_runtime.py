"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-163`` (``p2-b4-43``).

Cards covered:
1. Reverse the Sands (``b353f0ab-266c-4448-b93b-fafb68b03765``)
   - ``Redistribute any number of players' life totals. (Each of those players
     gets one life total back.)``

2. Whims of the Fates (``7d359434-eb1b-478e-a745-10e2c564d89f``)
   - ``Starting with you, each player separates all permanents they control
     into three piles. Then each player chooses one of their piles at random
     and sacrifices those permanents. (Piles can be empty.)``
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping, Sequence

from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

REVERSE_THE_SANDS_ORACLE_ID = "b353f0ab-266c-4448-b93b-fafb68b03765"
REVERSE_THE_SANDS_NAME = "Reverse the Sands"
REVERSE_THE_SANDS_CAPABILITY = "effect.reverse_the_sands.redistribute_life_totals"
REVERSE_THE_SANDS_TEMPLATE_ID = "p2-b4-43-reverse-the-sands-v1"
REVERSE_THE_SANDS_OP = "p2_b4_43_reverse_the_sands"
REVERSE_THE_SANDS_HANDLER_ID = "choice.p2_b4_43.reverse_the_sands.v1"
REVERSE_THE_SANDS_EVENT = "p2.b4_43.reverse_the_sands.redistributed"
REVERSE_THE_SANDS_STATS_KEY = "p2_b4_43_reverse_the_sands_records"

WHIMS_OF_THE_FATES_ORACLE_ID = "7d359434-eb1b-478e-a745-10e2c564d89f"
WHIMS_OF_THE_FATES_NAME = "Whims of the Fates"
WHIMS_OF_THE_FATES_CAPABILITY = (
    "effect.whims_of_the_fates.three_piles_random_sacrifice"
)
WHIMS_OF_THE_FATES_TEMPLATE_ID = "p2-b4-43-whims-of-the-fates-v1"
WHIMS_OF_THE_FATES_OP = "p2_b4_43_whims_of_the_fates"
WHIMS_OF_THE_FATES_HANDLER_ID = "choice.p2_b4_43.whims_of_the_fates.v1"
WHIMS_OF_THE_FATES_EVENT = "p2.b4_43.whims_of_the_fates.resolved"
WHIMS_OF_THE_FATES_STATS_KEY = "p2_b4_43_whims_of_the_fates_records"

P2_B4_43_ORACLE_IDS: dict[str, str] = {
    REVERSE_THE_SANDS_NAME: REVERSE_THE_SANDS_ORACLE_ID,
    WHIMS_OF_THE_FATES_NAME: WHIMS_OF_THE_FATES_ORACLE_ID,
}

P2_B4_43_OPS: frozenset[str] = frozenset(
    {
        REVERSE_THE_SANDS_OP,
        WHIMS_OF_THE_FATES_OP,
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


def _ensure_stats_list(pstate: Any, key: str) -> list[Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(
    sink: Any,
    actor: str,
    event_kind: str,
    message: str,
    details: dict[str, Any],
) -> None:
    log_fn = getattr(sink, "log_event", None)
    if callable(log_fn):
        log_fn(event_kind, message, actor=actor, **details)
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            {
                "kind": event_kind,
                "actor": actor,
                "message": message,
                "details": dict(details),
            }
        )


def _in_game_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    return tuple(
        seat
        for seat in turn_order
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def resolve_whims_player_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats in APNAP order starting with ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    if controller in turn_order:
        ordered = apnap_order(turn_order, controller)
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if seat in players and bool(getattr(players[seat], "in_game", True))
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return next(
        (c for c in cards.values() if getattr(c, "ref", None) == identifier),
        None,
    )


def battlefield_permanents_controlled_by(
    host_or_query: Any, seat: str
) -> list[Any]:
    """Return all battlefield permanents currently controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result = [
        card
        for card in cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == seat
    ]
    result.sort(key=lambda c: str(getattr(c, "object_id", "")))
    return result


def normalize_life_redistribution(
    host_or_query: Any,
    raw_assignments: Mapping[str, Any] | None,
) -> tuple[tuple[str, int], ...]:
    """Validate and normalize a life-total redistribution mapping.

    ``raw_assignments`` may map:
    - ``{seat: new_life_int}`` (must be a permutation of participating players'
      current life totals), OR
    - ``{seat: source_seat_str}`` (each participating player receives the
      current life total of ``source_seat``; ``source_seat`` values must be a
      permutation of participating players).
    """
    if not raw_assignments:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}

    seats = list(raw_assignments.keys())
    for seat in seats:
        if seat not in players:
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: unknown player seat {seat!r}"
            )
        if not bool(getattr(players[seat], "in_game", True)):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: player {seat!r} is not in the game"
            )

    current_lives = {seat: int(getattr(players[seat], "life", 0)) for seat in seats}
    values = list(raw_assignments.values())
    if all(isinstance(v, str) for v in values):
        source_seats = [str(v) for v in values]
        if Counter(source_seats) != Counter(seats):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: source player seats must be a permutation of participating players"
            )
        resolved = [(seat, current_lives[str(raw_assignments[seat])]) for seat in seats]
    elif all(isinstance(v, int) and not isinstance(v, bool) for v in values):
        new_lives = [int(v) for v in values]
        if Counter(new_lives) != Counter(current_lives.values()):
            raise SemanticNodeError(
                f"{REVERSE_THE_SANDS_NAME}: assigned life totals must be a permutation of participating players' current life totals"
            )
        resolved = [(seat, int(raw_assignments[seat])) for seat in seats]
    else:
        raise SemanticNodeError(
            f"{REVERSE_THE_SANDS_NAME}: assignments must map seats uniformly to ints or source seat strings"
        )

    return tuple(resolved)


def normalize_three_piles(
    host_or_query: Any,
    seat: str,
    raw_piles: Sequence[Sequence[str]],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Validate that ``raw_piles`` partitions all battlefield permanents
    controlled by ``seat`` into exactly three piles (empty piles allowed).

    Returns a 3-tuple of tuples of canonical ``object_id`` strings.
    """
    if not isinstance(raw_piles, (list, tuple)) or len(raw_piles) != 3:
        raise SemanticNodeError(
            f"{WHIMS_OF_THE_FATES_NAME}: player {seat!r} must supply exactly three piles"
        )

    controlled = battlefield_permanents_controlled_by(host_or_query, seat)
    controlled_oids = {str(card.object_id) for card in controlled}
    assigned_oids: list[str] = []
    normalized_piles: list[tuple[str, ...]] = []

    for pile_index, pile in enumerate(raw_piles):
        if not isinstance(pile, (list, tuple)):
            raise SemanticNodeError(
                f"{WHIMS_OF_THE_FATES_NAME}: pile {pile_index} for player {seat!r} must be a sequence"
            )
        pile_oids: list[str] = []
        for ident in pile:
            card = _card_by_object_id_or_ref(host_or_query, str(ident))
            if card is None:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: unknown permanent {ident!r} in pile {pile_index} for player {seat!r}"
                )
            oid = str(card.object_id)
            if oid not in controlled_oids:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: permanent {oid!r} is not controlled on the battlefield by {seat!r}"
                )
            if oid in assigned_oids:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: permanent {oid!r} appears in more than one pile for {seat!r}"
                )
            assigned_oids.append(oid)
            pile_oids.append(oid)
        normalized_piles.append(tuple(pile_oids))

    missing = controlled_oids - set(assigned_oids)
    if missing:
        raise SemanticNodeError(
            f"{WHIMS_OF_THE_FATES_NAME}: player {seat!r} failed to assign controlled permanents: {sorted(missing)}"
        )

    return (normalized_piles[0], normalized_piles[1], normalized_piles[2])


def choose_random_pile_index(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int,
    seed_hint: str = "",
) -> int:
    """Deterministically select pile index 0, 1, or 2 at random for ``seat``."""
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", None)
    if base_seed is None:
        base_seed = getattr(state, "seed", 0)
    material = f"whims:{base_seed}:{turn_sequence}:{seed_hint}:{seat}".encode("utf-8")
    digest = hashlib.sha256(material).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    return rng.randrange(3)


# ---------------------------------------------------------------------------
# Typed intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReverseTheSandsIntent:
    actor: str
    assignments: tuple[tuple[str, int], ...] = ()
    source_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class WhimsOfTheFatesIntent:
    actor: str
    piles_by_player: tuple[
        tuple[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]], ...
    ] = ()
    chosen_pile_indices: tuple[tuple[str, int], ...] = ()
    source_ref: str = ""
    seed_hint: str = ""
    turn_sequence: int = 0


P2_B4_43_INTENT_TYPES: tuple[type[Any], ...] = (
    ReverseTheSandsIntent,
    WhimsOfTheFatesIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b4_43_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_43_OPS:
        return None
    controller = str(
        raw_effect.get("controller")
        or getattr(item, "controller", None)
        or getattr(host, "active_player", "")
        or ""
    )
    bound = dict(raw_effect)
    bound.setdefault("controller", controller)
    bound.setdefault("player", controller)
    source_oid = str(getattr(item, "source_object_id", None) or "")
    if source_oid:
        bound.setdefault("_source_object_id", source_oid)
    stack_id = str(getattr(item, "stack_id", None) or "")
    if stack_id:
        bound.setdefault("_stack_id", stack_id)
    return bound


# ---------------------------------------------------------------------------
# Execution handlers
# ---------------------------------------------------------------------------

def _execute_reverse_the_sands(
    sink: Any,
    intent: ReverseTheSandsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor

    raw_map = dict(intent.assignments)
    validated = normalize_life_redistribution(sink, raw_map)

    changes: list[dict[str, Any]] = []
    old_lives: dict[str, int] = {}
    new_lives: dict[str, int] = {}
    for seat, new_life in validated:
        pstate = players[seat]
        old_life = int(getattr(pstate, "life", 0))
        old_lives[seat] = old_life
        new_lives[seat] = new_life
        delta = new_life - old_life
        pstate.life = new_life
        changes.append(
            {
                "seat": seat,
                "old_life": old_life,
                "new_life": new_life,
                "delta": delta,
                "life_gained": max(0, delta),
                "life_lost": max(0, -delta),
            }
        )

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "participants": [seat for seat, _ in validated],
        "old_lives": old_lives,
        "new_lives": new_lives,
        "changes": changes,
        "redistributed": len(validated) > 0,
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, REVERSE_THE_SANDS_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        REVERSE_THE_SANDS_EVENT,
        f"{REVERSE_THE_SANDS_NAME}: redistributed life totals for {len(validated)} player(s)",
        record,
    )
    return controller, record


def _execute_whims_of_the_fates(
    sink: Any,
    intent: WhimsOfTheFatesIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_trigger_events import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    controller = intent.actor
    ordered_seats = resolve_whims_player_order(sink, controller)

    piles_map = {seat: piles for seat, piles in intent.piles_by_player}
    chosen_override = {seat: idx for seat, idx in intent.chosen_pile_indices}

    resolved_piles: dict[str, list[list[str]]] = {}
    chosen_indices: dict[str, int] = {}
    sacrificed_oids: list[str] = []
    sacrificed_by_player: dict[str, list[str]] = {}

    # Phase 1: Validate all players' 3 piles in APNAP order starting with controller.
    for seat in ordered_seats:
        if seat in piles_map:
            three_piles = normalize_three_piles(sink, seat, piles_map[seat])
        else:
            controlled = battlefield_permanents_controlled_by(sink, seat)
            if controlled:
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: missing pile separation for player {seat!r}"
                )
            three_piles = ((), (), ())
        resolved_piles[seat] = [list(p) for p in three_piles]

    # Phase 2: Each player chooses one pile at random and sacrifices those permanents.
    for seat in ordered_seats:
        if seat in chosen_override:
            idx = int(chosen_override[seat])
            if idx not in (0, 1, 2):
                raise SemanticNodeError(
                    f"{WHIMS_OF_THE_FATES_NAME}: invalid pile index {idx!r} for player {seat!r}"
                )
        else:
            idx = choose_random_pile_index(
                sink,
                seat,
                turn_sequence=intent.turn_sequence,
                seed_hint=intent.seed_hint or intent.source_ref,
            )
        chosen_indices[seat] = idx
        pile_oids = resolved_piles[seat][idx]
        sacrificed_by_player[seat] = list(pile_oids)
        sacrificed_oids.extend(pile_oids)

    if sacrificed_oids:
        tx_owner = ZoneTransitionOwner(sink)
        changes = [(oid, "graveyard") for oid in sacrificed_oids]
        tx_kinds = {oid: ZoneTransitionKind.SACRIFICE for oid in sacrificed_oids}
        tx_owner.move_cards_simultaneously(
            changes,
            reason=WHIMS_OF_THE_FATES_NAME,
            transition_kinds=tx_kinds,
        )

    record = {
        "source_ref": intent.source_ref,
        "controller": controller,
        "player_order": list(ordered_seats),
        "piles_by_player": resolved_piles,
        "chosen_pile_indices": chosen_indices,
        "sacrificed_by_player": sacrificed_by_player,
        "sacrificed_object_ids": sacrificed_oids,
        "sacrificed_count": len(sacrificed_oids),
        "turn_sequence": intent.turn_sequence,
    }
    ctrl_state = players.get(controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, WHIMS_OF_THE_FATES_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        WHIMS_OF_THE_FATES_EVENT,
        f"{WHIMS_OF_THE_FATES_NAME}: sacrificed {len(sacrificed_oids)} permanent(s) across {len(ordered_seats)} player(s)",
        record,
    )
    return controller, record


def execute_p2_b4_43_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ReverseTheSandsIntent):
        return _execute_reverse_the_sands(sink, intent)
    if isinstance(intent, WhimsOfTheFatesIntent):
        return _execute_whims_of_the_fates(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_43 intent: {type(intent).__name__}")
