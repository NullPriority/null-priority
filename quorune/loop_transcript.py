"""Build and match normalized transcripts of accepted legal actions."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, fields
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .model import Event, GameState


@dataclass(frozen=True, slots=True)
class TranscriptEntry:
    actor: str
    clock: tuple[int, str, str]
    response: Mapping[str, Any] | None
    priority_epoch: int | None = None


def collect_transcript(
    decisions: Sequence[Mapping[str, Any]], response_event_ids: Mapping[str, int],
    opportunities: Sequence[Mapping[str, Any]], *, first_turn: int, end_event: int,
    ending_decision_id: str | None = None,
) -> tuple[TranscriptEntry, ...]:
    """Join accepted decisions and empty auto-passes in chronological order."""
    if not decisions or decisions[0]["turn"] != first_turn:
        return ()
    try:
        boundaries = (*(response_event_ids[row["decision_id"]] for row in decisions), end_event)
    except KeyError:
        return ()
    issued = {row["decision_id"]: row for row in decisions}
    automatic = []
    epochs = {}
    for opportunity in opportunities:
        if not boundaries[0] <= opportunity["event_sequence"] < end_event:
            continue
        if opportunity["outcome"] != "pilot_task_issued":
            automatic.append(opportunity)
            continue
        decision_id = opportunity.get("decision_id")
        row = issued.get(decision_id)
        if row is None:
            if decision_id is None or decision_id != ending_decision_id:
                return ()
        elif (opportunity["seat"], opportunity["turn_sequence"], opportunity["phase"], opportunity["step"]) != (
            row["actor"], row["turn"], row["phase"], row["step"],
        ):
            return ()
        else:
            epochs[decision_id] = opportunity.get("priority_epoch")
    remaining = iter(automatic)
    pending = next(remaining, None)
    result = []
    for row, start, stop in zip(decisions, boundaries[:-1], boundaries[1:], strict=True):
        actor = row["actor"]
        if (not start < stop or row["turn"] < first_turn or not row.get("accepted")
                or row["principal"] != f"pilot:{actor}"):
            return ()
        result.append(TranscriptEntry(actor, (row["turn"] - first_turn, row["phase"], row["step"]), row,
                                      epochs.get(row["decision_id"])))
        while pending is not None and pending["event_sequence"] < stop:
            if (pending["outcome"] != "pass_only_auto_pass" or pending["meaningful_actions_exist"]
                    or pending["turn_sequence"] < first_turn):
                return ()
            clock = pending["turn_sequence"] - first_turn, pending["phase"], pending["step"]
            result.append(TranscriptEntry(pending["seat"], clock, None, pending.get("priority_epoch")))
            pending = next(remaining, None)
    return tuple(result)


def matching_suffix_sizes(
    signatures: Sequence[object], *, sizes: Iterable[int] | None = None,
) -> Iterator[int]:
    """Find matching chronological suffixes at candidate boundaries."""
    limit = len(signatures) // 2
    candidates = range(1, limit + 1) if sizes is None else sorted(set(sizes))
    for size in candidates:
        if 0 < size <= limit and signatures[-size:] == signatures[-2 * size:-size]:
            yield size



def public_effect_events(
    events: Iterable[Event], allowed: Set[str], *, omit_passes: bool = False,
    private_bookkeeping: Set[str] = frozenset(),
) -> list[Event] | None:
    """Collect the demonstrated effects, failing closed on unexpected events."""
    public = []
    for event in events:
        if event.code == "decision.response" or event.code in private_bookkeeping:
            continue
        if event.code not in allowed or "spectator" not in event.visibility:
            return None
        if not omit_passes or event.code != "priority.pass":
            public.append(event)
    return public



def state_changed_outside(before: GameState, after: GameState, excluded: Set[str]) -> bool:
    """Reject any change outside the fields the outcome proof accounts for."""
    return any(
        getattr(before, field.name) != getattr(after, field.name)
        for field in fields(before) if field.name not in excluded
    )
