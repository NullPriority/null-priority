"""Stage B runtime handlers, intents, trigger detection, and stack binders for
P2 Batch 3 ``p2-sb-73`` (``p2-b3-13``).

Cards covered:
1. Elven Farsight (``04b35e95-2963-4a0a-bd1c-d516cda2dd37``, LTC)
   - Node 0 (``spell_ability``): Scry 3, then you may reveal the top card of your
     library. If a creature card is revealed this way, draw a card.
   - Uses ``prepend_effects`` to schedule the existing trusted ``scry`` (count 3)
     followed by ``p2_b3_13_elven_farsight_reveal_draw``.
2. Erestor of the Council (``b65e1dff-9423-4840-a6af-78cb3e6f4f31``, LTC)
   - Node 0 (``triggered_ability``): Whenever players finish voting, each opponent
     who voted for a choice you voted for creates a Treasure token. You scry X,
     where X is the number of opponents who voted for a choice you didn't vote for.
     Draw a card.
   - ``detect_erestor_voting_finished_triggers`` computes matching opponents (create
     a Treasure token each, in APNAP order) and non-matching opponent count ``X``
     (handling multi-vote ballots where an opponent can both match and not match),
     and enqueues a triggered ability onto ``pending_trigger_batches``.
   - Resolution creates the Treasure tokens, prepends ``scry`` with ``count=X``
     when ``X > 0`` (no scry event when ``X == 0``), and then draws a card.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ELVEN_FARSIGHT_ORACLE_ID = "04b35e95-2963-4a0a-bd1c-d516cda2dd37"
ELVEN_FARSIGHT_NAME = "Elven Farsight"
ELVEN_FARSIGHT_CAPABILITY = "spell.elven_farsight.scry_3_optional_reveal_top_creature_draw"
ELVEN_FARSIGHT_TEMPLATE_ID = "p2-b3-13-elven-farsight-resolve-v1"
ELVEN_FARSIGHT_RESOLVE_OP = "p2_b3_13_elven_farsight_resolve"
ELVEN_FARSIGHT_REVEAL_OP = "p2_b3_13_elven_farsight_reveal_draw"
ELVEN_FARSIGHT_RESOLVE_HANDLER_ID = "choice.p2_b3_13.elven_farsight_resolve.v1"
ELVEN_FARSIGHT_REVEAL_HANDLER_ID = "choice.p2_b3_13.elven_farsight_reveal_draw.v1"
ELVEN_FARSIGHT_REVEAL_EVENT = "p2.b3_13.elven_farsight.top_card_revealed"
ELVEN_FARSIGHT_DEPS: tuple[str, ...] = ()

ERESTOR_ORACLE_ID = "b65e1dff-9423-4840-a6af-78cb3e6f4f31"
ERESTOR_NAME = "Erestor of the Council"
ERESTOR_CAPABILITY = "trigger.erestor_of_the_council.voting_finished_treasure_scry_draw"
ERESTOR_TEMPLATE_ID = "p2-b3-13-erestor-voting-finished-v1"
ERESTOR_OP = "p2_b3_13_erestor_voting_finished"
ERESTOR_DRAW_OP = "p2_b3_13_erestor_draw"
ERESTOR_HANDLER_ID = "choice.p2_b3_13.erestor_voting_finished.v1"
ERESTOR_DRAW_HANDLER_ID = "choice.p2_b3_13.erestor_draw.v1"
ERESTOR_EVENT = "voting_finished"
ERESTOR_TREASURE_EVENT = "p2.b3_13.erestor.treasures_created"
ERESTOR_VOTE_CONTEXT_KEY = "p2_b3_13_erestor_vote_tally"
ERESTOR_DEPS: tuple[str, ...] = ()

P2_B3_13_ORACLE_IDS: dict[str, str] = {
    ELVEN_FARSIGHT_NAME: ELVEN_FARSIGHT_ORACLE_ID,
    ERESTOR_NAME: ERESTOR_ORACLE_ID,
}

P2_B3_13_OPS: frozenset[str] = frozenset(
    {
        ELVEN_FARSIGHT_RESOLVE_OP,
        ELVEN_FARSIGHT_REVEAL_OP,
        ERESTOR_OP,
        ERESTOR_DRAW_OP,
    }
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _require_current_resolving_stack_item(sink: Any, stack_ref: str, actor: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(
            f"p2_b3_13 intent requires current resolving stack item {stack_ref!r} for {actor!r}"
        )
    return item


def _reveal_card_to_active_seats(sink: Any, card: Any) -> list[str]:
    active = list(sink.active_seats)
    revealed = list(card.revealed_to)
    known = list(card.known_to)
    for seat in active:
        if seat not in revealed:
            revealed.append(seat)
        if seat not in known:
            known.append(seat)
    card.revealed_to = revealed
    card.known_to = known
    return active


def _draw_one_card(sink: Any, player: str, *, reason: str) -> list[str]:
    if hasattr(sink, "draw"):
        return list(sink.draw(player, 1, reason=reason))
    if hasattr(sink, "_draw_cards"):
        sink._draw_cards(player, 1, reason=reason)
        return []
    raise SemanticNodeError(f"Sink {type(sink).__name__!r} does not support drawing cards")


# ---------------------------------------------------------------------------
# Vote ballot normalization & Erestor trigger detection
# ---------------------------------------------------------------------------

def normalize_vote_ballots(
    ballots: Mapping[str, str | Sequence[str]] | Sequence[tuple[str, str | Sequence[str]]],
) -> dict[str, tuple[str, ...]]:
    """Normalize single-vote or multi-vote ballot records to ``{seat: (choice, ...)}``.

    Duplicate entries for the same seat are merged while preserving first-seen
    order. Empty/None choices are skipped.
    """
    pairs: list[tuple[str, str | Sequence[str] | None]] = []
    if isinstance(ballots, Mapping):
        for seat, raw in ballots.items():
            pairs.append((str(seat), raw))
    else:
        for entry in ballots:
            if not isinstance(entry, (tuple, list)) or len(entry) != 2:
                raise SemanticNodeError(f"Invalid vote ballot entry: {entry!r}")
            seat, raw = entry
            pairs.append((str(seat), raw))

    merged: dict[str, list[str]] = {}
    for seat, raw in pairs:
        bucket = merged.setdefault(seat, [])
        if raw is None:
            continue
        if isinstance(raw, str):
            items: Sequence[Any] = (raw,)
        elif isinstance(raw, Sequence):
            items = raw
        else:
            raise SemanticNodeError(f"Invalid vote choice value for {seat!r}: {raw!r}")
        for choice in items:
            if choice is None:
                continue
            text = str(choice).strip()
            if not text:
                continue
            if text not in bucket:
                bucket.append(text)
    return {seat: tuple(choices) for seat, choices in merged.items()}


def compute_erestor_vote_outcome(
    controller: str,
    active_seats: Sequence[str],
    ballots: Mapping[str, str | Sequence[str]] | Sequence[tuple[str, str | Sequence[str]]],
) -> tuple[tuple[str, ...], int, tuple[str, ...]]:
    """Return ``(matching_opponents, scry_count, non_matching_opponents)`` in APNAP order.

    Per Erestor of the Council's rules text:
    - Each opponent who voted for a choice you voted for creates a Treasure token
      (at most once per opponent, even if they cast multiple matching votes).
    - ``X`` is the number of opponents who voted for a choice you didn't vote for
      (each opponent counts at most once, even if they cast multiple non-matching
      votes).
    - An opponent with multiple votes who voted for BOTH a choice you voted for
      AND a choice you didn't vote for creates a Treasure token AND counts toward X.
    - If you didn't vote at all, 0 opponents match and every opponent who voted
      counts toward X.
    """
    if controller not in active_seats:
        return ((), 0, ())
    normalized = normalize_vote_ballots(ballots)
    controller_choices = set(normalized.get(controller, ()))
    ordered = apnap_order(tuple(active_seats), controller)

    matching: list[str] = []
    non_matching: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        opp_choices = set(normalized.get(seat, ()))
        if not opp_choices:
            continue
        if opp_choices & controller_choices:
            matching.append(seat)
        if opp_choices - controller_choices:
            non_matching.append(seat)
    return (tuple(matching), len(non_matching), tuple(non_matching))


def _is_live_erestor(host: Any, card: Any) -> bool:
    if (
        card is None
        or card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or card.controller not in host.active_seats
    ):
        return False
    if getattr(card, "oracle_id", None) == ERESTOR_ORACLE_ID:
        return True
    if getattr(card, "printed_name", None) == ERESTOR_NAME:
        card_db = getattr(host, "card_db", None)
        if card_db is not None:
            row = card_db.lookup(ERESTOR_NAME) if hasattr(card_db, "lookup") else None
            if row is not None and getattr(row, "oracle_id", None) == ERESTOR_ORACLE_ID:
                return True
        return True
    return False


def detect_erestor_voting_finished_triggers(
    host: Any,
    ballots: Mapping[str, str | Sequence[str]] | Sequence[tuple[str, str | Sequence[str]]],
    *,
    vote_source_label: str = "vote",
    enqueue: bool = True,
) -> list[Any]:
    """Detect and optionally enqueue Erestor of the Council triggers when voting finishes.

    Returns the list of constructed ``StackItem`` trigger objects (in APNAP order).
    """
    from ..model import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    active = tuple(host.active_seats)
    if not active:
        return []
    turn_order = tuple(host.state.turn_order)
    active_seat = getattr(host.state, "active_seat", turn_order[0] if turn_order else active[0])
    ordered_seats = apnap_order(active, active_seat if active_seat in active else active[0])
    seat_rank = {seat: idx for idx, seat in enumerate(ordered_seats)}

    candidates = [
        card
        for card in host.state.cards.values()
        if _is_live_erestor(host, card)
    ]
    if not candidates:
        return []
    candidates.sort(key=lambda c: (seat_rank.get(c.controller, 999), c.object_id))

    semantics = getattr(host, "semantics", None)
    erestor_semantic_key: str | None = None
    if semantics is not None and hasattr(semantics, "programs_for_oracle"):
        for prog in semantics.programs_for_oracle(ERESTOR_ORACLE_ID):
            if any(
                isinstance(e, Mapping) and e.get("op") == ERESTOR_OP
                for e in (getattr(prog, "effects", ()) or ())
            ):
                erestor_semantic_key = prog.key
                break

    normalized = normalize_vote_ballots(ballots)
    items: list[StackItem] = []
    event_seq = len(host.state.events)
    seats = list(getattr(host, "seats", ordered_seats))
    for idx, card in enumerate(candidates):
        matching, scry_count, non_matching = compute_erestor_vote_outcome(
            card.controller,
            ordered_seats,
            normalized,
        )
        stack_id = f"trig_erestor_{card.object_id}_{event_seq}_{idx}"
        item = StackItem(
            stack_id=stack_id,
            ref=stack_id,
            kind="triggered_ability",
            controller=card.controller,
            card_object_id=None,
            source_object_id=card.object_id,
            semantic_key=erestor_semantic_key,
            visibility=seats,
            label=f"{ERESTOR_NAME}: Whenever players finish voting",
            context={
                "source_logical_object_id": card.logical_object_id,
                "semantic_node_id": "front:n1",
                "trigger_event": ERESTOR_EVENT,
                ERESTOR_VOTE_CONTEXT_KEY: {
                    "matching_opponents": list(matching),
                    "scry_count": scry_count,
                    "non_matching_opponents": list(non_matching),
                    "vote_source_label": str(vote_source_label),
                },
            },
        )
        items.append(item)

    if enqueue and items:
        enqueue_trigger_batch(host, items)
    return items


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ElvenFarsightRevealAndDrawIntent:
    """Optionally reveal the top card of library; draw a card if it is a creature."""

    actor: str
    stack_ref: str
    reveal: bool
    expected_top_ref: str | None = None
    expected_top_logical_id: int | None = None
    reason: str = ELVEN_FARSIGHT_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Elven Farsight actor must be a nonempty string")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Elven Farsight stack_ref must be a nonempty string")
        if type(self.reveal) is not bool:
            raise SemanticNodeError("Elven Farsight reveal must be a bool")


@dataclass(frozen=True, slots=True)
class ErestorCreateTreasuresIntent:
    """Create one Treasure token for each matching opponent (APNAP order)."""

    actor: str
    stack_ref: str
    matching_opponents: tuple[str, ...]
    scry_count: int
    reason: str = ERESTOR_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Erestor actor must be a nonempty string")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Erestor stack_ref must be a nonempty string")
        if not isinstance(self.matching_opponents, tuple) or any(
            type(s) is not str or not s for s in self.matching_opponents
        ):
            raise SemanticNodeError("Erestor matching_opponents must be a tuple of seat ids")
        if type(self.scry_count) is not int or self.scry_count < 0:
            raise SemanticNodeError("Erestor scry_count must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class ErestorDrawCardIntent:
    """Draw a card for Erestor of the Council's controller."""

    actor: str
    stack_ref: str
    reason: str = ERESTOR_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Erestor draw actor must be a nonempty string")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Erestor draw stack_ref must be a nonempty string")


P2_B3_13_INTENT_TYPES: tuple[type, ...] = (
    ElvenFarsightRevealAndDrawIntent,
    ErestorCreateTreasuresIntent,
    ErestorDrawCardIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_elven_farsight_reveal_and_draw_intent(
    sink: Any,
    intent: ElvenFarsightRevealAndDrawIntent,
) -> dict[str, Any]:
    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    if not intent.reveal:
        return {"revealed": False, "is_creature": False, "drew": False}

    library = sink.state.players[intent.actor].zones["library"]
    if not library:
        return {"revealed": False, "is_creature": False, "drew": False}

    top_id = library[-1]
    top_card = sink.state.cards[top_id]
    if intent.expected_top_ref is not None and top_card.ref != intent.expected_top_ref:
        raise SemanticNodeError("Elven Farsight top card reference changed before reveal")
    if (
        intent.expected_top_logical_id is not None
        and top_card.logical_object_id != intent.expected_top_logical_id
    ):
        raise SemanticNodeError("Elven Farsight top card incarnation changed before reveal")

    viewers = _reveal_card_to_active_seats(sink, top_card)
    types, _subtypes, _supertypes = sink._effective_type_parts(top_card)
    is_creature = "creature" in types

    sink._log(
        intent.actor,
        ELVEN_FARSIGHT_REVEAL_EVENT,
        f"{intent.actor} revealed {top_card.printed_name} with {ELVEN_FARSIGHT_NAME}.",
        {
            "stack": intent.stack_ref,
            "card_ref": top_card.ref,
            "card_name": top_card.printed_name,
            "is_creature": is_creature,
        },
        importance=2,
        changed_players=viewers,
    )

    drew = False
    if is_creature:
        _draw_one_card(sink, intent.actor, reason=intent.reason)
        drew = True

    return {
        "revealed": True,
        "card_ref": top_card.ref,
        "card_name": top_card.printed_name,
        "is_creature": is_creature,
        "drew": drew,
    }


def execute_erestor_create_treasures_intent(
    sink: Any,
    intent: ErestorCreateTreasuresIntent,
) -> dict[str, Any]:
    from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
    from ..token_creation import create_tokens

    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    active = set(sink.active_seats)
    recipients: list[str] = []
    created_refs: list[str] = []
    for seat in intent.matching_opponents:
        if seat not in active:
            continue
        recipients.append(seat)
        created = create_tokens(
            sink,
            seat,
            name="Treasure",
            quantity=1,
            tapped=False,
            characteristics=dict(TREASURE_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        created_refs.extend(created)

    if recipients:
        sink._log(
            intent.actor,
            ERESTOR_TREASURE_EVENT,
            f"{ERESTOR_NAME}: {', '.join(recipients)} created a Treasure token.",
            {
                "stack": intent.stack_ref,
                "recipients": recipients,
                "created_refs": created_refs,
                "scry_count": intent.scry_count,
            },
            importance=2,
            changed_players=list(sink.active_seats),
        )
    return {
        "recipients": tuple(recipients),
        "created_refs": tuple(created_refs),
    }


def execute_erestor_draw_card_intent(
    sink: Any,
    intent: ErestorDrawCardIntent,
) -> dict[str, Any]:
    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    drawn = _draw_one_card(sink, intent.actor, reason=intent.reason)
    return {"drawn": tuple(drawn)}


def execute_p2_b3_13_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ElvenFarsightRevealAndDrawIntent):
        return (intent.actor, execute_elven_farsight_reveal_and_draw_intent(sink, intent))
    if isinstance(intent, ErestorCreateTreasuresIntent):
        return (intent.actor, execute_erestor_create_treasures_intent(sink, intent))
    if isinstance(intent, ErestorDrawCardIntent):
        return (intent.actor, execute_erestor_draw_card_intent(sink, intent))
    raise SemanticNodeError(f"Unsupported p2_b3_13 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_13_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind resolving stack item facts for Elven Farsight and Erestor of the Council."""
    op = raw_effect.get("op")
    if op not in P2_B3_13_OPS:
        return None
    if raw_effect.get("p2_b3_13_version") != 1:
        raise SemanticNodeError(f"{op!r} requires p2_b3_13_version == 1")

    controller = item.controller
    if controller not in host.active_seats:
        return None

    if op == ELVEN_FARSIGHT_RESOLVE_OP:
        # Short-circuit already-bound follow-up effects.
        if "_bound_controller" in raw_effect:
            return raw_effect
        scry_count = raw_effect.get("scry_count", 3)
        if type(scry_count) is not int or scry_count < 0:
            raise SemanticNodeError("Elven Farsight scry_count must be a nonnegative integer")
        return FrozenMap(
            {
                "op": ELVEN_FARSIGHT_RESOLVE_OP,
                "p2_b3_13_version": 1,
                "player": controller,
                "scry_count": scry_count,
                "_bound_controller": controller,
                "_stack_ref": item.ref,
            }
        )

    if op == ELVEN_FARSIGHT_REVEAL_OP:
        if "_bound_controller" in raw_effect:
            return raw_effect
        return FrozenMap(
            {
                "op": ELVEN_FARSIGHT_REVEAL_OP,
                "p2_b3_13_version": 1,
                "player": controller,
                "_bound_controller": controller,
                "_stack_ref": item.ref,
            }
        )

    if op == ERESTOR_OP:
        # Short-circuit already-bound effects (including prepend_effects re-entry).
        if "_matching_opponents" in raw_effect and "_scry_count" in raw_effect:
            return raw_effect
        context = getattr(item, "context", None) or {}
        tally = context.get(ERESTOR_VOTE_CONTEXT_KEY)
        if not isinstance(tally, Mapping):
            raise SemanticNodeError("Erestor trigger is missing recorded vote tally context")
        raw_matching = tally.get("matching_opponents", ())
        scry_count = tally.get("scry_count", 0)
        if type(scry_count) is not int or scry_count < 0:
            raise SemanticNodeError("Erestor scry_count must be a nonnegative integer")
        ordered = apnap_order(tuple(host.active_seats), controller)
        matching_set = {str(s) for s in raw_matching}
        matching_ordered = tuple(s for s in ordered if s != controller and s in matching_set)
        return FrozenMap(
            {
                "op": ERESTOR_OP,
                "p2_b3_13_version": 1,
                "player": controller,
                "_bound_controller": controller,
                "_stack_ref": item.ref,
                "_matching_opponents": matching_ordered,
                "_scry_count": scry_count,
            }
        )

    if op == ERESTOR_DRAW_OP:
        if "_bound_controller" in raw_effect:
            return raw_effect
        return FrozenMap(
            {
                "op": ERESTOR_DRAW_OP,
                "p2_b3_13_version": 1,
                "player": controller,
                "_bound_controller": controller,
                "_stack_ref": item.ref,
            }
        )

    return None


__all__ = [
    "ELVEN_FARSIGHT_CAPABILITY",
    "ELVEN_FARSIGHT_DEPS",
    "ELVEN_FARSIGHT_NAME",
    "ELVEN_FARSIGHT_ORACLE_ID",
    "ELVEN_FARSIGHT_RESOLVE_HANDLER_ID",
    "ELVEN_FARSIGHT_RESOLVE_OP",
    "ELVEN_FARSIGHT_REVEAL_EVENT",
    "ELVEN_FARSIGHT_REVEAL_HANDLER_ID",
    "ELVEN_FARSIGHT_REVEAL_OP",
    "ELVEN_FARSIGHT_TEMPLATE_ID",
    "ERESTOR_CAPABILITY",
    "ERESTOR_DEPS",
    "ERESTOR_DRAW_HANDLER_ID",
    "ERESTOR_DRAW_OP",
    "ERESTOR_EVENT",
    "ERESTOR_HANDLER_ID",
    "ERESTOR_NAME",
    "ERESTOR_OP",
    "ERESTOR_ORACLE_ID",
    "ERESTOR_TEMPLATE_ID",
    "ERESTOR_TREASURE_EVENT",
    "ERESTOR_VOTE_CONTEXT_KEY",
    "ElvenFarsightRevealAndDrawIntent",
    "ErestorCreateTreasuresIntent",
    "ErestorDrawCardIntent",
    "P2_B3_13_INTENT_TYPES",
    "P2_B3_13_OPS",
    "P2_B3_13_ORACLE_IDS",
    "bind_p2_b3_13_effect",
    "compute_erestor_vote_outcome",
    "detect_erestor_voting_finished_triggers",
    "execute_elven_farsight_reveal_and_draw_intent",
    "execute_erestor_create_treasures_intent",
    "execute_erestor_draw_card_intent",
    "execute_p2_b3_13_intent",
    "normalize_vote_ballots",
]
