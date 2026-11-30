"""Informational per-turn clocks scoped to the running server process."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import time
from typing import Literal, TypedDict

from quorune.runtime import GameTurnBoundary


TurnClockOperation = Literal["configure", "disable", "pause", "resume", "extend"]
_TickStatus = Literal["waiting", "running", "paused", "elapsed"]
_MATCH_STATUSES = {"active", "paused"}
_EXTENSION_MS = 30_000


class TurnClockSnapshot(TypedDict):
    turn_sequence: int
    active_player: str | None
    duration_seconds: int
    remaining_ms: int
    status: _TickStatus
    manual_paused: bool
    game_paused: bool


class TurnClockConflict(ValueError):
    """The requested clock action no longer matches the committed match."""


@dataclass(frozen=True, slots=True)
class _Clock:
    duration_seconds: int
    timed_turn: int | None
    remaining_ms: int
    running_since: int | None = None
    manual_paused: bool = False

    def remaining_at(self, now: int) -> int:
        elapsed = 0 if self.running_since is None else now - self.running_since
        return max(0, self.remaining_ms - elapsed)


def _monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000


class TurnClockRegistry:
    def __init__(self, now_ms: Callable[[], int] = _monotonic_ms) -> None:
        self._now = now_ms
        self._boundaries: dict[str, GameTurnBoundary] = {}
        self._clocks: dict[str, _Clock] = {}

    def observe(self, boundary: GameTurnBoundary) -> None:
        game_id = boundary.game_id
        if boundary.status not in _MATCH_STATUSES:
            self._boundaries.pop(game_id, None)
            self._clocks.pop(game_id, None)
            return
        previous = self._boundaries.get(game_id)
        self._boundaries[game_id] = boundary
        clock = self._clocks.get(game_id)
        if clock is None or previous is None:
            return
        if boundary.turn_sequence != previous.turn_sequence:
            if boundary.committed and boundary.turn_sequence > previous.turn_sequence:
                since = self._now() if boundary.status == "active" and not clock.manual_paused else None
                self._clocks[game_id] = _Clock(
                    clock.duration_seconds, boundary.turn_sequence, clock.duration_seconds * 1000, since, clock.manual_paused,
                )
            else:
                # A recovered snapshot may identify the turn without knowing when it began.
                self._clocks[game_id] = replace(clock, timed_turn=None, running_since=None)
        elif clock.timed_turn == boundary.turn_sequence and boundary.status != previous.status:
            now = self._now()
            self._clocks[game_id] = replace(
                clock, remaining_ms=clock.remaining_at(now),
                running_since=now if boundary.status == "active" and not clock.manual_paused else None,
            )

    def snapshot(self, game_id: str, turn_sequence: int, game_status: str) -> TurnClockSnapshot | None:
        boundary = self._boundaries.get(game_id)
        clock = self._clocks.get(game_id)
        if boundary is None or clock is None or (boundary.turn_sequence, boundary.status) != (turn_sequence, game_status):
            return None
        remaining = clock.duration_seconds * 1000 if clock.timed_turn is None else clock.remaining_at(self._now())
        if clock.timed_turn is None:
            status: _TickStatus = "waiting"
        elif remaining == 0:
            status = "elapsed"
        else:
            status = "running" if clock.running_since is not None else "paused"
        return {
            "turn_sequence": boundary.turn_sequence,
            "active_player": boundary.active_player if clock.timed_turn is not None else None,
            "duration_seconds": clock.duration_seconds,
            "remaining_ms": remaining,
            "status": status,
            "manual_paused": clock.manual_paused,
            "game_paused": boundary.status == "paused",
        }

    def change(
        self, game_id: str, turn_sequence: int, game_status: str, operation: TurnClockOperation,
        duration_seconds: int | None = None,
    ) -> TurnClockSnapshot | None:
        boundary = self._boundaries.get(game_id)
        if boundary is None or (boundary.turn_sequence, boundary.status) != (turn_sequence, game_status):
            raise TurnClockConflict("The turn or match changed. Try again from the current table.")
        clock = self._clocks.get(game_id)
        if operation == "disable":
            self._clocks.pop(game_id, None)
        elif operation == "configure":
            if duration_seconds is None:
                raise TurnClockConflict("Choose a turn duration.")
            self._clocks[game_id] = (
                _Clock(duration_seconds, None, duration_seconds * 1000)
                if clock is None else replace(clock, duration_seconds=duration_seconds)
            )
        elif clock is None or clock.timed_turn is None:
            raise TurnClockConflict("The clock can be adjusted after its first timed turn starts.")
        else:
            self._clocks[game_id] = self._adjust(clock, boundary.status, operation)
        return self.snapshot(game_id, turn_sequence, game_status)

    def _adjust(self, clock: _Clock, game_status: str, operation: TurnClockOperation) -> _Clock:
        now = self._now()
        remaining = clock.remaining_at(now)
        if operation == "extend":
            remaining += _EXTENSION_MS
        manual_paused = clock.manual_paused if operation == "extend" else operation == "pause"
        running_since = now if game_status == "active" and not manual_paused else None
        return replace(clock, remaining_ms=remaining, running_since=running_since, manual_paused=manual_paused)
