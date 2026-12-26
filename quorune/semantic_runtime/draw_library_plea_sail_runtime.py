"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-76`` (``p2-b3-16``).

Cards covered:
1. ``Plea for Power`` (``8b886623-5c96-48dd-a3d2-fd5865c58ff5``, ``{3}{U}``, Sorcery)
   - Will of the council — Starting with you, each player votes for time or
     knowledge. If time gets more votes, take an extra turn after this one. If
     knowledge gets more votes or the vote is tied, draw three cards.
     (CR 500.7 / 608.2c / 701.38)
2. ``Sail into the West`` (``0a8956d0-bd37-4305-8443-4df043796f6e``, ``{2}{G}{U}``, Instant)
   - Will of the council — Starting with you, each player votes for return or
     embark. If return gets more votes, each player returns up to two cards from
     their graveyard to their hand, then you exile Sail into the West. If embark
     gets more votes or the vote is tied, each player may discard their hand and
     draw seven cards.
     (CR 404.1 / 608.2c / 701.8 / 701.38)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..rules.p2_common import non_empty_str
from .context import SemanticNodeError
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PLEA_FOR_POWER_NAME = "Plea for Power"
PLEA_FOR_POWER_ORACLE_ID = "8b886623-5c96-48dd-a3d2-fd5865c58ff5"
PLEA_FOR_POWER_TEMPLATE_ID = "p2-b3-16-plea-for-power-v1"
PLEA_FOR_POWER_OP = "p2_b3_16_plea_for_power_vote"
PLEA_FOR_POWER_HANDLER_ID = "choice.p2-b3-16.plea-for-power-will-of-the-council.v1"
PLEA_FOR_POWER_CAPABILITY = "spell.plea_for_power.will_of_the_council_extra_turn_or_draw"
PLEA_FOR_POWER_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
)
PLEA_FOR_POWER_VOTE_OPTIONS: tuple[str, str] = ("time", "knowledge")

SAIL_INTO_THE_WEST_NAME = "Sail into the West"
SAIL_INTO_THE_WEST_ORACLE_ID = "0a8956d0-bd37-4305-8443-4df043796f6e"
SAIL_INTO_THE_WEST_TEMPLATE_ID = "p2-b3-16-sail-into-the-west-v1"
SAIL_INTO_THE_WEST_OP = "p2_b3_16_sail_into_the_west_vote"
SAIL_INTO_THE_WEST_HANDLER_ID = "choice.p2-b3-16.sail-into-the-west-will-of-the-council.v1"
SAIL_INTO_THE_WEST_CAPABILITY = "spell.sail_into_the_west.will_of_the_council_return_or_wheel"
SAIL_INTO_THE_WEST_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
)
SAIL_INTO_THE_WEST_VOTE_OPTIONS: tuple[str, str] = ("return", "embark")
SAIL_EMBARK_CHOICES: tuple[str, str] = ("discard_and_draw", "decline")

P2_B3_16_OPS: frozenset[str] = frozenset(
    {
        PLEA_FOR_POWER_OP,
        SAIL_INTO_THE_WEST_OP,
    }
)

P2_B3_16_CAPABILITIES: tuple[str, ...] = (
    PLEA_FOR_POWER_CAPABILITY,
    SAIL_INTO_THE_WEST_CAPABILITY,
)

P2_B3_16_ORACLE_IDS: dict[str, str] = {
    PLEA_FOR_POWER_NAME: PLEA_FOR_POWER_ORACLE_ID,
    SAIL_INTO_THE_WEST_NAME: SAIL_INTO_THE_WEST_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Pure rules helpers
# ---------------------------------------------------------------------------

def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return active seats rotated so ``active_seat`` is first."""
    seat_tuple = tuple(str(s) for s in seats)
    if not seat_tuple:
        return ()
    if active_seat not in seat_tuple:
        return seat_tuple
    idx = seat_tuple.index(active_seat)
    return seat_tuple[idx:] + seat_tuple[:idx]


def tally_plea_votes(ballots: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Count ``time`` and ``knowledge`` votes from ordered ``(seat, choice)`` pairs."""
    counts = {"time": 0, "knowledge": 0}
    for _seat, choice in ballots:
        key = str(choice).casefold()
        if key not in counts:
            raise ValueError(f"Invalid Plea for Power vote choice: {choice!r}")
        counts[key] += 1
    return counts


def plea_outcome(ballots: Sequence[tuple[str, str]]) -> str:
    """Return ``'time'`` iff time strictly leads; otherwise ``'knowledge'`` (ties draw 3)."""
    counts = tally_plea_votes(ballots)
    return "time" if counts["time"] > counts["knowledge"] else "knowledge"


def tally_sail_votes(ballots: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Count ``return`` and ``embark`` votes from ordered ``(seat, choice)`` pairs."""
    counts = {"return": 0, "embark": 0}
    for _seat, choice in ballots:
        key = str(choice).casefold()
        if key not in counts:
            raise ValueError(f"Invalid Sail into the West vote choice: {choice!r}")
        counts[key] += 1
    return counts


def sail_outcome(ballots: Sequence[tuple[str, str]]) -> str:
    """Return ``'return'`` iff return strictly leads; otherwise ``'embark'`` (ties wheel)."""
    counts = tally_sail_votes(ballots)
    return "return" if counts["return"] > counts["embark"] else "embark"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = getattr(sink, "state", sink)
    cards = getattr(state, "cards", None)
    if not cards:
        return None
    for card in cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _draw_n_cards(sink: Any, player: str, count: int, *, reason: str) -> int:
    """Draw ``count`` cards for ``player`` using engine draw API."""
    if count <= 0:
        return 0
    if hasattr(sink, "draw"):
        drawn = sink.draw(player, count, reason=reason)
        if isinstance(drawn, int):
            return drawn
        return len(drawn) if drawn is not None else 0
    if hasattr(sink, "draw_cards"):
        try:
            drawn = sink.draw_cards(player, count, reason=reason)
        except TypeError:
            drawn = sink.draw_cards(player, count)
        if isinstance(drawn, int):
            return drawn
        return len(drawn) if drawn is not None else 0
    pstate = sink.state.players[player]
    lib = pstate.zones["library"]
    hand = pstate.zones["hand"]
    moved = 0
    for _ in range(count):
        if not lib:
            break
        oid = lib.pop(0)
        card = sink.state.cards[oid]
        card.zone = "hand"
        hand.append(oid)
        known = list(getattr(card, "known_to", ()))
        if player not in known:
            known.append(player)
        card.known_to = known
        moved += 1
    return moved


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PleaForPowerVoteNoopIntent:
    actor: str
    stack_ref: str
    reason: str = PLEA_FOR_POWER_NAME


@dataclass(frozen=True, slots=True)
class PleaForPowerExtraTurnIntent:
    """Time strictly won: controller takes an extra turn after this one."""
    actor: str
    stack_ref: str
    time_votes: int
    knowledge_votes: int
    ballots: tuple[tuple[str, str], ...]
    reason: str = PLEA_FOR_POWER_NAME

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.reason, field="reason")


@dataclass(frozen=True, slots=True)
class PleaForPowerDrawIntent:
    """Knowledge won or tied: controller draws three cards."""
    actor: str
    stack_ref: str
    time_votes: int
    knowledge_votes: int
    ballots: tuple[tuple[str, str], ...]
    count: int = 3
    reason: str = PLEA_FOR_POWER_NAME

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.reason, field="reason")


@dataclass(frozen=True, slots=True)
class SailVoteNoopIntent:
    actor: str
    stack_ref: str
    reason: str = SAIL_INTO_THE_WEST_NAME


@dataclass(frozen=True, slots=True)
class SailReturnGraveyardIntent:
    """Return up to two cards from ``actor``'s graveyard to their hand."""
    actor: str
    selected_refs: tuple[str, ...]
    expected_logical_ids: tuple[str, ...]
    reason: str = SAIL_INTO_THE_WEST_NAME

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.reason, field="reason")
        if len(self.selected_refs) != len(self.expected_logical_ids):
            raise SemanticNodeError("Sail return refs and logical ids must align")
        if len(self.selected_refs) > 2:
            raise SemanticNodeError("Sail into the West returns at most two graveyard cards per player")


@dataclass(frozen=True, slots=True)
class SailExileSelfIntent:
    """Exile Sail into the West after all players finish returning on the 'return' branch."""
    actor: str
    stack_ref: str
    source_object_id: str | None
    return_votes: int
    embark_votes: int
    ballots: tuple[tuple[str, str], ...]
    reason: str = SAIL_INTO_THE_WEST_NAME

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.stack_ref, field="stack_ref")
        non_empty_str(self.reason, field="reason")


@dataclass(frozen=True, slots=True)
class SailEmbarkChoiceIntent:
    """Optional discard-hand-and-draw-seven for one player on the 'embark' / tie branch."""
    actor: str
    accept: bool
    reason: str = SAIL_INTO_THE_WEST_NAME

    def __post_init__(self) -> None:
        non_empty_str(self.actor, field="actor")
        non_empty_str(self.reason, field="reason")
        if type(self.accept) is not bool:
            raise SemanticNodeError("Sail embark accept must be a bool")


P2_B3_16_INTENT_TYPES: tuple[type, ...] = (
    PleaForPowerVoteNoopIntent,
    PleaForPowerExtraTurnIntent,
    PleaForPowerDrawIntent,
    SailVoteNoopIntent,
    SailReturnGraveyardIntent,
    SailExileSelfIntent,
    SailEmbarkChoiceIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _exec_plea_for_power_vote_noop(
    sink: Any,
    intent: PleaForPowerVoteNoopIntent,
) -> tuple[str, dict[str, Any]]:
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "plea_for_power.vote.skipped",
            f"{PLEA_FOR_POWER_NAME}: no active voters available.",
            {"stack": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, {"outcome": "skipped"}


def _exec_plea_for_power_extra_turn(
    sink: Any,
    intent: PleaForPowerExtraTurnIntent,
) -> tuple[str, dict[str, Any]]:
    if hasattr(sink, "schedule_extra_turn"):
        sink.schedule_extra_turn(intent.actor, source=intent.reason)
    details = {
        "stack": intent.stack_ref,
        "outcome": "time",
        "time_votes": intent.time_votes,
        "knowledge_votes": intent.knowledge_votes,
        "ballots": [list(b) for b in intent.ballots],
        "extra_turn_scheduled": True,
    }
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "plea_for_power.vote.resolved",
            f"{PLEA_FOR_POWER_NAME}: time wins ({intent.time_votes}-{intent.knowledge_votes}); scheduled an extra turn.",
            details,
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, details


def _exec_plea_for_power_draw(
    sink: Any,
    intent: PleaForPowerDrawIntent,
) -> tuple[str, dict[str, Any]]:
    drawn = _draw_n_cards(sink, intent.actor, intent.count, reason=intent.reason)
    details = {
        "stack": intent.stack_ref,
        "outcome": "knowledge",
        "time_votes": intent.time_votes,
        "knowledge_votes": intent.knowledge_votes,
        "ballots": [list(b) for b in intent.ballots],
        "drawn": drawn,
    }
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "plea_for_power.vote.resolved",
            f"{PLEA_FOR_POWER_NAME}: knowledge wins or ties ({intent.knowledge_votes}-{intent.time_votes}); drew {drawn} card(s).",
            details,
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, details


def _exec_sail_vote_noop(
    sink: Any,
    intent: SailVoteNoopIntent,
) -> tuple[str, dict[str, Any]]:
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "sail_into_the_west.vote.skipped",
            f"{SAIL_INTO_THE_WEST_NAME}: no active voters available.",
            {"stack": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, {"outcome": "skipped"}


def _exec_sail_return_graveyard(
    sink: Any,
    intent: SailReturnGraveyardIntent,
) -> tuple[str, dict[str, Any]]:
    returned_refs: list[str] = []
    for ref, expected_lid in zip(intent.selected_refs, intent.expected_logical_ids):
        card = _card_by_ref(sink, ref)
        card_lid = getattr(card, "logical_object_id", None) if card is not None else None
        if (
            card is None
            or card.zone != "graveyard"
            or card.owner != intent.actor
            or (expected_lid and card_lid is not None and card_lid != expected_lid)
        ):
            continue
        if hasattr(sink, "move_object_intent"):
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=intent.actor,
                    object_ref=card.ref,
                    expected_zones=("graveyard",),
                    destination="hand",
                    reason=intent.reason,
                    owned_only=True,
                    optional_if_missing=True,
                    expected_zone_change_counter=getattr(card, "zone_change_counter", None),
                )
            )
        else:
            sink.move_card(card.object_id, "hand", reason=intent.reason)
        moved = sink.state.cards.get(card.object_id)
        if moved is not None and moved.zone == "hand":
            returned_refs.append(moved.ref)
    details = {
        "player": intent.actor,
        "returned_refs": returned_refs,
        "returned_count": len(returned_refs),
    }
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "sail_into_the_west.return.player",
            f"{SAIL_INTO_THE_WEST_NAME}: {intent.actor} returned {len(returned_refs)} card(s) from graveyard to hand.",
            details,
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, details


def _exec_sail_exile_self(
    sink: Any,
    intent: SailExileSelfIntent,
) -> tuple[str, dict[str, Any]]:
    exiled_self = False
    spell_card = None
    if intent.source_object_id:
        spell_card = sink.state.cards.get(intent.source_object_id)
    if spell_card is None:
        for item in sink.state.stack:
            if getattr(item, "ref", None) == intent.stack_ref:
                coid = getattr(item, "card_object_id", None)
                if coid:
                    spell_card = sink.state.cards.get(coid)
                break
    if spell_card is not None and spell_card.zone == "stack":
        if hasattr(sink, "move_object_intent"):
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=intent.actor,
                    object_ref=spell_card.ref,
                    expected_zones=("stack",),
                    destination="exile",
                    reason=intent.reason,
                    optional_if_missing=True,
                    expected_zone_change_counter=getattr(spell_card, "zone_change_counter", None),
                )
            )
        else:
            sink.move_card(spell_card.object_id, "exile", reason=intent.reason)
        moved = sink.state.cards.get(spell_card.object_id)
        exiled_self = moved is not None and moved.zone == "exile"
    elif spell_card is not None and spell_card.zone == "exile":
        exiled_self = True

    details = {
        "stack": intent.stack_ref,
        "outcome": "return",
        "return_votes": intent.return_votes,
        "embark_votes": intent.embark_votes,
        "ballots": [list(b) for b in intent.ballots],
        "exiled_self": exiled_self,
    }
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "sail_into_the_west.vote.resolved",
            f"{SAIL_INTO_THE_WEST_NAME}: return wins ({intent.return_votes}-{intent.embark_votes}); exiled self.",
            details,
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, details


def _exec_sail_embark_choice(
    sink: Any,
    intent: SailEmbarkChoiceIntent,
) -> tuple[str, dict[str, Any]]:
    discarded = 0
    drawn = 0
    if intent.accept:
        pstate = sink.state.players[intent.actor]
        hand_ids = list(pstate.zones.get("hand", ()))
        for oid in hand_ids:
            card = sink.state.cards.get(oid)
            if card is None or card.zone != "hand":
                continue
            if hasattr(sink, "move_card"):
                sink.move_card(card.object_id, "graveyard", reason=intent.reason)
            elif hasattr(sink, "move_object_intent"):
                sink.move_object_intent(
                    ZoneMoveIntent(
                        actor=intent.actor,
                        object_ref=card.ref,
                        expected_zones=("hand",),
                        destination="graveyard",
                        reason=intent.reason,
                        owned_only=True,
                        optional_if_missing=True,
                        expected_zone_change_counter=getattr(card, "zone_change_counter", None),
                    )
                )
            discarded += 1
        drawn = _draw_n_cards(sink, intent.actor, 7, reason=intent.reason)
    details = {
        "player": intent.actor,
        "accepted": intent.accept,
        "discarded": discarded,
        "drawn": drawn,
    }
    if hasattr(sink, "_log"):
        msg = (
            f"{SAIL_INTO_THE_WEST_NAME}: {intent.actor} discarded {discarded} card(s) and drew {drawn}."
            if intent.accept
            else f"{SAIL_INTO_THE_WEST_NAME}: {intent.actor} declined to discard hand and draw seven."
        )
        sink._log(
            intent.actor,
            "sail_into_the_west.embark.player",
            msg,
            details,
            importance=1,
            changed_players=[intent.actor],
        )
    return intent.actor, details


def execute_p2_b3_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PleaForPowerVoteNoopIntent):
        return _exec_plea_for_power_vote_noop(sink, intent)
    if isinstance(intent, PleaForPowerExtraTurnIntent):
        return _exec_plea_for_power_extra_turn(sink, intent)
    if isinstance(intent, PleaForPowerDrawIntent):
        return _exec_plea_for_power_draw(sink, intent)
    if isinstance(intent, SailVoteNoopIntent):
        return _exec_sail_vote_noop(sink, intent)
    if isinstance(intent, SailReturnGraveyardIntent):
        return _exec_sail_return_graveyard(sink, intent)
    if isinstance(intent, SailExileSelfIntent):
        return _exec_sail_exile_self(sink, intent)
    if isinstance(intent, SailEmbarkChoiceIntent):
        return _exec_sail_embark_choice(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-16 intent: {intent!r}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    del host
    op = str(raw_effect.get("op") or "")
    if op not in P2_B3_16_OPS:
        return None
    controller = non_empty_str(
        raw_effect.get("controller") if raw_effect.get("controller") not in (None, "$controller") else item.controller,
        field="controller",
    )
    ctx = getattr(item, "context", None) or {}
    if op == PLEA_FOR_POWER_OP:
        return {
            "op": PLEA_FOR_POWER_OP,
            "p2_b3_16_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(item.ref),
        }
    if op == SAIL_INTO_THE_WEST_OP:
        source_object_id = str(
            getattr(item, "card_object_id", None)
            or ctx.get("source_object_id")
            or getattr(item, "source_object_id", None)
            or ""
        )
        return {
            "op": SAIL_INTO_THE_WEST_OP,
            "p2_b3_16_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(item.ref),
            "source_object_id": source_object_id,
        }
    return None


__all__ = [
    "P2_B3_16_CAPABILITIES",
    "P2_B3_16_INTENT_TYPES",
    "P2_B3_16_OPS",
    "P2_B3_16_ORACLE_IDS",
    "PLEA_FOR_POWER_CAPABILITY",
    "PLEA_FOR_POWER_DEPS",
    "PLEA_FOR_POWER_HANDLER_ID",
    "PLEA_FOR_POWER_NAME",
    "PLEA_FOR_POWER_OP",
    "PLEA_FOR_POWER_ORACLE_ID",
    "PLEA_FOR_POWER_TEMPLATE_ID",
    "PLEA_FOR_POWER_VOTE_OPTIONS",
    "PleaForPowerDrawIntent",
    "PleaForPowerExtraTurnIntent",
    "PleaForPowerVoteNoopIntent",
    "SAIL_EMBARK_CHOICES",
    "SAIL_INTO_THE_WEST_CAPABILITY",
    "SAIL_INTO_THE_WEST_DEPS",
    "SAIL_INTO_THE_WEST_HANDLER_ID",
    "SAIL_INTO_THE_WEST_NAME",
    "SAIL_INTO_THE_WEST_OP",
    "SAIL_INTO_THE_WEST_ORACLE_ID",
    "SAIL_INTO_THE_WEST_TEMPLATE_ID",
    "SAIL_INTO_THE_WEST_VOTE_OPTIONS",
    "SailEmbarkChoiceIntent",
    "SailExileSelfIntent",
    "SailReturnGraveyardIntent",
    "SailVoteNoopIntent",
    "apnap_order",
    "bind_p2_b3_16_effect",
    "execute_p2_b3_16_intent",
    "plea_outcome",
    "sail_outcome",
    "tally_plea_votes",
    "tally_sail_votes",
]
