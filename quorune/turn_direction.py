"""Logical traversal only. Physical seat rosters and extra turns stay unchanged."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

FIELD = "turn_direction"
MAX_REVERSALS = (1 << 63) - 1


def checked_count(count: int) -> int:
    if type(count) is not int or not 0 <= count <= MAX_REVERSALS:
        raise ValueError("Invalid turn reversal count")
    return count


def direction_fields(count: int) -> dict:
    if checked_count(count) == 0:
        return {}
    return {FIELD: {"version": 1, "reversals": count}}


def read_direction(record: Mapping) -> int:
    if FIELD not in record:
        return 0
    row = record[FIELD]
    if (type(row) is not dict or set(row) != {"version", "reversals"}
            or type(row["version"]) is not int or row["version"] != 1
            or not checked_count(row["reversals"])):
        raise ValueError("Invalid versioned turn direction")
    if "turn_order" in record:
        seats = record["turn_order"]
        if (type(seats) is not list or not seats or any(type(s) is not str or not s for s in seats)
                or len(set(seats)) != len(seats)
                or ("players" in record and (
                    not isinstance(record["players"], Mapping) or set(record["players"]) != set(seats)
                ))
                or record.get("last_normal_turn_player") not in (None, *seats)):
            raise ValueError("Invalid turn direction roster or normal cursor")
    return row["reversals"]


def directed_cycle(physical: Sequence[str], count: int) -> tuple[str, ...]:
    """Anchor at seat zero. Changing the view never moves or sorts a player."""
    seats = tuple(physical)
    if checked_count(count) % 2:
        return seats[:1] + seats[:0:-1]
    return seats


def directed_roster(state) -> tuple[str, ...]:
    physical = tuple(state.turn_order)
    count = checked_count(getattr(state, "turn_reversal_count", 0))
    config = getattr(state, "config", None)
    if not count % 2 or not (getattr(config, "giant_teams", None) or getattr(config, "archenemy_seat", None)):
        return directed_cycle(physical, count)

    # TeamCombat chooses the first living teammate in the physical roster.
    # Keep that ordering even across seat zero and when the anchor has left.
    from .team import TeamLedger

    ledger = TeamLedger.read(state)
    groups = []
    seen = set()
    for seat in physical:
        if seat not in seen:
            team = ledger.your_team(seat, physical)
            groups.append(team)
            seen.update(team)
    return tuple(member for team in (*groups[:1], *groups[:0:-1]) for member in team)


def directed_participants(state, live: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Validate the physical subsequence first, then project both axes together."""
    physical = tuple(state.turn_order)
    members = tuple(live)
    if (not physical or any(type(s) is not str or not s for s in physical)
            or len(physical) != len(set(physical))
            or members != tuple(s for s in physical if s in members)):
        raise ValueError("Directed traversal requires a physical seat subsequence")
    roster = directed_roster(state)
    return roster, tuple(s for s in roster if s in members)


def decision_order(state, live: Sequence[str], anchor: str | None) -> tuple[str, ...]:
    from .turn_priority_model import apnap_participants

    roster, participants = directed_participants(state, live)
    return apnap_participants(roster, participants, anchor)


@dataclass(frozen=True, slots=True)
class ReverseTurnOrderIntent:
    actor: str
    stack_ref: str
    source_id: str | None
    source_logical_id: str | None
